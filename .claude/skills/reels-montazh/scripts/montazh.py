#!/usr/bin/env python3
"""Графика и эффекты поверх ролика: python3 -I montazh.py plan.json in.mp4 out.mp4 | python3 -I montazh.py plan.json in.mp4 папка --still 1.5,3.2"""
import importlib.util, json, math, os, random, re, subprocess, sys, urllib.request
from functools import lru_cache
import numpy as np, skia
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from PIL import Image, ImageFont

W, H, FPS = 1080, 1920, 30
D = os.path.expanduser("~/montazh-assets"); os.makedirs(D, exist_ok=True)
P = json.load(open(sys.argv[1], encoding="utf-8")); ITEMS = P.get("items", []); BOARD = {"y": 1324, **(P["board"] or {})} if "board" in P else None
EFF = [{**e, "start": e.get("start", e.get("t0")), "end": e.get("end", e.get("t1"))} for e in P.get("effects", [])]
YEL, WHT, ORG, INK, GRN = "FAF584", "FFFFFF", "F47412", "111111", "17704F"
GF = "https://raw.githubusercontent.com/google/fonts/main/ofl/"
UN = "https://raw.githubusercontent.com/RichardSepsi/Unageo/HEAD/fonts/ttf/Unageo-"
SRC = {"bold": ("intertight/InterTight%5Bwght%5D.ttf", 800), "text": ("intertight/InterTight%5Bwght%5D.ttf", 500),
       "cond": ("sofiasansextracondensed/SofiaSansExtraCondensed%5Bwght%5D.ttf", 900), "condkz": ("oswald/Oswald%5Bwght%5D.ttf", 700),
       "mono": ("robotomono/RobotoMono%5Bwght%5D.ttf", 500), "script": ("greatvibes/GreatVibes-Regular.ttf", 0), "scriptkz": ("badscript/BadScript-Regular.ttf", 0)}
if P.get("font") == "unageo": SRC.update(bold=(UN + "Extrabold.ttf", 0), text=(UN + "Medium.ttf", 0))
RVM = "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp32.onnx"

# ---------- шрифты и текст ----------
@lru_cache(None)
def font(role):
    url, wg = SRC[role]; url = url if url.startswith("http") else GF + url
    p = f"{D}/{role}-{url.split('/')[-1].split('%')[0].replace('.ttf', '')}-{wg}.ttf"
    if not os.path.exists(p):
        urllib.request.urlretrieve(url, p + ".raw"); f = TTFont(p + ".raw")
        if wg: f = instantiateVariableFont(f, {"wght": wg})
        if "Unageo" in url:   # вернуть русские к, ж, з, в, ю вместо болгарских
            g = f["GSUB"].table; sw = {}
            for fr in g.FeatureList.FeatureRecord:
                if fr.FeatureTag in ("ss01", "ss02"):
                    for i in fr.Feature.LookupListIndex:
                        for st in g.LookupList.Lookup[i].SubTable: sw.update(getattr(getattr(st, "ExtSubTable", st), "mapping", {}))
            for t in f["cmap"].tables:
                if t.isUnicode(): t.cmap.update({c: sw.get(n, n) for c, n in t.cmap.items() if 0x400 <= c < 0x530})
        f.save(p)
    return skia.Typeface.MakeFromFile(p), ImageFont.truetype(p, 200), set(TTFont(p).getBestCmap()), p

def pick(role, s): return role + "kz" if role in ("cond", "script") and any(ord(ch) not in font(role)[2] for ch in s) else role

@lru_cache(4000)
def glyphs(s, role, size, tr=0.0):
    tf, pil, *_ = font(pick(role, s)); f = skia.Font(tf, size); out, x = [], 0
    for i, ch in enumerate(s):
        nx = s[i + 1:i + 2]; adv = (pil.getlength(ch + nx) - (pil.getlength(nx) if nx else 0)) * size / 200 + tr * size
        out.append((f.getPath(f.unicharToGlyph(ord(ch))) or skia.Path(), x, adv)); x += adv
    return out, x - tr * size

def wid(s, role, size, tr=0.0): return glyphs(s, role, size, tr)[1]
def fit(s, role, size, mw, tr=0.0): w = wid(s, role, size, tr); return size if w <= mw else size * mw / w
@lru_cache(4000)
def tpath(s, role, size, tr=0.0):
    p = skia.Path()
    for g, x, _ in glyphs(s, role, size, tr)[0]: p.addPath(g, x, 0)
    return p
def toks(s):
    out = []
    for m in re.finditer(r"\*([^*]+)\*(\S*)|_([^_]+)_(\S*)|(\S+)", s):
        k = "*" if m[1] else "_" if m[3] else ""
        out += [(w, k) for w in ((m[1] or "") + (m[2] or "") + (m[3] or "") + (m[4] or "") + (m[5] or "")).split()]
    return out

# ---------- рисование ----------
def cl(v, a=0.0, b=1.0): return max(a, min(b, v))
def E(x): x = cl(x); return 1 - (1 - x) ** 4
def S(x): x = cl(x); return x * x * (3 - 2 * x)
def back(x): x = cl(x) - 1; return 1 + 2.4 * x ** 3 + 1.4 * x * x
def rgb(h, a=1.0): return skia.Color(int(h[:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(255 * cl(a)))
def grad(p0, p1, cols, a=1.0): return skia.GradientShader.MakeLinear([p0, p1], [rgb(c, a) for c in cols])
def pt(col=WHT, a=1.0, blur=0, stroke=0, sh=None, dash=None):
    p = skia.Paint(AntiAlias=True, Color=rgb(col, a))
    if sh: p.setShader(sh); p.setAlphaf(cl(a))
    if blur > .3: p.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur))
    if stroke: p.setStyle(skia.Paint.kStroke_Style); p.setStrokeWidth(stroke); p.setStrokeCap(skia.Paint.kRound_Cap); p.setStrokeJoin(skia.Paint.kRound_Join)
    if dash: p.setPathEffect(skia.DashPathEffect.Make(dash, 0))
    return p
def ink(c, path, col=WHT, a=1.0, blur=0, sh=None, shadow=.45):
    if shadow and a > .02: c.save(); c.translate(0, 5); c.drawPath(path, pt("000000", a * shadow, 11 + blur)); c.restore()
    c.drawPath(path, pt(col, a, blur, sh=sh))
def label(c, s, role, size, x, y, col=WHT, a=1.0, blur=0, al="l", tr=0.0, shadow=0, sc=1.0):
    w = wid(s, role, size, tr); x -= {"l": 0, "c": w / 2, "r": w}[al]
    c.save(); c.translate(x + w / 2, y - size * .35); c.scale(sc, sc); c.translate(-w / 2, size * .35)
    ink(c, tpath(s, role, size, tr), col, a, blur, None, shadow); c.restore(); return w
