"""双子塔视频的前景: 天台无边泳池边的人、栏杆、棕榈、地灯 (线性 EXR, 透明底)。
用法: python film_roof.py <输出目录> [缩放] [采样数]    镜头与 film_pool.py 里的照片对齐"""
import bpy, sys, math, os
import numpy as np
OUT = sys.argv[1]; SCALE = float(sys.argv[2]) if len(sys.argv) > 2 else 1; SPP = int(sys.argv[3]) if len(sys.argv) > 3 else 96
R = np.random.default_rng(5); rad = math.radians
bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene; col = sc.collection
w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True; bg = w.node_tree.nodes['Background']; bg.inputs[0].default_value = (.10, .17, .34, 1); bg.inputs[1].default_value = .10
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

lamps = []
def L_(p, e, c, s=.1):
    l = bpy.data.lights.new('l', 'POINT'); l.energy = e; l.color = c; l.shadow_soft_size = s; o = bpy.data.objects.new('l', l); o.location = p; col.objects.link(o); lamps.append(o)

# ---------- 人体、头发 ----------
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
def strands(P, rad_, m):
    """P: (n, k, 3)"""
    n, k = P.shape[:2]; h = bpy.data.hair_curves.new('h'); h.add_curves([k] * n); h.points.foreach_set('position', P.astype('f').ravel())
    a = h.attributes.get('radius') or h.attributes.new('radius', 'FLOAT', 'POINT'); a.data.foreach_set('value', np.tile(np.linspace(rad_, rad_ * .35, k), n).astype('f')); h.materials.append(m)
    o = bpy.data.objects.new('hair', h); col.objects.link(o); return o
def hair_on(style, c):
    m = bpy.data.materials.new('strand'); m.use_nodes = True; N = m.node_tree.nodes; N.clear(); b = N.new('ShaderNodeBsdfHairPrincipled'); b.parametrization = 'MELANIN'; b.inputs['Melanin'].default_value = 1 - c[0] * 3; b.inputs['Melanin Redness'].default_value = .5; b.inputs['Roughness'].default_value = .32
    m.node_tree.links.new(b.outputs[0], N.new('ShaderNodeOutputMaterial').inputs[0])
    n = 9000; C = np.array([0, .005, 1.635]); A = np.array([.083, .1, .102])
    d = R.normal(0, 1, (n, 3)); d /= np.linalg.norm(d, axis=1)[:, None]; keep = (d[:, 2] > -.15 - .75 * (d[:, 1] < .15)) & ~((d[:, 1] > .5) & (d[:, 2] < .45)); d = d[keep]; n = len(d)
    k = 16 if style else 7; L = (R.uniform(.26, .40, n) if style == 1 else R.uniform(.035, .06, n)) ; P = [C + d * A]; v = d * .5 + np.array([0, -.35, -.25]) + R.normal(0, .18, (n, 3)); clump = R.normal(0, .12, (90, 3))[R.integers(0, 90, n)]
    for i in range(k - 1):
        v = v * .72 + np.array([0, -.02, -.55 if style else -.12]) + clump * .25 + R.normal(0, .05, (n, 3)); v /= np.linalg.norm(v, axis=1)[:, None]; q = P[-1] + v * (L / (k - 1))[:, None]
        e = (q - C) / (A * 1.05); l = np.linalg.norm(e, axis=1); push = l < 1; q[push] = C + (e[push] / l[push][:, None]) * A * 1.05  # 贴着头皮
        back = (q[:, 2] < 1.5) & (np.abs(q[:, 0]) < .2) & (q[:, 1] > -.1); q[back, 1] = -.1 - R.uniform(0, .03, back.sum()); P.append(q)
    return strands(np.stack(P, 1), .00016, m)
