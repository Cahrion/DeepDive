"""DeepDive logosunu Blender'da 3B olarak üretir (paraşüt kubbe + ipler + imleç).
Kullanım:  D:\\Blender\\blender.exe -b --python blender_logo.py -- <çıktı_klasörü>
Çıktı: logo-3b.png (saydam, 1024) ve simge-3b.png (koyu yuvarlak kare zeminli, 1024). logo.py bunlardan ico/png üretir."""
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

CIKTI = Path(sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else ".").resolve()
N = 7               # kubbe dilimi
TURUNCU = (0.88, 0.42, 0.24)   # doygun Claude turuncusu
TURUNCU2 = (0.937, 0.596, 0.427)  # açık dilim
KREM = (0.984, 0.953, 0.918)


def srgb(c):
    return tuple(((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92 for v in c) + (1.0,)


def temizle():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def malzeme(ad, renk, puruz=0.35, coat=0.4, isima=None, sss=0.0):
    m = bpy.data.materials.new(ad)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = srgb(renk)
    b.inputs["Roughness"].default_value = puruz
    for ad_, v in (("Coat Weight", coat), ("Coat Roughness", 0.15), ("Subsurface Weight", sss)):
        if ad_ in b.inputs:
            b.inputs[ad_].default_value = v
    if isima and "Emission Color" in b.inputs:
        b.inputs["Emission Color"].default_value = srgb(isima[0])
        b.inputs["Emission Strength"].default_value = isima[1]
    return m


def kubbe():
    """Dilimli kubbe: dikişlerde etek aşağı iner, dilim ortalarında kemer yapar; dilimler hafif şişkin."""
    U, V = N * 24, 40
    bm = bmesh.new()
    grid = []
    for j in range(V + 1):
        t = j / V
        satir = []
        for i in range(U):
            phi = 2 * math.pi * i / U
            s = abs(math.sin(N * phi / 2))           # 0 dikişte, 1 dilim ortasında
            a_max = 1.42 - 0.20 * s ** 0.8            # etek kemeri
            a = t * a_max
            r = 1.0 + 0.06 * s * math.sin(t * math.pi * 0.9)  # şişkinlik
            x, y, z = math.sin(a) * math.cos(phi) * r, math.sin(a) * math.sin(phi) * r, math.cos(a) * 0.78
            satir.append(bm.verts.new((x, y, z)))
        grid.append(satir)
    for j in range(V):
        for i in range(U):
            f = bm.faces.new((grid[j][i], grid[j][(i + 1) % U], grid[j + 1][(i + 1) % U], grid[j + 1][i]))
            f.material_index = (i * N // U) % 2
            f.smooth = True
    bmesh.ops.remove_doubles(bm, verts=grid[0], dist=1e-4)
    me = bpy.data.meshes.new("kubbe")
    bm.to_mesh(me)
    ob = bpy.data.objects.new("kubbe", me)
    bpy.context.collection.objects.link(ob)
    ob.data.materials.append(malzeme("dilim1", TURUNCU, 0.42, 0.5, sss=0.1))
    ob.data.materials.append(malzeme("dilim2", KREM, 0.45, 0.5, sss=0.1))
    sol = ob.modifiers.new("kalinlik", "SOLIDIFY")
    sol.thickness = 0.035
    sol.offset = -1
    ob.modifiers.new("yumusat", "SUBSURF").levels = 1
    # dikiş noktaları (etek uçları) — iplerin başladığı yerler
    uclar = []
    for k in range(N):
        phi = 2 * math.pi * k / N
        a = 1.42
        uclar.append(Vector((math.sin(a) * math.cos(phi), math.sin(a) * math.sin(phi), math.cos(a) * 0.78)))
    return ob, uclar


def tup(p0, p1, kalin, mat, ad="ip"):
    egri = bpy.data.curves.new(ad, "CURVE")
    egri.dimensions = "3D"
    egri.bevel_depth = kalin
    egri.bevel_resolution = 4
    egri.use_fill_caps = True
    sp = egri.splines.new("POLY")
    sp.points.add(1)
    sp.points[0].co = (*p0, 1)
    sp.points[1].co = (*p1, 1)
    ob = bpy.data.objects.new(ad, egri)
    bpy.context.collection.objects.link(ob)
    ob.data.materials.append(mat)
    return ob


def imlec(uc: Vector, boy: float, mat_ic, mat_kenar):
    """Ucu `uc`ta olan, aşağı bakan V/ok imleç (dalış): yuvarlatılmış kenarlı, kalın."""
    # aşağı bakan ok ucu: ucu en altta
    pts = [(0.0, 0.0), (-0.62, 0.95), (0.0, 0.66), (0.62, 0.95)]
    me = bpy.data.meshes.new("imlec")
    bm = bmesh.new()
    vs = [bm.verts.new((uc.x + px * boy, uc.y, uc.z + py * boy)) for px, py in pts]
    f = bm.faces.new(vs)
    ext = bmesh.ops.extrude_face_region(bm, geom=[f])
    for v in [e for e in ext["geom"] if isinstance(e, bmesh.types.BMVert)]:
        v.co.y -= 0.16 * boy
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    ob = bpy.data.objects.new("imlec", me)
    bpy.context.collection.objects.link(ob)
    ob.location.y += 0.08 * boy
    bev = ob.modifiers.new("pah", "BEVEL")
    bev.width = 0.05 * boy
    bev.segments = 5
    ob.data.materials.append(mat_ic)
    for p in ob.data.polygons:
        p.use_smooth = True
    return ob


def sahne(zeminli: bool):
    temizle()
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 96
    sc.cycles.use_denoising = True
    try:
        sc.cycles.device = "GPU"
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for tur in ("OPTIX", "CUDA", "HIP", "ONEAPI"):
            try:
                prefs.compute_device_type = tur
                prefs.get_devices()
                if any(d.type == tur for d in prefs.devices):
                    for d in prefs.devices:
                        d.use = True
                    break
            except TypeError:
                continue
        else:
            sc.cycles.device = "CPU"
    except Exception:
        sc.cycles.device = "CPU"
    sc.render.resolution_x = sc.render.resolution_y = 1024
    sc.render.film_transparent = True
    sc.view_settings.view_transform = "AgX" if "AgX" in [i.identifier for i in sc.view_settings.bl_rna.properties["view_transform"].enum_items] else "Filmic"
    looks = [i.identifier for i in sc.view_settings.bl_rna.properties["look"].enum_items]
    sc.view_settings.look = next((l for l in looks if "Punchy" in l), "None")

    w = bpy.data.worlds.new("dunya")
    sc.world = w
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value = srgb((0.55, 0.5, 0.52))
    bg.inputs[1].default_value = 0.35

    # --- nesneler ---
    kub, uclar = kubbe()
    kub.location = (0, 0, 0)
    ip_mat = malzeme("ip", KREM, 0.5, 0.0)
    imlec_uc = Vector((0, 0, -1.72))
    for u in uclar:
        tup(u, imlec_uc + Vector((0, 0, 0.42)), 0.016, ip_mat)
    imlec(imlec_uc, 0.5, malzeme("imlec", TURUNCU, 0.3, 0.8, isima=(TURUNCU, 0.4)), ip_mat)

    # --- ışık ---
    def alan(ad, konum, guc, boy, renk=(1, 1, 1)):
        l = bpy.data.lights.new(ad, "AREA")
        l.energy, l.size, l.color = guc, boy, renk
        o = bpy.data.objects.new(ad, l)
        o.location = konum
        bpy.context.collection.objects.link(o)
        hedef = bpy.data.objects.new(ad + "_h", None)
        bpy.context.collection.objects.link(hedef)
        hedef.location = (0, 0, -0.3)
        c = o.constraints.new("TRACK_TO")
        c.target = hedef
        return o
    alan("ana", (-2.6, -4.0, 3.2), 900, 3.0, (1.0, 0.96, 0.9))
    alan("dolgu", (3.5, -3.0, 0.5), 260, 4.0, (0.85, 0.9, 1.0))
    alan("arka", (0.5, 4.0, 2.5), 700, 2.0, (1.0, 0.8, 0.65))

    # --- kamera ---
    cam = bpy.data.cameras.new("kam")
    cam.lens = 85
    ko = bpy.data.objects.new("kam", cam)
    bpy.context.collection.objects.link(ko)
    sc.camera = ko
    ko.location = (0, -11.5, 1.9)
    hedef = bpy.data.objects.new("kam_h", None)
    bpy.context.collection.objects.link(hedef)
    hedef.location = (0, 0, -0.42)
    tr = ko.constraints.new("TRACK_TO")
    tr.target = hedef

    if zeminli:
        # yuvarlak kare (squircle) koyu zemin, kameraya dik
        bpy.ops.mesh.primitive_plane_add(size=3.6)
        z = bpy.context.active_object
        z.name = "zemin"
        bev = z.modifiers.new("kose", "BEVEL")
        bev.affect = "VERTICES"
        bev.width = 0.82
        bev.segments = 24
        z.rotation_euler = ko.matrix_world.to_euler() if False else (0, 0, 0)
        yon = (ko.location - hedef.location).normalized()
        z.rotation_euler = yon.to_track_quat("Z", "Y").to_euler()
        z.location = hedef.location - yon * 2.2
        zm = bpy.data.materials.new("zemin")
        zm.use_nodes = True
        nt = zm.node_tree
        b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        b.inputs["Roughness"].default_value = 0.9
        if "Specular IOR Level" in b.inputs:
            b.inputs["Specular IOR Level"].default_value = 0.05
        b.inputs["Base Color"].default_value = srgb((0.02, 0.02, 0.025))
        tc = nt.nodes.new("ShaderNodeTexCoord")
        gr = nt.nodes.new("ShaderNodeTexGradient")
        gr.gradient_type = "SPHERICAL"
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Location"].default_value = (0, -0.12, 0)
        mp.inputs["Scale"].default_value = (1 / 2.3, 1 / 2.3, 1)
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = srgb((0.045, 0.045, 0.055))
        ramp.color_ramp.elements[1].color = srgb((0.30, 0.13, 0.07))
        nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
        nt.links.new(mp.outputs["Vector"], gr.inputs["Vector"])
        nt.links.new(gr.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = 1.0
        z.data.materials.append(zm)
    return sc


def ciz(ad, zeminli):
    sc = sahne(zeminli)
    sc.render.filepath = str(CIKTI / ad)
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    bpy.ops.render.render(write_still=True)
    print("yazildi:", sc.render.filepath)


CIKTI.mkdir(parents=True, exist_ok=True)
SECIM = sys.argv[sys.argv.index("--") + 2:] if "--" in sys.argv else []
if not SECIM or "logo" in SECIM:
    ciz("logo-3b.png", False)
if not SECIM or "simge" in SECIM:
    ciz("simge-3b.png", True)