def rr(x, y, w, h, r): return skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), r, r)
def poly(pts):
    p = skia.Path(); p.addPoly([skia.Point(*q) for q in pts], True); return p
def curve(pts, r=0):
    """r>0: ломаная со скруглёнными углами; r=0: плавная кривая через точки."""
    p = skia.Path(); p.moveTo(*pts[0])
    if r:
        for i in range(1, len(pts) - 1): p.arcTo(*pts[i], *pts[i + 1], min(r, math.dist(pts[i], pts[i - 1]) / 2 + 1, math.dist(pts[i], pts[i + 1]) / 2 + 1))
        p.lineTo(*pts[-1]); return p
    q = [pts[0]] + list(pts) + [pts[-1]]
    for i in range(1, len(q) - 2):
        a, b, d, e = q[i - 1], q[i], q[i + 1], q[i + 2]
        p.cubicTo(b[0] + (d[0] - a[0]) / 6, b[1] + (d[1] - a[1]) / 6, d[0] - (e[0] - b[0]) / 6, d[1] - (e[1] - b[1]) / 6, *d)
    return p
def along(path, a, b, n=60):
    m = skia.PathMeasure(path, False); L = m.getLength(); out = []
    for i in range(n + 1):
        r = m.getPosTan(L * cl(a + (b - a) * i / n)); out.append((r[0].x(), r[0].y(), math.atan2(r[1].y(), r[1].x())))
    return out
def taper(pts, w):
    n = len(pts) - 1; L, R = [], []
    for i, (x, y, a) in enumerate(pts):
        k = w / 2 * math.sin(math.pi * i / n) ** .7 if 0 < i < n else 0
        L.append((x - math.sin(a) * k, y + math.cos(a) * k)); R.append((x + math.sin(a) * k, y - math.cos(a) * k))
    return poly(L + R[::-1])
def spark(c, x, y, r, a=1.0):
    p = skia.Path(); p.moveTo(x, y - r)
    for q in ((x + r, y), (x, y + r), (x - r, y), (x, y - r)): p.quadTo(x, y, *q)
    c.drawPath(p, pt(YEL, a))
@lru_cache(None)
def pic(f): return skia.Image.fromarray(np.array(Image.open(f).convert("RGBA")), skia.kRGBA_8888_ColorType)
def show(c, im, x, y, w, h, a=1.0, blur=0):
    p = skia.Paint(AntiAlias=True); p.setAlphaf(cl(a))
    if blur > .3: p.setImageFilter(skia.ImageFilters.Blur(blur, blur))
    c.drawImageRect(im, skia.Rect.MakeXYWH(x, y, w, h), skia.SamplingOptions(skia.CubicResampler.Mitchell()), p)
def times(e, n, step=.14): t = e.get("words"); return t if t and len(t) == n else [e["start"] + step * i for i in range(n)]
def out(e, t, d=.18): return cl((e["end"] - t) / d)
def blink(c, s, role, size, x, y, u, a=1.0, col=WHT, tr=-.05):
    """Белый светящийся блок, из которого появляется слово."""
    if u < 0: return
    w = wid(s, role, size, tr)
    if u < .1: r = skia.Rect.MakeXYWH(x, y - size * .72, w * E(u / .06), size * .8); c.drawRect(r, pt(WHT, .8, 14)); c.drawRect(r, pt(WHT, 1))
    else: label(c, s, role, size, x, y, col, a, 0, tr=tr, shadow=.35)

# ---------- стиль «шрифтовая пара» ----------
def title(c, e, t):
    u, o = t - e["start"], out(e, t); c.drawRect(skia.Rect.MakeWH(W, H), pt("000000", e.get("dim", .35) * min(E(u / .2), o)))
    B, s = e.get("y", 760), e["main"]; z = fit(s, "bold", 250, W - 140, -.035); w = wid(s, "bold", z, -.035); x = (W - w) / 2
    if e.get("top"): p = E((u - .1) / .3); label(c, e["top"], "text", fit(e["top"], "text", 52, w), x + 6, B - z * .84 + 18 * (1 - p), a=p * o, shadow=.4)
    label(c, s, "bold", z, x, B, YEL, o * cl(u / .05), tr=-.035, shadow=.45, sc=.8 + .2 * back(u / .22)); low = B + z * .25
    if e.get("script"):
        s = e["script"]; q = fit(s, "script", max(z * 1.35, 230), W * .62); k = wid(s, "script", q); X = min(x + w - k * .92, W - 60 - k)
        c.save(); c.clipRect(skia.Rect.MakeXYWH(X - q, 0, q + (k + q * .5) * cl((u - .35) / .45), H)); label(c, s, "script", q, X, B + q * .3, a=o, shadow=.5); c.restore(); low = B + q * .62
    for i, s in enumerate(e.get("sub", [])):
        r, col, q = ("bold", YEL, 62) if i == 0 else ("text", WHT, 50); p = E((u - .6 - .12 * i) / .3)
        label(c, s, r, fit(s, r, q, W - 160), W / 2, low + 80 + 72 * i + 18 * (1 - p), col, p * o, al="c", shadow=.4)
    if e.get("sparks", True):
        for i, (a, b, r) in enumerate([(x + 10, B - z * 1.25, 30), (x + 52, B - z * 1.42, 16), (x + w - 30, B - z * 1.12, 28), (x + 60, low + 10, 24)]): spark(c, a, b, r * back((u - .45 - .08 * i) / .3), o)
def tags(c, e, t):
    n = len(e["items"]); sl = (W - 120) / n; a = min(E((t - e["start"]) / .25), out(e, t))
    for i, s in enumerate(e["items"]):
        q = fit(s, "text", 34, sl - 70); w = wid(s, "text", q) + 48; x = 60 + sl * i + (sl - w) / 2
        c.drawRRect(rr(x, 250, w, 62, 31), pt(WHT, a, stroke=2)); label(c, s, "text", q, x + 24, 281 + q * .35, a=a)
