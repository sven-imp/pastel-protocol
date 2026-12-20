class_name PlayerBody
extends Node3D
## Sven's full body (assets/models/player.glb). Invisible to the player's own camera (render layer 2),
## but it casts a shadow and is visible to the portal cameras, so you can see yourself through a portal.

const BODY_LAYER := 2

var player: Player
var _anim: AnimationPlayer
var _current := ""


func setup(p: Player) -> void:
	player = p
	var scene := load("res://assets/models/player.glb") as PackedScene
	if scene == null:
		push_warning("player.glb missing - run blender/build_assets.py")
		return
	var model := scene.instantiate() as Node3D
	add_child(model)
	for mi: MeshInstance3D in Game.collect_meshes(model):
		mi.layers = BODY_LAYER
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
	_anim = Game.find_node_of_type(model, "AnimationPlayer") as AnimationPlayer
	if _anim != null:
		for n: String in ["idle", "walk", "run", "crouch", "crouch_walk", "air"]:
			if _anim.has_animation(n):
				_anim.get_animation(n).loop_mode = Animation.LOOP_LINEAR
	# the owner's camera must not draw its own body
	player.camera.cull_mask = ((1 << 20) - 1) & ~BODY_LAYER


func _process(_delta: float) -> void:
	if _anim == null:
		return
	visible = not player.dead
	var speed := player.horizontal_speed
	var want := "idle"
	if not player.is_on_floor():
		want = "air"
	elif player.crouching:
		want = "crouch_walk" if speed > 0.8 else "crouch"
	elif speed > 6.0:
		want = "run"
	elif speed > 0.8:
		want = "walk"
	if want != _current and _anim.has_animation(want):
		_current = want
		_anim.play(want, 0.15)
	if want == "walk" or want == "run" or want == "crouch_walk":
		_anim.speed_scale = clampf(speed / (6.0 if want == "run" else 3.6), 0.6, 1.8)
	else:
		_anim.speed_scale = 1.0