screens = []
def viewer(x, y, turn, h, coat, style, phone=None, puffer=True, hat=None, haircol=(.03, .018, .012), tilt=0):
    s = h / 1.72; parts = []; cloth = mat('jacket', coat, .42 if puffer else .9, 0, .35, 220, .2)
    zs = np.linspace(.8, 1.4, 60); body = []
    for z in zs:
        q = .5 + .5 * abs(math.sin((z - .8) / .078 * math.pi)) if puffer else 1; t_ = (z - .8) / .6
        body.append(((0, 0, z), ((.178 - .012 * t_ ** 3) * (.9 + .1 * q), (.122 - .02 * t_ ** 2) * (.86 + .14 * q), .03)))
    parts.append(blob([body, [((-.165, 0, 1.385), .07), ((.165, 0, 1.385), .07)]], cloth, .009, .016, 3))
    collar = [((math.cos(a) * .085, math.sin(a) * .08 - .005, 1.475), (.032, .032, .045)) for a in np.linspace(0, 2 * math.pi, 22)]
    parts.append(blob([collar], cloth, .008, .008, 3))
    for sx in (-1, 1):
        up = phone and (phone == 'both' or (phone == 'right') == (sx > 0))
        J = [(sx * .2, 0, 1.385), (sx * .27, .2, 1.36), (sx * .075, .33, 1.70)] if up else [(sx * .21, 0, 1.38), (sx * .3, -.03, 1.08), (sx * .22, .13, .9)]
        ch = []
        for a, b_, r0, r1 in ((J[0], J[1], .060, .050), (J[1], J[2], .050, .037)):
            a, b_ = np.array(a), np.array(b_); K = 26
            for i in range(K): u = i / (K - 1); ch.append((a + (b_ - a) * u, (r0 + (r1 - r0) * u) * ((.88 + .12 * abs(math.sin(u * math.pi * 3.5))) if puffer else 1)))
        parts.append(blob([ch], cloth, .009, .012, 3))
        if up:
            w_ = np.array(J[2]); parts.append(blob([[(w_, .034), (w_ + [-sx * .008, .02, .06], (.036, .02, .045))]] + [[(w_ + [-sx * .01, .035, .055 + i * .021], .0105), (w_ + [-sx * .05, .05, .06 + i * .021], .0095)] for i in range(4)] + [[(w_ + [-sx * .02, .0, .07], .012), (w_ + [-sx * .045, .012, .12], .010)]], skin, .005, 0, 2))
    parts.append(blob([[((0, 0, 1.42), .056), ((0, .01, 1.56), .054)], [((0, .015, 1.64), (.074, .092, .104)), ((0, .025, 1.60), (.066, .082, .09))], [((-.077, .005, 1.62), (.008, .018, .031)), ((-.083, -.004, 1.628), (.005, .017, .026))], [((.077, .005, 1.62), (.008, .018, .031)), ((.083, -.004, 1.628), (.005, .017, .026))]], skin, .006, 0, 3))
    parts.append(blob([[((0, -.006, 1.668), (.080, .098, .082)), ((0, -.022, 1.62), (.079, .082, .07))]], hairm[0], .007, .008, 3)); parts.append(hair_on(style, haircol))
    if hat:
        parts.append(blob([[((0, 0, 1.70), (.093, .108, .072)), ((0, 0, 1.665), (.096, .111, .05))]], mat('knit', hat, .98, 0, 1, 240, .3), .007, .006, 2))
        d = R.normal(0, 1, (4200, 3)); d /= np.linalg.norm(d, axis=1)[:, None]; c0 = np.array([0, -.01, 1.80]); parts.append(strands(np.stack([c0 + d * .008, c0 + d * .025, c0 + (d + R.normal(0, .2, d.shape)) * .046], 1), .0003, mat('pom', hat, .95)))
    if phone:
        c0 = np.array([0, .378, 1.785]); parts.append(boxes([((0, .384, 1.785), (.078, .008, .162))], iron, .004)); q = boxes([((0, .3795, 1.785), (.072, .0006, .155))], screen, 0); parts.append(q); screens.append((q, x, y, turn, s))
    for o in parts: o.scale = (s,) * 3; o.rotation_euler = (0, tilt, turn); o.location = (x, y, 0)

# ---------- 天台 (x 右, y 前; 眼睛在原点上方 1.62 米) ----------
WATER, EDGE, XL, XR = -.12, 8.9, -2.2, 4.6
deck = mat('deck', (.16, .125, .095), .38, 0, .3, 40, .35)
for x0, x1 in ((-14, XL), (XR, 14)):
    n_ = int((x1 - x0) / .14); boxes([((x0 + (i + .5) * .14, EDGE / 2, -.02), (.134, EDGE, .04)) for i in range(n_)], deck, .003)
