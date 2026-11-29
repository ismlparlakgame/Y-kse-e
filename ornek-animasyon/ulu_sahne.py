"""Ulu Efsaneler - örnek sahne: Ulu kamp ateşinin yanında uyanıyor.

Çalıştırma (bpy modülüyle):
    python ulu_sahne.py --out kareler/ --frames 1-240 --res 1280x720 --samples 32
Blender ile:
    blender -b -P ulu_sahne.py -- --out kareler/
"""
import bpy, math, random, sys, argparse
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
ap = argparse.ArgumentParser()
ap.add_argument("--out", default="kareler/")
ap.add_argument("--frames", default="1-240")
ap.add_argument("--res", default="1280x720")
ap.add_argument("--samples", type=int, default=32)
ap.add_argument("--still", type=int, default=0)
args = ap.parse_args(argv)

FPS = 24
F0, F1 = [int(x) for x in args.frames.split("-")]
random.seed(7)

bpy.ops.wm.read_factory_settings(use_empty=True)
scn = bpy.context.scene
scn.render.fps = FPS
scn.frame_start, scn.frame_end = F0, F1


# ---------- yardımcılar ----------
def mat(name, color, rough=0.6, emit=None, estr=0.0, sss=0.0, sheen=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    if sss:
        p.inputs["Subsurface Weight"].default_value = sss
    if sheen:
        p.inputs["Sheen Weight"].default_value = sheen
    if emit:
        p.inputs["Emission Color"].default_value = (*emit, 1)
        p.inputs["Emission Strength"].default_value = estr
    return m


def shade_smooth(o):
    for poly in o.data.polygons:
        poly.use_smooth = True


def sphere(name, loc, scale, m, parent=None, seg=48):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=seg // 2, location=loc)
    o = bpy.context.object
    o.name = name
    o.scale = scale
    o.data.materials.append(m)
    shade_smooth(o)
    if parent:
        o.parent = parent
        o.matrix_parent_inverse = parent.matrix_world.inverted()
    return o


def cone(name, loc, r1, r2, depth, m, rot=(0, 0, 0), parent=None, verts=32):
    bpy.ops.mesh.primitive_cone_add(vertices=verts, radius1=r1, radius2=r2, depth=depth, location=loc, rotation=rot)
    o = bpy.context.object
    o.name = name
    o.data.materials.append(m)
    shade_smooth(o)
    if parent:
        o.parent = parent
        o.matrix_parent_inverse = parent.matrix_world.inverted()
    return o


def cyl(name, loc, r, depth, m, rot=(0, 0, 0), verts=32):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=depth, location=loc, rotation=rot)
    o = bpy.context.object
    o.name = name
    o.data.materials.append(m)
    shade_smooth(o)
    return o


def key(o, path, frame, value):
    setattr(o, path, value) if not isinstance(value, tuple) else setattr(o, path, value)
    o.keyframe_insert(path, frame=frame)


def ease(t):
    return t * t * (3 - 2 * t)


# ---------- malzemeler ----------
M = {
    "feather": mat("feather", (0.16, 0.085, 0.04), 0.75, sheen=0.6),
    "feather_tip": mat("feather_tip", (0.55, 0.36, 0.12), 0.6, sheen=0.5),
    "face": mat("face", (0.62, 0.46, 0.28), 0.7, sheen=0.4),
    "belly": mat("belly", (0.5, 0.36, 0.2), 0.75, sheen=0.5),
    "eye": mat("eye", (1.0, 0.55, 0.05), 0.15, emit=(1.0, 0.45, 0.02), estr=0.6),
    "pupil": mat("pupil", (0.01, 0.01, 0.01), 0.1),
    "shine": mat("shine", (1, 1, 1), 0.0, emit=(1, 1, 1), estr=4.0),
    "beak": mat("beak", (0.35, 0.3, 0.22), 0.4),
    "turq": mat("turq", (0.05, 0.55, 0.55), 0.25),
    "gold": mat("gold", (0.9, 0.65, 0.2), 0.3),
    "bark": mat("bark", (0.12, 0.07, 0.04), 0.9),
    "ground": mat("ground", (0.03, 0.06, 0.06), 0.95),
    "log": mat("log", (0.09, 0.05, 0.03), 0.9, emit=(1.0, 0.25, 0.02), estr=0.4),
    "stone": mat("stone", (0.12, 0.12, 0.13), 0.9),
    "flame_o": mat("flame_o", (1, 0.3, 0.02), 0.5, emit=(1.0, 0.25, 0.02), estr=5.0),
    "flame_i": mat("flame_i", (1, 0.8, 0.3), 0.5, emit=(1.0, 0.65, 0.2), estr=8.0),
    "spark": mat("spark", (1, 0.6, 0.1), 0.5, emit=(1.0, 0.4, 0.05), estr=10.0),
    "felt": mat("felt", (0.55, 0.5, 0.42), 0.95, sheen=0.4),
    "yurt_roof": mat("yurt_roof", (0.35, 0.2, 0.12), 0.9),
    "door": mat("door", (1, 0.5, 0.15), 0.5, emit=(1.0, 0.5, 0.15), estr=6.0),
    "mount": mat("mount", (0.03, 0.08, 0.11), 0.95),
}

