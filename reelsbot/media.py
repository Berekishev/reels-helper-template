"""ffprobe / ffmpeg helpers for looking at source material."""
import io
import json
import subprocess
from pathlib import Path

from PIL import Image, ImageCms, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()  # iPhone photos sent as files are HEIC


class Unusable(Exception):
    """This file can never be used, so the bot should stop trying it."""


def run(args: list[str]) -> None:
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"{args[0]} failed: {result.stderr[-1500:]}")


def probe(path: Path) -> dict:
    """Duration, whether there is a picture, and the transfer curve (for HDR)."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,color_transfer,width,height:stream_side_data=rotation", "-of", "json", str(path)],
        capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    video = next((s for s in data.get("streams", []) if s["codec_type"] == "video"), None)
    turned = any(abs(int(d.get("rotation", 0))) % 180 == 90 for d in (video or {}).get("side_data_list", []))
    shape = (video["width"], video["height"]) if video else (0, 0)
    return {
        "shape": shape[::-1] if turned else shape,
        "duration": float(data.get("format", {}).get("duration") or 0),
        "has_video": video is not None,
        "has_sound": any(s["codec_type"] == "audio" for s in data.get("streams", [])),
        "hdr": bool(video) and video.get("color_transfer") in ("arib-std-b67", "smpte2084"),
    }


def normalise_photo(source: Path, target: Path) -> Path:
    """Upright sRGB JPEG, whatever the phone produced."""
    with Image.open(source) as image:
        profile = image.info.get("icc_profile")
        photo = ImageOps.exif_transpose(image)
        if profile and photo.mode == "RGB":
            try:  # iPhones shoot in Display P3, which looks dull when read as sRGB
                photo = ImageCms.profileToProfile(
                    photo, ImageCms.ImageCmsProfile(io.BytesIO(profile)), ImageCms.createProfile("sRGB"))
            except ImageCms.PyCMSError:
                pass
        photo = photo.convert("RGB")
        photo.info.pop("icc_profile", None)
        photo.save(target, quality=95)
    return target


def preview_frames(material: dict, folder: Path, per_video: int = 4) -> list[tuple[float, Path]]:
    """Small frames the agents look at, with their time in the clip."""
    path = Path(material["path"])
    if material["kind"] == "photo":
        times = [0.0]
    else:
        times = [material["duration"] * (i + 0.5) / per_video for i in range(per_video)]
    frames = []
    for i, t in enumerate(times):
        target = folder / f"{material['id']}_{i}.jpg"
        seek = ["-ss", f"{t:.2f}"] if material["kind"] == "video" else []
        run(["ffmpeg", "-y", "-v", "error", *seek, "-i", str(path), "-frames:v", "1",
             "-vf", "scale='min(512,iw)':'min(512,ih)':force_original_aspect_ratio=decrease",
             str(target)])
        if target.exists():
            frames.append((t, target))
    return frames


def _tile(path: Path, times: list[float], target: Path) -> bytes:
    inputs, graph = [], []
    for i, t in enumerate(times):
        inputs += ["-ss", f"{t:.2f}", "-i", str(path)]
        graph.append(f"[{i}:v]trim=end_frame=1,setpts=0,scale=360:640:force_original_aspect_ratio=decrease,"
                     f"pad=360:640:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p[c{i}]")
    layout = "|".join(f"{i % 4 * 360}_{i // 4 * 640}" for i in range(len(times)))
    run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex",
         ";".join(graph) + ";" + "".join(f"[c{i}]" for i in range(len(times)))
         + f"xstack=inputs={len(times)}:layout={layout}:fill=black", "-frames:v", "1", "-q:v", "4", str(target)])
    return target.read_bytes()


def reference_sheets(item: dict, folder: Path) -> list[tuple[str, bytes]]:
    """What a reference looks like: its opening closely, then the whole of it, each with a description."""
    if item["kind"] == "photo":
        return [("The reference is one picture.", item["frames"][0][1].read_bytes())]
    path, length = Path(item["path"]), item["duration"]
    sheets = []
    for name, first, last in (("opening", 0.0, min(3.0, length)), ("whole", 0.0, length)):
        times = [first + (last - first) * (i + 0.5) / 12 for i in range(12)]
        about = f"The {name} of the reference, left to right and top to bottom, at " + ", ".join(f"{t:.1f}" for t in times)
        sheets.append((about + " s", _tile(path, times, folder / f"{item['id']}_{name}.jpg")))
    return sheets


def count_cuts(path: Path) -> int:
    """Hard cuts in a video, found by how much the picture changes."""
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-an", "-vf",
                          "scale=160:-2,select='gt(scene,0.3)',metadata=print:file=-", "-f", "null", "-"],
                         capture_output=True, text=True)
    return out.stdout.count("lavfi.scene_score")


def prepare(entry: dict, path: Path, folder: Path) -> dict:
    """Material ready for the agents and the renderer."""
    item = {**entry, "path": path}
    try:
        if entry["kind"] == "photo":
            item["path"] = normalise_photo(path, path.with_name(f"{entry['id']}_up.jpg"))
        else:
            info = probe(path)
            if not info["has_video"] or info["duration"] < 1:
                raise Unusable("no usable picture")
            item.update(duration=info["duration"], hdr=info["hdr"], shape=info["shape"], has_sound=info["has_sound"])
        item["frames"] = preview_frames(item, folder)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        raise Unusable(str(error)) from error
    if not item["frames"]:
        raise Unusable("no frame could be read")
    return item