for x in (XL, XR): boxes([((x + (.14 if x < 0 else -.14) * -1, EDGE / 2, .0), (.30, EDGE, .06))], granite, .008)
boxes([((0, EDGE + .02, WATER - .01), (XR - XL, .10, .025))], granite, .004)                       # 无边池沿
for x0, x1 in ((-14, XL), (XR, 14)):                                                              # 玻璃栏板 + 扶手
    tubes([([(x0, EDGE, 1.08), (x1, EDGE, 1.08)], [.022] * 2)], steel, 12); boxes([((x0 + (x1 - x0) * (i + .5) / 5, EDGE, .03), ((x1 - x0) / 5 - .03, .05, .07)) for i in range(5)], steel)
tubes([([(XL, EDGE, 0), (XL, EDGE, 1.08)], [.02] * 2), ([(XR, EDGE, 0), (XR, EDGE, 1.08)], [.02] * 2)], steel, 12)
warm = emit('lantern', (1, .52, .20), 3.2)
for x, y, h in ((-2.75, 4.7, .34), (-2.62, 8.45, .22), (5.05, 7.2, .34), (5.0, 8.5, .22)):
    boxes([((x, y, .04 + h / 2), (h * .55, h * .55, h * .9))], warm, .01); b_ = h * .31
    boxes([((x + a * b_, y + c * b_, .04 + h / 2), (.016, .016, h)) for a in (-1, 1) for c in (-1, 1)] + [((x, y, .04 + h), (h * .68, h * .68, .02)), ((x, y, .04), (h * .68, h * .68, .02))], iron, .002); L_((x, y, .1 + h * 1.1), 9 * h / .3, (1, .55, .25), .12)
# 棕榈: 盆 + 弯曲的叶轴 + 两排小叶
palm = mat('palm', (.03, .07, .018), .42); pot = mat('pot', (.10, .095, .09), .7, 0, .3, 60, .2)
def palmtree(px, py, h, seed, s=1):
    q = np.random.default_rng(seed); boxes([((px, py, .3), (.62, .62, .6))], pot, .02); z = np.linspace(.5, h, 12); tubes([(np.stack([px + .10 * np.sin(z * 1.1), 0 * z + py, z], 1), np.linspace(.075, .045, 12) * (1 + .12 * (np.arange(12) % 2)))], bark, 12)
    V, F = [], []; ribs = []; top = np.array([px + .10 * math.sin(h * 1.1), py, h])
    for i in range(17):
        a = i * 2.4 + q.uniform(-.2, .2); el = q.uniform(.1, 1.25); L = s * q.uniform(1.0, 1.45); d = np.array([math.cos(a) * math.cos(el), math.sin(a) * math.cos(el), math.sin(el)]); p = top.copy(); P = [p]
        for k in range(16): d = d + [0, 0, -.115]; d /= np.linalg.norm(d); p = p + d * L / 16; P.append(p)
        ribs.append((P, np.linspace(.011, .003, 17))); side = np.cross(d * [1, 1, 0] + 1e-6, [0, 0, 1.]); side /= np.linalg.norm(side)
        for k in np.linspace(2, 15.9, 46):
            j = int(k); b_ = P[j] + (P[j + 1] - P[j]) * (k - j); ax = P[j + 1] - P[j]; ax /= np.linalg.norm(ax); l = s * .40 * math.sin(math.pi * (.12 + .84 * k / 16)) ** .7
            for sg in (-1, 1):
                dr = side * sg * .85 + ax * .55 + np.array([0, 0, -.32 + q.normal(0, .12)]); dr /= np.linalg.norm(dr); tip = b_ + dr * l + [0, 0, -.25 * l]; mid = b_ + dr * l * .5; wd = ax * .013 * s; o = len(V); V += [b_ - wd * .4, b_ + wd * .4, mid + wd, tip, mid - wd]; F.append([o, o + 1, o + 2, o + 3, o + 4])
    me = bpy.data.meshes.new('fr'); me.from_pydata([list(v) for v in V], [], F); ob(me, palm); tubes(ribs, palm, 6)
palmtree(5.55, 8.0, 2.35, 4); palmtree(6.75, 7.1, 1.75, 9, .9); palmtree(-6.0, 7.9, 2.1, 12)