# ---------- dünya (yıldızlı gece göğü) ----------
world = bpy.data.worlds.new("gece")
scn.world = world
world.use_nodes = True
nt = world.node_tree
nt.nodes.clear()
out = nt.nodes.new("ShaderNodeOutputWorld")
bg = nt.nodes.new("ShaderNodeBackground")
mix = nt.nodes.new("ShaderNodeMix")
mix.data_type = "RGBA"
tc = nt.nodes.new("ShaderNodeTexCoord")
vor = nt.nodes.new("ShaderNodeTexVoronoi")
vor.inputs["Scale"].default_value = 420
ramp = nt.nodes.new("ShaderNodeValToRGB")
ramp.color_ramp.elements[0].position = 0.0
ramp.color_ramp.elements[0].color = (1, 1, 1, 1)
ramp.color_ramp.elements[1].position = 0.07
ramp.color_ramp.elements[1].color = (0, 0, 0, 1)
grad_sep = nt.nodes.new("ShaderNodeSeparateXYZ")
grad = nt.nodes.new("ShaderNodeValToRGB")
grad.color_ramp.elements[0].position = 0.0
grad.color_ramp.elements[0].color = (0.02, 0.09, 0.12, 1)
grad.color_ramp.elements[1].position = 0.6
grad.color_ramp.elements[1].color = (0.003, 0.01, 0.025, 1)
starcol = nt.nodes.new("ShaderNodeMix")
starcol.data_type = "RGBA"
starcol.blend_type = "ADD"
starcol.inputs["Factor"].default_value = 1.0
starmul = nt.nodes.new("ShaderNodeMath")
starmul.operation = "MULTIPLY"
starmul.inputs[1].default_value = 3.0
l = nt.links
l.new(tc.outputs["Generated"], vor.inputs["Vector"])
l.new(vor.outputs["Distance"], ramp.inputs["Fac"])
l.new(tc.outputs["Generated"], grad_sep.inputs["Vector"])
l.new(grad_sep.outputs["Z"], grad.inputs["Fac"])
l.new(ramp.outputs["Color"], starmul.inputs[0])
l.new(grad.outputs["Color"], starcol.inputs["A"])
l.new(starmul.outputs["Value"], starcol.inputs["B"])
l.new(starcol.outputs["Result"], bg.inputs["Color"])
bg.inputs["Strength"].default_value = 1.0
l.new(bg.outputs["Background"], out.inputs["Surface"])

# ---------- zemin, dağlar, yurt ----------
bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, 0))
g = bpy.context.object
g.data.materials.append(M["ground"])

for i in range(9):
    x = -90 + i * 22 + random.uniform(-5, 5)
    h = random.uniform(5, 11)
    cone(f"dag{i}", (x, 120 + random.uniform(-5, 10), h / 2 - 0.5), random.uniform(18, 26), 0, h, M["mount"], verts=7)