def caption(c, e, t):
    ws = toks(e["text"]); T = times(e, len(ws), min(.22, (e["end"] - e["start"]) * .6 / len(ws))); y = e.get("y", P.get("caption_y", 1330)); o = out(e, t, .06)
    if BOARD or e.get("style") == "pill":   # чёрная плашка, 1-2 слова
        s = " ".join(w for w, _ in ws); y = e.get("y", BOARD.get("caption_y", 1170) if BOARD else y); q = fit(s, "bold", 36, W - 160); w = wid(s, "bold", q, -.01) + 24
        c.drawRRect(rr((W - w) / 2, y - 24, w, 48, 9), pt("0B0B0B")); label(c, s, "bold", q, W / 2, y + q * .35, tr=-.01, al="c"); return
    def lay(z):
        rows, cur, cw = [], [], 0
        for i, (s, k) in enumerate(ws):
            r = "script" if k == "_" else "bold"; q = z * 1.7 if k == "_" else z; tr = 0 if k == "_" else -.025; w = wid(s, r, q, tr)
            if cur and cw + z * .24 + w > W - 200: rows.append((cur, cw)); cur, cw = [], 0
            if cur: cw += z * .24
            cur.append((i, s, r, q, tr, YEL if k == "*" else WHT, cw)); cw += w
        return rows + [(cur, cw)]
    z = e.get("size", 92)
    while z > 50 and (len(lay(z)) > 2 or max(w for _, w in lay(z)) > W - 200): z *= .94
    for n, (row, w) in enumerate(lay(z)):
        for i, s, r, q, tr, col, dx in row:
            u = t - T[i]
            if u >= 0: label(c, s, r, q, (W - w) / 2 + dx, y + n * z * 1.12, col, o * cl(u / .05), tr=tr, shadow=.45, sc=.8 + .2 * back(u / .2))
def icon(c, e, t):
    im = pic(e["file"]); u, o = t - e["start"], out(e, t, .15); k = e.get("size", 620) / max(im.width(), im.height()); w, h = im.width() * k, im.height() * k
    x, y = e.get("x", W / 2), e.get("y", 760) + 9 * math.sin(u * 2.2); s = .2 + .8 * back(u / .3); show(c, im, x - w * s / 2, y - h * s / 2, w * s, h * s, o)
    if e.get("label"):
        q = fit(e["label"], "bold", 74, W - 260, -.02); tw = wid(e["label"], "bold", q, -.02); pw, ph = tw + q * 1.1, q * 1.75; a = E((u - .2) / .2) * o
        px, py = cl(x - pw / 2, 60, W - 60 - pw), e.get("y", 760) + h / 2 + 24; c.drawRRect(rr(px, py, pw, ph, ph / 2), pt(WHT, a)); label(c, e["label"], "bold", q, px + pw / 2, py + ph / 2 + q * .35, ORG, a, al="c", tr=-.02)

# ---------- стиль «кинетика» ----------
def stack(c, e, t):
    """Крупные белые слова вплотную друг под другом; exit=zoom: улетают сквозь камеру."""
    ws = [w for w, _ in toks(e["text"])]; T = times(e, len(ws)); z0 = e.get("size", 150); g = e.get("grow", 1.25); al = e.get("align", "c")
    x, y = e.get("x", W / 2), e.get("y", 600); k = cl((t - e["end"] + .28) / .28) if e.get("exit", "zoom") == "zoom" else 0; o = 1 - k ** 3 if k else out(e, t)
    c.save(); c.translate(W / 2, y + z0); c.scale(1 + 4 * k ** 2, 1 + 4 * k ** 2); c.rotate(e.get("rot", 0)); c.translate(-W / 2, -y - z0)
    for i, s in enumerate(ws):
        z = fit(s, "bold", z0 * g ** i, W - 60, -.06); y += z * .74 if i else 0; u = t - T[i]
        if u < 0: continue
        p = E(u / .32); d = e.get("in", "right"); w = wid(s, "bold", z, -.06); X = x - {"l": 0, "c": w / 2, "r": w}[al]
        c.save(); c.translate(X + w / 2 + (1 - p) * (700 if d == "right" else -700 if d == "left" else 60), y + (1 - p) * (-260 if d == "drop" else 0)); c.rotate((1 - p) * (14 if d == "drop" else 0)); q = 1 + .5 * (1 - p); c.scale(q, q); c.translate(-w / 2, 0)
        ink(c, tpath(s, "bold", z, -.06), a=o * cl(u / .08), blur=(1 - p) * 26 + k * 10, sh=grad((0, -z * .7), (0, z * .25), [WHT, WHT, "C9C9CF"]), shadow=.5); c.restore()
    c.restore()
def gold(c, e, t):
    """Золотое слово в коробке x,y,w,h; layer=back ставит его за спину спикера."""
    s = e["text"].upper(); x, y, w, h = e["x"], e["y"], e["w"], e["h"]; u, o = t - e["start"], out(e, t); g = glyphs(s, "cond", 400, -.01)[0]; b = tpath(s, "cond", 400, -.01).computeTightBounds()
    m = skia.Matrix(); m.setScale(w / b.width(), h / b.height()); m.preTranslate(-b.left(), -b.top()); L = []
    for i, (p, gx, adv) in enumerate(g):
        q = E((u - .045 * i) / .4)
        if q <= 0: continue
        r = skia.Path(p); r.offset(gx, 0); r.transform(m); n = skia.Matrix(); px = gx * w / b.width(); k = .3 + .7 * q; n.setScale(k, k, px, h); r.transform(n); L.append((r, q))
    c.save(); c.translate(x, y)
    if e.get("frame"): q = 18; c.drawRect(skia.Rect.MakeXYWH(-q, -q, w + 2 * q, h + 2 * q), pt(WHT, .85 * o * cl(u / .2), stroke=2.5, dash=[9, 7]))
    d = e.get("edge", 7)
    for r, q in L: r2 = skia.Path(r); r2.offset(d, d); c.drawPath(r2, pt("000000", .5 * o, 16)); c.drawPath(r2, pt(e.get("edge_color", "F3EDE6") if d > 4 else "B85A00", o * q))
    sh = grad((0, 0), (w * .75, h), ["F58A12", "FFB01E", "FFD92E", "FFF04A"])
    for r, q in L:
        c.drawPath(r, pt(a=o * q, sh=sh)); c.save(); c.clipPath(r, doAntiAlias=True); c.drawPath(r, pt("FFF6B0", .55 * o, stroke=5))
        if e.get("glint", True):
            X, Y, R = w * (.35 + .06 * u), h * .52, max(h, w) * .42; p = skia.Path(); p.moveTo(X - R, Y)
            for a, z in ((X, Y - R), (X + R, Y), (X, Y + R), (X - R, Y)): p.quadTo(X, Y, a, z)
            c.drawPath(p, pt("FFF23C", .75 * o)); c.drawCircle(X, Y, R * .5, pt("FFE02A", .5 * o, stroke=R * .16))
        c.restore()
    c.restore()
