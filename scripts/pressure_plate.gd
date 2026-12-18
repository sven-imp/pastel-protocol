class_name PressurePlate
extends Node3D
## Floor plate. Pressed while any body in group "pressable" (player, crates) stands on it.
## Model + down/up animations: plate.glb.

signal state_changed(pressed: bool)

var pressed := false

var _bodies: Array = []
var _model: Node3D
var _anim: AnimationPlayer
var _light: OmniLight3D

const OFF_COLOR := Color("#f38ba8")
const ON_COLOR := Color("#a6e3a1")


func _ready() -> void:
	_model = Props.instance_model("res://assets/models/plate.glb")
	add_child(_model)
	_anim = Game.find_node_of_type(_model, "AnimationPlayer") as AnimationPlayer

	var area := Area3D.new()
	area.collision_layer = 0
	area.collision_mask = 2 | 8
	var cs := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(1.1, 0.35, 1.1)
	cs.shape = box
	cs.position.y = 0.2
	area.add_child(cs)
	add_child(area)
	area.body_entered.connect(_on_enter)
	area.body_exited.connect(_on_exit)

	_light = OmniLight3D.new()
	_light.position.y = 0.6
	_light.omni_range = 4.0
	_light.light_energy = 1.0
	add_child(_light)
	_apply_visual()


func _on_enter(body: Node3D) -> void:
	if body.is_in_group("pressable") and not _bodies.has(body):
		_bodies.append(body)
		_refresh()


func _on_exit(body: Node3D) -> void:
	_bodies.erase(body)
	_refresh()


func _refresh() -> void:
	_bodies = _bodies.filter(func(b: Variant) -> bool: return is_instance_valid(b))
	var now := _bodies.size() > 0
	if now == pressed:
		return
	pressed = now
	if _anim != null:
		_anim.play("down" if pressed else "up")
	Game.play_3d("plate_down" if pressed else "plate_up", global_position, -2.0)
	_apply_visual()
	state_changed.emit(pressed)


func _apply_visual() -> void:
	var c := ON_COLOR if pressed else OFF_COLOR
	Props.set_glow(_model, "PadGlow", c, 3.0)
	_light.light_color = c