# yurt (uzakta)
yx, yy = 9.5, 30
cyl("yurt_govde", (yx, yy, 1.1), 2.4, 2.2, M["felt"], verts=48)
cone("yurt_cati", (yx, yy, 2.9), 2.6, 0.35, 1.4, M["yurt_roof"], verts=48)
bpy.ops.mesh.primitive_plane_add(size=1, location=(yx - 0.25, yy - 2.39, 0.75), rotation=(math.pi / 2, 0, 0))
door = bpy.context.object
door.scale = (0.8, 1.4, 1)
door.data.materials.append(M["door"])

# ---------- dal ----------
dal = cyl("dal", (0.2, 0, 1.0), 0.16, 4.2, M["bark"], rot=(0, math.pi / 2 + 0.08, 0.15))
cyl("dal_ayak", (-1.6, 0.25, 0.5), 0.2, 1.1, M["bark"], rot=(0.0, -0.25, 0))
cone("dal_uc", (2.4, -0.3, 1.18), 0.12, 0.02, 0.9, M["bark"], rot=(0, math.pi / 2 + 0.2, 0.15))

# ---------- ULU (baykuş) ----------
bpy.ops.object.empty_add(location=(0, 0, 1.12))
root = bpy.context.object
root.name = "ulu_root"

body = sphere("govde", (0, 0, 1.62), (0.42, 0.38, 0.5), M["feather"], root)
sphere("gogus", (0, -0.2, 1.55), (0.32, 0.22, 0.4), M["belly"], root)
for i in range(7):  # göğüs benekleri
    a = -0.5 + i * 0.17
    sphere(f"benek{i}", (a * 0.5, -0.4, 1.42 + (i % 3) * 0.12), (0.035, 0.015, 0.025), M["feather"], root, 16)
for s in (-1, 1):
    w = sphere(f"kanat{s}", (s * 0.38, 0.02, 1.6), (0.13, 0.3, 0.42), M["feather"], root)
    w.rotation_euler = (0.15, s * 0.12, 0)
    sphere(f"kanat_uc{s}", (s * 0.4, 0.05, 1.28), (0.1, 0.22, 0.18), M["feather_tip"], root)
    for t in range(3):
        sphere(f"tirnak{s}{t}", (s * 0.12 + (t - 1) * 0.05, -0.12, 1.16), (0.03, 0.06, 0.03), M["beak"], root, 16)

# kafa grubu
bpy.ops.object.empty_add(location=(0, 0, 2.1))
head = bpy.context.object
head.name = "kafa_pivot"
head.parent = root
head.matrix_parent_inverse = root.matrix_world.inverted()

sphere("kafa", (0, 0, 2.32), (0.44, 0.4, 0.38), M["feather"], head)
for s in (-1, 1):
    sphere(f"yuz_disk{s}", (s * 0.17, -0.27, 2.32), (0.2, 0.08, 0.2), M["face"], head)
    cone(f"kulak{s}", (s * 0.27, 0.02, 2.72), 0.1, 0.0, 0.32, M["feather"], rot=(0, s * -0.45, 0), parent=head)
    cone(f"kulak_uc{s}", (s * 0.31, 0.02, 2.82), 0.05, 0.0, 0.14, M["feather_tip"], rot=(0, s * -0.45, 0), parent=head)
    sphere(f"goz{s}", (s * 0.17, -0.33, 2.34), (0.12, 0.06, 0.12), M["eye"], head)
    sphere(f"bebek{s}", (s * 0.17, -0.385, 2.34), (0.06, 0.02, 0.065), M["pupil"], head)
    sphere(f"parilti{s}", (s * 0.17 + 0.03, -0.4, 2.38), (0.018, 0.008, 0.018), M["shine"], head, 16)
    sphere(f"kas{s}", (s * 0.17, -0.31, 2.47), (0.16, 0.05, 0.035), M["feather_tip"], head)

# göz kapakları: animasyonda Z ölçeği ile açılıp kapanır
lids = []
for s in (-1, 1):
    lid = sphere(f"kapak{s}", (s * 0.17, -0.335, 2.34), (0.13, 0.07, 0.13), M["face"], head)
    lids.append(lid)

cone("gaga", (0, -0.4, 2.22), 0.06, 0.0, 0.16, M["beak"], rot=(math.radians(110), 0, 0), parent=head)

