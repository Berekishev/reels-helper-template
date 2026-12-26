"""Whole runs with real ffmpeg and stand-ins for Telegram, Claude and ElevenLabs."""
import asyncio
import base64
import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from reelsbot import __main__ as app, agents, media, motion, voice


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *map(str, args)], check=True)


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    d = tmp_path_factory.mktemp("lib")
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=720x1280:r=30:d=6", "-pix_fmt", "yuv420p", d / "tall.mp4")
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=25:d=4", "-pix_fmt", "yuv420p", d / "wide.mp4")
    ffmpeg("-f", "lavfi", "-i", "mandelbrot=s=900x1200", "-frames:v", "1", d / "photo.jpg")
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=6", "-f", "lavfi", "-i", "sine=300:d=6",
           "-pix_fmt", "yuv420p", d / "talk.mp4")
    ffmpeg("-f", "lavfi", "-i", "sine=500:d=5", d / "voice.mp3")
    (d / "bad.mp4").write_bytes(b"not a video")
    return d


USAGE = SimpleNamespace(input_tokens=1, output_tokens=1)


class Telegram:
    def __init__(self, library, posts):
        self.library, self.posts = library, posts
        self.videos, self.notices, self.on = [], [], True

    def is_connected(self):
        return self.on

    async def connect(self):
        self.on = True

    async def get_messages(self, _, ids):
        assert self.on
        return [self.posts.get(i) for i in ids] if isinstance(ids, list) else self.posts.get(ids)

    async def download_media(self, message, file):
        assert self.on
        target = file + message.name[message.name.rindex("."):]
        shutil.copy(self.library / message.name, target)
        return target

    async def send_file(self, _, path, caption, **kwargs):
        assert self.on
        self.videos.append((media.probe(path), caption))

    async def send_message(self, _, text):
        assert self.on
        self.notices.append(text)

    async def disconnect(self):
        self.on = False


def post(i, name, caption="", album=None):
    mime = {"mp4": "video/mp4", "jpg": "image/jpeg"}[name.split(".")[-1]]
    return SimpleNamespace(id=i, name=name, media=True, photo=None, sticker=None, voice=None,
                           document=SimpleNamespace(attributes=[]), raw_text=caption, grouped_id=album,
                           file=SimpleNamespace(mime_type=mime, size=1000))


class Claude:
    """Answers by schema. `rejected` ids fail the screening, `fails` names the schemas that get no answer."""
    def __init__(self, rejected=(), fails=(), code=motion.DEFAULT_DESIGN, talks=True):
        self.talks, self.styled = talks, 0
        self.rejected, self.fails, self.code, self.briefs = set(rejected), fails, code, []
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self.parse))

    def parse(self, output_format, messages, **_):
        text = messages[0]["content"][-1]["text"]
        if any("chose the reference" in b.get("text", "") for b in messages[0]["content"]):
            self.styled += 1
        if output_format in self.fails:
            return SimpleNamespace(stop_reason="refusal", parsed_output=None, usage=USAGE)
        if output_format is agents.Review:
            ids = [int(x) for x in text.split(": ")[1].split(", ")]
            answer = agents.Review(verdicts=[agents.Verdict(material_id=i, usable=i not in self.rejected,
                                                            reason="test") for i in ids])
        elif output_format is agents.Script:
            self.briefs.append(next(b["text"] for b in messages[0]["content"]
                                    if b["type"] == "text" and b["text"].startswith("Language:")))
            answer = agents.Script(topic="негіз", hook_title="Брусчатка неге отырады?",
                                   lines=["Брусчатка неге отырып қалады? " * 5, "Офиске келіңіз!"],
                                   caption="Кеңес", hashtags=["брусчатка", "#аула"])
        elif output_format is agents.Style:
            answer = agents.Style(structure="s", editing="fast", titles="big", graphics="g", colours="#fff", mood="m")
        elif output_format is agents.Speech:
            answer = agents.Speech(speaks_to_viewers=self.talks)
        elif output_format is agents.Design:
            answer = agents.Design(idea="Төселген тас", code=self.code)
        elif output_format is agents.DesignReview:
            answer = agents.DesignReview(good=True, problems=[], code="")
        elif output_format is agents.SpeechCut:
            answer = agents.SpeechCut(ranges=[agents.Range(first=0, last=2), agents.Range(first=6, last=8)],
                                      topic="сөз", hook_title="Өз даусым", caption="Менің видеом", hashtags=["аула"])
        else:
            answer = agents.EditPlan(phrases=[agents.Phrase(line=0, text="отырып қалады", act="lay", shows="stones are laid")], cards=[], shots=[
                agents.Shot(material_id=1, start=5, seconds=3, fit="crop", motion="none"),
                agents.Shot(material_id=2, start=0, seconds=3, fit="blur", motion="none"),
                agents.Shot(material_id=3, start=0, seconds=3, fit="crop", motion="zoom_in"),
                agents.Shot(material_id=777, start=0, seconds=3, fit="crop", motion="none")])
        return SimpleNamespace(stop_reason="end_turn", parsed_output=answer, usage=USAGE)


