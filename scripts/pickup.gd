class_name Pickup
extends Area3D
## Thai tea (health) and wrapped candy (ammo). Models from tea_can.glb / candy.glb.

enum Kind { HEALTH, AMMO }

@export var kind := Kind.HEALTH
@export var amount := 25

var _model: Node3D
var _base_y := 0.0
var _t := 0.0


func _ready() -> void:
	collision_layer = 0
	collision_mask = 2
	monitoring = true

	var cs := CollisionShape3D.new()
	var sph := SphereShape3D.new()
	sph.radius = 1.0
	cs.shape = sph
	cs.position.y = 0.9
	add_child(cs)

	var is_health := kind == Kind.HEALTH
	_model = Props.instance_model("res://assets/models/tea_can.glb" if is_health else "res://assets/models/candy.glb")
	_model.scale = Vector3.ONE * (2.4 if is_health else 3.2)
	_model.position.y = 0.7
	add_child(_model)
	_base_y = _model.position.y

	var l := OmniLight3D.new()
	l.light_color = Color("#fab387") if is_health else Color("#f5c2e7")
	l.omni_range = 4.0
	l.light_energy = 0.8
	l.position.y = 1.0
	add_child(l)

	_t = randf() * TAU
	body_entered.connect(_on_body_entered)


func _process(delta: float) -> void:
	_t += delta
	_model.rotate_y(delta * 1.6)
	_model.position.y = _base_y + sin(_t * 2.2) * 0.08


func _on_body_entered(body: Node3D) -> void:
	var p := body as Player
	if p == null or p.dead:
		return
	if kind == Kind.HEALTH:
		if not p.heal(amount):
			return
		Game.toast.emit("Thai tea  +%d HP" % amount)
	else:
		if not p.weapon.add_ammo(amount):
			return
		Game.toast.emit("Godis!  +%d ammo" % amount)
	Game.play_2d("pickup", -4.0)
	queue_free()
