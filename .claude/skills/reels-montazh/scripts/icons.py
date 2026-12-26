#!/usr/bin/env python3
"""Глянцевые 3D-иконки: python3 -I icons.py outdir calendar house "0%" "0-0-24" [--size 900] [--color F47412] [--coin ₸]"""
import math, os, sys, bpy
from PIL import Image, ImageFilter

args = sys.argv[1:]
def opt(name, d):
    if name in args:
        i = args.index(name); v = args[i + 1]; del args[i:i + 2]; return v
    return d
SIZE, COLOR, COIN = int(opt("--size", 900)), opt("--color", "F47412"), opt("--coin", "₸")
FONT = os.path.expanduser(opt("--font", "~/montazh-fonts/MontazhInterBold.ttf"))
if not os.path.exists(FONT):
    import urllib.request
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont
    FONT = os.path.abspath("icons-font.ttf")
    urllib.request.urlretrieve("https://raw.githubusercontent.com/google/fonts/main/ofl/intertight/InterTight%5Bwght%5D.ttf", FONT + ".raw")
    instantiateVariableFont(TTFont(FONT + ".raw"), {"wght": 800}).save(FONT)
OUT = args[0]; os.makedirs(OUT, exist_ok=True)
C = bpy.context

def mat(name, rgb):
    lin = [((int(rgb[i:i + 2], 16) / 255 + .055) / 1.055) ** 2.4 for i in (0, 2, 4)]
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"].inputs
    b["Base Color"].default_value = (*lin, 1); b["Roughness"].default_value = .28
    b["Coat Weight"].default_value = 1; b["Coat Roughness"].default_value = .06
    return m

def solid(polys, z, depth, m, bevel=.05):
    """polys: контуры в плоскости XY (второй и далее внутри первого = отверстия); z: середина по глубине."""
    cu = bpy.data.curves.new("p", "CURVE"); cu.dimensions = "2D"; cu.fill_mode = "BOTH"
    for pts in polys:
        s = cu.splines.new("POLY"); s.points.add(len(pts) - 1); s.use_cyclic_u = True
        for p, (x, y) in zip(s.points, pts): p.co = (x, y, 0, 1)
    return finish(cu, z, depth, m, bevel)

def finish(cu, z, depth, m, bevel):
    cu.extrude = max(.001, depth / 2 - bevel); cu.bevel_depth = bevel; cu.bevel_resolution = 6
    cu.offset = -bevel * .6
    cu.materials.append(m)
    o = bpy.data.objects.new("o", cu); o.location.z = z; o.parent = ROOT
    C.collection.objects.link(o); return o

def text(s, z, depth, m, size=1.0, x=0, y=0, bevel=.05):
    cu = bpy.data.curves.new("t", "FONT"); cu.body = s; cu.font = bpy.data.fonts.load(FONT, check_existing=True)
    cu.size = size; cu.space_character = .97; cu.align_x = "CENTER"; cu.align_y = "CENTER"; cu.resolution_u = 24
    o = finish(cu, z, depth, m, bevel); o.location.x, o.location.y = x, y; return o

def rr(cx, cy, w, h, r, n=10):
    out = []
    for qx, qy, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            out.append((cx + qx * (w / 2 - r) + r * math.cos(a), cy + qy * (h / 2 - r) + r * math.sin(a)))
    return out

def circ(cx, cy, r, n=96): return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]

def rnd(pts, r, n=8):
    """Скруглить углы многоугольника."""
    out = []
    for i, p in enumerate(pts):
        a, b = pts[i - 1], pts[(i + 1) % len(pts)]
        la, lb = math.dist(p, a), math.dist(p, b); q = min(r, la / 2, lb / 2)
        s = [p[k] + (a[k] - p[k]) * q / la for k in (0, 1)]; e = [p[k] + (b[k] - p[k]) * q / lb for k in (0, 1)]
        for j in range(n + 1):
            t = j / n; out.append(tuple((1 - t) ** 2 * s[k] + 2 * t * (1 - t) * p[k] + t * t * e[k] for k in (0, 1)))
    return out

CHECK = [(-.62, .02), (-.2, -.42), (.66, .44), (.44, .66), (-.2, .02), (-.4, .24)]

def calendar(O, Wt):      # рассрочка
    solid([rr(0, -.1, 2.1, 1.9, .28)], 0, .5, Wt)
    solid([rr(0, .72, 2.16, .62, .24)], .02, .62, O)
    for x in (-.55, .55): solid([rr(x, 1.05, .2, .5, .1)], .02, .8, Wt)
    for r in range(2):
        for c in range(4):
            solid([rr(-.69 + .46 * c, .08 - .48 * r, .32, .32, .08)], .3, .16, O, .03)
    solid([circ(.86, -.86, .5)], .42, .3, O); solid([rnd([(.86 + x * .5, -.88 + y * .5) for x, y in CHECK], .05)], .6, .14, Wt, .03)
def house(O, Wt):         # ипотека, квартира
    solid([rr(0, -.45, 1.6, 1.3, .12)], 0, .9, Wt)
    solid([rnd([(-1.3, .0), (0, 1.2), (1.3, .0), (1.06, -.26), (0, .72), (-1.06, -.26)], .16)], 0, 1.15, O, .07)
    solid([rnd([(-.95, .1), (0, .95), (.95, .1)], .05)], -.05, .8, Wt)
    solid([rr(0, -.68, .5, .84, .1)], .46, .14, O, .03)
def key(O, Wt):           # ключи, заселение
    solid([circ(0, .75, .68), circ(0, .85, .3)], 0, .42, O, .09)
    solid([rnd([(-.17, .2), (.17, .2), (.17, -.75), (.55, -.75), (.55, -1.0), (.17, -1.0), (.17, -1.15), (.45, -1.15), (.45, -1.42), (-.17, -1.42)], .06)], 0, .36, O, .07)
