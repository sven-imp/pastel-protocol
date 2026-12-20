class_name Portal
extends Node3D
## One end of a portal pair. +Z (local) is the outward normal, +Y the "up" of the opening.
## The disc itself is drawn on render layer 20 so the portal cameras (which exclude it) never
## see portal surfaces - no infinite recursion, and no cost for it.

const HALF := Vector2(0.5, 1.0)             # half width / half height of the opening (metres)
const VISUAL_LAYER := 1 << 19

var index := 0
var color := Color.WHITE
var is_floor_like := false                  # floor / ceiling portal (needs different traversal rules)
var mat: ShaderMaterial

var _light: OmniLight3D


func setup(i: int, c: Color) -> void:
	index = i
	color = c
	mat = ShaderMaterial.new()
	mat.shader = load("res://assets/shaders/portal.gdshader") as Shader
	mat.set_shader_parameter("portal_color", c)
	mat.set_shader_parameter("open_t", 0.0)
	mat.set_shader_parameter("linked", 0.0)

	var q := QuadMesh.new()
	q.size = Vector2(1.3, 2.3)
	var mi := MeshInstance3D.new()
	mi.mesh = q
	mi.material_override = mat
	mi.layers = VISUAL_LAYER
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.position = Vector3(0.0, 0.0, 0.014)
	add_child(mi)

	_light = OmniLight3D.new()
	_light.light_color = c
	_light.omni_range = 4.5
	_light.light_energy = 0.0
	_light.position = Vector3(0.0, 0.0, 0.5)
	_light.shadow_enabled = false
	add_child(_light)


func open() -> void:
	var tw := create_tween().set_parallel(true)
	mat.set_shader_parameter("open_t", 0.0)
	tw.tween_method(func(v: float) -> void: mat.set_shader_parameter("open_t", v), 0.0, 1.0, 0.35) \
			.set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)
	_light.light_energy = 3.0
	tw.tween_property(_light, "light_energy", 0.9, 0.5)


func set_view(tex: Texture2D, is_linked: bool) -> void:
	mat.set_shader_parameter("view_tex", tex)
	mat.set_shader_parameter("linked", 1.0 if is_linked else 0.0)


func normal() -> Vector3:
	return global_transform.basis.z


## Lateral position of a world point inside the opening, in portal-local coordinates.
func to_local_point(p: Vector3) -> Vector3:
	return global_transform.affine_inverse() * p
