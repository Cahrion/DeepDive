"""Renders the DeepDive logo in 3D with Blender (parachute canopy + lines + cursor).
Usage:  blender -b --python blender_logo.py -- <output folder> [logo] [icon]
Output: logo-3d.png (transparent, 1024) and icon-3d.png (dark rounded-square background, 1024).
Then `python logo.py --blender <output folder>` builds the app's png/ico files."""
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

OUT = Path(sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else ".").resolve()
N = 7               # canopy dilimi
ORANGE = (0.88, 0.42, 0.24)   # saturated orange
ORANGE2 = (0.937, 0.596, 0.427)  # light panel
CREAM = (0.984, 0.953, 0.918)


def srgb(c):
    return tuple(((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92 for v in c) + (1.0,)


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def material(name, color, rough=0.35, coat=0.4, emit=None, sss=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = srgb(color)
    b.inputs["Roughness"].default_value = rough
    for ad_, v in (("Coat Weight", coat), ("Coat Roughness", 0.15), ("Subsurface Weight", sss)):
        if ad_ in b.inputs:
            b.inputs[ad_].default_value = v
    if emit and "Emission Color" in b.inputs:
        b.inputs["Emission Color"].default_value = srgb(emit[0])
        b.inputs["Emission Strength"].default_value = emit[1]
    return m


def canopy():
    """Paneled canopy: the hem dips at the seams and arches between them; panels bulge slightly."""
    U, V = N * 24, 40
    bm = bmesh.new()
    grid = []
    for j in range(V + 1):
        t = j / V
        row = []
        for i in range(U):
            phi = 2 * math.pi * i / U
            s = abs(math.sin(N * phi / 2))           # 0 at a seam, 1 mid-panel
            a_max = 1.42 - 0.20 * s ** 0.8            # hem arch
            a = t * a_max
            r = 1.0 + 0.06 * s * math.sin(t * math.pi * 0.9)  # bulge
            x, y, z = math.sin(a) * math.cos(phi) * r, math.sin(a) * math.sin(phi) * r, math.cos(a) * 0.78
            row.append(bm.verts.new((x, y, z)))
        grid.append(row)
    for j in range(V):
        for i in range(U):
            f = bm.faces.new((grid[j][i], grid[j][(i + 1) % U], grid[j + 1][(i + 1) % U], grid[j + 1][i]))
            f.material_index = (i * N // U) % 2
            f.smooth = True
    bmesh.ops.remove_doubles(bm, verts=grid[0], dist=1e-4)
    me = bpy.data.meshes.new("canopy")
    bm.to_mesh(me)
    ob = bpy.data.objects.new("canopy", me)
    bpy.context.collection.objects.link(ob)
    ob.data.materials.append(material("panel1", ORANGE, 0.42, 0.5, sss=0.1))
    ob.data.materials.append(material("panel2", CREAM, 0.45, 0.5, sss=0.1))
    sol = ob.modifiers.new("thickness", "SOLIDIFY")
    sol.thickness = 0.035
    sol.offset = -1
    ob.modifiers.new("smooth", "SUBSURF").levels = 1
    # seam points (hem tips): where the lines start
    tips = []
    for k in range(N):
        phi = 2 * math.pi * k / N
        a = 1.42
        tips.append(Vector((math.sin(a) * math.cos(phi), math.sin(a) * math.sin(phi), math.cos(a) * 0.78)))
    return ob, tips


def tube(p0, p1, radius, mat, name="line"):
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = radius
    curve.bevel_resolution = 4
    curve.use_fill_caps = True
    sp = curve.splines.new("POLY")
    sp.points.add(1)
    sp.points[0].co = (*p0, 1)
    sp.points[1].co = (*p1, 1)
    ob = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(ob)
    ob.data.materials.append(mat)
    return ob


def cursor(tip: Vector, size: float, mat_ic, mat_kenar):
    """Downward V/arrow cursor (the dive) with its tip at `tip`: thick, with rounded edges."""
    # downward arrowhead: tip at the bottom
    pts = [(0.0, 0.0), (-0.62, 0.95), (0.0, 0.66), (0.62, 0.95)]
    me = bpy.data.meshes.new("cursor")
    bm = bmesh.new()
    vs = [bm.verts.new((tip.x + px * size, tip.y, tip.z + py * size)) for px, py in pts]
    f = bm.faces.new(vs)
    ext = bmesh.ops.extrude_face_region(bm, geom=[f])
    for v in [e for e in ext["geom"] if isinstance(e, bmesh.types.BMVert)]:
        v.co.y -= 0.16 * size
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    ob = bpy.data.objects.new("cursor", me)
    bpy.context.collection.objects.link(ob)
    ob.location.y += 0.08 * size
    bev = ob.modifiers.new("bevel", "BEVEL")
    bev.width = 0.05 * size
    bev.segments = 5
    ob.data.materials.append(mat_ic)
    for p in ob.data.polygons:
        p.use_smooth = True
    return ob


def scene(with_bg: bool):
    reset()
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 96
    sc.cycles.use_denoising = True
    try:
        sc.cycles.device = "GPU"
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for kind in ("OPTIX", "CUDA", "HIP", "ONEAPI"):
            try:
                prefs.compute_device_type = kind
                prefs.get_devices()
                if any(d.type == kind for d in prefs.devices):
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

    w = bpy.data.worlds.new("world")
    sc.world = w
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value = srgb((0.55, 0.5, 0.52))
    bg.inputs[1].default_value = 0.35

    # --- objects ---
    can, tips = canopy()
    can.location = (0, 0, 0)
    line_mat = material("line", CREAM, 0.5, 0.0)
    cursor_tip = Vector((0, 0, -1.72))
    for u in tips:
        tube(u, cursor_tip + Vector((0, 0, 0.42)), 0.016, line_mat)
    cursor(cursor_tip, 0.5, material("cursor", ORANGE, 0.3, 0.8, emit=(ORANGE, 0.4)), line_mat)

    # --- lights ---
    def area(name, pos, power, size, color=(1, 1, 1)):
        l = bpy.data.lights.new(name, "AREA")
        l.energy, l.size, l.color = power, size, color
        o = bpy.data.objects.new(name, l)
        o.location = pos
        bpy.context.collection.objects.link(o)
        target = bpy.data.objects.new(name + "_h", None)
        bpy.context.collection.objects.link(target)
        target.location = (0, 0, -0.3)
        c = o.constraints.new("TRACK_TO")
        c.target = target
        return o
    area("key", (-2.6, -4.0, 3.2), 900, 3.0, (1.0, 0.96, 0.9))
    area("fill", (3.5, -3.0, 0.5), 260, 4.0, (0.85, 0.9, 1.0))
    area("back", (0.5, 4.0, 2.5), 700, 2.0, (1.0, 0.8, 0.65))

    # --- camera ---
    cam = bpy.data.cameras.new("cam")
    cam.lens = 85
    cam_ob = bpy.data.objects.new("cam", cam)
    bpy.context.collection.objects.link(cam_ob)
    sc.camera = cam_ob
    cam_ob.location = (0, -11.5, 1.9)
    target = bpy.data.objects.new("cam_target", None)
    bpy.context.collection.objects.link(target)
    target.location = (0, 0, -0.42)
    tr = cam_ob.constraints.new("TRACK_TO")
    tr.target = target

    if with_bg:
        # dark rounded square (squircle) background, facing the camera
        bpy.ops.mesh.primitive_plane_add(size=3.6)
        z = bpy.context.active_object
        z.name = "background"
        bev = z.modifiers.new("corners", "BEVEL")
        bev.affect = "VERTICES"
        bev.width = 0.82
        bev.segments = 24
        direction = (cam_ob.location - target.location).normalized()
        z.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
        z.location = target.location - direction * 2.2
        bg_mat = bpy.data.materials.new("background")
        bg_mat.use_nodes = True
        nt = bg_mat.node_tree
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
        z.data.materials.append(bg_mat)
    return sc


def render(name, with_bg):
    sc = scene(with_bg)
    sc.render.filepath = str(OUT / name)
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    bpy.ops.render.render(write_still=True)
    print("wrote:", sc.render.filepath)


OUT.mkdir(parents=True, exist_ok=True)
SELECT = sys.argv[sys.argv.index("--") + 2:] if "--" in sys.argv else []
if not SELECT or "logo" in SELECT:
    render("logo-3d.png", False)
if not SELECT or "icon" in SELECT:
    render("icon-3d.png", True)
