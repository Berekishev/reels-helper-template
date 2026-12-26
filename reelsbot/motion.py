"""Draws the motion-design layer in a headless browser, frame by frame."""
import asyncio
import base64
import json
import os
import wave
from pathlib import Path

import numpy as np
from playwright.async_api import async_playwright

from .config import ROOT

STAGE = ROOT / "motion" / "stage.html"
DEFAULT_DESIGN = (ROOT / "motion" / "default.js").read_text(encoding="utf-8")
FPS = 30
WORKERS = 3
RATE = 48000

# Text that is cut off or sits under Instagram's own buttons.
FIND_PROBLEMS = """() => {
  const found = new Set();
  for (const node of document.querySelectorAll('#stage *')) {
    const own = [...node.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (!own || !node.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
    const r = node.getBoundingClientRect(), what = node.textContent.trim().slice(0, 40);
    if (r.right < 0 || r.left > 1080 || r.bottom < 0 || r.top > 1920) continue;
    if (r.left < 24 || r.right > 1056) found.add(`"${what}" runs off the side`);
    if (r.top < 200 || r.bottom > 1560) found.add(`"${what}" is outside the safe area (y 200 to 1560)`);
  }
  return [...found];
}"""


class DesignError(Exception):
    """The design code does not run."""


class Layer:
    """One browser with the design loaded, able to draw any moment of it."""

    def __init__(self, playwright, reel: dict, design: str):
        self.playwright, self.reel, self.design = playwright, reel, design

    async def __aenter__(self):
        self.browser = await self.playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_PATH") or None)
        context = await self.browser.new_context(viewport={"width": 1080, "height": 1920}, offline=True)
        self.page = await context.new_page()
        errors: list[str] = []
        self.page.on("pageerror", lambda e: errors.append(str(e)))
        await self.page.goto(STAGE.as_uri())
        await self.page.evaluate("""async () => {
          await Promise.all([...document.fonts].map(f => f.load())); await document.fonts.ready; }""")
        await self.page.add_script_tag(content=f"const reel = {json.dumps(self.reel, ensure_ascii=False)};")
        # Runs as a function, so its names cannot clash with the toolkit's.
        await self.page.add_script_tag(content="(() => {\n" + self.design.replace("</script", "") + "\n})();")
        if errors:
            await self.browser.close()
            raise DesignError(errors[0])
        self.cdp = await context.new_cdp_session(self.page)
        await self.cdp.send("Emulation.setDefaultBackgroundColorOverride",
                            {"color": {"r": 0, "g": 0, "b": 0, "a": 0}})
        return self

    async def __aexit__(self, *_):
        await self.browser.close()

    async def draw(self, t: float) -> bytes:
        await self.seek(t)
        return await self.picture()

    async def picture(self) -> bytes:
        shot = await self.cdp.send("Page.captureScreenshot", {"format": "png", "optimizeForSpeed": True})
        return base64.b64decode(shot["data"])

    async def looks(self) -> str | None:
        """Everything on the stage as one short string, the same for frames that look the same."""
        return await self.page.evaluate("""() => {
          if (stage.querySelector('canvas, video, img')) return null;  // their content is not in the markup
          let a = 5381, b = 52711;
          const html = stage.innerHTML;
          for (let i = 0; i < html.length; i++) {
            const c = html.charCodeAt(i); a = (a * 33) ^ c; b = (b * 31) ^ c;
          }
          return `${html.length} ${a} ${b}`;
        }""")

    async def seek(self, t: float) -> None:
        try:
            await asyncio.wait_for(self.page.evaluate("t => seek(t)", t), 10)
        except Exception as error:
            raise DesignError(f"at {t:.2f} s: {error}") from error

    async def problems(self) -> list[str]:
        return await self.page.evaluate(FIND_PROBLEMS)

    async def sounds(self) -> list[dict]:
        return await self.page.evaluate("window.sfx")


async def preview(reel: dict, design: str, moments: list[float], folder: Path) -> tuple[list[Path], list[str]]:
    """A few frames of the design, plus layout problems found in them."""
    folder.mkdir(parents=True, exist_ok=True)
    paths, problems = [], []
    async with async_playwright() as playwright, Layer(playwright, reel, design) as layer:
        for i, t in enumerate(moments):
            path = folder / f"{i:02d}.png"
            path.write_bytes(await layer.draw(t))
            paths.append(path)
            problems += [f"{t:.1f} s: {p}" for p in await layer.problems()]
    return paths, problems


async def draw_layer(reel: dict, design: str, folder: Path) -> list[dict]:
    """All frames as folder/00000.png and so on. Returns the sound cues."""
    folder.mkdir(parents=True, exist_ok=True)
    frames = round(reel["total"] * FPS)

    async with async_playwright() as playwright:
        async def work(offset: int) -> list[dict]:
            async with Layer(playwright, reel, design) as layer:
                seen, picture = None, b""
                for i in range(offset, frames, WORKERS):
                    await layer.seek(i / FPS)
                    looks = await layer.looks()
                    if looks is None or looks != seen:  # still moments need no new picture
                        seen, picture = looks, await layer.picture()
                    (folder / f"{i:05d}.png").write_bytes(picture)
                return await layer.sounds()
        results = await asyncio.gather(*(work(k) for k in range(WORKERS)))
    return results[0]


def _effect(kind: str) -> np.ndarray:
    noise = np.random.default_rng(7)
    if kind == "whoosh":
        t = np.arange(int(0.45 * RATE)) / RATE
        raw = noise.normal(size=t.size)
        soft = np.convolve(raw, np.ones(24) / 24, "same")
        return soft * np.sin(np.pi * t / 0.45) ** 3 * 0.9
    if kind == "thud":
        t = np.arange(int(0.28 * RATE)) / RATE
        body = np.sin(2 * np.pi * (52 * t + 38 * (1 - np.exp(-t * 28)) / 28)) * np.exp(-t * 17)
        grit = np.convolve(noise.normal(size=t.size), np.ones(6) / 6, "same") * np.exp(-t * 75)
        return body * 0.75 + grit * 0.5
    if kind == "ding":
        t = np.arange(int(0.8 * RATE)) / RATE
        return sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t * d)
                   for f, a, d in ((1318.5, 0.28, 6), (1975.5, 0.16, 8), (2637, 0.07, 11)))
    t = np.arange(int(0.06 * RATE)) / RATE  # tick
    return np.sin(2 * np.pi * 1500 * t) * np.exp(-t * 85) * 0.5


def write_effects(cues: list[dict], total: float, target: Path) -> Path:
    track = np.zeros(int(total * RATE) + 1)
    for cue in cues:
        start = int(max(0.0, float(cue["t"])) * RATE)
        sound = _effect(cue["kind"]) * min(1.0, float(cue.get("gain", 1)))
        end = min(track.size, start + sound.size)
        if start < end:
            track[start:end] += sound[:end - start]
    with wave.open(str(target), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes((np.clip(track, -1, 1) * 32000).astype("<i2").tobytes())
    return target
