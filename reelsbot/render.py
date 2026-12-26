"""Turns a shot list, a voice track and word timings into a finished 9:16 reel."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import FONTS_DIR
from .media import probe, run

W, H, FPS = 1080, 1920, 30
TAIL = 0.7          # seconds of picture after the last word
MIN_SHOT = 0.8
ACCENT = "&H0000D2FF"  # amber, in ASS byte order (AABBGGRR)

TONEMAP = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable,"
           "zscale=t=bt709:m=bt709:r=tv,")


def fit_shots(shots: list[dict], materials: dict[int, dict], total: float) -> list[dict]:
    """Make the editor's list physically possible and exactly `total` long."""
    usable = [s for s in shots if s["material_id"] in materials]
    if not usable:
        usable = [{"material_id": i, "start": 0.0, "seconds": 3.0, "fit": "crop", "motion": "zoom_in"}
                  for i in materials]
    result, filled, i = [], 0.0, 0
    next_start: dict[int, float] = {}
    while total - filled > 0.01:
        shot = dict(usable[i % len(usable)])
        material = materials[shot["material_id"]]
        repeated = i >= len(usable)
        i += 1
        left = total - filled
        seconds = min(max(shot["seconds"], MIN_SHOT), left)
        if left - seconds < MIN_SHOT:
            seconds = left
        if material["kind"] == "video":
            length = material["duration"]
            seconds = min(seconds, length)
            start = next_start.get(shot["material_id"], 0.0) if repeated else shot["start"]
            if start + seconds > length:
                start = 0.0 if repeated else length - seconds
            shot["start"] = max(0.0, start)
            next_start[shot["material_id"]] = shot["start"] + seconds
        else:
            shot["start"] = 0.0
        shot["seconds"] = seconds
        result.append(shot)
        filled += seconds
    return result


def _shot_filter(shot: dict, material: dict, frames: int) -> str:
    # Phones shoot HDR in 4K. Converting it after scaling down is several times faster.
    base = (f"scale={W}:{H}:force_original_aspect_ratio={'decrease' if shot['fit'] == 'blur' else 'increase'}"
            f":force_divisible_by=2:flags=lanczos,{TONEMAP}") if material.get("hdr") else ""
    if shot["fit"] == "blur":
        frame = (f"{base}split[a][b];"
                 f"[a]scale={W // 4}:{H // 4}:force_original_aspect_ratio=increase,"
                 f"crop={W // 4}:{H // 4},gblur=sigma=12,eq=brightness=-0.08,scale={W}:{H}[bg];"
                 f"[b]scale={W}:{H}:force_original_aspect_ratio=decrease[fg];"
                 f"[bg][fg]overlay=(W-w)/2:(H-h)/2")
    else:
        frame = f"{base}scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H}"
        if material["kind"] == "video":
            # A slow push through the whole shot.
            # A given `zoom` is a steady framing instead.
            zoom = f"({shot['zoom']})" if "zoom" in shot else "(1.02+0.012*t)"
            frame += f",setpts=PTS-STARTPTS,scale=w='2*trunc({W}*{zoom}/2)':h='2*trunc({H}*{zoom}/2)':eval=frame,crop={W}:{H}"
    if material["kind"] == "photo" and shot["motion"] != "none":
        # Zoom on a doubled frame, otherwise zoompan visibly shakes.
        step = f"0.12*on/{frames}"
        zoom = f"1+{step}" if shot["motion"] == "zoom_in" else f"1.12-{step}"
        frame += (f",scale={W * 2}:{H * 2},zoompan=z='{zoom}':x='iw/2-iw/zoom/2':"
                  f"y='ih/2-ih/zoom/2':d={frames}:s={W}x{H}:fps={FPS}")
    elif material["kind"] == "photo":
        frame += f",loop=loop={frames}:size=1,fps={FPS}"
    else:
        frame += f",fps={FPS}"
    return frame + ",setsar=1,format=yuv420p"