def row(c, e, t):
    """Мелкие слова в разрядку по ширине w."""
    ws = [w for w, _ in toks(e["text"])]; z = e.get("size", 62); T = times(e, len(ws)); q = [wid(s, "text", z, -.05) for s in ws]; gap = (e.get("w", 800) - sum(q)) / max(1, len(ws) - 1); x = e["x"]
    for s, w, T0 in zip(ws, q, T): blink(c, s, "text", z, x, e["y"], t - T0, out(e, t)); x += w + gap
def stairs(c, e, t):
    """Мелкие слова лесенкой, строки внахлёст."""
    ws = [w for w, _ in toks(e["text"])]; z = e.get("size", 58); x, T = e["x"], times(e, len(ws))
    for i, s in enumerate(ws): blink(c, s, "text", z, x, e["y"] + i * z * .72, t - T[i], out(e, t)); x += wid(s, "text", z, -.05) * (.34 if i % 3 != 2 else .1)
def arc(c, e, t):
    """Текст по дуге: side=top над головой, side=bottom улыбкой; swoosh: оранжевый росчерк."""
    ws = toks(e["text"]); s = " ".join(w for w, _ in ws); acc = [k for w, k in ws for _ in w + " "]; bot = e.get("side", "top") == "bottom"; z = e.get("size", 60); role = "bold" if e.get("bold", bot) else "text"
    G, w = glyphs(s, role, z, -.03); r = e["r"]; u, o = t - e["start"], out(e, t); p = E(u / .45); a0 = math.radians(e.get("angle", 90 if bot else -90)); sg = -1 if bot else 1
    for i, (g, x, adv) in enumerate(G):
        q = p if e.get("in", "fly") == "fly" else E((u - i * .035) / .2); th = a0 + sg * (x + adv / 2 - w / 2) / r + (1 - p) * (1.3 if bot else -.5) * (e.get("in", "fly") == "fly")
        c.save(); c.translate(e["x"] + r * math.cos(th), e["y"] + r * math.sin(th)); c.rotate(math.degrees(th) + 90 * sg); c.translate(-adv / 2, 0)
        ink(c, g, "FFA31A" if acc[i] == "*" else WHT, o * q, (1 - q) * 14, shadow=.5); c.restore()
    if e.get("swoosh"):
        R = r + z * .42; h = w / r / 2 + .12; f = E((u - .15) / .5); A = [a0 + h - 2 * h * f * i / 60 for i in range(61)]
        q = taper([(e["x"] + R * math.cos(a), e["y"] + R * math.sin(a), a - math.pi / 2) for a in A], z * .2); c.drawPath(q, pt("FF7A00", .8 * o, 18)); c.drawPath(q, pt("FF9A14", o))
def card(c, e, t):
    """Светящаяся оранжевая карточка со словом; to=star, at=время: превращается в звезду."""
    u, o = t - e["start"], out(e, t); z = e.get("size", 330) / 2; m = back((t - e["at"]) / .35) if e.get("to") == "star" and t > e.get("at", 1e9) else 0; pts = []
    for i in range(240):
        a = 2 * math.pi * i / 240; sq = 1 / max(abs(math.cos(a)), abs(math.sin(a))); f = ((a + math.pi / 2) % (2 * math.pi / 5)) / (2 * math.pi / 5); f = abs(f - .5) * 2
        k = math.pi / 5; A, B = 1.5, .78; th = (1 - f) * k; st = A * B * math.sin(k) / (A * math.sin(th) + B * math.sin(k - th)); r = z * (sq + (st - sq) * m); pts.append((r * math.cos(a), r * math.sin(a)))
    c.save(); c.translate(e["x"], e["y"]); c.rotate(-14 * (1 - E(u / .5)) + 5 * math.sin(u * 1.8) + 14 * m); k = back(u / .3); c.scale(k, k); p = poly(pts)
    c.drawPath(p, pt("FF9500", .75 * o, 40)); c.drawPath(p, pt(a=o, sh=grad((-z, -z), (z, z), ["FFA51E", "F98C08"]))); q = fit(e["text"], "cond", z * .85, z * 1.5); label(c, e["text"], "cond", q, 0, q * .33, a=o, al="c", shadow=.2); c.restore()
def strip(c, e, t):
    """Полоса с рваными краями: картинка или цвет, обычно layer=back."""
    y, h = e["y"], e["h"]; R = random.Random(e.get("seed", 3)); n = 40; f = E((t - e["start"]) / .35); o = out(e, t); a = [(W * i / n, y + R.uniform(-9, 9)) for i in range(n + 1)]; b = [(W * i / n, y + h + R.uniform(-9, 9)) for i in range(n, -1, -1)]
    c.save(); c.clipRect(skia.Rect.MakeXYWH(0 if e.get("dir", "right") == "right" else W * (1 - f), y - 40, W * f, h + 80)); q = poly(a + b); c.drawPath(q, pt("000000", .4 * o, 12)); c.drawPath(q, pt(WHT, o)); c.clipPath(poly([(x, v + 7) for x, v in a] + [(x, v - 7) for x, v in b]), doAntiAlias=True)
    if e.get("file"): im = pic(e["file"]); k = max(W / im.width(), h / im.height()) * 1.08; show(c, im, (W - im.width() * k) / 2 + 20 * math.sin(t), y + (h - im.height() * k) / 2, im.width() * k, im.height() * k, o)
    else: c.drawPaint(pt(e.get("color", "BFE9F2"), o))
    c.restore()
def ribbon(c, e, t):
    """Оранжевая лента пролетает по кривой points."""
    k = S((t - e["start"]) / (e["end"] - e["start"])) * 1.6; a, b = cl(k - .6), cl(k)
    if b > a: p = taper(along(curve(e["points"]), a, b), e.get("w", 60)); c.drawPath(p, pt("FF7A00", .45, 20)); c.drawPath(p, pt("FDA51A"))