def building(O, Wt):      # жилой комплекс
    for x, h, z, m in ((-.5, 2.6, 0, O), (.62, 1.8, .12, Wt)):
        solid([rr(x, -1.3 + h / 2, 1.1, h, .1)], z, .9, m)
        for r in range(int(h / .5)):
            for c in (-.24, .24): solid([rr(x + c, -1.0 + .5 * r, .26, .28, .05)], z + .46, .1, Wt if m is O else O, .025)
def check(O, Wt):         # одобрено
    solid([circ(0, 0, 1.2)], 0, .5, O, .12); solid([rnd(CHECK, .1)], .32, .3, Wt, .06)
def coins(O, Wt):         # первый взнос, выгода
    for i in range(4):
        o = solid([circ(0, 0, .85)], 0, .3, O if i % 2 == 0 else Wt, .07)
        o.rotation_euler.x = math.radians(-90); o.location = (-.55 + .05 * (i % 2), -1.1 + .32 * i, 0)
    solid([circ(.62, .1, .95)], .75, .3, O, .08); solid([circ(.62, .1, .8), circ(.62, .1, .7)], .92, .1, O, .02)
    text(COIN, .95, .2, Wt, 1.6, .62, .1, .03)
def pin(O, Wt):           # локация
    t = [(math.cos(math.radians(a)) * .95, .4 + math.sin(math.radians(a)) * .95) for a in range(-28, 209, 4)]
    solid([t + [(-.08, -1.4), (0, -1.45), (.08, -1.4)], circ(0, .4, .4)], 0, .6, O, .12)
def down(O, Wt):          # ставка снижается
    solid([rnd([(-.38, 1.2), (.38, 1.2), (.38, -.1), (.95, -.1), (0, -1.25), (-.95, -.1), (-.38, -.1)], .16)], 0, .6, O, .1)
def gift(O, Wt):          # подарок, акция
    solid([rr(0, -.5, 1.9, 1.5, .12)], 0, 1.3, O); solid([rr(0, .4, 2.15, .5, .12)], 0, 1.5, O)
    solid([rr(0, -.3, .36, 2.0, .05)], .0, 1.6, Wt, .03)
    for s in (-1, 1): solid([rnd([(0, .62), (s * .95, .75), (s * .8, 1.4), (s * .35, 1.25)], .3), rnd([(s * .2, .78), (s * .7, .85), (s * .62, 1.15), (s * .38, 1.08)], .14)], .1, .36, Wt, .06)

BUILT = dict(calendar=calendar, house=house, key=key, building=building, check=check, coins=coins, pin=pin, down=down, gift=gift)

def light(loc, energy, size, target=(0, 0, 0)):
    l = bpy.data.lights.new("a", "AREA"); l.energy = energy; l.size = size
    o = bpy.data.objects.new("a", l); o.location = loc; C.collection.objects.link(o)
    from mathutils import Vector
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()

for name in args[1:]:
    bpy.ops.wm.read_factory_settings(use_empty=True); C = bpy.context
    ROOT = bpy.data.objects.new("root", None); C.collection.objects.link(ROOT)
    O, Wt = mat("o", COLOR), mat("w", "FFF8F2")
    if name in BUILT: BUILT[name](O, Wt)
    else: text(name, 0, .62, O, 2.4, bevel=.09)
    ROOT.rotation_euler = [math.radians(a) for a in (14, 24, 2)]
    light((-4, 5, 6), 380, 3); light((5, 1, 5), 170, 4); light((0, -5, 3), 90, 5); light((-3, 4, -4), 50, 3)
    w = bpy.data.worlds.new("w"); w.use_nodes = True; w.node_tree.nodes["Background"].inputs[0].default_value = (1, .97, .94, 1)
    w.node_tree.nodes["Background"].inputs[1].default_value = .55
    s = C.scene; s.world = w
    cam = bpy.data.objects.new("c", bpy.data.cameras.new("c")); cam.data.lens = 70; C.collection.objects.link(cam); s.camera = cam
    cam.location = (0, 0, 9)
    C.view_layer.update()
    dg = C.evaluated_depsgraph_get(); co = []
    for o in C.collection.objects:
        if o.type in ("CURVE", "FONT"):
            e = o.evaluated_get(dg); me = e.to_mesh(); co += [c for v in me.vertices for c in (o.matrix_world @ v.co)]; e.to_mesh_clear()
    loc, _ = cam.camera_fit_coords(dg, co); cam.location = loc; cam.location.z *= 1.06
    r = s.render; r.engine = "CYCLES"; s.cycles.samples = 48; s.cycles.use_denoising = True; s.cycles.device = "CPU"
    r.resolution_x = r.resolution_y = SIZE; r.film_transparent = True; s.view_settings.view_transform = "Standard"
    r.image_settings.file_format = "PNG"; r.image_settings.color_mode = "RGBA"
    p = os.path.abspath(f"{OUT}/{name.replace('%', 'pct').replace('/', '-').replace(' ', '_')}.png"); r.filepath = p
    bpy.ops.render.render(write_still=True)
    im = Image.open(p).convert("RGBA"); im = im.crop(im.getbbox()); pad = SIZE // 14   # мягкая тень
    cv = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad)); sh = Image.new("RGBA", cv.size, (40, 18, 6, 0))
    sh.paste((40, 18, 6, 110), (pad, pad + pad // 3), im.getchannel("A")); cv = Image.alpha_composite(cv, sh.filter(ImageFilter.GaussianBlur(pad / 3)))
    cv.alpha_composite(im, (pad, pad)); cv.save(p); print(p, cv.size)
