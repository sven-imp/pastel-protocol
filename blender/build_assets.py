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
import bmesh  # noqa: E402
from mathutils import Euler, Matrix, Vector

FPS = 60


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

    def __init__(self, name, material, smooth=False):
        self.name = name
        self.material = material
        self.smooth = smooth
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

    def build(self):
        for f in self.bm.faces:
            f.smooth = self.smooth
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
# MODEL: viewmodel pistol "SYSCALL-9"  (with hand + fluffy cardigan sleeve)
# ==========================================================================
def build_weapon(out):
    reset()
    P = palette()

    bones = [
        ("root", (0, 0, -0.02), None),
        ("slide", (0, -0.04, 0.04), "root"),
        ("mag", (0, -0.02, -0.08), "root"),
        ("trigger", (0, 0.012, -0.004), "root"),
        ("charm", (0, -0.060, -0.092), "root"),
    ]
    rig = Rig("WeaponRig", bones)

    tilt = deg(-12, 0, 0)                    # grip rake
    GC = Vector((0, -0.012, -0.045))         # grip centre
    Rg = Euler(tilt, "XYZ").to_matrix()

    def gp(x, y, z):                         # grip-local -> model space
        return tuple(GC + Rg @ Vector((x, y, z)))

    # --- slide (silver) ---------------------------------------------------
    slide = Part("Slide", P["silver"])
    slide.box((0, 0.055, 0.039), (0.028, 0.19, 0.030), bevel=0.003)
    rig.skin(slide.build(), "slide")

    sd = Part("SlideDetail", P["graphite"])
    for i in range(6):                       # rear serrations
        sd.box((0, -0.028 + i * 0.0075, 0.040), (0.0305, 0.0028, 0.022))
    sd.box((0, -0.036, 0.0585), (0.012, 0.010, 0.006), bevel=0.001)   # rear sight
    sd.box((0, 0.0, 0.0585), (0.016, 0.004, 0.005))
    rig.skin(sd.build(), "slide")

    sa = Part("SlideAccent", P["pink"])
    sa.box((0, 0.058, 0.0545), (0.007, 0.17, 0.0015))
    sa.box((0.0141, 0.07, 0.039), (0.0012, 0.12, 0.004))
    sa.box((-0.0141, 0.07, 0.039), (0.0012, 0.12, 0.004))
    rig.skin(sa.build(), "slide")

    sg = Part("SightGlow", P["glow_pink"])
    sg.box((0, 0.14, 0.0605), (0.004, 0.006, 0.008))
    rig.skin(sg.build(), "slide")

    # --- frame / barrel / trigger guard (graphite) ---------------------------
    fr = Part("Frame", P["graphite"])
    fr.box((0, 0.03, 0.008), (0.030, 0.16, 0.026), bevel=0.003)
    fr.cyl((0, 0.162, 0.040), 0.0072, 0.040, rot=deg(-90, 0, 0), segs=20)       # barrel tip
    fr.box((0, 0.034, -0.0225), (0.008, 0.042, 0.004), bevel=0.001)             # guard bottom
    fr.box((0, 0.0545, -0.011), (0.008, 0.004, 0.028), bevel=0.001)             # guard front
    # grip shell: side panels + straps (hollow so the mag can leave it)
    for sx in (-1, 1):
        fr.box(gp(sx * 0.012, 0, 0), (0.006, 0.045, 0.085), rot=tilt, bevel=0.0015)
    fr.box(gp(0, -0.0195, 0), (0.03, 0.006, 0.085), rot=tilt, bevel=0.0015)
    fr.box(gp(0, 0.0195, 0), (0.03, 0.006, 0.085), rot=tilt, bevel=0.0015)
    rig.skin(fr.build(), "root")

    gpnl = Part("GripPanels", P["pink"])
    for sx in (-1, 1):
        gpnl.box(gp(sx * 0.0155, 0, -0.002), (0.0025, 0.036, 0.07), rot=tilt, bevel=0.001)
    rig.skin(gpnl.build(), "root")

    # --- magazine ----------------------------------------------------------
    mb = Part("MagBody", P["dark"])
    mb.box(gp(0, 0, 0.0), (0.018, 0.030, 0.085), rot=tilt, bevel=0.001)
    rig.skin(mb.build(), "mag")
    mp = Part("MagBase", P["lav"])
    mp.box(gp(0, 0, -0.0475), (0.026, 0.044, 0.010), rot=tilt, bevel=0.002)
    rig.skin(mp.build(), "mag")

    # --- trigger -----------------------------------------------------------
    tr = Part("Trigger", P["silver"])
    tr.box((0, 0.014, -0.010), (0.004, 0.007, 0.020), rot=deg(12, 0, 0), bevel=0.0008)
    rig.skin(tr.build(), "trigger")

    # --- heart charm on a chain --------------------------------------------
    ch = Part("CharmChain", P["silver"])
    ch.rod((0, -0.060, -0.092), (0, -0.064, -0.118), 0.0012, segs=6)
    rig.skin(ch.build(), "charm")
    ht = Part("CharmHeart", P["glow_pink"], smooth=True)
    ht.heart((0, -0.065, -0.128), 0.014, thickness=0.004)
    rig.skin(ht.build(), "charm")

    # --- hand + oversized cardigan sleeve ------------------------------------
    hand = Part("Hand", P["skin"], smooth=True)
    hand.box((0, -0.050, -0.035), (0.040, 0.028, 0.070), rot=tilt, bevel=0.009, segs=3)   # palm
    for i, z in enumerate((-0.026, -0.044, -0.062)):                                        # fingers
        hand.box((0, 0.021, z - i * 0.0015), (0.036, 0.020, 0.016), rot=tilt, bevel=0.006, segs=3)
    hand.box((0.0215, 0.020, 0.001), (0.012, 0.046, 0.012), bevel=0.005, segs=3)            # index
    hand.box((-0.026, 0.004, -0.012), (0.014, 0.050, 0.016), rot=deg(10, 0, -8), bevel=0.006, segs=3)  # thumb
    rig.skin(hand.build(), "root")

    sleeve = Part("Sleeve", P["knit_pink"], smooth=True)
    sleeve.cyl((0, -0.125, -0.052), 0.030, 0.155, rot=deg(-90 - 8, 0, 0), segs=28, r2=0.030)
    sleeve.cyl((0, -0.20, -0.07), 0.044, 0.10, rot=deg(-90 - 8, 0, 0), segs=28, r2=0.030)
    rig.skin(sleeve.build(), "root")

    cuff = Part("SleeveCuff", P["knit_cream"], smooth=True)
    for i in range(4):
        cuff.cyl((0, -0.066 - i * 0.0068, -0.0455 - i * 0.0010), 0.0345, 0.0062,
                 rot=deg(-90 - 8, 0, 0), segs=28)
    rig.skin(cuff.build(), "root")

    rig.attach(empty("Muzzle", (0, 0.186, 0.040)))

    # ---- animations -----------------------------------------------------------
    rig.action("idle", {
        "root": {"loc": [(0, (0, 0, 0)), (1.0, (0, 0, 0.0025)), (2.0, (0, 0, 0))],
                 "rot": [(0, (0, 0, 0)), (1.0, (0.6, 0, 0.3)), (2.0, (0, 0, 0))]},
        "charm": {"rot": [(0, (0, 0, 0)), (0.5, (8, 0, 5)), (1.0, (0, 0, 0)),
                          (1.5, (-8, 0, -5)), (2.0, (0, 0, 0))]},
    }, 2.0)

    rig.action("fire", {
        "root": {"loc": [(0, (0, 0, 0)), (0.025, (0, -0.022, 0.002)), (0.18, (0, 0, 0))],
                 "rot": [(0, (0, 0, 0)), (0.025, (7, 0, 1.5)), (0.18, (0, 0, 0))]},
        "slide": {"loc": [(0, (0, 0, 0)), (0.02, (0, -0.046, 0)), (0.10, (0, 0, 0))]},
        "trigger": {"rot": [(0, (0, 0, 0)), (0.02, (-22, 0, 0)), (0.09, (0, 0, 0))]},
        "charm": {"rot": [(0, (0, 0, 0)), (0.04, (35, 0, 10)), (0.14, (-14, 0, -4)), (0.18, (0, 0, 0))]},
    }, 0.18)

    rig.action("reload", {
        "root": {
            "loc": [(0, (0, 0, 0)), (0.25, (0.02, -0.012, -0.035)), (0.95, (0.02, -0.012, -0.035)),
                    (1.2, (0.01, -0.005, -0.012)), (1.5, (0, 0, 0))],
            "rot": [(0, (0, 0, 0)), (0.25, (-22, 12, 24)), (0.95, (-22, 12, 24)),
                    (1.15, (-8, 6, 10)), (1.5, (0, 0, 0))],
        },
        "mag": {
            "loc": [(0, (0, 0, 0)), (0.30, (0, 0, 0)), (0.38, (0, 0, -0.025)), (0.58, (0, 0, -0.24)),
                    (0.60, (0, 0, -0.24)), (0.72, (0, 0, -0.16)), (0.74, (0, 0, -0.16)),
                    (0.98, (0, 0, 0)), (1.5, (0, 0, 0))],
            "scale": [(0, (1, 1, 1)), (0.58, (1, 1, 1)), (0.60, (0.001, 0.001, 0.001)),
                      (0.72, (0.001, 0.001, 0.001)), (0.74, (1, 1, 1)), (1.5, (1, 1, 1))],
        },
        "slide": {"loc": [(0, (0, 0, 0)), (1.05, (0, 0, 0)), (1.15, (0, -0.042, 0)), (1.24, (0, 0, 0)),
                          (1.5, (0, 0, 0))]},
        "charm": {"rot": [(0, (0, 0, 0)), (0.3, (25, 0, 8)), (0.7, (-15, 0, -6)), (1.1, (12, 0, 4)),
                          (1.5, (0, 0, 0))]},
    }, 1.5)

    rig.action("draw", {
        "root": {"loc": [(0, (0.03, -0.06, -0.28)), (0.35, (0, 0.005, 0.004)), (0.5, (0, 0, 0))],
                 "rot": [(0, (-55, 10, 18)), (0.35, (3, -1, -1)), (0.5, (0, 0, 0))]},
        "charm": {"rot": [(0, (40, 0, 14)), (0.35, (-18, 0, -6)), (0.5, (0, 0, 0))]},
    }, 0.5)

    rig.bake_actions()
    export(out, "weapon", True)