# kolye: turkuaz boncuklar + kurt tılsımı (altın)
for i in range(13):
    a = math.radians(200 + i * (140 / 12))
    x, y = 0.3 * math.cos(a), 0.27 * math.sin(a)
    z = 2.0 - 0.09 * math.sin(math.radians(i * 15))
    sphere(f"boncuk{i}", (x, y - 0.03, z), (0.035, 0.035, 0.035), M["turq"], root, 16)
sphere("tilsim", (0, -0.33, 1.86), (0.06, 0.03, 0.075), M["gold"], root, 24)
cone("tilsim_kulak", (0, -0.33, 1.94), 0.04, 0.0, 0.05, M["gold"], parent=root, verts=3)

root.rotation_euler = (0, 0, math.radians(-12))

# ---------- kamp ateşi ----------
fx, fy = -2.1, -0.4
for i in range(10):
    a = i / 10 * 2 * math.pi
    sphere(f"tas{i}", (fx + 0.6 * math.cos(a), fy + 0.6 * math.sin(a), 0.08), (0.16, 0.13, 0.1), M["stone"], None, 16)
for i in range(4):
    a = i / 4 * math.pi
    cyl(f"odun{i}", (fx, fy, 0.18), 0.07, 0.9, M["log"], rot=(math.pi / 2 - 0.3, 0, a))
flames = []
for i, (dx, dy, h, m) in enumerate([(0, 0, 1.0, "flame_o"), (0.12, 0.05, 0.75, "flame_o"), (-0.12, -0.04, 0.7, "flame_o"),
                                    (0, 0, 0.6, "flame_i"), (0.05, -0.08, 0.45, "flame_i")]):
    f = cone(f"alev{i}", (fx + dx, fy + dy, 0.25 + h / 2), 0.2 if m == "flame_o" else 0.11, 0.0, h, M[m])
    flames.append((f, h))

fire_light = bpy.data.lights.new("ates_isik", "POINT")
fire_light.color = (1.0, 0.45, 0.12)
fire_light.shadow_soft_size = 0.4
fl = bpy.data.objects.new("ates_isik", fire_light)
fl.location = (fx, fy, 0.8)
scn.collection.objects.link(fl)

# ay ışığı ve kontur ışığı
moon = bpy.data.lights.new("ay", "SUN")
moon.energy = 0.6
moon.color = (0.5, 0.7, 1.0)
mo = bpy.data.objects.new("ay", moon)
mo.rotation_euler = (math.radians(55), 0, math.radians(150))
scn.collection.objects.link(mo)

rim = bpy.data.lights.new("kontur", "AREA")
rim.energy = 120
rim.size = 3
rim.color = (0.4, 0.8, 0.85)
ro = bpy.data.objects.new("kontur", rim)
ro.location = (1.8, 3.0, 3.2)
ro.rotation_euler = (math.radians(-55), math.radians(25), 0)
scn.collection.objects.link(ro)

fill = bpy.data.lights.new("dolgu", "AREA")
fill.energy = 25
fill.size = 4
fill.color = (1.0, 0.75, 0.5)
fo = bpy.data.objects.new("dolgu", fill)
fo.location = (1.5, -4.5, 2.5)
fo.rotation_euler = (math.radians(70), 0, math.radians(20))
scn.collection.objects.link(fo)

# ---------- kıvılcımlar ----------
sparks = []
for i in range(28):
    s = sphere(f"kivilcim{i}", (fx, fy, 0.5), (0.018, 0.018, 0.018), M["spark"], None, 8)
    sparks.append((s, random.uniform(0, 1), random.uniform(0.6, 1.2), random.uniform(0, 6.28)))

# ---------- kamera ----------
cam_data = bpy.data.cameras.new("kamera")
cam_data.lens = 40
cam_data.dof.use_dof = True
cam_data.dof.aperture_fstop = 2.2
cam = bpy.data.objects.new("kamera", cam_data)
scn.collection.objects.link(cam)
scn.camera = cam
bpy.ops.object.empty_add(location=(-0.55, 0, 1.85))
target = bpy.context.object
target.name = "hedef"
c = cam.constraints.new("TRACK_TO")
c.target = target
c.track_axis = "TRACK_NEGATIVE_Z"
c.up_axis = "UP_Y"
cam_data.dof.focus_object = head

