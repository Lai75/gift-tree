"""第 2 步: 渲染身边的一切 (步道、栏杆、路灯、树、看烟花的人)。左右 ±75°, 上下 ±60°。
用法: python near.py <输出目录, 里面要有 city.py 生成的 base.png> [缩放] [采样数]"""
import bpy, sys, math, os
import numpy as np
from PIL import Image
OUT = sys.argv[1]; SCALE = float(sys.argv[2]) if len(sys.argv) > 2 else 1; SPP = int(sys.argv[3]) if len(sys.argv) > 3 else 64
R = np.random.default_rng(5); rad = math.radians
bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene; col = sc.collection

# ---------- 环境光: 天空 + 刚渲染好的对岸 ----------
W, H = 4096, 2048
lat = 90 - (np.arange(H) + .5) / H * 180; y = np.clip(lat / 60, 0, 1)[:, None]
sm = lambda a, b, x: (lambda t: t * t * (3 - 2 * t))(np.clip((x - a) / (b - a), 0, 1))
sky = np.array([.47, .36, .42]) * (1 - sm(0, .32, y)) + np.array([.27, .25, .40]) * sm(0, .32, y)
k = sm(.12, .85, y); sky = sky * (1 - k) + np.array([.075, .10, .215]) * k; sky[lat < -1] = [.05, .055, .08]
env = Image.fromarray((np.repeat(sky[:, None], W, 1) * 255).astype('u1')).convert('RGBA')
f = Image.open(OUT + '/base.png'); f = f.resize((round(W * 150 / 360), round(H * 37.5 / 180)))
env.alpha_composite(f, (W // 4 - f.width // 2, round((90 - 35) / 180 * H))); env.convert('RGB').save(OUT + '/env.png')
w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True; bg = w.node_tree.nodes['Background']
t = w.node_tree.nodes.new('ShaderNodeTexEnvironment'); t.image = bpy.data.images.load(OUT + '/env.png'); w.node_tree.links.new(t.outputs[0], bg.inputs[0]); bg.inputs[1].default_value = .8

# ---------- 材质 ----------
def mat(name, c, rough=.6, metal=0, bump=0, scale=60, vary=0):
    m = bpy.data.materials.new(name); m.use_nodes = True; N, L = m.node_tree.nodes, m.node_tree.links; b = N['Principled BSDF']
    b.inputs['Base Color'].default_value = (*c, 1); b.inputs['Roughness'].default_value = rough; b.inputs['Metallic'].default_value = metal
    if bump or vary:
        tc = N.new('ShaderNodeTexCoord'); n = N.new('ShaderNodeTexNoise'); n.inputs['Scale'].default_value = scale; n.inputs['Detail'].default_value = 8; L.new(tc.outputs['Object'], n.inputs['Vector'])
        if bump: u = N.new('ShaderNodeBump'); u.inputs['Strength'].default_value = bump; u.inputs['Distance'].default_value = .01; L.new(n.outputs['Fac'], u.inputs['Height']); L.new(u.outputs[0], b.inputs['Normal'])
        if vary:
            r = N.new('ShaderNodeMapRange'); r.inputs['To Min'].default_value = 1 - vary; r.inputs['To Max'].default_value = 1 + vary; L.new(n.outputs['Fac'], r.inputs['Value'])
            x = N.new('ShaderNodeVectorMath'); x.operation = 'SCALE'; x.inputs[0].default_value = c; L.new(r.outputs[0], x.inputs['Scale']); L.new(x.outputs[0], b.inputs['Base Color'])
    return m
def emit(name, c, s):
    m = bpy.data.materials.new(name); m.use_nodes = True; b = m.node_tree.nodes['Principled BSDF']; b.inputs['Base Color'].default_value = (*c, 1); b.inputs['Emission Color'].default_value = (*c, 1); b.inputs['Emission Strength'].default_value = s; emitters.append(b); return m
emitters = []
steel = mat('steel', (.42, .43, .45), .28, 1, .08, 90); iron = mat('iron', (.018, .02, .022), .42, .6, .2, 70); granite = mat('granite', (.30, .28, .26), .55, 0, .35, 120, .45)
bark = mat('bark', (.07, .05, .036), .9, 0, 1, 24, .5)

# 湿石板: 砖缝、颗粒、积水
pave = bpy.data.materials.new('pave'); pave.use_nodes = True; N, L = pave.node_tree.nodes, pave.node_tree.links; b = N['Principled BSDF']
tc = N.new('ShaderNodeTexCoord'); br = N.new('ShaderNodeTexBrick'); br.offset = .5
for k_, v in (('Scale', 1), ('Mortar Size', .006), ('Mortar Smooth', .3), ('Brick Width', .8), ('Row Height', .4)): br.inputs[k_].default_value = v
br.inputs['Color1'].default_value = (.17, .16, .155, 1); br.inputs['Color2'].default_value = (.095, .092, .092, 1); br.inputs['Mortar'].default_value = (.02, .02, .02, 1); L.new(tc.outputs['Object'], br.inputs['Vector'])
def noise(s, d=8): n = N.new('ShaderNodeTexNoise'); n.inputs['Scale'].default_value = s; n.inputs['Detail'].default_value = d; L.new(tc.outputs['Object'], n.inputs['Vector']); return n.outputs['Fac']
def ramp(x, a, b_, c=0, d=1): r = N.new('ShaderNodeMapRange'); r.interpolation_type = 'SMOOTHSTEP'; r.inputs[1].default_value = a; r.inputs[2].default_value = b_; r.inputs[3].default_value = c; r.inputs[4].default_value = d; L.new(x, r.inputs[0]); return r.outputs[0]
def mth(op, a, b_): m = N.new('ShaderNodeMath'); m.operation = op; L.new(a, m.inputs[0]); L.new(b_, m.inputs[1]); return m.outputs[0]
pud = ramp(noise(.55, 5), .50, .58); grain = noise(150)
dark = N.new('ShaderNodeVectorMath'); dark.operation = 'SCALE'; L.new(br.outputs['Color'], dark.inputs[0]); L.new(mth('MULTIPLY', ramp(pud, 0, 1, 1, .4), ramp(noise(3), .3, .7, .6, 1.2)), dark.inputs['Scale']); L.new(dark.outputs[0], b.inputs['Base Color'])
L.new(mth('MULTIPLY', ramp(pud, 0, 1, 1, .08), ramp(noise(9), .3, .7, .24, .5)), b.inputs['Roughness'])
bp = N.new('ShaderNodeBump'); bp.inputs['Distance'].default_value = .006; bp.inputs['Strength'].default_value = .7; L.new(mth('MULTIPLY', mth('SUBTRACT', grain, br.outputs['Fac']), ramp(pud, 0, 1, 1, 0)), bp.inputs['Height']); L.new(bp.outputs[0], b.inputs['Normal'])
pud_out = pud

# ---------- 基本形体 ----------
def ob(me, m, smooth=False):
    me.materials.append(m); o = bpy.data.objects.new(me.name, me); col.objects.link(o)
    if smooth: me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    return o
BV = np.array([[x, y, z] for z in (-.5, .5) for y in (-.5, .5) for x in (-.5, .5)]); BF = np.array([[0, 2, 3, 1], [4, 5, 7, 6], [0, 1, 5, 4], [2, 6, 7, 3], [0, 4, 6, 2], [1, 3, 7, 5]])
def boxes(l, m, bevel=.004):
    v = np.concatenate([BV * s + p for p, s in l]); f_ = np.concatenate([BF + 8 * i for i in range(len(l))]); me = bpy.data.meshes.new('box'); me.from_pydata(v.tolist(), [], f_.tolist()); o = ob(me, m)
    if bevel: q = o.modifiers.new('b', 'BEVEL'); q.width = bevel; q.segments = 2
    return o
def tubes(paths, m, seg=12):
    """paths: [(点列, 半径列)]"""
    V, F = [], []; n0 = 0
    for P, r in paths:
        P = np.array(P, float); T = np.gradient(P, axis=0); T /= np.linalg.norm(T, axis=1)[:, None] + 1e-9
        a = np.cross(T, [0.13, .97, .2]); a /= np.linalg.norm(a, axis=1)[:, None]; c = np.cross(T, a); th = np.arange(seg) / seg * 2 * np.pi
        V.append((P[:, None] + (a[:, None] * np.cos(th)[None, :, None] + c[:, None] * np.sin(th)[None, :, None]) * np.array(r, float)[:, None, None]).reshape(-1, 3))
        for i in range(len(P) - 1):
            for j in range(seg): F.append([n0 + i * seg + j, n0 + i * seg + (j + 1) % seg, n0 + (i + 1) * seg + (j + 1) % seg, n0 + (i + 1) * seg + j])
        F.append([n0 + j for j in range(seg)][::-1]); F.append([n0 + (len(P) - 1) * seg + j for j in range(seg)]); n0 += len(P) * seg
    me = bpy.data.meshes.new('tube'); me.from_pydata(np.concatenate(V).tolist(), [], F); return ob(me, m, True)

# ---------- 步道与栏杆 (人站在原点, 栏杆在前方 4.5 米) ----------
RY = 4.5
boxes([((0, RY / 2 - 6, -.1), (240, RY + 12.8, .2))], pave, 0)
boxes([((i * 1.6, RY + .1, .06), (1.59, .5, .14)) for i in range(-60, 61)], granite, .012)
posts = [((i * 1.8 + .9, RY, .62), (.07, .07, 1.0)) for i in range(-50, 50)]; boxes(posts, steel, .008)
boxes([((i * 1.8 + .9, RY, .15), (.16, .16, .03)) for i in range(-50, 50)], steel)
x_ = np.linspace(-90, 90, 60); line = lambda z, r: ([(x, RY, z) for x in x_], [r] * 60)
tubes([line(1.14, .034), line(.98, .012), line(.26, .014)] + [([(i * .12, RY, .26), (i * .12, RY, .98)], [.0065] * 2) for i in range(-700, 700)], steel, 14)

lamps = []
def L_(p, e, c, s=.1):
    l = bpy.data.lights.new('l', 'POINT'); l.energy = e; l.color = c; l.shadow_soft_size = s; o = bpy.data.objects.new('l', l); o.location = p; col.objects.link(o); lamps.append(o)
warm = emit('lampglass', (1, .50, .17), 4.2)
for x in (-22, -3.75, 15, 34, -41):
    y0 = RY + .02 - .75
    tubes([([(x, y0, 0), (x, y0, .12), (x, y0, .16), (x, y0, .9), (x, y0, 1.0), (x, y0, 3.7), (x, y0, 3.78), (x, y0, 3.84)], [.15, .15, .085, .075, .055, .042, .10, .11])], iron, 20)
    tubes([([(x, y0, 3.84), (x, y0, 3.95), (x, y0, 4.2), (x, y0, 4.27)], [.09, .15, .17, .13])], warm, 24)
    tubes([([(x, y0, 4.27), (x, y0, 4.31), (x, y0, 4.42), (x, y0, 4.52)], [.22, .21, .07, .015])], iron, 24)
    for a in range(6): c, s = math.cos(a * 1.0472), math.sin(a * 1.0472); tubes([([(x + c * .1, y0 + s * .1, 3.84), (x + c * .18, y0 + s * .18, 4.1), (x + c * .18, y0 + s * .18, 4.28)], [.007] * 3)], iron, 6)
    L_((x, y0 - .24, 4.05), 420, (1, .60, .30))
L_((-3, -7, 5), 420, (1, .66, .38), .3); L_((9, -8, 5), 420, (1, .66, .38), .3)   # 身后的路灯

# ---------- 树 ----------
leafm = mat('leaf', (.045, .07, .018), .45); leafm.node_tree.nodes['Principled BSDF'].inputs['Transmission Weight'].default_value = .0
def tree(px, py, s=1, seed=0, lean=(0, 0)):
    q = np.random.default_rng(seed); paths, tips = [], []
    def grow(p, d, r, ln, lv):
        n = 7; P = [p]
        for i in range(n): d = d + q.normal(0, .11, 3) + np.array([0, 0, .03 if lv < 3 else -.02]); d /= np.linalg.norm(d); P.append(P[-1] + d * ln / n)
        paths.append((P, np.linspace(r, r * .62, n + 1)))
        if lv >= 3: tips.extend(P[2:])
        if lv == 5: return
        for i in range(2 if lv < 1 else 3):
            a = d + q.normal(0, .62, 3) + (np.array([*lean, .12]) if lv < 2 else 0); grow(P[-1] if i < 2 else P[4], a / np.linalg.norm(a), r * .62 * q.uniform(.75, 1), ln * q.uniform(.62, .85), lv + 1)
    grow(np.array([px, py, 0.]), np.array([0, 0, 1.]), .15 * s, 2.5 * s, 0); tubes(paths, bark, 8)
    T = np.array(tips); T = np.repeat(T, 7, 0) + q.normal(0, .13, (len(T) * 7, 3)); n = len(T)
    a = q.normal(0, 1, (n, 3)); a[:, 2] -= .6; a /= np.linalg.norm(a, axis=1)[:, None]; b_ = np.cross(a, q.normal(0, 1, (n, 3))); b_ /= np.linalg.norm(b_, axis=1)[:, None]; up = np.cross(a, b_)
    l = q.uniform(.035, .06, (n, 1)); wd = l * .42
    v = np.stack([T - a * l, T - a * l * .3 + b_ * wd + up * wd * .4, T + a * l * .4 + b_ * wd * .75 + up * wd * .3, T + a * l * 1.2, T + a * l * .4 - b_ * wd * .75 + up * wd * .3, T - a * l * .3 - b_ * wd + up * wd * .4], 1).reshape(-1, 3)
    i = np.arange(n)[:, None] * 6; f_ = np.concatenate([i + [0, 1, 2, 3], i + [0, 3, 4, 5]]); me = bpy.data.meshes.new('leaves'); me.from_pydata(v.tolist(), [], f_.tolist()); ob(me, leafm)
tree(5.9, 3.0, 1.0, 3, (-.5, .1)); tree(-9.5, 2.6, 1.15, 8, (.1, 0)); tree(20, 2.7, 1.1, 5); tree(-27, 2.7, 1.1, 6); tree(33, 2.7, 1.1, 7)

# ---------- 看烟花的人: 用球串出体块, 再重构成连续的衣服 ----------
tex = bpy.data.textures.new('folds', 'CLOUDS'); tex.noise_scale = .11; tex.noise_depth = 3
skin = mat('skin', (.42, .25, .17), .5); hairm = [mat('hair', (.012, .009, .008), .38, 0, 1, 260), mat('hair2', (.05, .025, .015), .4, 0, 1, 260)]; screen = emit('phone', (.55, .66, 1), 2.2); shoe = mat('shoe', (.02, .02, .022), .5)
def blob(chains, m, voxel=.016, fold=.022, smooth=6):
    P, Q = [], []
    for c in chains:
        for (p, a), (q, b_) in zip(c, c[1:]):
            p, q = np.array(p, float), np.array(q, float); a, b_ = np.broadcast_to(a, 3), np.broadcast_to(b_, 3)
            k = max(2, int(np.linalg.norm(p - q) / .025))
            for t in np.linspace(0, 1, k): P.append(p + (q - p) * t); Q.append(a + (b_ - a) * t)
    import bmesh
    b0 = bmesh.new(); bmesh.ops.create_icosphere(b0, subdivisions=2, radius=1); sv = np.array([v.co[:] for v in b0.verts]); sf = np.array([[v.index for v in f.verts] for f in b0.faces]); b0.free()
    V = (sv[None] * np.array(Q)[:, None] + np.array(P)[:, None]).reshape(-1, 3); F = (sf[None] + np.arange(len(P))[:, None, None] * len(sv)).reshape(-1, 3)
    me = bpy.data.meshes.new('blob'); me.from_pydata(V.tolist(), [], F.tolist()); o = ob(me, m)
    q = o.modifiers.new('r', 'REMESH'); q.mode = 'VOXEL'; q.voxel_size = voxel; q.use_smooth_shade = True
    q = o.modifiers.new('s', 'SMOOTH'); q.iterations = smooth
    if fold: q = o.modifiers.new('d', 'DISPLACE'); q.texture = tex; q.strength = fold; q.mid_level = .5; q.texture_coords = 'GLOBAL'
    return o
def person(x, y, turn=0, h=1.72, coat=(.05, .055, .07), legs=(.03, .035, .05), pose='rail', long=False, hair=0, hat=None):
    """turn=0 面朝江面; pose: rail 扶栏 / phone 举手机 / stand 手插兜"""
    s = h / 1.72; parts = []; E = lambda a, b, c: (a, b, c)
    cloth = mat('coat', coat, .85, 0, .5, 300, .25); jean = mat('legs', legs, .9, 0, .4, 400, .2)
    hem = .52 if long else .86
    parts.append(blob([[((0, 0, 1.36), E(.15, .095, .09)), ((0, .005, 1.2), E(.175, .12, .1)), ((0, 0, .98), E(.165, .12, .1)), ((0, -.005, hem), E(.215 if long else .175, .175 if long else .14, .06))],
        [((-.17, 0, 1.385), .062), ((.17, 0, 1.385), .062)], [((0, 0, 1.42), E(.09, .08, .05)), ((0, .0, 1.49), E(.068, .068, .03))]], cloth))
    if pose == 'rail': arms = [[((sx * .2, 0, 1.37), .062), ((sx * .27, .06, 1.12), .056), ((sx * .2, .30, 1.10), .044)] for sx in (-1, 1)]; hands = [(sx * .19, .345, 1.115) for sx in (-1, 1)]
    elif pose == 'phone': arms = [[((sx * .2, 0, 1.37), .062), ((sx * .25, .17, 1.24), .055), ((sx * .085, .33, 1.52), .042)] for sx in (-1, 1)]; hands = [(sx * .07, .35, 1.585) for sx in (-1, 1)]
    else: arms = [[((sx * .2, 0, 1.37), .064), ((sx * .28, -.05, 1.1), .058), ((sx * .2, .08, .93), .05)] for sx in (-1, 1)]; hands = []
    parts.append(blob(arms, cloth, .014, .018))
    parts.append(blob([[((sx * .08, 0, .92), E(.076, .09, .09)), ((sx * .09, .01, .5), .064), ((sx * (.1 + .02 * (sx > 0)), -.01, .1), E(.055, .06, .05))] for sx in (-1, 1)], jean, .015, .02))
    parts.append(blob([[((sx * .1, -.05, .055), E(.045, .05, .05)), ((sx * .115, .12, .035), E(.045, .06, .032))] for sx in (-1, 1)], shoe, .012, 0))
    parts.append(blob([[((0, .01, 1.46), .05), ((0, .015, 1.56), .05)], [((0, .02, 1.63), E(.072, .088, .1)), ((0, .02, 1.60), E(.068, .085, .09))], [((-.076, .01, 1.615), E(.012, .02, .03)), ((.076, .01, 1.615), E(.012, .02, .03))]], skin, .011, 0, 4))
    if hands: parts.append(blob([[(p, E(.03, .035, .035)), (p, .034)] for p in hands], skin, .01, 0, 3))
    hc = [[((0, -.005, 1.655), E(.086, .098, .092)), ((0, -.02, 1.63), E(.084, .088, .085))]]
    if hair == 1: hc += [[((0, -.045, 1.6), E(.085, .06, .08)), ((0, -.075, 1.4), E(.095, .04, .06)), ((0, -.09, 1.27), E(.07, .025, .05))]]
    if hair == 2: hc += [[((0, -.1, 1.69), .045), ((0, -.14, 1.6), .035), ((0, -.13, 1.45), .018)]]
    parts.append(blob(hc, hairm[hair % 2], .009, .016, 3))
    if hat: parts.append(blob([[((0, 0, 1.70), E(.095, .106, .075)), ((0, 0, 1.67), E(.098, .108, .05))], [((0, -.01, 1.8), .035), ((0, -.01, 1.8), .036)]], mat('hat', hat, .95, 0, 1, 200), .01, .012, 3))
    if pose == 'phone':
        parts.append(boxes([((0, .372, 1.6), (.155, .009, .075))], iron, .003)); parts.append(boxes([((0, .366, 1.6), (.147, .001, .068))], screen, 0))
    c, n = math.cos(turn), math.sin(turn)
    for o in parts: o.scale = (s, s, s); o.rotation_euler = (0, 0, turn); o.location = (x, y, 0)
Y = RY - .36
person(-2.55, Y, .12, 1.76, (.035, .045, .075), pose='rail'); person(-1.98, Y + .02, -.2, 1.63, (.33, .27, .21), (.02, .02, .025), 'rail', True, 1)
person(2.5, Y - .25, -.1, 1.70, (.16, .03, .035), pose='phone', hair=2); person(3.55, Y, .15, 1.8, (.06, .065, .06), pose='stand', hat=(.10, .11, .13))
person(3.12, Y - .02, .05, 1.14, (.42, .27, .06), pose='rail', hair=0, hat=(.35, .05, .05))
person(-6.4, Y, 0, 1.72, (.12, .12, .13), pose='phone'); person(-7.2, Y, .2, 1.62, (.25, .1, .12), pose='rail', hair=1); person(6.7, Y, -.1, 1.74, (.03, .03, .035), pose='rail'); person(7.3, Y - .1, .3, 1.6, (.30, .30, .32), pose='stand', long=True, hair=1)
for x in (-10.5, -12.2, -12.8, -15.5, 9.5, 11.2, 11.8, 14, 17.5, -19): person(x, Y - R.uniform(0, .5), R.uniform(-.4, .4), R.uniform(1.58, 1.82), R.uniform(.02, .25) * R.uniform(.7, 1.2, 3), pose=['rail', 'phone', 'stand'][R.integers(3)], hair=int(R.integers(3)), long=bool(R.random() < .3))

# ---------- 渲染 ----------
cam = bpy.data.cameras.new('c'); co = bpy.data.objects.new('c', cam); col.objects.link(co); sc.camera = co; co.location = (0, 0, 1.6); co.rotation_euler = (math.pi / 2, 0, 0); cam.type = 'PANO'; cam.clip_start = .05
cam.panorama_type = 'EQUIRECTANGULAR'; cam.longitude_min, cam.longitude_max = rad(-75), rad(75); cam.latitude_min, cam.latitude_max = rad(-60), rad(60)
sc.render.engine = 'CYCLES'; cy = sc.cycles; cy.device = 'CPU'; cy.samples = SPP; cy.use_denoising = True; cy.denoiser = 'OPENIMAGEDENOISE'; cy.max_bounces = 4; cy.sample_clamp_indirect = 4; cy.use_adaptive_sampling = True; cy.adaptive_threshold = .03
sc.render.resolution_x = 3072; sc.render.resolution_y = 2458; sc.render.resolution_percentage = int(100 * SCALE); sc.render.film_transparent = True; sc.render.use_persistent_data = True
sc.render.image_settings.file_format = 'PNG'; sc.render.image_settings.color_mode = 'RGBA'; vs = sc.view_settings; vs.view_transform = 'AgX'; vs.look = 'AgX - Medium High Contrast'; vs.exposure = .75
def shot(n): sc.render.filepath = os.path.join(OUT, n); bpy.ops.render.render(write_still=True); print('done', n, flush=True)
shot('near.png')
bg.inputs[1].default_value = 0; vs.view_transform = 'Standard'; vs.look = 'None'; vs.exposure = 0; cy.samples = max(12, SPP // 2); sc.render.resolution_percentage = int(50 * SCALE)
for l in lamps: l.hide_render = True
for e in emitters: e.inputs['Emission Strength'].default_value = 0
for i, x in enumerate((-193, 0, 193)):
    l = bpy.data.lights.new('f', 'POINT'); l.energy = 3.2e6; l.shadow_soft_size = 25; o = bpy.data.objects.new('f', l); o.location = (x, 210 if x == 0 else 170, 146); col.objects.link(o); shot(f'nlit{i}.png'); bpy.data.objects.remove(o)
# 积水遮罩: 网页里用它把实时的烟花倒影画进水洼
black = bpy.data.materials.new('k'); black.use_nodes = True; black.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0, 0, 0, 1); black.node_tree.nodes['Principled BSDF'].inputs['Specular IOR Level'].default_value = 0
for o in col.objects:
    if o.type == 'MESH' and o.data.materials[0] != pave: o.data.materials[0] = black
e = N.new('ShaderNodeEmission'); L.new(pud_out, e.inputs['Strength']); L.new(e.outputs[0], N['Material Output'].inputs['Surface']); vs.view_transform = 'Raw'; cy.samples = 8; shot('wet.png')