# ==========================================================================
# MODEL: "Daemon" - hovering imp-drone enemy
# ==========================================================================
def build_drone(out):
    reset()
    P = palette()

    bones = [
        ("root", (0, 0, 0), None),
        ("eye", (0, 0.28, 0.05), "root"),
        ("wing_l", (-0.25, -0.04, 0.13), "root"),
        ("wing_r", (0.25, -0.04, 0.13), "root"),
        ("tail1", (0, -0.26, 0.0), "root"),
        ("tail2", (0, -0.40, 0.02), "tail1"),
    ]
    rig = Rig("DaemonRig", bones)

    shell = Part("Shell", P["pink"], smooth=True)
    shell.sphere((0, 0, 0.03), 0.30, scale=(1.0, 1.05, 0.80), segs=32)
    rig.skin(shell.build(), "root")

    hull = Part("Hull", P["graphite"], smooth=True)
    hull.sphere((0, 0, -0.06), 0.29, scale=(0.92, 0.97, 0.46), segs=32)
    hull.cyl((0, 0.285, 0.05), 0.108, 0.05, rot=deg(-90, 0, 0), segs=28)         # lens ring
    for sx in (-1, 1):
        hull.cyl((sx * 0.265, -0.04, 0.13), 0.036, 0.07, rot=deg(0, 90, 0), segs=16)  # wing sockets
        hull.cyl((sx * 0.12, 0.05, 0.285), 0.032, 0.05, segs=16)                      # horn bases
    hull.cyl((0, 0, -0.185), 0.19, 0.028, segs=36)                                   # thruster rim
    rig.skin(hull.build(), "root")

    horns = Part("Horns", P["mauve"], smooth=True)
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
        w = Part("WingMembrane" + side, P["pink"])
        w.prism(outline, 0.007, loc=(px, -0.04, 0.13), mirror_x=mirror)
        rig.skin(w.build(), bone)
        r = Part("WingBones" + side, P["graphite"], smooth=True)
        for fx, fy in fingers:
            r.rod((px, -0.04, 0.13), (px + (-fx if mirror else fx), -0.04 + fy, 0.13), 0.009, segs=8)
        rig.skin(r.build(), bone)

    # tail: two segments + heart tip
    t1 = Part("Tail1", P["graphite"], smooth=True)
    t1.rod((0, -0.26, 0.0), (0, -0.40, 0.02), 0.013, segs=10)
    rig.skin(t1.build(), "tail1")
    t2 = Part("Tail2", P["graphite"], smooth=True)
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