# ---------- animasyon ----------
total = F1 - F0 + 1
for f in range(F0, F1 + 1):
    t = (f - F0) / max(total - 1, 1)
    sec = (f - F0) / FPS

    # kamera: yavaş yaklaşma
    p0, p1 = Vector((-1.2, -6.8, 2.5)), Vector((-0.55, -3.9, 2.25))
    cam.location = p0.lerp(p1, ease(t))
    cam.keyframe_insert("location", frame=f)

    # gözler: 0-1.2 sn kapalı, 1.2-2.0 sn açılır, 6.5 sn'de göz kırpma
    if sec < 1.2:
        open_amt = 0.0
    elif sec < 2.0:
        open_amt = ease((sec - 1.2) / 0.8)
    else:
        open_amt = 1.0
    if 6.5 < sec < 6.8:
        open_amt = 0.15
    for lid in lids:
        lid.scale = (0.13, 0.07, 0.13 * (1 - open_amt) + 0.001)
        lid.location.z = 2.34 + 0.11 * open_amt
        lid.keyframe_insert("scale", frame=f)
        lid.keyframe_insert("location", frame=f)

    # kafa: uyanınca sağa eğilme (2.2-3.5 sn), sonra kameraya baş selamı (4.5-5.5 sn)
    tilt = 0.0
    if 2.2 < sec:
        tilt = math.radians(14) * ease(min((sec - 2.2) / 1.3, 1))
    if 3.8 < sec:
        tilt -= math.radians(14) * ease(min((sec - 3.8) / 0.7, 1))
    nod = 0.0
    if 4.5 < sec < 5.6:
        nod = math.radians(12) * math.sin(math.pi * (sec - 4.5) / 1.1)
    turn = math.radians(10) * ease(min(max((sec - 2.0) / 1.5, 0), 1))
    head.rotation_euler = (nod, tilt, turn)
    head.keyframe_insert("rotation_euler", frame=f)

    # nefes alma
    br = 1 + 0.015 * math.sin(sec * 2 * math.pi / 3.2)
    root.scale = (br, br, 1 + (br - 1) * 0.5)
    root.keyframe_insert("scale", frame=f)

    # ateş titremesi
    flick = 0.8 + 0.2 * math.sin(sec * 23) * math.sin(sec * 7.3) + random.uniform(-0.08, 0.08)
    fire_light.energy = 260 * flick
    fire_light.keyframe_insert("energy", frame=f)
    for i, (fo_, h) in enumerate(flames):
        k = 1 + 0.18 * math.sin(sec * (11 + i * 2.3) + i) + random.uniform(-0.05, 0.05)
        fo_.scale = (1 - (k - 1) * 0.5, 1 - (k - 1) * 0.5, k)
        fo_.rotation_euler = (0.08 * math.sin(sec * 5 + i), 0.08 * math.cos(sec * 4 + i), 0)
        fo_.keyframe_insert("scale", frame=f)
        fo_.keyframe_insert("rotation_euler", frame=f)

    # kıvılcımlar yükselir
    for s, off, spd, ph in sparks:
        u = (sec * spd * 0.45 + off) % 1.0
        s.location = (fx + 0.25 * math.sin(ph + u * 7) * u, fy + 0.2 * math.cos(ph + u * 5) * u, 0.5 + u * 3.2)
        sc = 0.012 * (1 - u)
        s.scale = (sc, sc, sc)
        s.keyframe_insert("location", frame=f)
        s.keyframe_insert("scale", frame=f)

# ---------- render ayarları ----------
w, h = [int(x) for x in args.res.split("x")]
r = scn.render
r.engine = "CYCLES"
scn.cycles.device = "CPU"
scn.cycles.samples = args.samples
scn.cycles.use_denoising = True
scn.cycles.max_bounces = 4
r.resolution_x, r.resolution_y = w, h
r.film_transparent = False
scn.view_settings.view_transform = "AgX"
scn.view_settings.look = "AgX - Medium High Contrast"
r.image_settings.file_format = "PNG"
r.filepath = args.out

if args.still:
    scn.frame_set(args.still)
    r.filepath = args.out
    bpy.ops.render.render(write_still=True)
else:
    bpy.ops.render.render(animation=True)