# ---------- 人 ----------
def legs_of(x, y, turn, h, c, skirt=None):
    s = h / 1.72; ps = []; m = mat('trouser', c, .85, 0, .3, 300, .2); E = lambda *a: a
    if skirt:
        ps.append(blob([[((0, 0, z), (.17 + .11 * (1.02 - z) / .5, .125 + .09 * (1.02 - z) / .5, .03)) for z in np.linspace(1.02, .52, 40)]], mat('skirt', skirt, .8, 0, .2, 90, .15), .011, .03, 4)); m = skin
    ps.append(blob([[((sx * .085, 0, .9), (.078, .09, .09) if not skirt else (.06, .065, .07)), ((sx * .088, .012, .5), .058 if not skirt else .046), ((sx * .085, -.01, .32), .052 if not skirt else .046), ((sx * .09, -.012, .09), .048 if not skirt else .028)] for sx in (-1, 1)], m, .010, .012 if not skirt else 0, 4))
    ps.append(blob([[((sx * .09, -.04, .045), (.036, .042, .04)), ((sx * .1, .12, .028), (.04, .055, .024))] for sx in (-1, 1)], mat('shoe', (.03, .03, .03), .5), .009, 0, 3))
    for o in ps: o.scale = (s,) * 3; o.rotation_euler = (0, 0, turn); o.location = (x, y, 0)
viewer(-3.42, 8.35, -.10, 1.76, (.30, .32, .34), 0, None, False, haircol=(.012, .009, .008), tilt=.02); legs_of(-3.42, 8.35, -.10, 1.76, (.035, .04, .06))
viewer(-2.98, 8.40, .12, 1.63, (.42, .10, .09), 1, None, False, haircol=(.035, .018, .012), tilt=-.05); legs_of(-2.98, 8.40, .12, 1.63, (0, 0, 0), (.42, .10, .09))
viewer(-4.75, 8.3, .05, 1.70, (.05, .07, .10), 0, 'right', False); legs_of(-4.75, 8.3, .05, 1.70, (.20, .17, .13))

# ---------- 镜头 ----------
cam = bpy.data.cameras.new('c'); co = bpy.data.objects.new('c', cam); col.objects.link(co); sc.camera = co; co.location = (0, 0, 1.62); co.rotation_euler = (rad(90), 0, 0); cam.clip_start = .05
cam.sensor_width = 36; cam.sensor_fit = 'HORIZONTAL'; cam.lens = 625 / 960 * 36; cam.shift_y = (228 + 116 - 656 / 2) / 960
sc.render.resolution_x, sc.render.resolution_y = 2112, 1443; sc.render.resolution_percentage = int(100 * SCALE); sc.render.film_transparent = True; sc.render.use_persistent_data = True
sc.render.engine = 'CYCLES'; cy = sc.cycles; cy.device = 'CPU'; cy.samples = SPP; cy.use_denoising = True; cy.denoiser = 'OPENIMAGEDENOISE'; cy.max_bounces = 5; cy.sample_clamp_indirect = 6; cy.use_adaptive_sampling = True; cy.adaptive_threshold = .02
sc.render.image_settings.file_format = 'OPEN_EXR'; sc.render.image_settings.color_depth = '16'; sc.render.image_settings.color_mode = 'RGBA'
def area(loc, tgt, size, e, c):
    from mathutils import Vector
    l = bpy.data.lights.new('a', 'AREA'); l.size = size; l.energy = e; l.color = c; o = bpy.data.objects.new('a', l); o.location = loc; o.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler(); col.objects.link(o); lamps.append(o)
area((2, 40, -6), (0, 6, 1), 40, 5200, (1, .74, .48)); area((1.2, 6, -.5), (-3, 8.4, 1), 3.5, 26, (.12, .75, .85))   # 城市灯火、泳池水光
def shot(n): sc.render.filepath = os.path.join(OUT, n); bpy.ops.render.render(write_still=True); print('done', n, flush=True)
shot('roof.exr')
bg.inputs[1].default_value = 0
for l in lamps: l.hide_render = True
for e in emitters: e.inputs['Emission Strength'].default_value = 0
for i, x in enumerate((-230, 230)):
    l = bpy.data.lights.new('f', 'POINT'); l.energy = 3e7; l.shadow_soft_size = 60; o = bpy.data.objects.new('f', l); o.location = (x, 560, 210); col.objects.link(o); shot(f'rlit{i}.exr'); bpy.data.objects.remove(o)
