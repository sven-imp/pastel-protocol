#!/usr/bin/env python3
"""
PASTEL PROTOCOL - procedural asset pipeline
===========================================
Builds every model + animation used by the game and exports them as .glb
for Godot 4.x.

Run with Blender (4.2+ / 5.x):

    blender -b -P blender/build_assets.py -- --out assets/models

...or with the `bpy` pip module:

    python blender/build_assets.py --out assets/models

Optional:  --only weapon drone door      (build a subset)

Conventions
-----------
* Blender is Z-up / +Y forward.  The glTF exporter converts to Y-up, so a model
  that points down +Y in Blender points down -Z (Godot "forward") in-engine.
* Every skinned model uses bones that all point along +Y with zero roll, so
  pose-bone euler / location channels are in plain armature axes.
* Animations are pushed to NLA tracks (one per action) and exported with
  export_animation_mode='NLA_TRACKS', so each ends up as a named Animation in
  Godot's AnimationPlayer.
"""
import math
import os
import sys

import bpy  # must come before bmesh when running as the pip module
import numpy as np
import bmesh  # noqa: E402
from mathutils import Euler, Matrix, Vector

FPS = 60
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else argv[1:]
    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.normpath(os.path.join(here, "..", "assets", "models"))
    only = []
    i = 0
    while i < len(argv):
        if argv[i] == "--out" and i + 1 < len(argv):
            out = os.path.abspath(argv[i + 1])
            i += 2
        elif argv[i] == "--only":
            i += 1
            while i < len(argv) and not argv[i].startswith("--"):
                only.append(argv[i])
                i += 1
        else:
            i += 1
    return out, only


# --------------------------------------------------------------------------
# Materials
# --------------------------------------------------------------------------
_mats = {}
_imgs = {}


def hex_rgba(h, a=1.0):
    h = h.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))

    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return (lin(r), lin(g), lin(b), a)


def mat(name, color, metallic=0.0, rough=0.5, emit=None, emit_strength=1.0):
    if name in _mats:
        return _mats[name]
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = hex_rgba(color)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = rough
    if emit:
        bsdf.inputs["Emission Color"].default_value = hex_rgba(emit)
        bsdf.inputs["Emission Strength"].default_value = emit_strength
    _mats[name] = m
    return m


def palette():
    """Catppuccin-Mocha-ish pastel palette, PBR-flavoured."""
    return {
        "silver": mat("silver", "#cdd6f4", 0.85, 0.28),
        "graphite": mat("graphite", "#313244", 0.55, 0.5),
        "dark": mat("dark", "#1e1e2e", 0.3, 0.6),
        "steel": mat("steel", "#585b70", 0.8, 0.4),
        "pink": mat("pink", "#f5c2e7", 0.05, 0.5),
        "lav": mat("lavender", "#b4befe", 0.2, 0.4),
        "mauve": mat("mauve", "#cba6f7", 0.1, 0.45),
        "glow_pink": mat("glow_pink", "#f5c2e7", 0.0, 0.4, "#f5c2e7", 4.0),
        "glow_mauve": mat("glow_mauve", "#cba6f7", 0.0, 0.3, "#cba6f7", 6.0),
        "glow_teal": mat("glow_teal", "#94e2d5", 0.0, 0.3, "#94e2d5", 4.0),
        "glow_red": mat("glow_red", "#f38ba8", 0.0, 0.3, "#f38ba8", 4.0),
        "skin": mat("skin", "#f6dcd5", 0.0, 0.7),
        "knit_pink": mat("knit_pink", "#f5c2e7", 0.0, 1.0),
        "knit_cream": mat("knit_cream", "#fdeef6", 0.0, 1.0),
        "tea_orange": mat("tea_orange", "#fab387", 0.55, 0.32),
        "cream": mat("cream", "#f9e2af", 0.1, 0.5),
        "candy_red": mat("candy_red", "#f38ba8", 0.0, 0.25),
        "candy_white": mat("candy_white", "#fff5fa", 0.0, 0.25),
        "wrapper": mat("wrapper", "#cba6f7", 0.2, 0.2),
    }



# --------------------------------------------------------------------------
# PBR texture plumbing
# --------------------------------------------------------------------------
def make_image(name, arr, srgb):
    if name in _imgs:
        return _imgs[name]
    h, w = arr.shape[:2]
    img = bpy.data.images.new(name, w, h, alpha=False)
    # NB: colour space must be set BEFORE the pixels are written. Changing it afterwards (or calling
    # update()/pack()) throws away a generated buffer and the texture exports as solid black.
    img.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., :3] = arr
    img.pixels.foreach_set(rgba.ravel())
    check = np.array(img.pixels[:16]).reshape(-1, 4)[:, :3]
    assert check.max() > 0.0, "texture %s came out black" % name
    _imgs[name] = img
    return img


def make_set(name, maps):
    return {"albedo": make_image(name + "_albedo", maps["albedo"], True),
            "orm": make_image(name + "_orm", maps["orm"], False),
            "normal": make_image(name + "_normal", maps["normal"], False)}


