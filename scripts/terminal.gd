class_name Terminal
extends StaticBody3D
## Wall console with one big button (button.glb). Press E. One-shot.

signal activated

var hint_text := "[E] Press"
var used := false

var _model: Node3D
var _anim: AnimationPlayer


func _ready() -> void:
	collision_layer = 16 | 1
	_model = Props.instance_model("res://assets/models/button.glb")
	add_child(_model)
	_anim = Game.find_node_of_type(_model, "AnimationPlayer") as AnimationPlayer
	var scr := _model.find_child("Screen", true, false) as MeshInstance3D
	if scr != null:
		var sm := ShaderMaterial.new()
		sm.shader = load("res://assets/shaders/screen.gdshader") as Shader
		scr.material_override = sm

	var cs := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(0.6, 1.25, 0.45)
	cs.shape = box
	cs.position.y = 0.62
	add_child(cs)

	var l := OmniLight3D.new()
	l.position = Vector3(0.0, 1.5, 0.7)
	l.omni_range = 4.5
	l.light_color = Color("#f5c2e7")
	l.light_energy = 1.0
	add_child(l)


func interact() -> void:
	if used:
		return
	used = true
	hint_text = ""
	if _anim != null:
		_anim.play("press")
	Game.play_3d("button", global_position, 0.0)
	Props.set_glow(_model, "ButtonGlow", Color("#a6e3a1"), 4.0)
	activated.emit()
