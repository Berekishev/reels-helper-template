"""ElevenLabs voiceover with word timings."""
import base64
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

from .media import probe, run

URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice}/with-timestamps"
TRANSCRIBE_URL = "https://api.elevenlabs.io/v1/speech-to-text"
FASTEST, SLOWEST = 1.15, 0.93


def _session() -> requests.Session:
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=Retry(
        total=3, backoff_factor=5, status_forcelist=(429, 500, 502, 503), allowed_methods=None,
        read=0, raise_on_status=False)))
    return session


def words_from_alignment(alignment: dict) -> list[dict]:
    words, current = [], None
    for char, start, end in zip(alignment["characters"],
                                alignment["character_start_times_seconds"],
                                alignment["character_end_times_seconds"]):
        if char.isspace():
            current = None
        elif current is None:
            current = {"text": char, "start": start, "end": end}
            words.append(current)
        else:
            current["text"] += char
            current["end"] = end
    # A dash standing alone is not a word: attach it to the one before.
    joined = []
    for word in words:
        if joined and not any(c.isalnum() for c in word["text"]):
            joined[-1]["text"] += " " + word["text"]
        else:
            joined.append(word)
    return joined


def tempo_for(duration: float, target: float) -> float:
    """Small speed change that brings the voice nearer the wanted length."""
    if abs(duration - target) <= 1.5:
        return 1.0
    return round(min(FASTEST, max(SLOWEST, duration / target)), 3)


def speak(api_key: str, voice: str, model: str, language: str, lines: list[str],
          target: float, folder: Path) -> tuple[Path, float, list[dict]]:
    response = _session().post(
        URL.format(voice=voice), params={"output_format": "mp3_44100_128"},
        headers={"xi-api-key": api_key}, timeout=180,
        json={"text": " ".join(lines), "model_id": model, "language_code": language})
    if not response.ok:
        raise RuntimeError(f"ElevenLabs {response.status_code}: {response.text[:500]}")
    data = response.json()
    raw, final = folder / "voice_raw.mp3", folder / "voice.wav"
    raw.write_bytes(base64.b64decode(data["audio_base64"]))
    words = words_from_alignment(data["alignment"])
    tempo = tempo_for(probe(raw)["duration"], target)
    run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-af", f"atempo={tempo}",
         "-ar", "48000", str(final)])
    for word in words:
        word["start"] /= tempo
        word["end"] /= tempo
    return final, probe(final)["duration"], words


def line_times(lines: list[str], words: list[dict]) -> list[tuple[float, float]]:
    """When each script line is spoken, matched by counting characters."""
    times, index = [], 0
    for line in lines:
        need = len("".join(line.split()))
        start = words[min(index, len(words) - 1)]["start"]
        got = 0
        while index < len(words) and got < need:
            got += len("".join(words[index]["text"].split()))
            index += 1
        times.append((start, words[index - 1]["end"]))
    return times


def transcribe(api_key: str, video: Path, folder: Path) -> tuple[str, list[dict]]:
    """Language ("kk" or "ru") and the spoken words with their times."""
    audio = folder / "speech.mp3"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-b:a", "96k", str(audio)])
    response = _session().post(
        TRANSCRIBE_URL, headers={"xi-api-key": api_key}, timeout=600,
        data={"model_id": "scribe_v2", "timestamps_granularity": "word", "tag_audio_events": "false"},
        files={"file": ("speech.mp3", audio.read_bytes(), "audio/mpeg")})
    if not response.ok:
        raise RuntimeError(f"ElevenLabs {response.status_code}: {response.text[:500]}")
    data = response.json()
    words = [{"text": w["text"].strip(), "start": w["start"], "end": w["end"]}
             for w in data["words"] if w["type"] == "word" and w["start"] is not None and w["text"].strip()]
    return ("kk" if data.get("language_code", "").startswith("k") else "ru"), words


def keep_ranges(words: list[dict], ranges: list[tuple[int, int]], length: float, fps: int,
                longest_pause: float = 0.45) -> tuple[list[tuple[float, float]], list[dict]]:
    """Turn kept word ranges into (start, seconds) pieces of the source.

    Long pauses inside a range are cut as well. Returns the pieces and the words on
    the new timeline.
    """
    runs: list[list[dict]] = []
    last_used = -1
    for first, last in ranges:
        first, last = max(first, last_used + 1, 0), min(last, len(words) - 1)
        for i in range(first, last + 1):
            if i == first or words[i]["start"] - words[i - 1]["end"] > longest_pause:
                runs.append([])
            runs[-1].append(words[i])
            last_used = i
    pieces, moved, now = [], [], 0.0
    source_end = 0.0
    for run_words in runs:
        start = max(source_end, run_words[0]["start"] - 0.10, 0.0)
        frames = max(1, round((min(length, run_words[-1]["end"] + 0.14) - start) * fps))
        frames = min(frames, max(1, int((length - start) * fps)))
        pieces.append((start, frames / fps))
        for word in run_words:
            moved.append({"text": word["text"], "start": max(now, now + word["start"] - start),
                          "end": min(now + frames / fps, now + word["end"] - start)})
        now += frames / fps
        source_end = start + frames / fps
    return pieces, moved


def sentences(words: list[dict]) -> tuple[list[str], list[tuple[float, float]]]:
    """The speech as sentences with their times, split at full stops."""
    groups: list[list[dict]] = [[]]
    for word in words:
        groups[-1].append(word)
        if word["text"][-1] in ".?!…":
            groups.append([])
    groups = [g for g in groups if g]
    return [" ".join(w["text"] for w in g) for g in groups], [(g[0]["start"], g[-1]["end"]) for g in groups]


def cut_audio(video: Path, pieces: list[tuple[float, float]], target: Path) -> Path:
    parts = "".join(
        f"[0:a]atrim={start:.4f}:{start + seconds:.4f},asetpts=PTS-STARTPTS,"
        f"afade=t=in:d=0.012,afade=t=out:st={max(0, seconds - 0.012):.4f}:d=0.012,"
        f"apad=whole_dur={seconds:.4f}[p{i}];" for i, (start, seconds) in enumerate(pieces))
    joined = "".join(f"[p{i}]" for i in range(len(pieces)))
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-filter_complex",
         f"{parts}{joined}concat=n={len(pieces)}:v=0:a=1,highpass=f=70,aresample=48000[a]",
         "-map", "[a]", str(target)])
    return target