def build_tea_can(out):
    reset()
    P = palette()
    # ~66 mm dia / 170 mm tall (16.2 fl oz) -- the game scales it up for pickups
    body = Part("CanBody", P["tea_orange"], smooth=True)
    body.cyl((0, 0, 0.083), 0.033, 0.150, segs=32)
    body.build()
    band = Part("CanBand", P["cream"], smooth=True)
    band.cyl((0, 0, 0.083), 0.0335, 0.060, segs=32)
    band.build()
    stripe = Part("CanStripe", P["pink"], smooth=True)
    stripe.cyl((0, 0, 0.115), 0.0338, 0.008, segs=32)
    stripe.cyl((0, 0, 0.051), 0.0338, 0.008, segs=32)
    stripe.build()
    top = Part("CanTop", P["silver"], smooth=True)
    top.cyl((0, 0, 0.162), 0.031, 0.012, segs=32, r2=0.027)
    top.cyl((0, 0, 0.006), 0.031, 0.012, segs=32)
    top.box((0, 0, 0.1695), (0.016, 0.028, 0.002), bevel=0.0008)
    top.build()
    export(out, "tea_can", False)


def build_candy(out):
    reset()
    P = palette()
    core = Part("CandyCore", P["candy_red"], smooth=True)
    core.sphere((0, 0, 0.06), 0.045, scale=(1.5, 1, 1), segs=24)
    core.build()
    stripes = Part("CandyStripes", P["candy_white"], smooth=True)
    for i in range(-2, 3):
        stripes.cyl((i * 0.026, 0, 0.06), 0.0455 * math.sqrt(max(0.05, 1 - (i * 0.026 / 0.0675) ** 2)),
                    0.009, rot=deg(0, 90, 0), segs=24)
    stripes.build()
    wr = Part("CandyWrapper", P["wrapper"], smooth=True)
    for sx in (-1, 1):
        wr.cyl((sx * 0.075, 0, 0.06), 0.012, 0.03, rot=deg(0, 90, 0), segs=12)
        wr.cyl((sx * 0.105, 0, 0.06), 0.002, 0.034, rot=deg(0, sx * 90, 0), segs=12, r2=0.032)
    wr.build()
    export(out, "candy", False)


BUILDERS = {
    "weapon": build_weapon,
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