# A light, even grade: a little more depth, slightly calmer colour, corners a touch darker.
GRADE = "eq=contrast=1.05:saturation=0.94:gamma=0.98,vignette=angle=PI/9"


def _render_shot(shot: dict, material: dict, target: Path) -> None:
    frames = max(1, round(shot["seconds"] * FPS))
    seek = ["-ss", f"{shot['start']:.3f}"] if material["kind"] == "video" else []
    run(["ffmpeg", "-y", "-v", "error", *seek, "-i", str(material["path"]), "-an",
         "-filter_complex", _shot_filter(shot, material, frames) + f",{GRADE},tpad=stop_mode=clone:stop_duration=4",
         "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
         "-video_track_timescale", "15360", str(target)])


def _clock(t: float) -> str:
    cs = round(t * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _escape(text: str) -> str:
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def group_words(words: list[dict], max_words: int = 3, max_chars: int = 20) -> list[list[dict]]:
    groups: list[list[dict]] = []
    for word in words:
        group = groups[-1] if groups else None
        fits = group and len(group) < max_words and (
            len(" ".join(w["text"] for w in group)) + 1 + len(word["text"]) <= max_chars)
        if fits and group[-1]["text"][-1] not in ".?!…":
            group.append(word)
        else:
            groups.append([word])
    return groups


def subtitles(words: list[dict], hook: str, brand: str, final_card: str,
              card_from: float, total: float) -> str:
    # Instagram covers roughly the top 220 px and the bottom 400 px with its own
    # buttons and caption, so all text stays between them.
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Word,Inter Black,82,&H00FFFFFF,&H00FFFFFF,&H00141414,&H80000000,0,0,0,0,100,100,0,0,1,7,2,5,90,90,0,1
Style: Hook,Inter Black,88,&H00141414,&H00141414,{ACCENT},{ACCENT},0,0,0,0,100,100,0,0,3,22,0,8,110,110,400,1
Style: Brand,Inter,40,&H00FFFFFF,&H00FFFFFF,&H64141414,&H00000000,1,0,0,0,100,100,1,0,1,3,0,8,90,90,250,1
Style: Card,Inter Black,66,&H00FFFFFF,&H00FFFFFF,&H28141414,&H28141414,0,0,0,0,100,100,0,0,3,26,0,8,110,110,400,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []

    def add(start: float, end: float, style: str, text: str) -> None:
        events.append(f"Dialogue: 0,{_clock(start)},{_clock(end)},{style},,0,0,0,,{text}")

    add(0, total, "Brand", _escape(brand))
    add(0, min(2.8, card_from), "Hook", r"{\fad(0,150)}" + _escape(hook))
    add(card_from, total, "Card", r"{\fad(150,0)}" + r"\N".join(_escape(p) for p in final_card.split("\n")))
    groups = group_words(words)
    for g, group in enumerate(groups):
        group_end = groups[g + 1][0]["start"] if g + 1 < len(groups) else total
        group_end = min(group_end, group[-1]["end"] + 0.6)
        for i, word in enumerate(group):
            end = group[i + 1]["start"] if i + 1 < len(group) else group_end
            text = " ".join(
                (r"{\c" + ACCENT + r"&}" + _escape(w["text"]) + r"{\c&H00FFFFFF&}") if w is word
                else _escape(w["text"]) for w in group)
            add(word["start"], end, "Word", rf"{{\pos({W // 2},1290)}}" + text)
    return head + "\n".join(events) + "\n"


def render_footage(shots: list[dict], materials: dict[int, dict], folder: Path) -> Path:
    """The cut without sound or graphics."""
    # Cut on whole frames so rounding never drifts away from the voice.
    jobs, elapsed, used = [], 0.0, 0
    for i, shot in enumerate(shots):
        elapsed += shot["seconds"]
        frames = round(elapsed * FPS) - used
        if frames <= 0:
            continue
        used += frames
        jobs.append(({**shot, "seconds": frames / FPS}, materials[shot["material_id"]], folder / f"shot_{i:02d}.mp4"))
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda job: _render_shot(*job), jobs))
    (folder / "shots.txt").write_text("".join(f"file '{target.name}'\n" for _, _, target in jobs))
    out = folder / "footage.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(folder / "shots.txt"),
         "-c", "copy", str(out)])
    return out