@pytest.fixture
def run_bot(library, tmp_path, monkeypatch):
    for name in ("SOURCE_CHANNEL", "OUTPUT_CHANNEL", "ANTHROPIC_API_KEY", "ELEVENLABS_API_KEY"):
        monkeypatch.setenv(name, "@x")
    monkeypatch.setattr(app, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(app, "WORK_DIR", tmp_path / "work")

    def eleven(self, url, json=None, **_):
        if url == voice.TRANSCRIBE_URL:
            heard = [{"text": f"сөз{i}.", "type": "word", "start": i * 0.6, "end": i * 0.6 + 0.4} for i in range(9)]
            return SimpleNamespace(ok=True, json=lambda: {"language_code": "kaz", "words": heard})
        n = len(json["text"])
        times = [i * 5 / n for i in range(n + 1)]
        body = {"audio_base64": base64.b64encode((library / "voice.mp3").read_bytes()).decode(),
                "alignment": {"characters": list(json["text"]), "character_start_times_seconds": times[:-1],
                              "character_end_times_seconds": times[1:]}}
        return SimpleNamespace(ok=True, json=lambda: body)
    monkeypatch.setattr(voice.requests.Session, "post", eleven)

    def go(posts, claude):
        telegram = Telegram(library, {p.id: p for p in posts})

        async def connected():
            return telegram
        monkeypatch.setattr(app, "telegram", connected)
        monkeypatch.setattr(app.anthropic, "Anthropic", lambda **_: claude)
        error = None
        try:
            asyncio.run(app.make())
        except (Exception, SystemExit) as caught:
            error = caught
        return telegram, json.loads((tmp_path / "state.json").read_text()), error
    return go


GOOD = [post(1, "tall.mp4"), post(2, "wide.mp4", "Атырау"), post(3, "photo.jpg")]


def test_full_run_with_bad_file_and_rejected_material(run_bot):
    telegram, state, error = run_bot(
        [*GOOD, post(4, "bad.mp4"), post(5, "tall.mp4")], Claude(rejected=[5]))
    assert error is None and telegram.notices == []
    (info, caption), = telegram.videos
    assert info["duration"] == pytest.approx(6.1, abs=0.2)
    assert caption.endswith("#брусчатка #аула")
    materials = state["materials"]
    assert materials["4"]["broken"] and materials["5"]["broken"] and materials["5"]["uses"] == 0
    assert materials["1"]["uses"] == 1
    assert state["reels"][0]["language"] == "kk"


def test_second_run_moves_on_to_russian_and_knows_past_topics(run_bot):
    claude = Claude()
    run_bot(GOOD, claude)
    _, state, error = run_bot(GOOD, claude)
    assert error is None and [r["language"] for r in state["reels"]] == ["kk", "ru"]
    assert "Language: Russian" in claude.briefs[-1] and "негіз" in claude.briefs[-1]


@pytest.mark.parametrize("claude", [
    Claude(fails=[agents.EditPlan, agents.Design]),
    Claude(code="this is not JavaScript"),
    Claude(code="scene(0, 99, () => t => { if (t > 5.5) throw new Error('late'); });"),
], ids=["no answers", "broken design", "design breaks midway"])
def test_agent_failures_still_give_a_reel(run_bot, claude):
    telegram, _, error = run_bot(GOOD, claude)
    assert error is None and len(telegram.videos) == 1


def test_empty_channel_and_all_rejected_tell_the_owner(run_bot):
    for posts, claude in (([], Claude()), (GOOD, Claude(rejected=[1, 2, 3]))):
        telegram, state, error = run_bot(posts, claude)
        assert isinstance(error, app.NoMaterials)
        assert "Материал салыңыз" in telegram.notices[0] and state["reels"] == []


def test_instagram_failure_keeps_the_telegram_reel(run_bot, monkeypatch):
    config = app.load_config()
    config["instagram"]["enabled"] = True
    monkeypatch.setattr(app, "load_config", lambda: config)
    monkeypatch.setenv("INSTAGRAM_USER_ID", "1")
    monkeypatch.setenv("INSTAGRAM_TOKEN", "t")

    def refuse(*_, **__):
        raise RuntimeError("expired token")
    monkeypatch.setattr(app.instagram, "publish_reel", refuse)
    telegram, state, error = run_bot(GOOD, Claude())
    assert isinstance(error, app.InstagramFailed)
    assert len(telegram.videos) == 1 and len(state["reels"]) == 1
    assert "Instagram" in telegram.notices[0]


def test_own_voice_album_becomes_one_reel_and_the_daily_one_still_comes(run_bot):
    talk = [post(7, "talk.mp4", "Атырау", album=1), post(8, "talk.mp4", album=1)]
    telegram, state, error = run_bot([*GOOD, *talk], Claude())
    assert error is None and len(telegram.videos) == 2
    info, caption = telegram.videos[0]
    assert caption.startswith("Менің видеом")
    assert info["duration"] == pytest.approx(6 * 0.64 + app.INVITATION_SECONDS, abs=0.4)
    assert state["own_reels"][0]["posts"] == [7, 8] and len(state["reels"]) == 1
    assert state["materials"]["7"]["done"] and state["materials"]["8"]["done"]


def test_failed_talk_is_reported_and_does_not_stop_the_daily_reel(run_bot):
    telegram, state, error = run_bot([*GOOD, post(7, "talk.mp4")], Claude(fails=[agents.SpeechCut]))
    assert error and len(telegram.videos) == 1 and len(state["reels"]) == 1
    assert telegram.notices[0].startswith(app.OWN_FAILED) and state["materials"]["7"]["attempts"] == 1


def test_background_chatter_stays_ordinary_footage(run_bot):
    telegram, state, error = run_bot([*GOOD, post(7, "talk.mp4")], Claude(talks=False))
    assert error is None and len(telegram.videos) == 1
    assert state["materials"]["7"]["heard"] and not state["materials"]["7"]["own_voice"]


def test_reference_sets_the_style_of_one_reel_and_is_never_shown(run_bot):
    claude = Claude()
    posts = [*GOOD, post(7, "talk.mp4", "Референс, осындай болсын")]
    telegram, state, error = run_bot(posts, claude)
    assert error is None and telegram.notices == [] and len(telegram.videos) == 1
    assert state["reels"][0]["reference"] == 7 and state["materials"]["7"]["done"]
    assert state["materials"]["7"]["uses"] == 0 and not state["materials"]["7"].get("heard")
    assert claude.styled == 2  # the design and its review
    _, state, error = run_bot(posts, claude)
    assert error is None and "reference" not in state["reels"][1] and claude.styled == 2


def test_broken_reference_is_reported_and_the_reel_still_comes(run_bot):
    telegram, state, error = run_bot([*GOOD, post(7, "bad.mp4", "reference")], Claude())
    assert error is None and len(telegram.videos) == 1
    assert telegram.notices == [app.REFERENCE_FAILED] and state["materials"]["7"]["broken"]
