class_name Door
extends Node3D
## Sliding blast door (door.glb). Opens while all linked plates are pressed, or can be
## latched open permanently (enemy-clear locks, terminals). Passage runs along local Z.

signal opened

var is_open := false
var latched := false

var _plates: Array = []
var _model: Node3D
var _anim: AnimationPlayer
var _body: StaticBody3D
var _shape: CollisionShape3D
var _light: OmniLight3D
var _shield_mat: ShaderMaterial

const LOCKED_COLOR := Color("#f38ba8")
const OPEN_COLOR := Color("#a6e3a1")


func _ready() -> void:
	_model = Props.instance_model("res://assets/models/door.glb")
	add_child(_model)
	_anim = Game.find_node_of_type(_model, "AnimationPlayer") as AnimationPlayer

	# hex energy shield on both faces, over the closed leaves
	_shield_mat = ShaderMaterial.new()
	_shield_mat.shader = load("res://assets/shaders/door_shield.gdshader") as Shader
	for zoff in [0.13, -0.13]:
		var q := MeshInstance3D.new()
		var qm := QuadMesh.new()
		qm.size = Vector2(4.0, 4.3)
		q.mesh = qm
		q.material_override = _shield_mat
		q.position = Vector3(0.0, 2.15, zoff)
		q.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(q)

	_body = StaticBody3D.new()
	_body.collision_layer = 1
	_shape = CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(4.0, 4.3, 0.35)
	_shape.shape = box
	_shape.position.y = 2.15
	_body.add_child(_shape)
	add_child(_body)

	_light = OmniLight3D.new()
	_light.position = Vector3(0.0, 4.2, 1.2)
	_light.omni_range = 7.0
	_light.light_energy = 1.2
	add_child(_light)
	_apply_visual()


func link_plates(plates: Array) -> void:
	_plates = plates
	for p: PressurePlate in plates:
		p.state_changed.connect(_on_plate_changed)


func _on_plate_changed(_pressed: bool) -> void:
	if latched:
		return
	var all := true
	for p: PressurePlate in _plates:
		all = all and p.pressed
	set_open(all)


func latch_open() -> void:
	latched = true
	set_open(true)


func set_open(value: bool) -> void:
	if value == is_open:
		return
	is_open = value
	if _anim != null:
		_anim.play("open" if is_open else "close")
	_shape.set_deferred("disabled", is_open)
	Game.play_3d("door", global_position + Vector3.UP * 2.0, 0.0)
	var tw := create_tween()
	tw.tween_property(_shield_mat, "shader_parameter/open_amount", 1.0 if is_open else 0.0, 0.8)
	_apply_visual()
	if is_open:
		opened.emit()


func _apply_visual() -> void:
	var c := OPEN_COLOR if is_open else LOCKED_COLOR
	Props.set_glow(_model, "StatusLight", c, 4.0)
	_light.light_color = c
	if _shield_mat != null:
		_shield_mat.set_shader_parameter("color", c)
