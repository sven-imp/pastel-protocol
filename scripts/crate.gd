class_name Crate
extends RigidBody3D
## Physics crate: push it, carry it (E), throw it (LMB). Presses pressure plates.

var hint_text := "[E] Pick up"
var _home := Vector3.ZERO


func _ready() -> void:
	add_to_group("pressable")
	add_to_group("grabbable")
	collision_layer = 8
	collision_mask = 1 | 2 | 8
	mass = 18.0
	linear_damp = 0.7
	angular_damp = 3.5
	continuous_cd = true
	var mat := PhysicsMaterial.new()
	mat.friction = 0.9
	mat.bounce = 0.0
	physics_material_override = mat

	var cs := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3.ONE * 0.8
	cs.shape = box
	add_child(cs)

	var model := Props.instance_model("res://assets/models/crate.glb")
	model.position.y = -0.4     # model origin is its base; body origin is its centre
	add_child(model)
	_home = global_position


func set_home(pos: Vector3) -> void:
	_home = pos


func _physics_process(_delta: float) -> void:
	if global_position.y < -8.0:
		global_position = _home
		linear_velocity = Vector3.ZERO
		angular_velocity = Vector3.ZERO