def beam(c, e, t):
    """Луч из точки: оранжевый клин с белыми кружками, текст по верхней кромке."""
    u, o = t - e["start"], out(e, t); f = E(u / .8); a, sp, L = e.get("angle", -25), e.get("spread", 22), e.get("len", 1100); R = random.Random(5); top = -math.tan(math.radians(sp / 2)); k = L * f; c.save(); c.translate(e["x"], e["y"]); c.rotate(a)
    w = poly([(0, 0), (k, k * top), (k, -k * top)]); c.drawPath(w, pt("000000", .35 * o, 14)); c.save(); c.clipPath(w, doAntiAlias=True); c.drawPaint(pt("F3A21B", o)); d = e.get("dot", 34)
    for i in range(int(L / d / 1.7) + 2):
        for j in range(-8, 9): x = i * d * 1.7 + R.uniform(-9, 9) + (u * 26) % (d * 1.7) - d; v = (j + (i % 2) / 2) * d * 2.1 + R.uniform(-9, 9); org = R.random() < .1; c.drawCircle(x + 3, v + 5, d, pt("9A5A00", .3 * o, 6)); c.drawCircle(x, v, d, pt("FF9F0F" if org else WHT, o))
    c.restore(); c.rotate(-sp / 2); x = 110
    for i, s in enumerate(e.get("text", "").split()): z = e.get("size", 50); blink(c, s, "text", z, x, -12, u - .3 - .22 * i, o); x += wid(s, "text", z, -.05) + z * .22
    c.restore()
def pieces(c, e, t):
    """Фрагменты кадра (src=[x,y,w,h]) отъезжают на dx,dy и растут в s раз."""
    for i, r in enumerate(e["rects"]):
        p = min(back((t - e["start"] - .07 * i) / .3), S((e["end"] - t) / .2)); x, y, w, h = r["src"]; s = 1 + (r.get("s", 1.25) - 1) * p
        if p <= 0: continue
        q = skia.Rect.MakeXYWH(x + w / 2 - w * s / 2 + r.get("dx", 0) * p, y + h / 2 - h * s / 2 + r.get("dy", 0) * p, w * s, h * s); c.drawRect(q, pt("000000", .5 * cl(p), 16)); c.drawImageRect(FRAME[0], skia.Rect.MakeXYWH(x, y, w, h), q, skia.SamplingOptions(skia.FilterMode.kLinear), skia.Paint()); c.drawRect(q, pt(sh=grad((q.left(), q.top()), (q.right(), q.bottom()), [WHT, "E9C9B0", "8A6A58"]), a=.8, stroke=3))
