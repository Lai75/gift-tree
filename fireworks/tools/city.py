"""第 1 步: 用 Blender Cycles 渲染对岸城市的全景 (左右 ±75°, 上下 -2.5°~35°)。相机就是站在这边江堤上的人眼。
用法: python city.py <输出目录> [缩放 0-1] [采样数]      (pip install bpy==4.5.18 pillow, Python 3.11)
输出: base.png (带透明通道) 与 lit0/1/2.png (分别被左/中/右上空的烟花照亮)
"""
import bpy, sys, math, os
import numpy as np
from mathutils import Matrix

FILM = bool(os.environ.get('FILM'))  # 视频素材: 普通镜头、深夜、线性 EXR
OUT = sys.argv[1]; SCALE = float(sys.argv[2]) if len(sys.argv) > 2 else 1; SPP = int(sys.argv[3]) if len(sys.argv) > 3 else 96
R = np.random.default_rng(11)
CAM = np.array([0, -230., 5.6])
G = 4.0  # 岸上地面高度

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene

# ---------- 几何：所有盒子和窗玻璃攒到数组里，一次写入 ----------
BV = np.array([[x, y, z] for z in (-.5, .5) for y in (-.5, .5) for x in (-.5, .5)])
BF = np.array([[0, 2, 3, 1], [4, 5, 7, 6], [0, 1, 5, 4], [2, 6, 7, 3], [0, 4, 6, 2], [1, 3, 7, 5]])
verts, faces, mats, cols, emis = [], [], [], [], []
nv = 0
WALL, GLASS, METAL = 0, 1, 2

class Frame:
    """局部坐标: u 沿墙面, d 朝外, z 向上"""
    def __init__(s, o, u, d): s.o = np.array(o, float); s.u = np.array(u, float); s.d = np.array(d, float)
    def p(s, a): return s.o + a[:, :1] * s.u + a[:, 1:2] * s.d + a[:, 2:3] * np.array([0, 0, 1.])

def add(v, f, m, c, e=(0, 0, 0)):
    global nv
    verts.append(v); faces.append(f + nv); mats.append(np.full(len(f), m)); nv += len(v)
    cols.append(np.tile([*c, 1.], (len(v), 1))); emis.append(np.tile([*e, 1.], (len(v), 1)))

def box(fr, u, d, z, su, sd, sz, c, m=WALL, e=(0, 0, 0)):
    add(fr.p(BV * [su, sd, sz] + [u, d, z]), BF, m, c, e)

def pane(fr, u, d, z, su, sz, e=(0, 0, 0), tint=(.03, .04, .05), tilt=.004):
    a, b = R.normal(0, tilt, 2)
    q = np.array([[-.5, 0, -.5], [.5, 0, -.5], [.5, 0, .5], [-.5, 0, .5]])
    v = q * [su, 1, sz]; v[:, 1] = v[:, 0] * a + v[:, 2] * b
    add(fr.p(v + [u, d, z]), np.array([[0, 1, 2, 3]]), GLASS, tint, e)

WARM = [(1, .44, .13), (1, .54, .21), (1, .64, .32), (1, .78, .52), (.72, .86, 1)]
def glow(prob, lo=.07, hi=.95, w=(.27, .3, .22, .13, .08)):
    if R.random() > prob: return np.zeros(3)
    return np.array(WARM[R.choice(5, p=w)]) * np.exp(R.uniform(np.log(lo), np.log(hi)))

def window(fr, u, d, z, w, h, e, frame=(.35, .35, .36)):
    """一扇窗: 窗帘、天花板较亮的光、窗框"""
    if e.any():
        s = R.uniform(.25, .75); cut = R.random()
        for k, (a, b) in enumerate(((0, s), (s, 1))):
            f = R.uniform(.3, .6) if (cut < .45 and k == 0) else 1
            um = u + ((a + b) / 2 - .5) * w; ww = (b - a) * w
            pane(fr, um, d, z + h * .28, ww, h * .44, e * f * 1.25, tilt=0); pane(fr, um, d, z - h * .22, ww, h * .56, e * f * .72, tilt=0)
    else: pane(fr, u, d, z, w, h)
    box(fr, u, d + .04, z, .06, .06, h, frame, METAL)
    box(fr, u, d + .04, z + h * .22, w, .06, .05, frame, METAL)