def pbr_tex(name, imgs, normal_strength=1.0):
    """Principled BSDF wired the way the glTF exporter wants it: albedo, ORM (G=rough, B=metal), normal map."""
    if name in _mats:
        return _mats[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")

    def tex(img, y):
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = img
        n.location = (-700, y)
        return n

    a = tex(imgs["albedo"], 300)
    nt.links.new(a.outputs["Color"], bsdf.inputs["Base Color"])
    o = tex(imgs["orm"], 0)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    sep.location = (-420, 0)
    nt.links.new(o.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    n_ = tex(imgs["normal"], -300)
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.location = (-420, -300)
    nm.inputs["Strength"].default_value = normal_strength
    nt.links.new(n_.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    _mats[name] = m
    return m


# --------------------------------------------------------------------------
# Geometry builder (bmesh, everything baked in armature/world space)
# --------------------------------------------------------------------------
def _xf(loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1)):
    if hasattr(rot, "to_matrix"):
        r = rot.to_matrix().to_4x4()
    else:
        r = Euler(rot, "XYZ").to_matrix().to_4x4()
    s = Matrix.Diagonal(Vector((scale[0], scale[1], scale[2], 1.0)))
    return Matrix.Translation(Vector(loc)) @ r @ s


def deg(*a):
    return tuple(math.radians(x) for x in a)


class Part:
    """A single mesh object made from several primitives sharing one material."""

    def __init__(self, name, material, smooth=False, tile=0.25):
        self.name = name
        self.material = material
        self.smooth = smooth
        self.tile = tile            # metres covered by one texture repeat
        self.bm = bmesh.new()

    def _merge(self, tmp):
        me = bpy.data.meshes.new("_tmp")
        tmp.to_mesh(me)
        tmp.free()
        self.bm.from_mesh(me)
        bpy.data.meshes.remove(me)

    def box(self, loc, size, rot=(0, 0, 0), bevel=0.0, segs=2):
        tmp = bmesh.new()
        bmesh.ops.create_cube(tmp, size=1.0, matrix=_xf(loc, rot, size))
        if bevel > 0:
            bmesh.ops.bevel(tmp, geom=list(tmp.edges), offset=bevel, offset_type="OFFSET",
                            profile=0.5, segments=segs, affect="EDGES", clamp_overlap=True)
        self._merge(tmp)
        return self

    def cyl(self, loc, r, depth, rot=(0, 0, 0), segs=24, r2=None, caps=True):
        tmp = bmesh.new()
        bmesh.ops.create_cone(tmp, cap_ends=caps, cap_tris=False, segments=segs,
                              radius1=r, radius2=r if r2 is None else r2, depth=depth,
                              matrix=_xf(loc, rot))
        self._merge(tmp)
        return self

    def sphere(self, loc, r, scale=(1, 1, 1), rot=(0, 0, 0), segs=24):
        tmp = bmesh.new()
        bmesh.ops.create_uvsphere(tmp, u_segments=segs, v_segments=max(6, segs // 2), radius=r,
                                  matrix=_xf(loc, rot, scale))
        self._merge(tmp)
        return self

    def rod(self, p1, p2, r, segs=10):
        p1, p2 = Vector(p1), Vector(p2)
        d = p2 - p1
        q = d.to_track_quat("Z", "Y")
        return self.cyl((p1 + p2) / 2, r, d.length, rot=q, segs=segs)

    def prism(self, pts, thickness, loc=(0, 0, 0), rot=(0, 0, 0), mirror_x=False):
        """Extrude a 2D outline (XY plane) into a thin slab."""
        tmp = bmesh.new()
        pts = [((-x if mirror_x else x), y) for x, y in pts]
        vs = [tmp.verts.new((x, y, -thickness / 2)) for x, y in pts]
        f = tmp.faces.new(vs)
        res = bmesh.ops.extrude_face_region(tmp, geom=[f])
        top = [g for g in res["geom"] if isinstance(g, bmesh.types.BMVert)]
        bmesh.ops.translate(tmp, vec=(0, 0, thickness), verts=top)
        bmesh.ops.recalc_face_normals(tmp, faces=list(tmp.faces))
        bmesh.ops.transform(tmp, matrix=_xf(loc, rot), verts=list(tmp.verts))
        self._merge(tmp)
        return self

    def heart(self, loc, size, rot=(0, 0, 0), thickness=0.01):
        """Heart in the local XZ plane (faces +/-Y)."""
        s = size
        d = s * math.sqrt(2) / 2.0  # half-diagonal
        base = _xf(loc, rot)
        # diamond
        tmp = bmesh.new()
        m = base @ Euler((0, math.radians(45), 0), "XYZ").to_matrix().to_4x4() @ \
            Matrix.Diagonal(Vector((s, thickness, s, 1.0)))
        bmesh.ops.create_cube(tmp, size=1.0, matrix=m)
        self._merge(tmp)
        # two lobes
        for sx in (-1, 1):
            c = base @ Vector((sx * d / 2, 0, d / 2))
            tmp = bmesh.new()
            bmesh.ops.create_cone(tmp, cap_ends=True, cap_tris=False, segments=16,
                                  radius1=s / 2, radius2=s / 2, depth=thickness,
                                  matrix=Matrix.Translation(c) @ rot_matrix(rot) @
                                  Euler((math.radians(90), 0, 0), "XYZ").to_matrix().to_4x4())
            self._merge(tmp)
        return self

    def _project_uv(self):
        """Box projection: each face uses the plane of its dominant normal axis. 1 texture = self.tile metres."""
        bm = self.bm
        for key in list(bm.loops.layers.uv.keys()):
            bm.loops.layers.uv.remove(bm.loops.layers.uv[key])
        uv = bm.loops.layers.uv.new("UVMap")
        bm.normal_update()
        k = 1.0 / self.tile
        for f in bm.faces:
            n = f.normal
            ax = max(range(3), key=lambda i: abs(n[i]))
            for lp in f.loops:
                p = lp.vert.co
                if ax == 0:
                    u, v = p.y, p.z
                elif ax == 1:
                    u, v = p.x, p.z
                else:
                    u, v = p.y, p.x       # streaks run along the model's Y (barrel) axis
                lp[uv].uv = (u * k, v * k)

    def build(self):
        for f in self.bm.faces:
            f.smooth = self.smooth
        self._project_uv()
        me = bpy.data.meshes.new(self.name)
        self.bm.to_mesh(me)
        self.bm.free()
        me.materials.append(self.material)
        ob = bpy.data.objects.new(self.name, me)
        bpy.context.collection.objects.link(ob)
        return ob


def rot_matrix(rot):
    if hasattr(rot, "to_matrix"):
        return rot.to_matrix().to_4x4()
    return Euler(rot, "XYZ").to_matrix().to_4x4()


# --------------------------------------------------------------------------
# Scene / rig helpers
# --------------------------------------------------------------------------
def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _mats.clear()
    _imgs.clear()
    sc = bpy.context.scene
    sc.render.fps = FPS
    sc.frame_start = 1


class Rig:
    """Armature whose bones all point +Y (so pose axes == armature axes)."""

    def __init__(self, name, bones):
        """bones: list of (bone_name, head(x,y,z), parent_name|None)"""
        data = bpy.data.armatures.new(name)
        self.obj = bpy.data.objects.new(name, data)
        bpy.context.collection.objects.link(self.obj)
        bpy.context.view_layer.objects.active = self.obj
        self.obj.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        eb = data.edit_bones
        for bname, head, parent in bones:
            b = eb.new(bname)
            b.head = Vector(head)
            b.tail = Vector(head) + Vector((0, 0.03, 0))
            b.roll = 0.0
            if parent:
                b.parent = eb[parent]
        bpy.ops.object.mode_set(mode="OBJECT")
        self.names = [b[0] for b in bones]
        self.animated = set()
        self.actions = []
        self.rest = {}              # bone -> {'loc','rot','scale'} parked pose used for the auto rest keys

    def skin(self, ob, bone):
        vg = ob.vertex_groups.new(name=bone)
        vg.add(list(range(len(ob.data.vertices))), 1.0, "REPLACE")
        mod = ob.modifiers.new("Armature", "ARMATURE")
        mod.object = self.obj
        ob.parent = self.obj
        return ob

    def attach(self, ob):
        ob.parent = self.obj
        return ob

    # ---- animation ------------------------------------------------------
    def action(self, name, tracks, length, interp="BEZIER"):
        """
        tracks = { bone: { 'loc':[(t,(x,y,z))], 'rot':[(t,(rx,ry,rz) degrees)], 'scale':[(t,(x,y,z))] } }
        Times are seconds. Every bone mentioned in ANY action gets a rest key at
        t=0 in EVERY action, so poses never leak between animations.
        """
        self.animated.update(tracks.keys())
        self.actions.append((name, tracks, length, interp))

    def bake_actions(self):
        arm = self.obj
        ad = arm.animation_data_create()
        for name, tracks, length, interp in self.actions:
            act = bpy.data.actions.new(name)
            act.use_fake_user = True
            ad.action = act
            for pb in arm.pose.bones:
                pb.rotation_mode = "XYZ"
                pb.location = (0, 0, 0)
                pb.rotation_euler = (0, 0, 0)
                pb.scale = (1, 1, 1)
            f = lambda t: 1 + round(t * FPS)
            # rest keys for every bone that any action touches
            for bn in self.animated:
                pb = arm.pose.bones[bn]
                r_ = self.rest.get(bn, {})
                pb.location = r_.get("loc", (0, 0, 0))
                pb.rotation_euler = deg(*r_.get("rot", (0, 0, 0)))
                pb.scale = r_.get("scale", (1, 1, 1))
                for prop in ("location", "rotation_euler", "scale"):
                    pb.keyframe_insert(prop, frame=f(0.0), group=bn)
                    pb.keyframe_insert(prop, frame=f(length), group=bn)
            for bn, tr in tracks.items():
                pb = arm.pose.bones[bn]
                for t, v in tr.get("loc", []):
                    pb.location = v
                    pb.keyframe_insert("location", frame=f(t), group=bn)
                for t, v in tr.get("rot", []):
                    pb.rotation_euler = deg(*v)
                    pb.keyframe_insert("rotation_euler", frame=f(t), group=bn)
                for t, v in tr.get("scale", []):
                    pb.scale = v
                    pb.keyframe_insert("scale", frame=f(t), group=bn)
            set_interpolation(act, interp)
            # push down to an NLA track named after the action
            track = ad.nla_tracks.new()
            track.name = name
            strip = track.strips.new(name, 1, act)
            strip.name = name
            ad.action = None
        for pb in arm.pose.bones:
            pb.location = (0, 0, 0)
            pb.rotation_euler = (0, 0, 0)
            pb.scale = (1, 1, 1)


def iter_fcurves(act):
    """Works on both legacy (<=4.3) and slotted/layered (>=4.4/5.x) actions."""
    try:
        for fc in act.fcurves:
            yield fc
        return
    except Exception:
        pass
    for layer in act.layers:
        for strip in layer.strips:
            for cb in strip.channelbags:
                for fc in cb.fcurves:
                    yield fc


def set_interpolation(act, interp):
    for fc in iter_fcurves(act):
        for kp in fc.keyframe_points:
            kp.interpolation = interp


def export(out_dir, name, animated):
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, name + ".glb")
    kwargs = dict(
        filepath=path,
        export_format="GLB",
        export_yup=True,
        export_cameras=False,
        export_lights=False,
        export_apply=False,
    )
    if animated:
        kwargs.update(export_animations=True, export_animation_mode="NLA_TRACKS",
                      export_force_sampling=True)
    else:
        kwargs.update(export_animations=False)
    bpy.ops.export_scene.gltf(**kwargs)
    print(f"[export] {path}  ({os.path.getsize(path) // 1024} KiB)")
    return path


def empty(name, loc, parent=None):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = "PLAIN_AXES"
    e.location = Vector(loc)
    bpy.context.collection.objects.link(e)
    if parent:
        e.parent = parent
    return e


# ==========================================================================
# MODEL: viewmodel pistol "SYSCALL-9"  (PBR textured, support hand, cardigan sleeves)
# ==========================================================================
def weapon_materials():
    import textures as TX
    M = {}
    M["steel"] = pbr_tex("w_steel", make_set("w_steel", TX.brushed_steel()), 0.8)
    M["dark"] = pbr_tex("w_dark", make_set("w_dark", TX.dark_anodized()), 0.6)
    M["lav"] = pbr_tex("w_lav", make_set("w_lav", TX.lav_anodized()), 0.6)
    M["polymer"] = pbr_tex("w_polymer", make_set("w_polymer", TX.polymer()), 1.0)
    M["rubber"] = pbr_tex("w_rubber", make_set("w_rubber", TX.rubber_grip()), 1.0)
    pink = make_set("w_knit_pink", TX.knit())
    M["knit_pink"] = pbr_tex("w_knit_pink", pink, 1.0)
    cream = dict(pink)                                  # share the normal + ORM images
    cream["albedo"] = make_image("w_knit_cream_albedo", TX.knit(base=(0.99, 0.93, 0.96))["albedo"], True)
    M["knit_cream"] = pbr_tex("w_knit_cream", cream, 1.0)
    M["skin"] = pbr_tex("w_skin", make_set("w_skin", TX.skin()), 0.4)
    M["detail"] = mat("w_detail", "#16161f", 0.2, 0.7)
    M["glass"] = mat("w_glass", "#0a0a14", 0.0, 0.05)
    return M


def build_weapon(out):
    reset()
    P = palette()
    W = weapon_materials()

    bones = [
        ("root", (0, 0, -0.02), None),
        ("slide", (0, -0.04, 0.04), "root"),
        ("mag", (0, -0.02, -0.08), "root"),
        ("trigger", (0, 0.012, -0.004), "root"),
        ("index", (0.017, -0.012, -0.012), "root"),
        ("slidestop", (-0.0165, -0.004, 0.016), "root"),
        ("magrel", (-0.0165, -0.012, -0.005), "root"),
        ("charm", (0, -0.060, -0.092), "root"),
        ("lhand", (-0.01, -0.03, -0.13), "root"),
        ("lmag", (0, -0.03, -0.16), "lhand"),
    ]
    rig = Rig("WeaponRig", bones)
    OFF = (-0.13, -0.06, -0.34)                       # support hand parked below the screen
    rig.rest["lhand"] = {"loc": OFF, "rot": (20, 0, -25)}
    rig.rest["lmag"] = {"scale": (0.001, 0.001, 0.001)}

    tilt = deg(-12, 0, 0)
    GC = Vector((0, -0.012, -0.045))
    Rg = Euler(tilt, "XYZ").to_matrix()

    def gp(x, y, z):                                   # grip-local -> model space
        return tuple(GC + Rg @ Vector((x, y, z)))

    def lg(x, y, z):                                   # grip-local, for the fresh mag held 7 cm below the well
        return gp(x, y, z)

    def limb(part, p1, p2, r, segs=14, ends=True):
        part.rod(p1, p2, r, segs=segs)
        if ends:
            part.sphere(p1, r, segs=14)
            part.sphere(p2, r, segs=14)

    def ring(part, c, d, r, thick, segs=28):
        q = Vector(d).normalized().to_track_quat("Z", "Y")
        part.cyl(c, r, thick, rot=q, segs=segs)

    # ---- slide ----------------------------------------------------------------
    s = Part("Slide", W["steel"], tile=0.12)
    s.box((0, 0.055, 0.039), (0.028, 0.19, 0.030), bevel=0.004, segs=3)
    rig.skin(s.build(), "slide")

    sd = Part("SlideDetail", W["detail"], tile=0.05)
    for i in range(6):
        sd.box((0, -0.028 + i * 0.0075, 0.040), (0.0305, 0.0028, 0.022))     # rear serrations
    for i in range(4):
        sd.box((0, 0.102 + i * 0.0075, 0.040), (0.0305, 0.0026, 0.020))      # front serrations
    sd.box((0.0143, 0.056, 0.0435), (0.0012, 0.040, 0.012))                  # ejection port
    rig.skin(sd.build(), "slide")

    sa = Part("SlideAccent", P["pink"])
    sa.box((0, 0.088, 0.0545), (0.007, 0.115, 0.0015))
    sa.box((0.0141, 0.075, 0.032), (0.0012, 0.10, 0.004))
    sa.box((-0.0141, 0.075, 0.032), (0.0012, 0.10, 0.004))
    rig.skin(sa.build(), "slide")

    sg = Part("SightGlow", P["glow_pink"])
    sg.box((0, 0.143, 0.0575), (0.004, 0.006, 0.006))
    rig.skin(sg.build(), "slide")

    # red-dot optic
    ob = Part("Optic", W["dark"], tile=0.06)
    ob.box((0, -0.010, 0.064), (0.026, 0.040, 0.018), bevel=0.003, segs=2)
    rig.skin(ob.build(), "slide")
    om = Part("OpticMount", W["lav"], tile=0.06)
    om.box((0, -0.010, 0.0555), (0.030, 0.044, 0.003), bevel=0.001)
    rig.skin(om.build(), "slide")
    og = Part("OpticGlass", W["glass"], smooth=True)
    og.cyl((0, -0.0305, 0.064), 0.0072, 0.0016, rot=deg(-90, 0, 0), segs=24)
    og.cyl((0, 0.0105, 0.064), 0.0072, 0.0016, rot=deg(-90, 0, 0), segs=24)
    rig.skin(og.build(), "slide")
    od = Part("OpticDot", P["glow_pink"], smooth=True)
    od.sphere((0, -0.0317, 0.064), 0.0012, segs=10)
    rig.skin(od.build(), "slide")

    # ---- frame -----------------------------------------------------------------
    fr = Part("Frame", W["polymer"], tile=0.08)
    fr.box((0, 0.03, 0.008), (0.030, 0.16, 0.026), bevel=0.003, segs=3)
    P0, C, P2 = (0.058, -0.002), (0.066, -0.032), (0.013, -0.016)         # curved trigger guard
    pts = []
    for i in range(9):
        t = i / 8.0
        pts.append(((1 - t) ** 2 * P0[0] + 2 * (1 - t) * t * C[0] + t * t * P2[0],
                    (1 - t) ** 2 * P0[1] + 2 * (1 - t) * t * C[1] + t * t * P2[1]))
    for a, b in zip(pts, pts[1:]):
        ln = math.hypot(b[0] - a[0], b[1] - a[1])
        ang = math.atan2(b[1] - a[1], b[0] - a[0])
        fr.box((0, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2), (0.013, ln + 0.0012, 0.0042), rot=(ang, 0, 0), bevel=0.0008)
    for sx in (-1, 1):
        fr.box(gp(sx * 0.012, 0, 0), (0.006, 0.045, 0.085), rot=tilt, bevel=0.0015)
    fr.box(gp(0, -0.0195, 0), (0.03, 0.006, 0.085), rot=tilt, bevel=0.0015)
    fr.box(gp(0, 0.0195, 0), (0.03, 0.006, 0.085), rot=tilt, bevel=0.0015)
    fr.box(gp(0, 0, -0.0405), (0.037, 0.052, 0.006), rot=tilt, bevel=0.0015)   # magwell flare
    fr.box((0, 0.088, -0.0075), (0.021, 0.050, 0.005), bevel=0.0008)           # picatinny rail
    rig.skin(fr.build(), "root")

    fd = Part("FrameDetail", W["detail"], tile=0.05)
    for i in range(5):
        fd.box((0, 0.068 + i * 0.0105, -0.0075), (0.0216, 0.0032, 0.0056))     # rail slots
    for i in range(3):
        fd.box(gp(0, 0.0236, -0.02 - i * 0.012), (0.026, 0.0008, 0.0035), rot=tilt)   # frontstrap grooves
    rig.skin(fd.build(), "root")

    br = Part("Barrel", W["dark"], tile=0.05, smooth=True)
    br.cyl((0, 0.121, 0.040), 0.0072, 0.122, rot=deg(-90, 0, 0), segs=24)
    rig.skin(br.build(), "root")
    cp = Part("Compensator", W["lav"], tile=0.05, smooth=True)
    cp.cyl((0, 0.176, 0.040), 0.0092, 0.009, rot=deg(-90, 0, 0), segs=24)
    cp.cyl((0, 0.1855, 0.040), 0.0092, 0.006, rot=deg(-90, 0, 0), segs=24)
    cp.cyl((-0.0158, 0.034, 0.014), 0.0046, 0.004, rot=deg(0, 90, 0), segs=20)   # takedown lever
    rig.skin(cp.build(), "root")

    gpn = Part("GripPanels", W["rubber"], tile=0.06)
    for sx in (-1, 1):
        gpn.box(gp(sx * 0.0155, 0, -0.002), (0.0025, 0.036, 0.07), rot=tilt, bevel=0.001)
    gpn.box(gp(0, 0.0222, -0.002), (0.024, 0.0016, 0.07), rot=tilt, bevel=0.0006)
    gpn.box(gp(0, -0.0222, -0.002), (0.024, 0.0016, 0.07), rot=tilt, bevel=0.0006)
    rig.skin(gpn.build(), "root")

    # ---- controls --------------------------------------------------------------
    tr = Part("Trigger", W["steel"], tile=0.04)
    tr.box((0, 0.014, -0.010), (0.004, 0.007, 0.020), rot=deg(12, 0, 0), bevel=0.0008)
    tr.box((0, 0.0105, -0.0065), (0.0018, 0.0016, 0.010), rot=deg(12, 0, 0))      # safety blade
    rig.skin(tr.build(), "trigger")

    ss = Part("SlideStop", W["lav"], tile=0.04)
    ss.box((-0.0172, 0.013, 0.016), (0.003, 0.034, 0.005), bevel=0.0008)
    ss.box((-0.0178, 0.030, 0.0165), (0.004, 0.008, 0.007), bevel=0.0008)
    rig.skin(ss.build(), "slidestop")

    mr = Part("MagRelease", W["lav"], tile=0.04, smooth=True)
    mr.cyl((-0.0166, -0.012, -0.005), 0.0045, 0.004, rot=deg(0, 90, 0), segs=20)
    rig.skin(mr.build(), "magrel")

    # ---- magazines (real + the fresh one in the support hand) ----------------------
    def mag_parts(prefix, dz, bone):
        mb = Part(prefix + "Body", W["dark"], tile=0.06)
        mb.box(gp(0, 0, dz), (0.018, 0.030, 0.085), rot=tilt, bevel=0.001)
        rig.skin(mb.build(), bone)
        md = Part(prefix + "Holes", W["detail"], tile=0.05)
        for k in (-0.022, -0.004, 0.014):
            md.box(gp(-0.0092, 0, dz + k), (0.0012, 0.008, 0.004), rot=tilt)
        rig.skin(md.build(), bone)
        mp = Part(prefix + "Base", W["lav"], tile=0.06)
        mp.box(gp(0, 0, dz - 0.0475), (0.026, 0.044, 0.010), rot=tilt, bevel=0.002)
        rig.skin(mp.build(), bone)

    mag_parts("Mag", 0.0, "mag")
    mag_parts("FreshMag", -0.085, "lmag")

    # ---- charm ------------------------------------------------------------------
    ch = Part("CharmChain", P["silver"])
    ch.rod((0, -0.060, -0.092), (0, -0.064, -0.118), 0.0012, segs=6)
    rig.skin(ch.build(), "charm")
    ht = Part("CharmHeart", P["glow_pink"], smooth=True)
    ht.heart((0, -0.065, -0.128), 0.014, thickness=0.004)
    rig.skin(ht.build(), "charm")

    # ---- shooting hand + cardigan sleeve ----------------------------------------------
    hand = Part("Hand", W["skin"], smooth=True, tile=0.1)
    hand.box((0, -0.050, -0.035), (0.040, 0.028, 0.070), rot=tilt, bevel=0.010, segs=3)
    for z in (-0.022, -0.039, -0.056):
        limb(hand, gp(-0.017, 0.0285, z), gp(0.016, 0.0285, z), 0.0078)
    limb(hand, gp(-0.030, -0.032, -0.016), gp(-0.019, 0.010, 0.003), 0.0085)       # thumb
    rig.skin(hand.build(), "root")

    idx = Part("IndexFinger", W["skin"], smooth=True, tile=0.1)
    limb(idx, (0.017, -0.012, -0.012), (0.012, 0.002, -0.0125), 0.0072)
    limb(idx, (0.012, 0.002, -0.0125), (0.004, 0.0125, -0.0105), 0.0068)
    rig.skin(idx.build(), "index")

    sleeve = Part("Sleeve", W["knit_pink"], smooth=True, tile=0.12)
    sleeve.cyl((0, -0.125, -0.052), 0.030, 0.155, rot=deg(-90 - 8, 0, 0), segs=28)
    sleeve.cyl((0, -0.20, -0.07), 0.044, 0.10, rot=deg(-90 - 8, 0, 0), segs=28, r2=0.030)
    rig.skin(sleeve.build(), "root")
    cuff = Part("SleeveCuff", W["knit_cream"], smooth=True, tile=0.12)
    for i in range(4):
        cuff.cyl((0, -0.066 - i * 0.0068, -0.0455 - i * 0.0010), 0.0345, 0.0062, rot=deg(-90 - 8, 0, 0), segs=28)
    rig.skin(cuff.build(), "root")

    # ---- support hand (built at the "about to insert" pose; animation parks it off-screen) ----
    lh = Part("LHand", W["skin"], smooth=True, tile=0.1)
    lh.box(lg(-0.030, -0.004, -0.112), (0.028, 0.046, 0.050), rot=tilt, bevel=0.009, segs=3)
    for z, yy in ((-0.098, 0.0215), (-0.114, 0.0215), (-0.131, 0.0295)):
        limb(lh, lg(-0.017, yy, z), lg(0.012, yy, z), 0.0075)
    limb(lh, lg(-0.026, -0.020, -0.104), lg(0.009, -0.0215, -0.104), 0.008)        # thumb behind the mag
    rig.skin(lh.build(), "lhand")
    ls = Part("LSleeve", W["knit_pink"], smooth=True, tile=0.12)
    a, b = Vector(lg(-0.045, 0.0, -0.118)), Vector(lg(-0.20, 0.010, -0.20))
    ls.rod(a, b, 0.033, segs=28)
    rig.skin(ls.build(), "lhand")
    lc = Part("LCuff", W["knit_cream"], smooth=True, tile=0.12)
    d = (b - a).normalized()
    for i in range(4):
        ring(lc, a + d * (0.004 + i * 0.0068), d, 0.0355, 0.0062)
    rig.skin(lc.build(), "lhand")

    rig.attach(empty("Muzzle", (0, 0.192, 0.040)))

    # ============================ animations ======================================
    Z3 = (0, 0, 0)
    BACK = (0, -0.046, 0)

    def sway(period, amp):
        k = period / 4.0
        return [(0, Z3), (k, (amp, 0, amp * 0.7)), (2 * k, Z3), (3 * k, (-amp, 0, -amp * 0.7)), (period, Z3)]

    def idle(empty_slide):
        tr_ = {
            "root": {"loc": [(0, Z3), (1.5, (0.0004, 0, 0.0016)), (3.0, Z3)],
                     "rot": [(0, Z3), (1.5, (0.5, 0.15, 0.25)), (3.0, Z3)]},
            "charm": {"rot": sway(3.0, 6)},
        }
        if empty_slide:
            tr_["slide"] = {"loc": [(0, BACK), (3.0, BACK)]}
            tr_["slidestop"] = {"rot": [(0, (14, 0, 0)), (3.0, (14, 0, 0))]}
        return tr_

    rig.action("idle", idle(False), 3.0)
    rig.action("idle_empty", idle(True), 3.0)

    rig.action("draw", {
        "root": {"loc": [(0, (0.05, -0.06, -0.30)), (0.34, (-0.002, 0.008, 0.006)), (0.46, (0.001, -0.002, -0.001)), (0.6, Z3)],
                 "rot": [(0, (-62, 14, 26)), (0.34, (5, -2, -2.5)), (0.46, (-1, 0.5, 0.5)), (0.6, Z3)]},
        "slide": {"loc": [(0, Z3), (0.30, (0, -0.012, 0)), (0.40, Z3), (0.6, Z3)]},
        "charm": {"rot": [(0, (45, 0, 16)), (0.34, (-20, 0, -8)), (0.6, Z3)]},
    }, 0.6)

    def fire(last):
        L = 0.4 if last else 0.18
        t_ = {
            "root": {"loc": [(0, Z3), (0.025, (0, -0.022, 0.002)), (0.18, Z3), (L, Z3)],
                     "rot": [(0, Z3), (0.025, (6.5, 0, 1.2)), (0.10, (-0.6, 0, -0.2)), (0.18, Z3), (L, Z3)]},
            "trigger": {"rot": [(0, Z3), (0.01, (-22, 0, 0)), (0.08, Z3), (L, Z3)]},
            "index": {"loc": [(0, Z3), (0.01, (0, -0.004, 0)), (0.08, Z3), (L, Z3)]},
            "charm": {"rot": [(0, Z3), (0.04, (35, 0, 10)), (0.14, (-14, 0, -4)), (0.18, Z3), (L, Z3)]},
        }
        if last:
            t_["slide"] = {"loc": [(0, Z3), (0.02, BACK), (0.05, (0, -0.0455, 0)), (L, BACK)]}
            t_["slidestop"] = {"rot": [(0, Z3), (0.04, (14, 0, 0)), (L, (14, 0, 0))]}
        else:
            t_["slide"] = {"loc": [(0, Z3), (0.02, BACK), (0.10, Z3), (L, Z3)]}
        return t_, L

    t_, L = fire(False)
    rig.action("fire", t_, L)
    t_, L = fire(True)
    rig.action("fire_last", t_, L)

    rig.action("dry", {
        "trigger": {"rot": [(0, Z3), (0.03, (-22, 0, 0)), (0.10, Z3), (0.14, Z3)]},
        "index": {"loc": [(0, Z3), (0.03, (0, -0.004, 0)), (0.10, Z3), (0.14, Z3)]},
        "root": {"rot": [(0, Z3), (0.03, (-0.8, 0, 0)), (0.12, Z3), (0.14, Z3)]},
    }, 0.14)

    def reload(empty_):
        L = 2.0 if empty_ else 1.75
        tilt_loc, tilt_rot = (0.018, -0.010, -0.030), (-16, 9, 22)
        t_ = {
            "root": {
                "loc": [(0, Z3), (0.28, tilt_loc), (1.20, tilt_loc), (1.50, Z3), (L, Z3)],
                "rot": [(0, Z3), (0.28, tilt_rot), (1.04, tilt_rot), (1.08, (-19, 9, 23)), (1.16, tilt_rot),
                        (1.20, tilt_rot), (1.50, Z3), (L, Z3)],
            },
            "magrel": {"loc": [(0, Z3), (0.26, Z3), (0.30, (0.0025, 0, 0)), (0.42, Z3), (L, Z3)]},
            "mag": {
                "loc": [(0, Z3), (0.31, Z3), (0.40, (0, 0, -0.035)), (0.60, (0, 0, -0.30)), (0.62, Z3), (L, Z3)],
                "scale": [(0, (1, 1, 1)), (0.59, (1, 1, 1)), (0.60, (0.001,) * 3), (1.05, (0.001,) * 3),
                          (1.06, (1, 1, 1)), (L, (1, 1, 1))],
            },
            "lmag": {"scale": [(0, (0.001,) * 3), (0.33, (0.001,) * 3), (0.34, (1, 1, 1)), (1.05, (1, 1, 1)),
                               (1.06, (0.001,) * 3), (L, (0.001,) * 3)]},
            "lhand": {
                "loc": [(0, OFF), (0.30, OFF), (0.66, Z3), (0.90, (0, 0.001, 0)), (1.04, (0, 0.0177, 0.0831)),
                        (1.12, (0, 0.0177, 0.0831)), (1.30, (-0.03, 0.0, 0.0)), (1.52, OFF), (L, OFF)],
                "rot": [(0, (20, 0, -25)), (0.30, (20, 0, -25)), (0.66, Z3), (1.04, Z3), (1.30, (0, 0, 8)),
                        (1.52, (20, 0, -25)), (L, (20, 0, -25))],
            },
            "charm": {"rot": [(0, Z3), (0.3, (25, 0, 8)), (0.7, (-15, 0, -6)), (1.1, (12, 0, 4)), (1.5, Z3), (L, Z3)]},
        }
        if empty_:
            t_["slide"] = {"loc": [(0, BACK), (1.34, BACK), (1.38, Z3), (1.42, (0, 0.002, 0)), (1.46, Z3), (L, Z3)]}
            t_["slidestop"] = {"rot": [(0, (14, 0, 0)), (1.30, (14, 0, 0)), (1.34, Z3), (L, Z3)]}
        return t_, L

    t_, L = reload(False)
    rig.action("reload", t_, L)
    t_, L = reload(True)
    rig.action("reload_empty", t_, L)

    rig.action("inspect", {
        "root": {"loc": [(0, Z3), (0.5, (-0.02, 0.01, 0.012)), (2.6, (-0.02, 0.01, 0.012)), (3.2, Z3)],
                 "rot": [(0, Z3), (0.5, (-6, 38, -22)), (1.2, (-6, 52, -30)), (2.0, (8, 25, -12)),
                         (2.6, (-6, 38, -22)), (3.2, Z3)]},
        "charm": {"rot": [(0, Z3), (0.5, (30, 0, 14)), (1.0, (-25, 0, -12)), (1.6, (18, 0, 8)), (2.2, (-10, 0, -5)), (3.2, Z3)]},
        "slide": {"loc": [(0, Z3), (1.40, Z3), (1.50, (0, -0.012, 0)), (1.65, Z3), (3.2, Z3)]},
        "index": {"loc": [(0, Z3), (0.6, (0, 0.003, 0.004)), (2.5, (0, 0.003, 0.004)), (3.2, Z3)]},
    }, 3.2)

    rig.bake_actions()
    export(out, "weapon", True)


# ==========================================================================
# MODEL: "Daemon" - hovering imp-drone enemy
# ==========================================================================
def drone_materials():
    import textures as TX
    M = {}
    M["shell"] = pbr_tex("d_shell", make_set("d_shell", TX.drone_shell()), 0.9)
    M["hull"] = pbr_tex("d_hull", make_set("d_hull", TX.drone_hull()), 0.9)
    M["horn"] = pbr_tex("d_horn", make_set("d_horn", TX.drone_horn()), 0.8)
    M["membrane"] = pbr_tex("d_membrane", make_set("d_membrane", TX.drone_membrane()), 0.9)
    M["metal"] = pbr_tex("d_metal", make_set("d_metal", TX.dark_anodized()), 0.6)
    return M


def build_drone(out):
    reset()
    P = palette()
    D = drone_materials()

    bones = [
        ("root", (0, 0, 0), None),
        ("eye", (0, 0.28, 0.05), "root"),
        ("wing_l", (-0.25, -0.04, 0.13), "root"),
        ("wing_r", (0.25, -0.04, 0.13), "root"),
        ("tail1", (0, -0.26, 0.0), "root"),
        ("tail2", (0, -0.40, 0.02), "tail1"),
    ]
    rig = Rig("DaemonRig", bones)

    shell = Part("Shell", D["shell"], smooth=True, tile=0.3)
    shell.sphere((0, 0, 0.03), 0.30, scale=(1.0, 1.05, 0.80), segs=32)
    rig.skin(shell.build(), "root")

    hull = Part("Hull", D["hull"], smooth=True, tile=0.3)
    hull.sphere((0, 0, -0.06), 0.29, scale=(0.92, 0.97, 0.46), segs=32)
    hull.cyl((0, 0.285, 0.05), 0.108, 0.05, rot=deg(-90, 0, 0), segs=28)         # lens ring
    for sx in (-1, 1):
        hull.cyl((sx * 0.265, -0.04, 0.13), 0.036, 0.07, rot=deg(0, 90, 0), segs=16)  # wing sockets
        hull.cyl((sx * 0.12, 0.05, 0.285), 0.032, 0.05, segs=16)                      # horn bases
    hull.cyl((0, 0, -0.185), 0.19, 0.028, segs=36)                                   # thruster rim
    rig.skin(hull.build(), "root")

    horns = Part("Horns", D["horn"], smooth=True, tile=0.1)
    for sx in (-1, 1):
        horns.cyl((sx * 0.135, 0.035, 0.36), 0.030, 0.15, rot=deg(14, sx * 22, 0), segs=14, r2=0.003)
    rig.skin(horns.build(), "root")

    thr = Part("ThrusterGlow", P["glow_teal"], smooth=True)
    thr.cyl((0, 0, -0.192), 0.15, 0.03, segs=36)
    rig.skin(thr.build(), "root")

    eye = Part("Eye", P["glow_mauve"], smooth=True)
    eye.sphere((0, 0.30, 0.05), 0.078, scale=(1, 0.6, 1), segs=24)
    rig.skin(eye.build(), "eye")

    # wings: membrane + finger rods (one part per wing => one bone each)
    outline = [(0, 0.07), (0.18, 0.13), (0.36, 0.10), (0.33, 0.02), (0.42, -0.05),
               (0.30, -0.04), (0.27, -0.13), (0.15, -0.07), (0, -0.09)]
    fingers = [(0.36, 0.10), (0.42, -0.05), (0.27, -0.13)]
    for side, bone, mirror in (("L", "wing_l", True), ("R", "wing_r", False)):
        px = 0.25 * (-1 if mirror else 1)
        w = Part("WingMembrane" + side, D["membrane"], tile=0.3)
        w.prism(outline, 0.007, loc=(px, -0.04, 0.13), mirror_x=mirror)
        rig.skin(w.build(), bone)
        r = Part("WingBones" + side, D["metal"], smooth=True, tile=0.1)
        for fx, fy in fingers:
            r.rod((px, -0.04, 0.13), (px + (-fx if mirror else fx), -0.04 + fy, 0.13), 0.009, segs=8)
        rig.skin(r.build(), bone)

    # tail: two segments + heart tip
    t1 = Part("Tail1", D["metal"], smooth=True, tile=0.1)
    t1.rod((0, -0.26, 0.0), (0, -0.40, 0.02), 0.013, segs=10)
    rig.skin(t1.build(), "tail1")
    t2 = Part("Tail2", D["metal"], smooth=True, tile=0.1)
    t2.rod((0, -0.40, 0.02), (0, -0.50, 0.07), 0.011, segs=10)
    rig.skin(t2.build(), "tail2")
    th = Part("TailHeart", P["glow_pink"], smooth=True)
    th.heart((0, -0.535, 0.095), 0.075, rot=deg(0, 0, 0), thickness=0.02)
    rig.skin(th.build(), "tail2")

    # --- animations --------------------------------------------------------
    def flap(period, amp, steps, phase=0.0):
        """wing keyframes: returns (left, right) rotation key lists."""
        L, R = [], []
        for i in range(steps + 1):
            t = i * period / steps
            s = math.sin((i / steps) * 2 * math.pi + phase)
            L.append((t, (0, amp * s, 0)))
            R.append((t, (0, -amp * s, 0)))
        return L, R

    wl, wr = flap(0.8, 24, 8)
    wl2 = [(t + 0.8, v) for t, v in wl[1:]]
    wr2 = [(t + 0.8, v) for t, v in wr[1:]]
    wag = lambda amp, ph: [(i * 0.2, (0, 0, amp * math.sin(i * math.pi / 4 + ph))) for i in range(9)]
    rig.action("idle", {
        "root": {"loc": [(0, (0, 0, 0)), (0.4, (0, 0, 0.03)), (0.8, (0, 0, 0)), (1.2, (0, 0, -0.03)),
                         (1.6, (0, 0, 0))]},
        "wing_l": {"rot": wl + wl2},
        "wing_r": {"rot": wr + wr2},
        "tail1": {"rot": wag(14, 0.0)},
        "tail2": {"rot": wag(22, 1.1)},
        "eye": {"scale": [(0, (1, 1, 1)), (0.8, (1.08, 1.08, 1.08)), (1.6, (1, 1, 1))]},
    }, 1.6)

    rig.action("attack", {
        "root": {"loc": [(0, (0, 0, 0)), (0.5, (0, -0.09, 0.03)), (0.58, (0, 0.12, 0)), (0.9, (0, 0, 0))],
                 "rot": [(0, (0, 0, 0)), (0.5, (-12, 0, 0)), (0.58, (8, 0, 0)), (0.9, (0, 0, 0))]},
        "wing_l": {"rot": [(0, (0, 0, 0)), (0.5, (0, 52, 0)), (0.58, (0, -35, 0)), (0.9, (0, 0, 0))]},
        "wing_r": {"rot": [(0, (0, 0, 0)), (0.5, (0, -52, 0)), (0.58, (0, 35, 0)), (0.9, (0, 0, 0))]},
        "eye": {"scale": [(0, (1, 1, 1)), (0.5, (1.9, 1.9, 1.9)), (0.58, (2.2, 2.2, 2.2)), (0.9, (1, 1, 1))]},
        "tail1": {"rot": [(0, (0, 0, 0)), (0.5, (0, 0, 20)), (0.9, (0, 0, 0))]},
    }, 0.9)

    rig.action("hit", {
        "root": {"loc": [(0, (0, 0, 0)), (0.06, (0, -0.14, 0.02)), (0.3, (0, 0, 0))],
                 "rot": [(0, (0, 0, 0)), (0.06, (-18, 0, 6)), (0.3, (0, 0, 0))]},
        "wing_l": {"rot": [(0, (0, 0, 0)), (0.06, (0, 40, 0)), (0.3, (0, 0, 0))]},
        "wing_r": {"rot": [(0, (0, 0, 0)), (0.06, (0, -40, 0)), (0.3, (0, 0, 0))]},
        "tail2": {"rot": [(0, (0, 0, 0)), (0.08, (0, 0, -35)), (0.3, (0, 0, 0))]},
    }, 0.3)

    rig.action("die", {
        "root": {"loc": [(0, (0, 0, 0)), (0.15, (0, -0.1, 0.1)), (0.9, (0, 0, -0.55))],
                 "rot": [(0, (0, 0, 0)), (0.9, (55, 0, 720))]},
        "wing_l": {"rot": [(0, (0, 0, 0)), (0.25, (0, -45, 0)), (0.9, (0, 85, 0))]},
        "wing_r": {"rot": [(0, (0, 0, 0)), (0.25, (0, 45, 0)), (0.9, (0, -85, 0))]},
        "eye": {"scale": [(0, (1, 1, 1)), (0.15, (2.4, 2.4, 2.4)), (0.9, (0.1, 0.1, 0.1))]},
        "tail1": {"rot": [(0, (0, 0, 0)), (0.9, (35, 0, 30))]},
        "tail2": {"rot": [(0, (0, 0, 0)), (0.9, (40, 0, -30))]},
    }, 1.0)

    rig.bake_actions()
    export(out, "drone", True)


# ==========================================================================
# MODEL: blast door (two sliding leaves)
# ==========================================================================
def build_door(out):
    reset()
    P = palette()
    bones = [
        ("root", (0, 0, 0), None),
        ("leaf_l", (-1.0, 0, 0), "root"),
        ("leaf_r", (1.0, 0, 0), "root"),
    ]
    rig = Rig("DoorRig", bones)

    frame = Part("Frame", P["graphite"])
    for sx in (-1, 1):
        frame.box((sx * 2.3, 0, 2.4), (0.6, 0.7, 4.8), bevel=0.02)
    frame.box((0, 0, 4.5), (5.2, 0.7, 0.6), bevel=0.02)
    rig.skin(frame.build(), "root")

    trim = Part("TrimGlow", P["glow_pink"])
    for sx in (-1, 1):
        for sy in (-1, 1):
            trim.box((sx * 2.3, sy * 0.352, 2.2), (0.08, 0.012, 3.8))
    trim.box((0, 0.352, 4.5), (4.6, 0.012, 0.05))
    trim.box((0, -0.352, 4.5), (4.6, 0.012, 0.05))
    rig.skin(trim.build(), "root")

    sl = Part("StatusLight", P["glow_red"])
    sl.box((0, 0.36, 4.5 - 0.15), (0.40, 0.04, 0.12), bevel=0.004)
    sl.box((0, -0.36, 4.5 - 0.15), (0.40, 0.04, 0.12), bevel=0.004)
    rig.skin(sl.build(), "root")

    for side, bone, sx in (("L", "leaf_l", -1), ("R", "leaf_r", 1)):
        leaf = Part("Leaf" + side, P["steel"])
        leaf.box((sx * 1.0, 0, 2.1), (2.0, 0.2, 4.2), bevel=0.02)
        rig.skin(leaf.build(), bone)
        lg = Part("LeafGlow" + side, P["glow_pink"])
        for z in (0.9, 2.1, 3.3):
            lg.box((sx * 1.0, 0, z), (1.7, 0.214, 0.035))
        rig.skin(lg.build(), bone)

    def slide(sign, a, b):
        return [(0, (0, 0, 0)), (0.9, (sign * 1.9, 0, 0))] if a else [(0, (sign * 1.9, 0, 0)), (0.9, (0, 0, 0))]

    rig.action("open", {"leaf_l": {"loc": slide(-1, True, False)},
                        "leaf_r": {"loc": slide(1, True, False)}}, 0.9)
    # NOTE: rest keys are inserted at t=0 for all bones, so the "close" clip's first
    # key is overwritten below with the open pose (inserted later wins).
    rig.action("close", {"leaf_l": {"loc": slide(-1, False, True)},
                         "leaf_r": {"loc": slide(1, False, True)}}, 0.9)
    rig.bake_actions()
    export(out, "door", True)


# ==========================================================================
# MODEL: pressure plate
# ==========================================================================
def build_plate(out):
    reset()
    P = palette()
    rig = Rig("PlateRig", [("root", (0, 0, 0), None), ("pad", (0, 0, 0.06), "root")])

    base = Part("Base", P["graphite"])
    base.box((0, 0, 0.02), (1.5, 1.5, 0.04), bevel=0.01)
    for sx in (-1, 1):
        base.box((sx * 0.69, 0, 0.05), (0.12, 1.5, 0.07), bevel=0.012)
        base.box((0, sx * 0.69, 0.05), (1.26, 0.12, 0.07), bevel=0.012)
    rig.skin(base.build(), "root")

    pad = Part("Pad", P["pink"])
    pad.box((0, 0, 0.06), (1.2, 1.2, 0.05), bevel=0.012)
    rig.skin(pad.build(), "pad")
    pg = Part("PadGlow", P["glow_pink"])
    pg.box((0, 0, 0.0865), (0.9, 0.9, 0.004))
    rig.skin(pg.build(), "pad")

    rig.action("down", {"pad": {"loc": [(0, (0, 0, 0)), (0.15, (0, 0, -0.045))]}}, 0.15)
    rig.action("up", {"pad": {"loc": [(0, (0, 0, -0.045)), (0.2, (0, 0, 0))]}}, 0.2)
    rig.bake_actions()
    export(out, "plate", True)


# ==========================================================================
# MODEL: wall/console terminal with big button
# ==========================================================================
def build_button(out):
    reset()
    P = palette()
    rig = Rig("ButtonRig", [("root", (0, 0, 0), None), ("btn", (0, 0.02, 1.07), "root")])

    col = Part("Column", P["graphite"])
    col.box((0, 0, 0.5), (0.55, 0.42, 1.0), bevel=0.02)
    col.box((0, 0.02, 1.04), (0.58, 0.40, 0.07), rot=deg(-25, 0, 0), bevel=0.012)
    rig.skin(col.build(), "root")

    scr = Part("Screen", P["glow_teal"])
    scr.box((0, 0.213, 0.7), (0.34, 0.01, 0.16))
    rig.skin(scr.build(), "root")

    ring = Part("BtnRing", P["silver"], smooth=True)
    ring.cyl((0, 0.02, 1.09), 0.115, 0.03, rot=deg(-25, 0, 0), segs=32)
    rig.skin(ring.build(), "root")

    cap = Part("ButtonGlow", P["glow_pink"], smooth=True)
    cap.cyl((0, 0.02, 1.115), 0.085, 0.05, rot=deg(-25, 0, 0), segs=32)
    rig.skin(cap.build(), "btn")

    rig.action("press", {"btn": {"loc": [(0, (0, 0, 0)), (0.08, (0, 0, -0.03)), (0.3, (0, 0, 0))]}}, 0.3)
    rig.bake_actions()
    export(out, "button", True)


# ==========================================================================
# STATIC PROPS
# ==========================================================================
def build_crate(out):
    reset()
    P = palette()
    body = Part("CrateBody", P["graphite"])
    body.box((0, 0, 0.4), (0.8, 0.8, 0.8), bevel=0.03, segs=3)
    body.build()

    frame = Part("CrateFrame", P["lav"])
    h = 0.4
    for a in (-1, 1):
        for b in (-1, 1):
            frame.box((a * h, b * h, 0.4), (0.07, 0.07, 0.82), bevel=0.01)          # verticals
            frame.box((0.0, a * h, 0.4 + b * h), (0.82, 0.07, 0.07), bevel=0.01)    # along X
            frame.box((a * h, 0.0, 0.4 + b * h), (0.07, 0.82, 0.07), bevel=0.01)    # along Y
    frame.build()

    panels = Part("CratePanels", P["pink"])
    s = 0.46
    for sg in (-1, 1):
        panels.box((sg * 0.404, 0, 0.4), (0.012, s, s), bevel=0.004)
        panels.box((0, sg * 0.404, 0.4), (s, 0.012, s), bevel=0.004)
        panels.box((0, 0, 0.4 + sg * 0.404), (s, s, 0.012), bevel=0.004)
    panels.build()

    glow = Part("CrateGlow", P["glow_pink"])
    for sg in (-1, 1):
        glow.box((sg * 0.411, 0, 0.4), (0.004, 0.2, 0.05))
        glow.box((0, sg * 0.411, 0.4), (0.2, 0.004, 0.05))
        glow.box((0, 0, 0.4 + sg * 0.411), (0.2, 0.05, 0.004))
    glow.build()
    export(out, "crate", False)


def pickup_materials():
    import textures as TX
    M = {}
    M["paint"] = pbr_tex("p_can_paint", make_set("p_can_paint", TX.can_paint()), 0.6)
    M["label"] = pbr_tex("p_can_label", make_set("p_can_label", TX.can_label()), 0.5)
    M["alu"] = pbr_tex("p_alu", make_set("p_alu", TX.brushed_steel(256, 31, (0.88, 0.88, 0.92))), 0.7)
    M["gloss"] = pbr_tex("p_candy_gloss", make_set("p_candy_gloss", TX.candy_gloss()), 0.4)
    M["gloss_w"] = pbr_tex("p_candy_white", make_set("p_candy_white", TX.candy_gloss(256, 25, (0.99, 0.96, 0.98))), 0.4)
    M["foil"] = pbr_tex("p_foil", make_set("p_foil", TX.foil_wrapper()), 1.0)
    return M


def build_tea_can(out):
    reset()
    P = palette()
    K = pickup_materials()
    # ~66 mm dia / 170 mm tall (16.2 fl oz) -- the game scales it up for pickups
    body = Part("CanBody", K["paint"], smooth=True, tile=0.1)
    body.cyl((0, 0, 0.083), 0.033, 0.150, segs=32)
    body.build()
    band = Part("CanBand", K["label"], smooth=True, tile=0.1)
    band.cyl((0, 0, 0.083), 0.0335, 0.060, segs=32)
    band.build()
    stripe = Part("CanStripe", P["pink"], smooth=True)
    stripe.cyl((0, 0, 0.115), 0.0338, 0.008, segs=32)
    stripe.cyl((0, 0, 0.051), 0.0338, 0.008, segs=32)
    stripe.build()
    top = Part("CanTop", K["alu"], smooth=True, tile=0.1)
    top.cyl((0, 0, 0.162), 0.031, 0.012, segs=32, r2=0.027)
    top.cyl((0, 0, 0.006), 0.031, 0.012, segs=32)
    top.box((0, 0, 0.1695), (0.016, 0.028, 0.002), bevel=0.0008)
    top.build()
    export(out, "tea_can", False)


def build_candy(out):
    reset()
    P = palette()
    K = pickup_materials()
    core = Part("CandyCore", K["gloss"], smooth=True, tile=0.1)
    core.sphere((0, 0, 0.06), 0.045, scale=(1.5, 1, 1), segs=24)
    core.build()
    stripes = Part("CandyStripes", K["gloss_w"], smooth=True, tile=0.1)
    for i in range(-2, 3):
        stripes.cyl((i * 0.026, 0, 0.06), 0.0455 * math.sqrt(max(0.05, 1 - (i * 0.026 / 0.0675) ** 2)),
                    0.009, rot=deg(0, 90, 0), segs=24)
    stripes.build()
    wr = Part("CandyWrapper", K["foil"], smooth=True, tile=0.05)
    for sx in (-1, 1):
        wr.cyl((sx * 0.075, 0, 0.06), 0.012, 0.03, rot=deg(0, 90, 0), segs=12)
        wr.cyl((sx * 0.105, 0, 0.06), 0.002, 0.034, rot=deg(0, sx * 90, 0), segs=12, r2=0.032)
    wr.build()
    export(out, "candy", False)


def build_shotgun(out):
    """SYSCALL-12 pump shotgun. +Y = forward, Z = up. Receiver sits near the origin."""
    reset()
    P = palette()
    W = weapon_materials()

    bones = [
        ("root", (0, -0.06, -0.04), None),
        ("pump", (0, 0.30, -0.012), "root"),
        ("lhand", (0, 0.30, -0.045), "pump"),
        ("trigger", (0, 0.0, -0.02), "root"),
        ("index", (0.02, -0.03, -0.045), "root"),
        ("shellhand", (0.0, 0.05, -0.12), "root"),
        ("charm", (0, -0.10, -0.12), "root"),
    ]
    rig = Rig("ShotgunRig", bones)
    HOFF = (-0.10, -0.02, -0.26)
    rig.rest["shellhand"] = {"loc": (0.06, -0.10, -0.30), "rot": (0, 0, 0), "scale": (0.001, 0.001, 0.001)}

    tilt = deg(-18, 0, 0)
    GC = Vector((0, -0.10, -0.075))
    Rg = Euler(tilt, "XYZ").to_matrix()

    def gp(x, y, z):
        return tuple(GC + Rg @ Vector((x, y, z)))

    def limb(part, p1, p2, r, segs=14):
        part.rod(p1, p2, r, segs=segs)
        part.sphere(p1, r, segs=14)
        part.sphere(p2, r, segs=14)

    # receiver + ports
    rc = Part("Receiver", W["steel"], tile=0.12)
    rc.box((0, 0.0, 0.0), (0.036, 0.20, 0.050), bevel=0.005, segs=3)
    rig.skin(rc.build(), "root")
    rd = Part("ReceiverDetail", W["detail"], tile=0.05)
    rd.box((0.0185, 0.01, 0.006), (0.002, 0.060, 0.016))                       # ejection port
    rd.box((0, 0.02, -0.0265), (0.020, 0.050, 0.002))                          # loading port
    for i in range(5):
        rd.box((0.0185, -0.045 + i * 0.0045, -0.008), (0.0016, 0.0022, 0.020))  # grip serrations
    rig.skin(rd.build(), "root")
    ra = Part("ReceiverAccent", P["pink"])
    ra.box((0, 0.0, 0.0255), (0.012, 0.18, 0.0015))
    ra.box((0.0182, -0.03, -0.012), (0.0012, 0.08, 0.004))
    rig.skin(ra.build(), "root")

    # barrel, magazine tube, rib, sights
    br = Part("Barrel", W["dark"], tile=0.06, smooth=True)
    br.cyl((0, 0.35, 0.016), 0.0115, 0.52, rot=deg(-90, 0, 0), segs=28)
    rig.skin(br.build(), "root")
    mt = Part("MagTube", W["dark"], tile=0.06, smooth=True)
    mt.cyl((0, 0.30, -0.012), 0.0095, 0.42, rot=deg(-90, 0, 0), segs=24)
    rig.skin(mt.build(), "root")
    cl = Part("Clamps", W["lav"], tile=0.05, smooth=True)
    cl.cyl((0, 0.50, 0.002), 0.0165, 0.012, rot=deg(-90, 0, 0), segs=24)
    cl.cyl((0, 0.59, 0.016), 0.0135, 0.014, rot=deg(-90, 0, 0), segs=24)       # muzzle ring
    cl.cyl((0, 0.115, -0.012), 0.0125, 0.010, rot=deg(-90, 0, 0), segs=24)
    rig.skin(cl.build(), "root")
    rib = Part("Rib", W["steel"], tile=0.08)
    rib.box((0, 0.35, 0.0295), (0.006, 0.50, 0.003), bevel=0.0006)
    rig.skin(rib.build(), "root")
    sg = Part("BeadGlow", P["glow_pink"])
    sg.box((0, 0.585, 0.0335), (0.0035, 0.004, 0.004))
    rig.skin(sg.build(), "root")
    gr = Part("GhostRing", W["dark"], tile=0.04, smooth=True)
    gr.cyl((0, 0.07, 0.036), 0.0105, 0.004, rot=deg(-90, 0, 0), segs=24)
    gr.box((0.0105, 0.07, 0.030), (0.003, 0.004, 0.012))
    gr.box((-0.0105, 0.07, 0.030), (0.003, 0.004, 0.012))
    rig.skin(gr.build(), "root")

    # trigger guard + pistol grip + stock
    fr = Part("Guard", W["polymer"], tile=0.08)
    P0, C, P2 = (0.045, -0.026), (0.052, -0.062), (-0.020, -0.052)
    pts = []
    for i in range(9):
        t = i / 8.0
        pts.append(((1 - t) ** 2 * P0[0] + 2 * (1 - t) * t * C[0] + t * t * P2[0],
                    (1 - t) ** 2 * P0[1] + 2 * (1 - t) * t * C[1] + t * t * P2[1]))
    for a, b in zip(pts, pts[1:]):
        ln = math.hypot(b[0] - a[0], b[1] - a[1])
        ang = math.atan2(b[1] - a[1], b[0] - a[0])
        fr.box((0, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2), (0.014, ln + 0.0012, 0.0045), rot=(ang, 0, 0), bevel=0.0008)
    rig.skin(fr.build(), "root")
    gb = Part("GripBody", W["polymer"], tile=0.08)
    gb.box(gp(0, 0, 0), (0.034, 0.042, 0.105), rot=tilt, bevel=0.007, segs=3)
    gb.box((0, -0.19, -0.002), (0.040, 0.20, 0.064), rot=deg(4, 0, 0), bevel=0.008, segs=3)   # stock
    rig.skin(gb.build(), "root")
    gpn = Part("GripPanels", W["rubber"], tile=0.06)
    for sx in (-1, 1):
        gpn.box(gp(sx * 0.0175, 0, -0.002), (0.0025, 0.036, 0.09), rot=tilt, bevel=0.001)
    gpn.box((0, -0.295, -0.002), (0.044, 0.012, 0.070), rot=deg(4, 0, 0), bevel=0.003)          # recoil pad
    rig.skin(gpn.build(), "root")

    tr = Part("Trigger", W["steel"], tile=0.04)
    tr.box((0, 0.012, -0.040), (0.004, 0.007, 0.022), rot=deg(12, 0, 0), bevel=0.0008)
    rig.skin(tr.build(), "trigger")

    # pump forend (slides)
    pf = Part("Forend", W["polymer"], tile=0.08)
    pf.box((0, 0.30, -0.012), (0.046, 0.17, 0.042), bevel=0.012, segs=3)
    rig.skin(pf.build(), "pump")
    pd = Part("ForendGrooves", W["rubber"], tile=0.06)
    for i in range(7):
        pd.box((0, 0.235 + i * 0.022, -0.012), (0.0472, 0.008, 0.044), bevel=0.002)
    rig.skin(pd.build(), "pump")
    pa = Part("ForendAccent", W["lav"], tile=0.05)
    pa.box((0, 0.388, -0.012), (0.048, 0.006, 0.046), bevel=0.002)
    pa.box((0, 0.212, -0.012), (0.048, 0.006, 0.046), bevel=0.002)
    rig.skin(pa.build(), "pump")

    # shooting hand + sleeve
    hand = Part("Hand", W["skin"], smooth=True, tile=0.1)
    hand.box(gp(0.0, -0.030, -0.015), (0.040, 0.030, 0.075), rot=tilt, bevel=0.010, segs=3)
    for z in (-0.020, -0.038, -0.056):
        limb(hand, gp(-0.018, 0.027, z), gp(0.017, 0.027, z), 0.0085)
    limb(hand, gp(-0.030, -0.030, 0.015), gp(-0.018, 0.018, 0.026), 0.009)            # thumb over the tang
    rig.skin(hand.build(), "root")
    idx = Part("IndexFinger", W["skin"], smooth=True, tile=0.1)
    limb(idx, (0.02, -0.030, -0.045), (0.016, -0.014, -0.046), 0.0078)
    limb(idx, (0.016, -0.014, -0.046), (0.006, 0.006, -0.044), 0.0072)
    rig.skin(idx.build(), "index")
    sl = Part("Sleeve", W["knit_pink"], smooth=True, tile=0.12)
    sl.cyl((0, -0.20, -0.095), 0.034, 0.17, rot=deg(-90 - 14, 0, 0), segs=28)
    sl.cyl((0, -0.30, -0.12), 0.048, 0.12, rot=deg(-90 - 14, 0, 0), segs=28, r2=0.034)
    rig.skin(sl.build(), "root")
    cf = Part("SleeveCuff", W["knit_cream"], smooth=True, tile=0.12)
    for i in range(4):
        cf.cyl((0, -0.135 - i * 0.0072, -0.082 - i * 0.0018), 0.0385, 0.0066, rot=deg(-90 - 14, 0, 0), segs=28)
    rig.skin(cf.build(), "root")

    # support hand on the forend (rides with the pump)
    lh = Part("LHand", W["skin"], smooth=True, tile=0.1)
    lh.box((0, 0.30, -0.048), (0.050, 0.075, 0.030), bevel=0.010, segs=3)              # palm cupping the forend
    for y in (0.275, 0.298, 0.321):
        limb(lh, (-0.024, y, -0.030), (-0.026, y, -0.004), 0.0085)                       # fingers up the left side
    limb(lh, (0.024, 0.27, -0.040), (0.024, 0.285, -0.004), 0.0095)                      # thumb on the right
    rig.skin(lh.build(), "lhand")
    ls = Part("LSleeve", W["knit_pink"], smooth=True, tile=0.12)
    ls.rod(Vector((0.0, 0.26, -0.052)), Vector((-0.05, 0.02, -0.17)), 0.036, segs=28)
    rig.skin(ls.build(), "lhand")

    # shell + loading hand (parked scaled to nothing)
    shp = Part("ShellHull", P["glow_red"], smooth=True)
    shp.cyl((0, 0.0, 0.0), 0.0100, 0.040, rot=deg(-90, 0, 0), segs=20)
    rig.skin(shp.build(), "shellhand")
    shb = Part("ShellBrass", W["steel"], tile=0.04, smooth=True)
    shb.cyl((0, -0.0245, 0.0), 0.0104, 0.011, rot=deg(-90, 0, 0), segs=20)
    rig.skin(shb.build(), "shellhand")
    sh_h = Part("ShellHand", W["skin"], smooth=True, tile=0.1)
    sh_h.box((0.0, -0.02, -0.030), (0.040, 0.050, 0.030), bevel=0.010, segs=3)
    limb(sh_h, (-0.018, 0.005, -0.012), (0.018, 0.005, -0.012), 0.0085)
    limb(sh_h, (-0.018, -0.012, -0.014), (0.018, -0.012, -0.014), 0.0085)
    rig.skin(sh_h.build(), "shellhand")
    shs = Part("ShellSleeve", W["knit_pink"], smooth=True, tile=0.12)
    shs.rod(Vector((0.0, -0.04, -0.045)), Vector((0.05, -0.16, -0.22)), 0.034, segs=28)
    rig.skin(shs.build(), "shellhand")

    ch = Part("CharmChain", P["silver"])
    ch.rod((0, -0.10, -0.12), (0, -0.104, -0.146), 0.0012, segs=6)
    rig.skin(ch.build(), "charm")
    ht = Part("CharmHeart", P["glow_pink"], smooth=True)
    ht.heart((0, -0.105, -0.156), 0.015, thickness=0.004)
    rig.skin(ht.build(), "charm")

    rig.attach(empty("Muzzle", (0, 0.60, 0.016)))

    # ============================ animations ======================================
    Z3 = (0, 0, 0)
    PB = (0, -0.095, 0)          # pump fully back
    HB = lambda: (0, -0.095, 0)

    rig.action("idle", {
        "root": {"loc": [(0, Z3), (1.6, (0.0006, 0, 0.002)), (3.2, Z3)],
                 "rot": [(0, Z3), (1.6, (0.6, 0.2, 0.3)), (3.2, Z3)]},
        "charm": {"rot": [(0, Z3), (0.8, (7, 0, 4)), (1.6, Z3), (2.4, (-7, 0, -4)), (3.2, Z3)]},
    }, 3.2)

    rig.action("draw", {
        "root": {"loc": [(0, (0.06, -0.08, -0.34)), (0.42, (-0.003, 0.01, 0.008)), (0.56, (0.001, -0.002, -0.001)), (0.7, Z3)],
                 "rot": [(0, (-66, 12, 28)), (0.42, (5, -2, -2.5)), (0.56, (-1, 0.5, 0.5)), (0.7, Z3)]},
        "pump": {"loc": [(0, Z3), (0.4, Z3), (0.5, PB), (0.64, Z3), (0.7, Z3)]},
        "charm": {"rot": [(0, (45, 0, 16)), (0.42, (-20, 0, -8)), (0.7, Z3)]},
    }, 0.7)

    rig.action("fire", {
        "root": {"loc": [(0, Z3), (0.035, (0, -0.075, 0.004)), (0.22, (0, -0.012, 0.001)), (0.45, Z3)],
                 "rot": [(0, Z3), (0.035, (11, 0, 0.8)), (0.22, (3, 0, 0.2)), (0.45, Z3)]},
        "trigger": {"rot": [(0, Z3), (0.02, (-20, 0, 0)), (0.2, Z3), (0.45, Z3)]},
        "index": {"rot": [(0, Z3), (0.02, (-14, 0, 0)), (0.2, Z3), (0.45, Z3)]},
        "charm": {"rot": [(0, Z3), (0.05, (-34, 0, 0)), (0.3, (10, 0, 2)), (0.45, Z3)]},
    }, 0.45)

    rig.action("pump", {
        "pump": {"loc": [(0, Z3), (0.06, Z3), (0.22, PB), (0.30, PB), (0.46, Z3), (0.52, Z3)]},
        "root": {"rot": [(0, Z3), (0.2, (-1.5, 0, 0.3)), (0.3, (-1.5, 0, 0.3)), (0.46, (0.4, 0, 0)), (0.52, Z3)]},
        "charm": {"rot": [(0, Z3), (0.22, (14, 0, 0)), (0.46, (-8, 0, 0)), (0.52, Z3)]},
    }, 0.52)

    rig.action("dry", {
        "trigger": {"rot": [(0, Z3), (0.03, (-20, 0, 0)), (0.15, Z3), (0.2, Z3)]},
        "index": {"rot": [(0, Z3), (0.03, (-14, 0, 0)), (0.15, Z3), (0.2, Z3)]},
        "root": {"rot": [(0, Z3), (0.03, (0.8, 0, 0)), (0.12, Z3), (0.2, Z3)]},
    }, 0.2)

    TILT = (-6, 0, -34)      # gun rolled toward the player so the loading port faces the shell hand
    TLOC = (-0.012, 0.0, 0.01)
    HAND_OUT = (0.0, -0.10, -0.26)
    rig.action("reload_start", {
        "root": {"loc": [(0, Z3), (0.35, TLOC), (0.4, TLOC)],
                 "rot": [(0, Z3), (0.35, TILT), (0.4, TILT)]},
        "lhand": {"loc": [(0, Z3), (0.18, Z3), (0.35, HAND_OUT), (0.4, HAND_OUT)]},
    }, 0.4)

    rig.action("reload_shell", {
        "root": {"loc": [(0, TLOC), (0.55, TLOC)], "rot": [(0, TILT), (0.55, TILT)]},
        "lhand": {"loc": [(0, HAND_OUT), (0.55, HAND_OUT)]},
        "shellhand": {"loc": [(0, (0.06, -0.10, -0.30)), (0.17, (0.004, 0.04, -0.075)), (0.28, (0.0, 0.05, -0.052)),
                              (0.36, (0.004, 0.05, -0.062)), (0.55, (0.06, -0.10, -0.30))],
                      "rot": [(0, Z3), (0.28, (6, 0, 0)), (0.55, Z3)],
                      "scale": [(0, (1, 1, 1)), (0.55, (1, 1, 1))]},
        "charm": {"rot": [(0, Z3), (0.28, (-10, 0, 0)), (0.55, Z3)]},
    }, 0.55)

    rig.action("reload_end", {
        "root": {"loc": [(0, TLOC), (0.35, Z3), (0.4, Z3)], "rot": [(0, TILT), (0.35, Z3), (0.4, Z3)]},
        "lhand": {"loc": [(0, HAND_OUT), (0.15, HAND_OUT), (0.35, Z3), (0.4, Z3)]},
    }, 0.4)

    rig.action("inspect", {
        "root": {"loc": [(0, Z3), (0.5, (-0.03, 0.02, 0.0)), (2.4, (-0.03, 0.02, 0.0)), (3.0, Z3)],
                 "rot": [(0, Z3), (0.5, (-8, 0, 40)), (1.2, (-8, 12, 78)), (1.9, (4, -10, 60)), (2.4, (0, 0, 38)), (3.0, Z3)]},
        "lhand": {"loc": [(0, Z3), (0.4, HAND_OUT), (2.3, HAND_OUT), (3.0, Z3)]},
        "pump": {"loc": [(0, Z3), (2.3, Z3), (2.4, Z3)]},
        "charm": {"rot": [(0, Z3), (1.0, (30, 0, 25)), (2.0, (-25, 0, -20)), (3.0, Z3)]},
    }, 3.0)

    rig.bake_actions()
    export(out, "shotgun", True)


def build_portal_gun(out):
    """ASHPD-7 handheld portal device: lavender-and-white body, three prongs around a glowing orb."""
    reset()
    P = palette()
    W = weapon_materials()
    bones = [
        ("root", (0, -0.02, -0.03), None),
        ("orb", (0, 0.20, 0.0), "root"),
        ("prongs", (0, 0.16, 0.0), "root"),
        ("index", (0.02, -0.03, -0.045), "root"),
        ("charm", (0, -0.075, -0.09), "root"),
    ]
    rig = Rig("PortalGunRig", bones)

    tilt = deg(-14, 0, 0)
    GC = Vector((0, -0.045, -0.062))
    Rg = Euler(tilt, "XYZ").to_matrix()

    def gp(x, y, z):
        return tuple(GC + Rg @ Vector((x, y, z)))

    def limb(part, p1, p2, r, segs=14):
        part.rod(p1, p2, r, segs=segs)
        part.sphere(p1, r, segs=14)
        part.sphere(p2, r, segs=14)

    body = Part("Body", W["lav"], tile=0.1, smooth=True)
    body.sphere((0, 0.04, 0.0), 0.052, scale=(0.9, 1.9, 0.9), segs=32)
    rig.skin(body.build(), "root")
    shell = Part("Shell", W["steel"], tile=0.1, smooth=True)
    shell.cyl((0, 0.145, 0.0), 0.040, 0.06, rot=deg(-90, 0, 0), segs=32, r2=0.030)
    shell.cyl((0, -0.03, 0.036), 0.012, 0.09, rot=deg(-90, 0, 0), segs=20)         # top spine
    rig.skin(shell.build(), "root")
    trim = Part("Trim", P["pink"])
    for yy in (0.0, 0.03, 0.06):
        trim.cyl((0, yy, 0.0), 0.0545, 0.004, rot=deg(-90, 0, 0), segs=32)
    rig.skin(trim.build(), "root")
    dark = Part("Dark", W["dark"], tile=0.06, smooth=True)
    dark.cyl((0, 0.178, 0.0), 0.0285, 0.016, rot=deg(-90, 0, 0), segs=32)
    dark.box((0.0535, 0.045, 0.004), (0.002, 0.05, 0.018))
    dark.box((-0.0535, 0.045, 0.004), (0.002, 0.05, 0.018))
    rig.skin(dark.build(), "root")

    pr = Part("Prongs", W["steel"], tile=0.06)
    for k in range(3):
        a = math.radians(90 + k * 120)
        x, z = math.cos(a) * 0.034, math.sin(a) * 0.034
        pr.rod((x, 0.185, z), (x * 0.55, 0.275, z * 0.55), 0.0065, segs=10)
        pr.sphere((x * 0.55, 0.275, z * 0.55), 0.0075, segs=10)
    rig.skin(pr.build(), "prongs")
    orb = Part("Orb", P["glow_mauve"], smooth=True)
    orb.sphere((0, 0.225, 0.0), 0.021, segs=24)
    rig.skin(orb.build(), "orb")
    ol = Part("OrbHalo", P["glow_teal"], smooth=True)
    ol.cyl((0, 0.19, 0.0), 0.0165, 0.006, rot=deg(-90, 0, 0), segs=24)
    rig.skin(ol.build(), "orb")

    grip = Part("Grip", W["polymer"], tile=0.08)
    grip.box(gp(0, 0, 0), (0.032, 0.040, 0.092), rot=tilt, bevel=0.007, segs=3)
    rig.skin(grip.build(), "root")
    gpn = Part("GripPanels", W["rubber"], tile=0.06)
    for sx in (-1, 1):
        gpn.box(gp(sx * 0.0165, 0, 0), (0.0025, 0.034, 0.08), rot=tilt, bevel=0.001)
    rig.skin(gpn.build(), "root")
    guard = Part("Guard", W["lav"], tile=0.06)
    guard.box((0, 0.03, -0.038), (0.012, 0.075, 0.004), bevel=0.001)
    guard.box((0, 0.065, -0.026), (0.012, 0.004, 0.026), bevel=0.001)
    rig.skin(guard.build(), "root")

    hand = Part("Hand", W["skin"], smooth=True, tile=0.1)
    hand.box(gp(0.0, -0.028, 0.0), (0.040, 0.030, 0.072), rot=tilt, bevel=0.010, segs=3)
    for z in (-0.020, -0.038, -0.056):
        limb(hand, gp(-0.017, 0.025, z + 0.02), gp(0.016, 0.025, z + 0.02), 0.0082)
    limb(hand, gp(-0.030, -0.030, 0.012), gp(-0.018, 0.015, 0.024), 0.0088)
    rig.skin(hand.build(), "root")
    idx = Part("IndexFinger", W["skin"], smooth=True, tile=0.1)
    limb(idx, (0.02, -0.030, -0.045), (0.016, -0.012, -0.040), 0.0075)
    limb(idx, (0.016, -0.012, -0.040), (0.008, 0.012, -0.036), 0.007)
    rig.skin(idx.build(), "index")
    sl = Part("Sleeve", W["knit_pink"], smooth=True, tile=0.12)
    sl.cyl((0, -0.155, -0.075), 0.033, 0.16, rot=deg(-90 - 12, 0, 0), segs=28)
    sl.cyl((0, -0.245, -0.098), 0.047, 0.11, rot=deg(-90 - 12, 0, 0), segs=28, r2=0.033)
    rig.skin(sl.build(), "root")
    cf = Part("SleeveCuff", W["knit_cream"], smooth=True, tile=0.12)
    for i in range(4):
        cf.cyl((0, -0.095 - i * 0.007, -0.062 - i * 0.0015), 0.0375, 0.0065, rot=deg(-90 - 12, 0, 0), segs=28)
    rig.skin(cf.build(), "root")
    ch = Part("CharmChain", P["silver"])
    ch.rod((0, -0.075, -0.09), (0, -0.079, -0.116), 0.0012, segs=6)
    rig.skin(ch.build(), "charm")
    ht = Part("CharmHeart", P["glow_pink"], smooth=True)
    ht.heart((0, -0.08, -0.126), 0.014, thickness=0.004)
    rig.skin(ht.build(), "charm")
    rig.attach(empty("Muzzle", (0, 0.225, 0.0)))

    Z3 = (0, 0, 0)
    rig.action("idle", {
        "root": {"loc": [(0, Z3), (1.5, (0.0005, 0, 0.0018)), (3.0, Z3)],
                 "rot": [(0, Z3), (1.5, (0.6, 0.2, 0.3)), (3.0, Z3)]},
        "orb": {"scale": [(0, (1, 1, 1)), (0.75, (1.18, 1.18, 1.18)), (1.5, (1, 1, 1)), (2.25, (1.18, 1.18, 1.18)), (3.0, (1, 1, 1))]},
        "prongs": {"rot": [(0, Z3), (1.5, (0, 3, 0)), (3.0, Z3)]},
        "charm": {"rot": [(0, Z3), (0.75, (6, 0, 4)), (1.5, Z3), (2.25, (-6, 0, -4)), (3.0, Z3)]},
    }, 3.0)
    rig.action("draw", {
        "root": {"loc": [(0, (0.05, -0.06, -0.30)), (0.34, (-0.002, 0.008, 0.006)), (0.46, (0.001, -0.002, -0.001)), (0.6, Z3)],
                 "rot": [(0, (-62, 14, 26)), (0.34, (5, -2, -2.5)), (0.46, (-1, 0.5, 0.5)), (0.6, Z3)]},
        "orb": {"scale": [(0, (0.1, 0.1, 0.1)), (0.45, (1.4, 1.4, 1.4)), (0.6, (1, 1, 1))]},
        "charm": {"rot": [(0, (45, 0, 16)), (0.34, (-20, 0, -8)), (0.6, Z3)]},
    }, 0.6)
    rig.action("fire", {
        "root": {"loc": [(0, Z3), (0.04, (0, -0.03, 0.003)), (0.3, (0, -0.006, 0.0)), (0.5, Z3)],
                 "rot": [(0, Z3), (0.04, (7, 0, 0.6)), (0.3, (1.5, 0, 0)), (0.5, Z3)]},
        "orb": {"scale": [(0, (1, 1, 1)), (0.04, (2.1, 2.1, 2.1)), (0.18, (0.8, 0.8, 0.8)), (0.5, (1, 1, 1))]},
        "prongs": {"rot": [(0, Z3), (0.04, (0, 22, 0)), (0.3, (0, -6, 0)), (0.5, Z3)]},
        "index": {"rot": [(0, Z3), (0.02, (-12, 0, 0)), (0.2, Z3), (0.5, Z3)]},
        "charm": {"rot": [(0, Z3), (0.05, (-28, 0, 0)), (0.3, (8, 0, 2)), (0.5, Z3)]},
    }, 0.5)
    rig.action("inspect", {
        "root": {"loc": [(0, Z3), (0.5, (-0.03, 0.02, 0.0)), (2.0, (-0.03, 0.02, 0.0)), (2.6, Z3)],
                 "rot": [(0, Z3), (0.5, (-6, 0, 35)), (1.1, (-6, 14, 85)), (1.7, (4, -12, 55)), (2.0, (0, 0, 30)), (2.6, Z3)]},
        "prongs": {"rot": [(0, Z3), (1.0, (0, 360, 0)), (2.6, (0, 360, 0))]},
        "orb": {"scale": [(0, (1, 1, 1)), (1.1, (1.5, 1.5, 1.5)), (2.6, (1, 1, 1))]},
        "charm": {"rot": [(0, Z3), (1.0, (30, 0, 25)), (1.8, (-25, 0, -20)), (2.6, Z3)]},
    }, 2.6)
    rig.bake_actions()
    export(out, "portal_gun", True)


def build_player(out):
    """Sven, the 19yo pastel imp: full body, ~1.72 m, feet at the origin, facing +Y (Godot -Z)."""
    reset()
    P = palette()
    W = weapon_materials()

    bones = [
        ("root", (0, 0, 0), None),
        ("hips", (0, 0, 0.90), "root"),
        ("spine", (0, 0, 1.00), "hips"),
        ("head", (0, 0, 1.46), "spine"),
        ("arm_l", (-0.22, 0, 1.40), "spine"),
        ("forearm_l", (-0.22, 0, 1.12), "arm_l"),
        ("arm_r", (0.22, 0, 1.40), "spine"),
        ("forearm_r", (0.22, 0, 1.12), "arm_r"),
        ("leg_l", (-0.095, 0, 0.90), "hips"),
        ("shin_l", (-0.095, 0, 0.49), "leg_l"),
        ("leg_r", (0.095, 0, 0.90), "hips"),
        ("shin_r", (0.095, 0, 0.49), "leg_r"),
        ("tail", (0, -0.12, 0.92), "hips"),
        ("tail2", (0, -0.30, 0.86), "tail"),
    ]
    rig = Rig("SvenRig", bones)

    skin_m = W["skin"]
    hair_m = mat("s_hair", "#f5a8d4", 0.0, 0.45)
    hair_d = mat("s_hair_d", "#e58cc0", 0.0, 0.5)
    eye_m = mat("s_eye", "#1e1e2e", 0.0, 0.2)
    iris = mat("s_iris", "#94e2d5", 0.0, 0.2, "#94e2d5", 1.5)
    blush = mat("s_blush", "#f2a3bc", 0.0, 0.6)

    # ---------------- head ----------------
    hd = Part("Head", skin_m, smooth=True, tile=0.2)
    hd.sphere((0, 0, 1.58), 0.105, scale=(0.95, 1.0, 1.08), segs=32)
    hd.sphere((0, 0.04, 1.535), 0.07, scale=(1.0, 0.8, 0.9), segs=20)            # soft jaw
    rig.skin(hd.build(), "head")
    ey = Part("Eyes", eye_m, smooth=True)
    ir = Part("Iris", iris, smooth=True)
    bl = Part("Blush", blush, smooth=True)
    for sx in (-1, 1):
        ey.sphere((sx * 0.042, 0.092, 1.585), 0.015, scale=(0.8, 0.4, 1.3), segs=14)
        ir.sphere((sx * 0.042, 0.099, 1.587), 0.008, scale=(0.8, 0.3, 1.0), segs=12)
        bl.sphere((sx * 0.062, 0.082, 1.552), 0.017, scale=(1.2, 0.3, 0.7), segs=12)
    rig.skin(ey.build(), "head")
    rig.skin(ir.build(), "head")
    rig.skin(bl.build(), "head")
    hr = Part("Hair", hair_m, smooth=True, tile=0.2)
    hr.sphere((0, -0.012, 1.60), 0.118, scale=(1.0, 1.02, 1.0), segs=32)
    hr.sphere((0, 0.075, 1.668), 0.07, scale=(1.5, 0.7, 0.5), segs=20)             # fringe
    for sx in (-1, 1):
        hr.sphere((sx * 0.105, 0.0, 1.55), 0.036, scale=(0.7, 0.9, 1.9), segs=14)  # side locks
    rig.skin(hr.build(), "head")
    hrd = Part("HairBack", hair_d, smooth=True, tile=0.2)
    hrd.sphere((0, -0.075, 1.54), 0.07, scale=(1.35, 0.9, 1.45), segs=20)
    rig.skin(hrd.build(), "head")
    hn = Part("Horns", W["lav"], smooth=True, tile=0.1)
    for sx in (-1, 1):
        hn.cyl((sx * 0.07, 0.01, 1.70), 0.017, 0.085, rot=deg(10, sx * 24, 0), segs=14, r2=0.003)
    rig.skin(hn.build(), "head")
    ea = Part("Ears", skin_m, smooth=True)
    for sx in (-1, 1):
        ea.cyl((sx * 0.112, 0.0, 1.585), 0.016, 0.06, rot=deg(0, sx * 90 - 12 * sx, 18 * sx), segs=10, r2=0.004)
    rig.skin(ea.build(), "head")

    # ---------------- torso ----------------
    ne = Part("Neck", skin_m, smooth=True, tile=0.2)
    ne.cyl((0, 0, 1.455), 0.036, 0.07, segs=16)
    rig.skin(ne.build(), "spine")
    tr = Part("Cardigan", W["knit_pink"], smooth=True, tile=0.25)
    tr.cyl((0, 0, 1.19), 0.135, 0.34, segs=28, r2=0.115)
    tr.sphere((0, 0, 1.36), 0.13, scale=(1.18, 0.82, 0.55), segs=24)              # shoulders
    rig.skin(tr.build(), "spine")
    hem = Part("CardiHem", W["knit_cream"], smooth=True, tile=0.25)
    hem.cyl((0, 0, 1.015), 0.141, 0.035, segs=28)
    hem.box((0, 0.114, 1.20), (0.026, 0.01, 0.34), bevel=0.003)                   # button band
    rig.skin(hem.build(), "spine")
    bt = Part("Buttons", P["glow_pink"], smooth=True)
    for k in range(4):
        bt.sphere((0, 0.124, 1.10 + k * 0.07), 0.009, segs=8)
    rig.skin(bt.build(), "spine")
    sk = Part("Shorts", W["dark"], smooth=True, tile=0.25)
    sk.cyl((0, 0, 0.93), 0.142, 0.15, segs=28, r2=0.135)
    rig.skin(sk.build(), "hips")
    bk = Part("Belt", P["pink"], smooth=True)
    bk.cyl((0, 0, 0.995), 0.145, 0.02, segs=28)
    rig.skin(bk.build(), "hips")

    # ---------------- arms ----------------
    for sd, sx in (("l", -1), ("r", 1)):
        ua = Part("UpperArm_" + sd, W["knit_pink"], smooth=True, tile=0.2)
        ua.rod((sx * 0.22, 0, 1.37), (sx * 0.225, 0, 1.13), 0.044, segs=18)
        ua.sphere((sx * 0.22, 0, 1.38), 0.05, segs=16)
        rig.skin(ua.build(), "arm_" + sd)
        fa = Part("Forearm_" + sd, W["knit_pink"], smooth=True, tile=0.2)
        fa.rod((sx * 0.225, 0, 1.12), (sx * 0.225, 0, 0.92), 0.038, segs=18)
        rig.skin(fa.build(), "forearm_" + sd)
        cf = Part("Cuff_" + sd, W["knit_cream"], smooth=True, tile=0.2)
        cf.cyl((sx * 0.225, 0, 0.935), 0.043, 0.04, segs=20)
        rig.skin(cf.build(), "forearm_" + sd)
        hdp = Part("Hand_" + sd, skin_m, smooth=True, tile=0.2)
        hdp.sphere((sx * 0.225, 0.005, 0.87), 0.036, scale=(0.9, 1.0, 1.3), segs=16)
        rig.skin(hdp.build(), "forearm_" + sd)

    # ---------------- legs ----------------
    for sd, sx in (("l", -1), ("r", 1)):
        th = Part("Thigh_" + sd, W["knit_cream"], smooth=True, tile=0.2)        # thigh-high socks
        th.rod((sx * 0.095, 0, 0.84), (sx * 0.095, 0, 0.5), 0.062, segs=20)
        th.sphere((sx * 0.095, 0, 0.5), 0.062, segs=16)
        rig.skin(th.build(), "leg_" + sd)
        tb = Part("ThighBand_" + sd, W["lav"], smooth=True, tile=0.2)
        tb.cyl((sx * 0.095, 0, 0.775), 0.066, 0.03, segs=20)
        rig.skin(tb.build(), "leg_" + sd)
        sh = Part("Shin_" + sd, W["knit_cream"], smooth=True, tile=0.2)
        sh.rod((sx * 0.095, 0, 0.5), (sx * 0.095, 0, 0.12), 0.05, segs=20)
        rig.skin(sh.build(), "shin_" + sd)
        bo = Part("Boot_" + sd, W["polymer"], smooth=True, tile=0.2)
        bo.cyl((sx * 0.095, 0, 0.12), 0.06, 0.2, segs=20, r2=0.058)
        bo.box((sx * 0.095, 0.055, 0.04), (0.105, 0.2, 0.08), bevel=0.025, segs=3)
        rig.skin(bo.build(), "shin_" + sd)
        bs = Part("Sole_" + sd, P["pink"], smooth=True)
        bs.box((sx * 0.095, 0.052, 0.012), (0.11, 0.215, 0.024), bevel=0.01, segs=2)
        rig.skin(bs.build(), "shin_" + sd)

    # ---------------- tail ----------------
    t1 = Part("Tail1", P["graphite"], smooth=True)
    t1.rod((0, -0.12, 0.92), (0, -0.30, 0.86), 0.018, segs=12)
    rig.skin(t1.build(), "tail")
    t2 = Part("Tail2", P["graphite"], smooth=True)
    t2.rod((0, -0.30, 0.86), (0, -0.46, 0.92), 0.014, segs=12)
    rig.skin(t2.build(), "tail2")
    th2 = Part("TailHeart", P["glow_pink"], smooth=True)
    th2.heart((0, -0.50, 0.95), 0.07, rot=deg(-90, 0, 0), thickness=0.02)
    rig.skin(th2.build(), "tail2")

    # ============================ animations ======================================
    Z3 = (0, 0, 0)

    def cyc(period, steps, fn):
        return [(i * period / steps, fn(i / steps * 2 * math.pi)) for i in range(steps + 1)]

    def gait(period, swing, knee, arm, bob, lean):
        S = 8
        sn = math.sin
        tracks = {
            "hips": {"loc": cyc(period, S, lambda a: (0, 0, -bob * abs(sn(a)))),
                     "rot": cyc(period, S, lambda a: (lean, 0, 2.5 * sn(a)))},
            "spine": {"rot": cyc(period, S, lambda a: (lean * 0.5, 0, -3 * sn(a)))},
            "leg_l": {"rot": cyc(period, S, lambda a: (swing * sn(a), 0, 0))},
            "leg_r": {"rot": cyc(period, S, lambda a: (-swing * sn(a), 0, 0))},
            "shin_l": {"rot": cyc(period, S, lambda a: (-knee * max(0.0, -sn(a + 0.7)) - 4, 0, 0))},
            "shin_r": {"rot": cyc(period, S, lambda a: (-knee * max(0.0, sn(a + 0.7)) - 4, 0, 0))},
            "arm_l": {"rot": cyc(period, S, lambda a: (-arm * sn(a), 0, -3))},
            "arm_r": {"rot": cyc(period, S, lambda a: (arm * sn(a), 0, 3))},
            "forearm_l": {"rot": cyc(period, S, lambda a: (-(8 + arm * 0.5 * (1 + sn(a))), 0, 0))},
            "forearm_r": {"rot": cyc(period, S, lambda a: (-(8 + arm * 0.5 * (1 - sn(a))), 0, 0))},
            "tail": {"rot": cyc(period, S, lambda a: (8 + 6 * sn(a * 2), 0, 14 * sn(a)))},
            "tail2": {"rot": cyc(period, S, lambda a: (0, 0, 22 * sn(a - 0.9)))},
            "head": {"rot": cyc(period, S, lambda a: (-lean * 0.6, 0, 2 * sn(a)))},
        }
        return tracks

    rig.action("idle", {
        "hips": {"loc": [(0, Z3), (1.5, (0, 0, -0.006)), (3.0, Z3)]},
        "spine": {"rot": [(0, Z3), (1.5, (1.5, 0, 0.6)), (3.0, Z3)]},
        "head": {"rot": [(0, Z3), (0.9, (0, 0, 4)), (1.8, (1.5, 0, -3)), (3.0, Z3)]},
        "arm_l": {"rot": [(0, (0, 0, -3)), (1.5, (1.5, 0, -4)), (3.0, (0, 0, -3))]},
        "arm_r": {"rot": [(0, (0, 0, 3)), (1.5, (1.5, 0, 4)), (3.0, (0, 0, 3))]},
        "forearm_l": {"rot": [(0, (-6, 0, 0)), (3.0, (-6, 0, 0))]},
        "forearm_r": {"rot": [(0, (-6, 0, 0)), (3.0, (-6, 0, 0))]},
        "tail": {"rot": [(0, (8, 0, 0)), (0.75, (8, 0, 14)), (1.5, (8, 0, 0)), (2.25, (8, 0, -14)), (3.0, (8, 0, 0))]},
        "tail2": {"rot": [(0, Z3), (0.75, (0, 0, 24)), (1.5, Z3), (2.25, (0, 0, -24)), (3.0, Z3)]},
    }, 3.0)
    rig.action("walk", gait(0.9, 26, 38, 20, 0.025, 3), 0.9)
    rig.action("run", gait(0.55, 42, 70, 38, 0.045, 9), 0.55)

    CR = {
        "hips": {"loc": [(0, (0, 0.02, -0.40)), (1.0, (0, 0.02, -0.40))], "rot": [(0, (8, 0, 0)), (1.0, (8, 0, 0))]},
        "leg_l": {"rot": [(0, (78, 0, 0)), (1.0, (78, 0, 0))]},
        "leg_r": {"rot": [(0, (78, 0, 0)), (1.0, (78, 0, 0))]},
        "shin_l": {"rot": [(0, (-110, 0, 0)), (1.0, (-110, 0, 0))]},
        "shin_r": {"rot": [(0, (-110, 0, 0)), (1.0, (-110, 0, 0))]},
        "spine": {"rot": [(0, (12, 0, 0)), (1.0, (12, 0, 0))]},
        "head": {"rot": [(0, (-14, 0, 0)), (1.0, (-14, 0, 0))]},
        "arm_l": {"rot": [(0, (-24, 0, -4)), (1.0, (-24, 0, -4))]},
        "arm_r": {"rot": [(0, (-24, 0, 4)), (1.0, (-24, 0, 4))]},
        "forearm_l": {"rot": [(0, (-50, 0, 0)), (1.0, (-50, 0, 0))]},
        "forearm_r": {"rot": [(0, (-50, 0, 0)), (1.0, (-50, 0, 0))]},
        "tail": {"rot": [(0, (20, 0, 0)), (0.5, (20, 0, 12)), (1.0, (20, 0, 0))]},
    }
    rig.action("crouch", CR, 1.0)
    cw = {k: {"rot": list(v["rot"]), "loc": list(v.get("loc", []))} for k, v in CR.items()}
    cw["leg_l"] = {"rot": cyc(0.9, 8, lambda a: (78 + 22 * math.sin(a), 0, 0))}
    cw["leg_r"] = {"rot": cyc(0.9, 8, lambda a: (78 - 22 * math.sin(a), 0, 0))}
    cw["shin_l"] = {"rot": cyc(0.9, 8, lambda a: (-110 - 14 * max(0.0, -math.sin(a)), 0, 0))}
    cw["shin_r"] = {"rot": cyc(0.9, 8, lambda a: (-110 - 14 * max(0.0, math.sin(a)), 0, 0))}
    cw["hips"] = {"loc": cyc(0.9, 8, lambda a: (0, 0.02, -0.40 - 0.015 * abs(math.sin(a)))), "rot": [(0, (8, 0, 0)), (0.9, (8, 0, 0))]}
    for k in ("spine", "head", "arm_l", "arm_r", "forearm_l", "forearm_r", "tail"):
        cw[k] = {"rot": [(0, CR[k]["rot"][0][1]), (0.9, CR[k]["rot"][0][1])]}
    rig.action("crouch_walk", cw, 0.9)

    rig.action("air", {
        "hips": {"loc": [(0, (0, 0, -0.04)), (0.6, (0, 0, -0.04))], "rot": [(0, (4, 0, 0)), (0.6, (4, 0, 0))]},
        "leg_l": {"rot": [(0, (34, 0, -4)), (0.6, (34, 0, -4))]},
        "leg_r": {"rot": [(0, (-12, 0, 4)), (0.6, (-12, 0, 4))]},
        "shin_l": {"rot": [(0, (-62, 0, 0)), (0.6, (-62, 0, 0))]},
        "shin_r": {"rot": [(0, (-48, 0, 0)), (0.6, (-48, 0, 0))]},
        "arm_l": {"rot": [(0, (-20, 0, -38)), (0.6, (-20, 0, -38))]},
        "arm_r": {"rot": [(0, (-20, 0, 38)), (0.6, (-20, 0, 38))]},
        "forearm_l": {"rot": [(0, (-26, 0, 0)), (0.6, (-26, 0, 0))]},
        "forearm_r": {"rot": [(0, (-26, 0, 0)), (0.6, (-26, 0, 0))]},
        "tail": {"rot": [(0, (-18, 0, 0)), (0.3, (-26, 0, 10)), (0.6, (-18, 0, 0))]},
        "tail2": {"rot": [(0, (-10, 0, 0)), (0.6, (-10, 0, 0))]},
    }, 0.6)
    rig.bake_actions()
    export(out, "player", True)


BUILDERS = {
    "weapon": build_weapon,
    "shotgun": build_shotgun,
    "portal_gun": build_portal_gun,
    "player": build_player,
    "drone": build_drone,
    "door": build_door,
    "plate": build_plate,
    "button": build_button,
    "crate": build_crate,
    "tea_can": build_tea_can,
    "candy": build_candy,
}


def main():
    out, only = parse_args()
    names = only or list(BUILDERS.keys())
    print(f"[pastel-protocol] output dir: {out}")
    for n in names:
        BUILDERS[n](out)
    print("[pastel-protocol] done.")


if __name__ == "__main__":
    main()