def grid(c, e, t):
    """Оранжевые карточки 2 в ряд; ячейка в расфокусе, пока до неё не дошёл курсор (at)."""
    z, g = e.get("size", 400), e.get("gap", 20); u, o = t - e["start"], out(e, t); K = []
    for i, q in enumerate(e["cells"]):
        x, y = e["x"] + (i % 2) * (z + g), e["y"] + (i // 2) * (z + g); f = 1 - S((t - q["at"]) / .3) if "at" in q else 0; k = back((u - .06 * i) / .35); K.append((q.get("at", 0), x + z * .62, y + z * .6))
        c.save(); c.translate(x + z / 2, y + z / 2); c.scale(k, k); b = rr(-z / 2, -z / 2, z, z, 34); c.drawRRect(b, pt("000000", .4 * o, 18)); c.drawRRect(b, pt(a=o, blur=5 * f, sh=grad((-z / 2, -z / 2), (z / 2, z / 2), ["F7A93B", "FFC163", "F79A22"]))); c.drawRRect(b, pt("FFE7B8", .7 * o, stroke=3))
        if q.get("file"): im = pic(q["file"]); s = z * .62 / max(im.width(), im.height()); show(c, im, -im.width() * s / 2, -im.height() * s / 2, im.width() * s, im.height() * s, o, 9 * f)
        else:
            L = q["text"].split("\n"); s = min(fit(l, "bold", 58, z - 60, -.03) for l in L)
            for j, l in enumerate(L): label(c, l, "bold", s, 0, (j - (len(L) - 1) / 2) * s * 1.1 + s * .35, a=o, blur=9 * f, al="c", tr=-.03)
        c.restore()
    K = sorted(k for k in K if k[0])
    if K:
        x, y = K[0][1] + 60, K[0][2] - 260
        for T, a, b in K: p = S((t - T + .4) / .4); x += (a - x) * p; y += (b - y) * p
        c.save(); c.translate(x, y); c.scale(2, 2); q = poly([(0, 0), (0, 25), (6, 19.5), (10, 29), (14.5, 27), (10.5, 18), (18, 18)]); c.drawPath(q, pt("000000", .4 * o, 3)); c.drawPath(q, pt(WHT, o)); c.drawPath(q, pt("222222", o, stroke=1.4)); c.restore()
def end(c, e, t):
    """Финальная чёрная заставка: логотип file или text со вспышкой, под ним lines."""
    u = t - e["start"]; c.drawRect(skia.Rect.MakeWH(W, H), pt("000000", E(u / .15))); g = 1 - S((u - .3) / .7); p = E(u / .5); y = 860; k = 1 + 1.6 * (1 - p)
    c.save(); c.translate(W / 2, y); c.scale(k, k)
    if e.get("file"): im = pic(e["file"]); s = min(760 / im.width(), 420 / im.height()); show(c, im, -im.width() * s / 2, -im.height() * s / 2, im.width() * s, im.height() * s, p, 10 * (1 - p))
    elif e.get("text"):
        z = fit(e["text"], "bold", 190, 860, -.05); w = wid(e["text"], "bold", z, -.05); c.translate(-w / 2, z * .35); q = tpath(e["text"], "bold", z, -.05); c.drawPath(q, pt("FF8A1E", .35 + .6 * g, 40)); c.drawPath(q, pt(a=p, blur=12 * (1 - p), sh=grad((0, -z), (w, 0), [WHT, WHT] if g > .6 else ["FFB347", "FF6A2B"])))
    c.restore()
    for i, s in enumerate(e.get("lines", [])):
        ws = toks(s); z = 58; w = sum(wid(a, "text", z) + 14 for a, _ in ws) - 14; x = (W - w) / 2; q = E((u - .7 - .35 * i) / .3)
        for a, m in ws: x += label(c, a, "text", z, x, y + 260 + 78 * i, "FFA31A" if m else WHT, q, 8 * (1 - q)) + 14

# ---------- стиль «схема»: белая доска сверху, спикер снизу ----------
NODE = {e["id"]: e for e in ITEMS if e.get("id")}
def xy(p): return (NODE[p]["x"], NODE[p]["y"]) if isinstance(p, str) else tuple(p)
def io(e, t, d=.3): p = E((t - e["start"]) / d); return min(p, out(e, t, .25)), 8 * (1 - min(p, out(e, t, .25)))
def on(e, k, t): return max([S((t - a) / .25) * S((b - t) / .25) for a, b in e.get(k, [])] or [0])
def green(x0, x1, a=1.0): return grad((x0, 0), (x1, 0), ["0C3A2C", "17704F", "2C9A60"], a)
def lines(c, s, role, z, x, y, col=INK, a=1.0, b=0, al="l", lh=1.12):
    for i, l in enumerate(s.split("\n")): label(c, l, role, z, x, y + i * z * lh, col, a, b, al, -.02 if role != "mono" else 0)
def big(c, e, t):
    a, b = io(e, t); z = e.get("size", 70)
    for i, l in enumerate(e["text"].split("\n")): q = fit(l, "bold", z, W - 120, -.02); w = wid(l, "bold", q, -.02); c.save(); c.translate((W - w) / 2, e.get("y", 340) + i * z * 1.08); c.drawPath(tpath(l, "bold", q, -.02), pt(a=a, blur=b, sh=green(0, w))); c.restore()
def head(c, e, t):
    a, b = io(e, t); x, y = 92, 226; n = e.get("num", "")
    if n: x += label(c, n, "mono", 50, x, y, GRN, a, b) + 24
    z = fit(e["title"], "bold", 50, W - 92 - x, -.02); w = wid(e["title"], "bold", z, -.02); c.save(); c.translate(x, y); c.drawPath(tpath(e["title"], "bold", z, -.02), pt(a=a, blur=b, sh=green(0, w))); c.restore(); y += 58
    for k, s in e.get("rows", []): label(c, k.upper(), "mono", 19, 92, y, "777777", a, b); lines(c, s, "text", 31, 222, y, a=a, b=b); y += 13 + 35 * (s.count("\n") + 1)
    c.drawLine(92, y - 14, 92 + 896 * E((t - e["start"] - .1) / .5), y - 14, pt("555555", a, stroke=1.5))
def node(c, e, t):
    a, b = io(e, t); a *= 1 - .6 * on(e, "dim", t); w, h = e.get("w", 134), e.get("h", 70); x, y = e["x"], e["y"]; ro = e.get("kind") == "circle"; r = h / 2 if not ro else e.get("r", 22)
    B = rr(x - r, y - r, 2 * r, 2 * r, r) if ro else rr(x - w / 2, y - h / 2, w, h, min(18, h / 4)); c.drawRRect(B, pt("F5F3F4", cl(a * 3))); f = on(e, "fill", t)
    if f: c.drawRRect(B, pt("0B0B0B", a * f))
    c.drawRRect(B, pt(INK, a, b / 3, stroke=3.2)); q = on(e, "pulse", t)
    if q: k = 9 + 4 * math.sin(t * 6); c.drawRRect(rr(B.rect().left() - k, B.rect().top() - k, B.width() + 2 * k, B.height() + 2 * k, 24), pt(INK, .45 * q * a, stroke=1.6))
    if e.get("file"): im = pic(e["file"]); c.save(); c.clipRRect(B, doAntiAlias=True); k = 2 * r / min(im.width(), im.height()); show(c, im, x - im.width() * k / 2, y - im.height() * k / 2, im.width() * k, im.height() * k, a); c.restore()
    if e.get("label"):
        L = e["label"]; n = L.count("\n"); z = e.get("size", 31); d = e.get("side", "right"); hx, hy = (r, r) if ro else (w / 2, h / 2)
        if d in ("right", "left"): lines(c, L, "text", z, x + (hx + 26) * (1 if d == "right" else -1), y + z * .35 - n * z * .56, a=a, b=b, al="l" if d == "right" else "r")
        else: lines(c, L, "text", z, x, y - hy - e.get("gap", 20) - n * z * 1.12 if d == "top" else y + hy + e.get("gap", 20) + 22, a=a, b=b, al="c")
    if e.get("note"): label(c, e["note"].upper(), "mono", 22, x + w / 2 + 26, y + 44, "444444", a, b)
def wire(c, e, t):
    """Линия рисуется сама; pts: координаты или id узлов; thin, arrow, smooth."""
    a = out(e, t, .25) * (1 - .6 * on(e, "dim", t)); p = curve([xy(q) for q in e["pts"]], 0 if e.get("smooth") else e.get("r", 36)); f = S((t - e["start"]) / e.get("draw", .5))
    if f <= 0: return
    m = skia.PathMeasure(p, False); q = skia.Path(); m.getSegment(0, m.getLength() * f, q, True); c.drawPath(q, pt(INK if not e.get("thin") else "666666", a, stroke=1.8 if e.get("thin") else 3.2))
    if e.get("arrow"): x, y, h = along(p, f - .01, f, 1)[1]; c.save(); c.translate(x, y); c.rotate(math.degrees(h)); c.drawPath(curve([(-16, -11), (0, 0), (-16, 11)], .01), pt("444444", a, stroke=2)); c.restore()
def dot(c, e, t):
    """Точка едет по схеме: keys=[[время, id или [x,y]], ...], в пути move секунд; wire=id линии: едет по ней."""
    K = [(k[0], xy(k[1])) for k in e["keys"]]; x, y = K[0][1]; mv = e.get("move", .5)
    for T, (a, b) in K[1:]:
        p = S((t - T) / mv)
        if p > 0: x += (a - x) * p; y += (b - y) * p
    for w in e.get("rides", []):   # [начало, конец, id линии]
        if w[0] <= t <= w[1]: x, y, _ = along(curve([xy(q) for q in NODE[w[2]]["pts"]], NODE[w[2]].get("r", 36)), 0, S((t - w[0]) / (w[1] - w[0])), 1)[1]
    c.drawCircle(x, y, e.get("r", 8), pt("0B0B0B", io(e, t)[0]))
def note(c, e, t):
    a, b = io(e, t); z = e.get("size", 24); lines(c, e["text"], e.get("font", "mono"), z, e["x"], e["y"], e.get("color", INK), a, b, e.get("al", "l"), 1.6)
    if e.get("line"): w = wid(e["text"], e.get("font", "mono"), z); c.drawLine(e["x"], e["y"] + 10, e["x"] + w * E((t - e["start"]) / .5), e["y"] + 10, pt("444444", a, stroke=1.6))
def loop(c, e, t):
    n = xy(e["at"]); a = io(e, t)[0]; w, h = e.get("w", 210), e.get("h", 150); B = skia.Rect.MakeXYWH(n[0] - w / 2, n[1] - h / 2, w, h); c.drawArc(B, -90, 360 * S((t - e["start"]) / .7), False, pt("666666", a, stroke=1.8)); g = (t - e["start"]) * 1.6 - math.pi / 2; c.drawCircle(n[0] + w / 2 * math.cos(g), n[1] + h / 2 * math.sin(g), 7, pt("0B0B0B", a))
def ladder(c, e, t):
    a = io(e, t)[0]; f = S((t - e["start"]) / .7); x, y0, y1, w = e["x"], e["y0"], e["y1"], e.get("w", 38); y = y0 + (y1 - y0) * f; n = e.get("n", 6)
    for s in (-1, 1): c.drawLine(x + s * w / 2, y0, x + s * w / 2, y, pt("666666", a, stroke=1.8))
    for i in range(1, n + 1):
        if i / (n + 1) <= f: q = y0 + (y1 - y0) * i / (n + 1); c.drawLine(x - w / 2, q, x + w / 2, q, pt("666666", a, stroke=1.8))
def steps(c, e, t):
    """Шкала разделов 01..n; now=[[время, номер], ...]."""
    n, y, g = e["n"], e.get("y", 1248), 90; x = W / 2 - g * (n - 1) / 2; k = max([i for T, i in e["now"] if t >= T] or [0]); a = io(e, t)[0]; c.drawLine(x, y, x + g * (n - 1), y, pt("BBBBBB", a, stroke=1.5))
    for i in range(1, n + 1):
        X = x + g * (i - 1); col = GRN if i == k else INK if i < k else "AAAAAA"; c.drawCircle(X, y, 10 if i == k else 7, pt(col if i <= k else "F5F3F4", a))
        if i > k: c.drawCircle(X, y, 7, pt("AAAAAA", a, stroke=1.6))
        label(c, f"{i:02}", "mono", 20, X, y + 38, col, a, al="c")
def listing(c, e, t):
    """Список с зелёной подсветкой строки: hl=[[время, номер], ...]."""
    y = e.get("y", 420); k = max([(T, i) for T, i in e.get("hl", []) if t >= T] or [(0, 0)]); o = out(e, t, .25)
    for i, r in enumerate(e["rows"], 1):
        a = E((t - e["start"] - .1 * i) / .3) * o
        if i == k[1]: q = E((t - k[0]) / .3) * o; B = rr(76, y - 52, 928, 104, 14); c.drawRRect(B, pt("DDF3E4", q)); c.drawRRect(B, pt(GRN, q, stroke=2))
        label(c, f"{i:02}", "mono", 28, 110, y + 10, GRN if i == k[1] else "666666", a); label(c, r[0], "bold", 35, 200, y - (4 if len(r) > 1 else -12), a=a, tr=-.02, col=INK)
        if len(r) > 1: label(c, r[1], "text", 27, 200, y + 32, "777777", a)
        y += 126
def score(c, e, t):
    """Таблица оценки с квадратами 1..n; marks=[[время, строка, балл], ...]."""
    n = e.get("n", 5); y = e.get("y", 330); o = out(e, t, .25); X = [988 - 17 - 55 * (n - 1 - i) for i in range(n)]; r = 0; u = t - e["start"]
    for i, x in enumerate(X): label(c, str(i + 1), "mono", 23, x, y, a=E(u / .3) * o, al="c", col=INK)
    y += 40
    for g, rows in e["groups"]:
        a = E((u - .08 * r) / .3) * o; w = label(c, g.upper(), "mono", 22, 92, y, INK, a); c.drawLine(92, y + 11, 92 + w * E((u - .5) / .5), y + 11, pt("444444", a, stroke=1.5)); y += 54
        for s in rows:
            r += 1; label(c, s, "text", 31, 92, y, INK, a, tr=-.02); m = [q for q in e.get("marks", []) if q[1] == r]
            for i, x in enumerate(X):
                B = rr(x - 17, y - 28, 34, 34, 3)
                if m and i + 1 == m[0][2]: c.drawRRect(B, pt(GRN, E((t - m[0][0]) / .2) * o))
                c.drawRRect(B, pt("555555", a, stroke=1.8))
            c.drawLine(92, y + 24, 988, y + 24, pt("D5D3D4", a, stroke=1.2)); y += 66
        y += 4

DRAW = {k: globals()[k] for k in "title tags caption icon stack gold row stairs arc card strip ribbon beam pieces grid end big head node wire dot note loop ladder steps score".split()}; DRAW["list"] = listing
FIXED = {"title", "tags", "caption", "ribbon", "end"}; ORDER = {"loop": 1, "wire": 1, "ladder": 1, "strip": -1, "caption": 8, "end": 9}; FRAME = [None]

def camera(t):
    """camera=[{t, z, x, y, d}]: наезд z от 1, центр x,y в долях кадра, d секунд. Возвращает ещё скорость для смаза."""
    def at(q):
        z, x, y = 1, .5, .5
        for k in P.get("camera", []): p = S((q - k["t"]) / k.get("d", .4)) if k.get("d", .4) else float(q >= k["t"]); z += (k.get("z", 1) - z) * p; x += (k.get("x", .5) - x) * p; y += (k.get("y", .5) - y) * p
        m = .5 / z; return z, cl(x, m, 1 - m), cl(y, m, 1 - m)
    a, b = at(t), at(t - 1 / FPS); return a, abs(a[0] - b[0]) * 40 + math.hypot(a[1] - b[1], a[2] - b[2]) * 120

def matte(sess, st, rgbf):
    s = np.ascontiguousarray(rgbf[::2, ::2, :3]).transpose(2, 0, 1)[None].astype(np.float32) / 255; r = sess.run(None, dict(src=s, r1i=st[0], r2i=st[1], r3i=st[2], r4i=st[3], downsample_ratio=np.array([.5], np.float32)))
    st[:] = r[2:]; return np.array(Image.fromarray((r[1][0, 0] * 255).astype(np.uint8)).resize((rgbf.shape[1], rgbf.shape[0]), Image.BILINEAR))

def fail(s): sys.exit("План: " + s)
class Fx:
    """Среда для fx.py: маски, чистый фон, прошлые кадры."""
    def __init__(s, src, vf, dur, sess):
        q = importlib.util.spec_from_file_location("fx", os.path.join(os.path.dirname(os.path.abspath(__file__)), "fx.py")); s.lib = importlib.util.module_from_spec(q); q.loader.exec_module(s.lib)
        s.src, s.vf, s.dur, s.sess, s.state, s.hist, s.bg, s.fonts, s.t, s.i = src, vf, dur, sess, {}, [], None, {}, 0, 0
        for e in EFF:
            if e.get("fx") not in s.lib.FX: fail(f"нет эффекта {e.get('fx')}. Есть: {', '.join(s.lib.FX)}")
            if any(b.get("layer") == "back" and b["start"] < e["end"] and e["start"] < b["end"] for b in ITEMS): fail(f"эффект {e['fx']} сдвигает человека, слой back в это же время не ляжет за спину")
    def font(s, role, size, ch=""):
        k = pick(role, ch), int(size); s.fonts[k] = s.fonts.get(k) or ImageFont.truetype(font(k[0])[3], k[1]); return s.fonts[k]
    def grab(s, t): return np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", s.src, "-vf", s.vf, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout, np.uint8).reshape(H, W, 3)
    def past(s, lag): return s.hist[max(0, len(s.hist) - 1 - lag)]
    def plate(s):
        """Фон без человека: медиана кадров всего ролика, дыра дорисована."""
        if s.bg is None:
            import cv2; L = []
            for k in range(12): f = s.grab(s.dur * (k + .5) / 12); m = matte(s.sess, [np.zeros((1, 1, 1, 1), np.float32)] * 4, f); g = f[::2, ::2].astype(np.float32); g[cv2.dilate(m[::2, ::2], np.ones((21, 21), np.uint8)) > 12] = np.nan; L.append(g)
            L = np.stack(L); hole = np.isnan(L[..., 0]).all(0); L[:, hole] = 0; md = np.nanmedian(L, 0).astype(np.uint8); q = cv2.GaussianBlur(cv2.inpaint(md, hole.astype(np.uint8) * 255, 9, cv2.INPAINT_TELEA), (0, 0), 4); md[hole] = q[hole]; s.bg = cv2.resize(md, (W, H), interpolation=cv2.INTER_CUBIC).astype(np.float32)
        return s.bg

def main():
    src, dst = sys.argv[2], sys.argv[3]; probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", src], capture_output=True, text=True, check=True).stdout)
    dur = float(probe["format"]["duration"]); total = max([dur] + [e["end"] for e in ITEMS if e["type"] == "end"]); sound = any(s["codec_type"] == "audio" for s in probe["streams"])
    fw, fh = (BOARD.get("w", 1008), BOARD.get("h", 532)) if BOARD else (W, H); fx, fy = P.get("crop_x", .5), P.get("crop_y", .3 if BOARD else .5)
    vf = f"scale={fw}:{fh}:force_original_aspect_ratio=increase,crop={fw}:{fh}:(iw-ow)*{fx}:(ih-oh)*{fy},setsar=1,fps={FPS},tpad=stop_mode=clone:stop_duration={total:.2f}"
    still = [float(v) for v in sys.argv[sys.argv.index("--still") + 1].split(",")] if "--still" in sys.argv else None
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", src, "-vf", vf, "-t", f"{total:.3f}", "-f", "rawvideo", "-pix_fmt", "rgba", "-"], stdout=subprocess.PIPE)
    enc = None if still else subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", src, "-map", "0:v"] + (["-map", "1:a:0", "-af", "apad", "-t", f"{total:.3f}", "-c:a", "aac", "-b:a", "192k"] if sound else []) +
                           ["-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p", "-movflags", "+faststart", dst], stdin=subprocess.PIPE)
    items = sorted(ITEMS, key=lambda e: e.get("z", ORDER.get(e["type"], 2))); backs = [e for e in items if e.get("layer") == "back"]; sess = None; st = [np.zeros((1, 1, 1, 1), np.float32)] * 4
    buf = np.zeros((H, W, 4), np.uint8); c = skia.Surface(buf, skia.kRGBA_8888_ColorType).getCanvas(); i = 0
    if BOARD and (EFF or backs): fail("в режиме board нет effects и layer back")
    if backs or EFF:
        import onnxruntime; m = D + "/rvm.onnx"
        if not os.path.exists(m): urllib.request.urlretrieve(RVM, m)
        sess = onnxruntime.InferenceSession(m, providers=["CPUExecutionProvider"])
    X = Fx(src, vf, dur, sess) if EFF else None
    while True:
        raw = dec.stdout.read(fw * fh * 4)
        if len(raw) < fw * fh * 4: break
        t = i / FPS; i += 1; near = [e for e in backs if e["start"] - .3 <= t < e["end"]]; fxs = [e for e in EFF if e["start"] - .5 <= t < e["end"]]; live = [e for e in fxs if e["start"] <= t]; want = not still or any(abs(t - s) < .5 / FPS for s in still)
        if not (want or near or fxs): continue
        a = np.frombuffer(raw, np.uint8).reshape(fh, fw, 4); need = near or any(e["fx"] not in X.lib.NOMASK for e in fxs); mask = matte(sess, st, a) if need else None
        if not need: st = [np.zeros((1, 1, 1, 1), np.float32)] * 4
        if fxs:
            m = mask.astype(np.float32) / 255 if need else None; X.hist = X.hist[-13:] + [(a[..., :3], m)]; X.t, X.i = t, i - 1
            if live and want: a = np.dstack([X.lib.run(live[0], a[..., :3].copy(), m, t, X), np.full((H, W, 1), 255, np.uint8)])
        if not want: continue
        im = FRAME[0] = skia.Image.fromarray(a, skia.kRGBA_8888_ColorType); act = [e for e in items if e["start"] <= t < e["end"]]; c.save()
        if BOARD:
            c.clear(rgb("F5F3F4")); show(c, im, (W - fw) / 2, BOARD.get("y", 1324), fw, fh); rest = act
        else:
            (z, x, y), v = camera(t); fl = max([1 - abs(t - e["t"]) / .1 for e in P.get("flash", []) if abs(t - e["t"]) < .1] or [0])
            bb = max([min(E((t - e["start"]) / .25), S((e["end"] - t) / .25)) * 14 for e in act if e.get("bg_blur")] or [0]) + min(v, 14) + 18 * fl
            c.translate(W / 2, H / 2); c.scale(z, z); c.translate(-W * x, -H * y); show(c, im, 0, 0, W, H, 1, bb)
            for e in act:
                if e in near: DRAW[e["type"]](c, e, t)
            if near: f = a.copy(); f[..., 3] = mask; show(c, skia.Image.fromarray(f, skia.kRGBA_8888_ColorType), 0, 0, W, H, 1, bb)
            rest = [e for e in act if e not in near]
            for e in rest:
                if not e.get("fixed", e["type"] in FIXED): DRAW[e["type"]](c, e, t)
        c.restore()
        for e in rest:
            if BOARD or e.get("fixed", e["type"] in FIXED): DRAW[e["type"]](c, e, t)
        if not BOARD and fl: c.drawPaint(pt(WHT, .75 * fl))
        if still: Image.fromarray(buf[..., :3]).save(os.path.join(dst, f"{t:07.2f}.jpg"), quality=90)
        else: enc.stdin.write(buf.tobytes())
    if enc:
        enc.stdin.close()
        if enc.wait(): sys.exit("ffmpeg не записал ролик")
    if dec.wait() not in (0, None) and i == 0: sys.exit("ffmpeg не прочитал исходник")

main()