def sides(cx, cy, w, dp, yaw):
    c, s = math.cos(yaw), math.sin(yaw); X = np.array([c, s, 0]); Y = np.array([-s, c, 0]); o = np.array([cx, cy, 0])
    for n, u, wid, off in ((-Y, X, w, dp / 2), (X, Y, dp, w / 2), (-X, -Y, dp, w / 2)):
        q = o + n * off
        if n @ (CAM - q) > 1: yield Frame(q, u, n), wid

def core(cx, cy, w, dp, yaw, z0, z1, c, m=WALL):
    fr = Frame([cx, cy, 0], [math.cos(yaw), math.sin(yaw), 0], [-math.sin(yaw), math.cos(yaw), 0])
    box(fr, 0, 0, (z0 + z1) / 2, w, dp, z1 - z0, c, m); return fr

def roof(cx, cy, w, dp, yaw, z, c):
    fr = core(cx, cy, w * .4, dp * .5, yaw, z, z + R.uniform(3, 5.5), np.array(c) * .8)
    for _ in range(R.integers(3, 8)):
        box(fr, R.uniform(-.4, .4) * w, R.uniform(-.4, .1) * dp, z + .9, R.uniform(1, 3), R.uniform(1, 2.5), R.uniform(1.2, 2.4), (.3, .3, .31), METAL)
    if R.random() < .5:
        h = R.uniform(6, 13); box(fr, R.uniform(-.2, .2) * w, 0, z + 3 + h / 2, .18, .18, h, (.3, .3, .3), METAL)
    for sx in (-1, 1): box(fr, sx * w * .48, -dp * .48, z + 1.9, .35, .35, .35, (.2, 0, 0), METAL, (5, .25, .12) if z > 62 else (0, 0, 0))