def join_clips(clips: list[dict], folder: Path) -> Path:
    """One vertical, steady-rate video with sound out of whatever the phone recorded."""
    parts = []
    for i, clip in enumerate(clips):
        part = folder / f"part_{i:02d}.mkv"
        width, height = clip["shape"]
        shot = {"fit": "blur" if width > height else "crop", "zoom": 1.0, "motion": "none"}
        run(["ffmpeg", "-y", "-v", "error", "-i", str(clip["path"]), "-filter_complex",
             f"[0:v]{_shot_filter(shot, clip, 0)}[v];[0:a:0]aresample=48000:async=1:first_pts=0,"
             f"aformat=channel_layouts=mono,apad[a]",
             "-map", "[v]", "-map", "[a]", "-t", f"{clip['duration']:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "15",
             "-c:a", "pcm_s16le", str(part)])
        parts.append(part)
    (folder / "parts.txt").write_text("".join(f"file '{p.name}'\n" for p in parts))
    out = folder / "speech.mkv"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(folder / "parts.txt"),
         "-c", "copy", str(out)])
    return out


def contact_sheet(footage: Path, overlays: list[Path], moments: list[float], folder: Path) -> bytes:
    """Frames of footage with the design on top, eight to a sheet, for Claude to look at."""
    inputs, graph = [], []
    for i, (t, overlay) in enumerate(zip(moments, overlays)):
        inputs += ["-ss", f"{t:.2f}", "-i", str(footage), "-i", str(overlay)]
        graph.append(f"[{2 * i}:v]trim=end_frame=1,setpts=0[f{i}];[f{i}][{2 * i + 1}:v]overlay,scale=400:-2[c{i}]")
    columns = 4
    layout = "|".join(f"{(i % columns) * 400}_{(i // columns) * 712}" for i in range(len(moments)))
    joined = "".join(f"[c{i}]" for i in range(len(moments)))
    out = folder / "sheet.jpg"
    run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex",
         ";".join(graph) + f";{joined}xstack=inputs={len(moments)}:layout={layout}:fill=black",
         "-frames:v", "1", "-q:v", "4", str(out)])
    return out.read_bytes()


def finish(footage: Path, voice: Path, total: float, folder: Path, layer: Path | None = None,
           effects: Path | None = None, ass: str | None = None) -> Path:
    """Footage, voice and graphics together. Graphics are a frame folder, or plain subtitles."""
    inputs = ["-i", str(footage), "-i", str(voice)]
    if layer:
        inputs += ["-framerate", str(FPS), "-i", str(layer / "%05d.png"), "-i", str(effects)]
        picture = "[0:v][2:v]overlay=eof_action=pass:format=auto[video];"
        audio = (f"[1:a]aformat=channel_layouts=mono,apad,atrim=0:{total},loudnorm=I=-15:TP=-2:LRA=11,aresample=48000[v];"
                 "[3:a]volume=0.32[fx];[v][fx]amix=inputs=2:normalize=0,alimiter=limit=0.85:level=0[audio]")
    else:
        (folder / "text.ass").write_text(ass or "", encoding="utf-8")
        picture = f"[0:v]ass={folder / 'text.ass'}:fontsdir={FONTS_DIR}[video];"
        audio = f"[1:a]apad,atrim=0:{total},loudnorm=I=-15:TP=-2:LRA=11[audio]"
    out = folder / "reel.mp4"
    run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", picture + audio,
         "-map", "[video]", "-map", "[audio]", "-t", f"{total:.3f}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-maxrate", "12M", "-bufsize", "24M",
         "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
         "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
         "-movflags", "+faststart", str(out)])
    if abs(probe(out)["duration"] - total) > 0.5:
        raise RuntimeError("The finished reel has the wrong length")
    return out