def residential(cx, cy, w, dp, floors, yaw, c, lit=.4):
    fh = 3.05; top = G + 4.5 + floors * fh; c = np.array(c)
    core(cx, cy, w, dp, yaw, G, top, c * .85)
    accent = c * R.uniform(.55, .8)
    for fr, wid in sides(cx, cy, w, dp, yaw):
        n = max(2, round(wid / 3.6)); bw = wid / n
        kind = [('b' if (i % 3 == 1 if wid > 14 else i == n // 2) else 'w') for i in range(n)]
        for i in range(n + 1): box(fr, -wid / 2 + i * bw, .15, (G + top) / 2, .75, .32, top - G, accent if i % 3 == 0 else c)
        for f in range(floors + 1): box(fr, 0, .13, G + 4.5 + f * fh, wid, .27, .95, c)
        for f in range(floors):
            z = G + 4.5 + f * fh + 1.6
            for i in range(n):
                u = -wid / 2 + (i + .5) * bw; e = glow(lit)
                if kind[i] == 'b':
                    window(fr, u, .05, z - .1, bw - .8, 2.2, e)
                    box(fr, u, .8, z - 1.5, bw - .3, 1.5, .16, c * .9)
                    if f % 1 == 0:
                        for k in range(9): box(fr, u + (k / 8 - .5) * (bw - .4), 1.5, z - .95, .05, .05, 1, (.25, .25, .26), METAL)
                        box(fr, u, 1.5, z - .42, bw - .3, .08, .08, (.3, .3, .3), METAL)
                    if R.random() < .3:  # 晾着的衣服
                        for k in range(R.integers(2, 5)): box(fr, u + R.uniform(-.4, .4) * bw, 1.1, z + .25, .5, .05, .9, R.uniform(.1, .6, 3))
                else:
                    window(fr, u, .05, z + .05, bw - .8, 1.75, e)
                    if R.random() < .5:
                        box(fr, u + bw * .28 * R.choice([-1, 1]), .55, z - 1.25, .85, .4, .6, (.55, .55, .53)); 
        box(fr, 0, .2, top + .5, wid + .5, .5, 1.5, c * .95)
        for i in range(n):  # 底商
            u = -wid / 2 + (i + .5) * bw; pane(fr, u, .3, G + 1.8, bw - .7, 2.9, glow(.75, .4, 1.6))
    roof(cx, cy, w, dp, yaw, top + 1, c)

def office(cx, cy, w, dp, h, yaw, tint, z0=G, lit=.4, crown=None, cap=True):
    fh = 3.9; floors = int(h / fh); top = z0 + floors * fh; frame = (.22, .23, .25)
    core(cx, cy, w - .3, dp - .3, yaw, z0, top, (.04, .045, .05))
    plan = R.random((floors, 1)) * .8 + R.random((floors, 1)) * .2
    for fr, wid in sides(cx, cy, w, dp, yaw):
        n = round(wid / 1.6); bw = wid / n
        for i in range(n + 1): box(fr, -wid / 2 + i * bw, .06, (z0 + top) / 2, .09 if i % 4 else .22, .2 if i % 4 else .4, top - z0, frame, METAL)
        for f in range(floors):
            z = z0 + f * fh; box(fr, 0, .03, z + .35, wid, .1, .75, np.array(tint) * 1.2, METAL)
            on = np.zeros(3); base = np.array(WARM[R.choice([2, 3, 4], p=[.35, .45, .2])]) * R.uniform(.12, .5)
            for i in range(n):
                if i % R.integers(3, 8) == 0: on = base * R.uniform(.7, 1.2) if R.random() < lit * (1.6 if plan[f, 0] > .6 else .45) else np.zeros(3)
                u = -wid / 2 + (i + .5) * bw; dim = R.uniform(.65, 1)
                pane(fr, u, 0, z + 2.95, bw, 1.3, on * dim * 1.5, tint); pane(fr, u, 0, z + 1.5, bw, 1.6, on * dim * .75, tint)
        if crown is not None:
            for k in range(2): box(fr, 0, .25, top + .4 + k * 2.2, wid + .3, .12, .22, (.1, .1, .1), METAL, crown)
        box(fr, 0, .02, top + 1.6, wid, .3, 3.2, frame, METAL)
    if cap: roof(cx, cy, w, dp, yaw, top, (.3, .3, .32))
    return top

def light(kind, loc, energy, color, size=.3, **k):
    l = bpy.data.lights.new('l', kind); l.energy = energy; l.color = color; l.shadow_soft_size = size
    for a, b in k.items(): setattr(l, a, b)
    o = bpy.data.objects.new('l', l); o.location = loc; sc.collection.objects.link(o); return o
city_lights = []

def heritage(cx, cy, w, dp, floors, yaw, c):
    """江边的老石头房子: 壁柱、檐口、拱窗、泛光灯"""
    fh = 4.1; top = G + 1 + floors * fh; c = np.array(c); core(cx, cy, w, dp, yaw, G, top, c)
    for fr, wid in sides(cx, cy, w, dp, yaw):
        n = max(3, round(wid / 3.4)); bw = wid / n
        for i in range(n + 1): box(fr, -wid / 2 + i * bw, .3, G + 5 + (top - G - 5) / 2, .8, .6, top - G - 5, c * 1.05)
        for f in range(floors):
            z = G + 1 + f * fh
            box(fr, 0, .22, z + .35, wid, .42, 1.1, c); box(fr, 0, .22, z + 3.85, wid, .42, .55, c)
            for i in range(n):
                u = -wid / 2 + (i + .5) * bw; ww = bw - 1.35
                box(fr, u - bw / 2 + .5, .12, z + 2.2, .4, .3, 2.8, c); box(fr, u + bw / 2 - .5, .12, z + 2.2, .4, .3, 2.8, c)
                window(fr, u, .04, z + 2.25, ww + .3, 2.7, glow(.9 if f == 0 else .38, .12, 1.1), (.12, .1, .09))
                box(fr, u, .42, z + .95, bw - .9, .5, .16, c * 1.1)
                if f in (0, floors - 1):  # 拱
                    for k in range(7):
                        a = math.pi * (k + .5) / 7; box(fr, u + math.cos(a) * ww * .6, .3, z + 3.1 + math.sin(a) * .75, .42, .4, .42, c * 1.05)
        for z, out, t in ((G + 5.1, .9, .5), (top - .3, 1.5, .5), (top + .1, 1.9, .35), (top + 1.6, .5, .3)): box(fr, 0, out / 2, z, wid + out, out, t, c * 1.08)
        for i in range(n * 2 + 1): box(fr, -wid / 2 + i * bw / 2, .35, top + .9, .3, .3, 1.2, c)
        for i in range(0, n + 1):  # 立面泛光
            p = fr.p(np.array([[-wid / 2 + i * bw, 1.3, G + 5.6]]))[0]; city_lights.append((p, 190, (1, .62, .3)))
    if R.random() < .62:
        roof(cx, cy, w, dp, yaw, top, c * .8); return
    fr = core(cx, cy, w * .28, dp * .5, yaw, top, top + 7, c)
    for k in range(6): core(cx, cy, w * .28 * (1 - k / 6), dp * .5 * (1 - k / 6), yaw, top + 7 + k * 1.1, top + 8.1 + k * 1.1, (.10, .16, .15))
    box(fr, 0, 0, top + 16.5, .2, .2, 6, (.3, .3, .3), METAL)

# ---------- 排布 ----------
STONE = [(.50, .43, .34), (.42, .37, .31), (.55, .50, .42), (.36, .24, .18), (.47, .42, .37)]
PAINT = [(.55, .48, .40), (.60, .57, .52), (.45, .36, .30), (.52, .50, .48), (.40, .42, .44), (.62, .52, .42), (.38, .27, .22)]
TINT = [(.03, .05, .07), (.03, .06, .06), (.05, .05, .055), (.02, .03, .05)]
x = -900; i = 0
while x < 900:                                    # 第一排: 老建筑夹几栋住宅
    w = R.uniform(24, 40)
    if i % 4 == 3: residential(x + w / 2, 42, w - 5, 16, R.integers(8, 13), R.uniform(-.06, .06), PAINT[R.integers(7)])
    else: heritage(x + w / 2, 42, w - 4, 20, R.integers(3, 6), R.uniform(-.05, .05), STONE[i % 5])
    x += w + R.uniform(0, 4); i += 1
for y, lo, hi, step in ((95, 42, 82, 34), (165, 58, 118, 38), (250, 75, 150, 42)):   # 后面几排高楼
    x = -900
    while x < 900:
        w = R.uniform(20, 32); h = R.uniform(lo, hi) * (.72 + .42 * math.exp(-((x - 95) / 150) ** 2) + .16 * math.exp(-((x + 190) / 70) ** 2)); yaw = R.uniform(-.45, .45)
        if y > 160 and abs(x - 95) < 34: x += 30; continue
        if R.random() < .5: residential(x, y + R.uniform(-10, 10), w, R.uniform(13, 18), int(h / 3.05), yaw, PAINT[R.integers(7)], R.uniform(.28, .5))
        else: office(x, y + R.uniform(-10, 10), w, R.uniform(18, 26), h, yaw, TINT[R.integers(4)], lit=R.uniform(.25, .55), crown=[None, (2.4, 1.5, .7), (1.2, 1.7, 2.6)][R.integers(3)])
        x += w + R.uniform(3, step - 18)
z = G                                              # 地标塔: 逐级收分
for w, h in ((38, 82), (33, 62), (27, 42), (19, 22)): z = office(95, 185, w, w, h, .5, (.03, .05, .075), z0=z, lit=.5, crown=(2.6, 1.8, 1), cap=False)
fr = Frame([95, 185, 0], [1, 0, 0], [0, 1, 0])
for k in range(8): box(fr, 0, 0, z + 1.5 + k * 3, 3.2 - k * .38, 3.2 - k * .38, 3, (.4, .4, .42), METAL, (.5, .4, .25))
box(fr, 0, 0, z + 25.5, .8, .8, .8, (.2, 0, 0), METAL, (9, .4, .2))

# ---------- 江堤 ----------
fr = Frame([0, 0, 0], [1, 0, 0], [0, -1, 0])
box(fr, 0, -300, G - 2.5, 2400, 598, 5, (.13, .125, .12))
for k in range(-240, 241): box(fr, k * 4, .0, 1.4, 3.9, 2.4, 4.6, np.array([.27, .25, .23]) * R.uniform(.75, 1.1))
box(fr, 0, .15, 3.95, 1900, 2.8, .35, (.40, .38, .35)); box(fr, 0, .9, 5.2, 1900, .09, .09, (.2, .2, .2), METAL); box(fr, 0, .9, 4.75, 1900, .05, .05, (.2, .2, .2), METAL)
for k in range(-300, 301): box(fr, k * 1.75, .9, 4.6, .08, .08, 1.2, (.2, .2, .2), METAL)
for k in range(-52, 53):
    x = k * 17.5
    box(fr, x, -2.5, G + 3.1, .16, .16, 6.2, (.06, .07, .07), METAL)
    for s in (-1, 1): box(fr, x + s * .6, -2.5, G + 6.1, .5, .5, .6, (.8, .7, .6), METAL, (9, 5.4, 2.6)); 
    box(fr, x, -2.5, G + 5.7, 1.3, .1, .1, (.06, .07, .07), METAL)
    city_lights.append(((x, 2.4, G + 5.3), 420, (1, .66, .36)))
for x in np.arange(-890, 891, 32): city_lights.append(((x + R.uniform(-6, 6), 72 + R.uniform(-4, 4), 14), 2600, (1, .6, .32)))
for x in np.arange(-890, 891, 48): city_lights.append(((x, 130, 16), 5200, (1, .64, .38)))
for _ in range(110):  # 江边路上的车
    x = R.uniform(-880, 880); s = R.choice([-1, 1]); c = R.uniform(.03, .5) * np.ones(3); y = -15 if s > 0 else -19
    box(fr, x, y, G + .65, 4.4, 1.8, .7, c, METAL); box(fr, x - .2, y, G + 1.25, 2.4, 1.6, .6, (.03, .03, .04), GLASS)
    box(fr, x + 2.25 * s, y, G + .75, .1, 1.5, .2, (1, 1, 1), METAL, (14, 13, 11)); box(fr, x - 2.25 * s, y, G + .8, .1, 1.5, .2, (1, 0, 0), METAL, (7, .4, .2))

# ---------- 写入网格与材质 ----------
V = np.concatenate(verts); F = np.concatenate(faces); M = np.concatenate(mats)
print('faces', len(F))
me = bpy.data.meshes.new('city'); me.vertices.add(len(V)); me.vertices.foreach_set('co', V.astype('f').ravel())
me.loops.add(len(F) * 4); me.loops.foreach_set('vertex_index', F.astype('i').ravel())
me.polygons.add(len(F)); me.polygons.foreach_set('loop_start', np.arange(len(F), dtype='i') * 4)
me.polygons.foreach_set('material_index', M.astype('i'))
for n, a in (('col', cols), ('emi', emis)): me.attributes.new(n, 'FLOAT_COLOR', 'POINT').data.foreach_set('color', np.concatenate(a).astype('f').ravel())
me.update(calc_edges=True)
ob = bpy.data.objects.new('city', me); sc.collection.objects.link(ob)

haze_nodes, emit_nodes = [], []
def material(name, rough, metal, wall=False, leaf=False):
    m = bpy.data.materials.new(name); m.use_nodes = True; t = m.node_tree; N, L = t.nodes, t.links
    b = N['Principled BSDF']; out = N['Material Output']; b.inputs['Roughness'].default_value = rough; b.inputs['Metallic'].default_value = metal
    if leaf: b.inputs['Base Color'].default_value = (.05, .085, .03, 1); 
    else:
        c = N.new('ShaderNodeAttribute'); c.attribute_name = 'col'; e = N.new('ShaderNodeAttribute'); e.attribute_name = 'emi'
        L.new(e.outputs['Color'], b.inputs['Emission Color']); b.inputs['Emission Strength'].default_value = 1; emit_nodes.append(b)
        if wall:  # 雨水痕和污渍
            tc = N.new('ShaderNodeTexCoord'); mp = N.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value = (.9, .9, .07); L.new(tc.outputs['Object'], mp.inputs['Vector'])
            mix = c.outputs['Color']
            for vec, sc_ in ((mp.outputs['Vector'], 1), (tc.outputs['Object'], .35)):
                no = N.new('ShaderNodeTexNoise'); no.inputs['Scale'].default_value = sc_; no.inputs['Detail'].default_value = 6; L.new(vec, no.inputs['Vector'])
                r = N.new('ShaderNodeMapRange'); r.inputs['From Min'].default_value = .35; r.inputs['From Max'].default_value = .65; r.inputs['To Min'].default_value = .5; r.inputs['To Max'].default_value = 1.08; L.new(no.outputs['Fac'], r.inputs['Value'])
                x = N.new('ShaderNodeVectorMath'); x.operation = 'SCALE'; L.new(mix, x.inputs[0]); L.new(r.outputs[0], x.inputs['Scale']); mix = x.outputs[0]
            L.new(mix, b.inputs['Base Color'])
        else: L.new(c.outputs['Color'], b.inputs['Base Color'])
    # 空气透视: 越远越融进天色 (只对相机光线)
    cd = N.new('ShaderNodeCameraData'); r = N.new('ShaderNodeMapRange'); r.inputs['From Min'].default_value = 240; r.inputs['From Max'].default_value = 900; r.inputs['To Max'].default_value = .8
    lp = N.new('ShaderNodeLightPath'); mu = N.new('ShaderNodeMath'); mu.operation = 'MULTIPLY'; L.new(cd.outputs['View Distance'], r.inputs['Value']); L.new(r.outputs[0], mu.inputs[0]); L.new(lp.outputs['Is Camera Ray'], mu.inputs[1])
    h = N.new('ShaderNodeEmission'); h.inputs['Color'].default_value = (.135, .115, .19, 1); haze_nodes.append(h)
    s = N.new('ShaderNodeMixShader'); L.new(mu.outputs[0], s.inputs[0]); L.new(b.outputs[0], s.inputs[1]); L.new(h.outputs[0], s.inputs[2]); L.new(s.outputs[0], out.inputs['Surface'])
    return m
me.materials.append(material('wall', .85, 0, wall=True)); g = material('glass', .04, 0); g.node_tree.nodes['Principled BSDF'].inputs['IOR'].default_value = 2.0
me.materials.append(g); me.materials.append(material('metal', .4, .5))

# 行道树: 叶片簇 + 树干
leaf = material('leaf', .6, 0, leaf=True); trees = []
for k in range(5):
    cl = R.normal(0, 1, (26, 3)); cl = cl / np.linalg.norm(cl, axis=1)[:, None] * R.uniform(.5, 1, (26, 1)) * [2.3, 2.3, 1.9] + [0, 0, 4.7]
    p = np.repeat(cl, 110, 0) + R.normal(0, .5, (26 * 110, 3)); a, b = R.normal(0, .16, (2, len(p), 3))
    v = np.stack([p - a, p - b, p + a, p + b], 1).reshape(-1, 3); f = np.arange(len(v)).reshape(-1, 4)
    tv = BV * [.28, .28, 4] + [0, 0, 2]; v = np.concatenate([v, tv]); f = np.concatenate([f, BF + len(v) - 8])
    t = bpy.data.meshes.new('tree'); t.from_pydata(v.tolist(), [], f.tolist()); t.materials.append(leaf); trees.append(t)
for k, x in enumerate(np.arange(-890, 891, 8.75)):
    if k % 2 == 0: continue
    o = bpy.data.objects.new('t', trees[R.integers(5)]); s = R.uniform(.85, 1.3); o.matrix_world = Matrix.Translation((x + R.uniform(-1, 1), 8 + R.uniform(-1, 1), G)) @ Matrix.Rotation(R.uniform(0, 6), 4, 'Z') @ Matrix.Scale(s, 4); sc.collection.objects.link(o)
lamps = [light('POINT', p, e, c, .25) for p, e, c in city_lights]

# ---------- 天光、相机、渲染 ----------
w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True; N, L = w.node_tree.nodes, w.node_tree.links
tc = N.new('ShaderNodeTexCoord'); sp = N.new('ShaderNodeSeparateXYZ'); rp = N.new('ShaderNodeValToRGB'); L.new(tc.outputs['Generated'], sp.inputs[0]); L.new(sp.outputs['Z'], rp.inputs[0]); L.new(rp.outputs[0], N['Background'].inputs[0])
el = rp.color_ramp.elements; el[0].position = 0; el[0].color = (.30, .23, .29, 1); el[1].position = .75; el[1].color = (.05, .085, .24, 1); m_ = el.new(.22); m_.color = (.15, .16, .32, 1)
bg = N['Background']; bg.inputs[1].default_value = 1.15
cam = bpy.data.cameras.new('c'); co = bpy.data.objects.new('c', cam); sc.collection.objects.link(co); sc.camera = co
co.location = CAM; co.rotation_euler = (math.pi / 2, 0, 0); cam.clip_end = 5000; cam.type = 'PANO'; cam.panorama_type = 'EQUIRECTANGULAR'
cam.longitude_min, cam.longitude_max = -math.radians(75), math.radians(75); cam.latitude_min, cam.latitude_max = math.radians(-2.5), math.radians(35)
sc.render.engine = 'CYCLES'; cy = sc.cycles; cy.device = 'CPU'; cy.samples = SPP; cy.use_denoising = True; cy.denoiser = 'OPENIMAGEDENOISE'; cy.max_bounces = 4; cy.sample_clamp_indirect = 4; cy.use_adaptive_sampling = True; cy.adaptive_threshold = .03
sc.render.resolution_x = 4096; sc.render.resolution_y = 1024; sc.render.resolution_percentage = int(100 * SCALE); sc.render.film_transparent = True; sc.render.use_persistent_data = True
sc.render.image_settings.file_format = 'PNG'; sc.render.image_settings.color_mode = 'RGBA'; sc.view_settings.view_transform = 'AgX'; sc.view_settings.look = 'AgX - Medium High Contrast'; sc.view_settings.exposure = .9
if FILM:
    cam.type = 'PERSP'; cam.sensor_width = 36; cam.lens = 1700 / 1300 * 36; cam.sensor_fit = 'HORIZONTAL'; co.rotation_euler = (math.radians(107), 0, math.radians(-4))
    sc.render.resolution_x, sc.render.resolution_y = 1300, 2240; bg.inputs[1].default_value = .16
    for n in haze_nodes: n.inputs['Color'].default_value = (.030, .024, .030, 1)
    sc.render.image_settings.file_format = 'OPEN_EXR'; sc.render.image_settings.color_depth = '16'
def shot(n):
    if FILM: n = n.replace('.png', '.exr')
    sc.render.filepath = os.path.join(OUT, n); bpy.ops.render.render(write_still=True); print('done', n, flush=True)
shot('base.png')
# 烟花照明层: 关掉一切别的光
bg.inputs[1].default_value = 0
for l in lamps: l.hide_render = True
for n in haze_nodes: n.inputs['Strength'].default_value = 0
for n in emit_nodes: n.inputs['Emission Strength'].default_value = 0
sc.view_settings.view_transform = 'Standard'; sc.view_settings.look = 'None'; sc.view_settings.exposure = 0; cy.samples = max(16, SPP // 2)
for i, x in enumerate((-60, 75) if FILM else (-193, 0, 193)):
    o = light('POINT', (x, -10, 115) if FILM else (x, -20 if x == 0 else -60, 150), 5e6, (1, 1, 1), 22); shot(f'lit{i}.png'); bpy.data.objects.remove(o)
