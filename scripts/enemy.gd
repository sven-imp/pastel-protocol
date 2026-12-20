class_name Daemon
extends CharacterBody3D
## "Daemon" - hovering imp-drone. Model + idle/attack/hit/die animations come from
## assets/models/drone.glb (built in Blender).
## Behaviour: hovers until it spots the player, then keeps a mid-range orbit,
## strafes, telegraphs (attack anim + charge sound), and lobs slow pink packets you can dodge.

signal died(daemon: Daemon)

enum State { IDLE, ALERT, DEAD }

@export var max_health := 60
@export var move_speed := 4.6
@export var aggro_range := 36.0
@export var fire_range := 32.0
@export var projectile_speed := 16.0
@export var projectile_damage := 9

var health := 60
var state := State.IDLE
var target: Player

var _model: Node3D
var _anim: AnimationPlayer
var _flash_mat: ShaderMaterial
var _eye_light: OmniLight3D
var _shape: CollisionShape3D
var _body: RigidBody3D
var _attack_cd := 1.2
var _attacking := false
var _alerted := false
var _strafe := 1.0
var _strafe_timer := 0.0
var _phase := 0.0
var _last_seen := Vector3.ZERO

static var _dissolve_noise: NoiseTexture2D


func _ready() -> void:
	add_to_group("enemy")
	collision_layer = 4
	collision_mask = 1
	motion_mode = CharacterBody3D.MOTION_MODE_FLOATING
	health = max_health
	_phase = randf() * TAU
	_strafe = 1.0 if randf() < 0.5 else -1.0

	_shape = CollisionShape3D.new()
	var sph := SphereShape3D.new()
	sph.radius = 0.55
	_shape.shape = sph
	add_child(_shape)

	var scene := load("res://assets/models/drone.glb") as PackedScene
	if scene != null:
		_model = scene.instantiate() as Node3D
		_model.scale = Vector3.ONE * 1.25
		add_child(_model)
		_anim = Game.find_node_of_type(_model, "AnimationPlayer") as AnimationPlayer
		if _anim != null:
			if _anim.has_animation("idle"):
				_anim.get_animation("idle").loop_mode = Animation.LOOP_LINEAR
			_anim.animation_finished.connect(_on_anim_done)
			_play("idle")
			_anim.seek(randf() * 1.5, true)
		_flash_mat = ShaderMaterial.new()
		_flash_mat.shader = load("res://assets/shaders/flash.gdshader") as Shader
		for mi: MeshInstance3D in Game.collect_meshes(_model):
			mi.material_overlay = _flash_mat

	_eye_light = OmniLight3D.new()
	_eye_light.light_color = Color("#d8a8ff")
	_eye_light.omni_range = 7.0
	_eye_light.light_energy = 0.9
	_eye_light.position = Vector3(0.0, 0.0, -0.5)
	add_child(_eye_light)

	target = get_tree().get_first_node_in_group("player") as Player
	_get_noise()      # warm the dissolve noise up so it is ready by the time we die


func _play(anim_name: String, blend := 0.12) -> void:
	if _anim != null and _anim.has_animation(anim_name):
		_anim.play(anim_name, blend)


func _on_anim_done(anim_name: StringName) -> void:
	if state != State.DEAD and anim_name != &"idle":
		_play("idle", 0.2)


func _physics_process(delta: float) -> void:
	if state == State.DEAD:
		return
	if target == null or not is_instance_valid(target):
		target = get_tree().get_first_node_in_group("player") as Player
		return
	_phase += delta

	var eye := target.global_position + Vector3.UP * 1.3
	var dist := global_position.distance_to(eye)
	var los := dist < aggro_range and _line_of_sight(eye)
	if los:
		_last_seen = eye
		if not _alerted:
			_alerted = true
			state = State.ALERT
			Game.play_3d("enemy_alert", global_position)

	if not _alerted or target.dead:
		velocity = velocity.lerp(Vector3(0.0, sin(_phase * 1.4) * 0.35, 0.0), 1.0 - exp(-3.0 * delta))
		move_and_slide()
		return

	var goal := eye if los else _last_seen
	var flat := Vector3(goal.x - global_position.x, 0.0, goal.z - global_position.z)
	var fdist := flat.length()
	var fdir := flat / maxf(fdist, 0.001)

	_strafe_timer -= delta
	if _strafe_timer <= 0.0:
		_strafe = 1.0 if randf() < 0.5 else -1.0
		_strafe_timer = randf_range(1.2, 2.6)

	var wish := Vector3.ZERO
	var want_dist := 11.0
	if fdist > want_dist + 3.0:
		wish += fdir
	elif fdist < want_dist - 4.0:
		wish -= fdir * 0.8
	if los:
		wish += fdir.cross(Vector3.UP) * _strafe * 0.8

	# altitude: hover a bit above the player's eye line, but stay inside the room
	var ceil_y := _ray_y(Vector3.UP, 20.0, global_position.y + 20.0)
	var floor_y := _ray_y(Vector3.DOWN, 30.0, global_position.y - 30.0)
	var ideal := clampf(eye.y + 0.8 + sin(_phase * 1.1) * 0.6, floor_y + 1.4, ceil_y - 1.2)
	wish.y = clampf((ideal - global_position.y) * 0.9, -1.5, 1.5)

	# separation from other daemons
	for other in get_tree().get_nodes_in_group("enemy"):
		if other == self:
			continue
		var off: Vector3 = global_position - (other as Node3D).global_position
		var d := off.length()
		if d < 2.6 and d > 0.01:
			wish += off / d * (2.6 - d)

	# simple wall avoidance
	if wish.length() > 0.1:
		var ahead := wish.normalized() * 1.7
		var q := PhysicsRayQueryParameters3D.create(global_position, global_position + ahead, 1)
		var hit := get_world_3d().direct_space_state.intersect_ray(q)
		if not hit.is_empty():
			wish = wish.slide(hit.normal) + hit.normal * 0.6
			_strafe = -_strafe

	var speed := move_speed * (0.25 if _attacking else 1.0)
	velocity = velocity.lerp(wish.limit_length(1.0) * speed, 1.0 - exp(-4.0 * delta))
	move_and_slide()

	# face the goal
	var dir := (goal - global_position).normalized()
	if absf(dir.y) < 0.97:
		var want := Basis.looking_at(dir, Vector3.UP)
		var qn := basis.get_rotation_quaternion().slerp(want.get_rotation_quaternion(), 1.0 - exp(-7.0 * delta))
		basis = Basis(qn)

	_attack_cd -= delta
	if los and not _attacking and _attack_cd <= 0.0 and dist < fire_range:
		_attack()


func _line_of_sight(eye: Vector3) -> bool:
	var q := PhysicsRayQueryParameters3D.create(global_position, eye, 1)
	return get_world_3d().direct_space_state.intersect_ray(q).is_empty()


func _ray_y(dir: Vector3, length: float, fallback: float) -> float:
	var q := PhysicsRayQueryParameters3D.create(global_position, global_position + dir * length, 1)
	var r := get_world_3d().direct_space_state.intersect_ray(q)
	return fallback if r.is_empty() else (r.position as Vector3).y


func _attack() -> void:
	_attacking = true
	_attack_cd = randf_range(1.7, 2.8)
	_play("attack", 0.1)
	Game.play_3d("enemy_charge", global_position, -4.0)
	await get_tree().create_timer(0.55).timeout
	if state == State.DEAD:
		return
	if is_instance_valid(target) and not target.dead:
		var origin := global_position + (-global_basis.z) * 0.8
		var aim := target.global_position + Vector3.UP * 1.2 + target.velocity * 0.18
		var p := EnemyProjectile.new()
		p.velocity = (aim - origin).normalized() * projectile_speed
		p.damage = projectile_damage
		get_tree().current_scene.add_child(p)
		p.global_position = origin
		Game.play_3d("enemy_shoot", origin)
	await get_tree().create_timer(0.35).timeout
	_attacking = false


func take_damage(amount: int, _point := Vector3.ZERO, _normal := Vector3.UP) -> void:
	if state == State.DEAD:
		return
	health -= amount
	if not _alerted:
		_alerted = true
		state = State.ALERT
		if is_instance_valid(target):
			_last_seen = target.global_position + Vector3.UP * 1.3
	Game.play_3d("hit", global_position, -2.0, randf_range(0.9, 1.2))
	_flash()
	if health <= 0:
		_die()
		return
	if not _attacking:
		_play("hit", 0.0)


func _flash() -> void:
	if _flash_mat == null:
		return
	_flash_mat.set_shader_parameter("flash", 1.0)
	var t := create_tween()
	t.tween_method(func(v: float) -> void: _flash_mat.set_shader_parameter("flash", v), 1.0, 0.0, 0.2)


func _die() -> void:
	state = State.DEAD
	remove_from_group("enemy")
	collision_layer = 0
	collision_mask = 0
	_shape.set_deferred("disabled", true)
	Game.kills += 1
	_play("die", 0.05)
	Game.play_3d("enemy_die", global_position)
	died.emit(self)

	var push := Vector3.ZERO
	if is_instance_valid(target):
		push = (global_position - target.global_position).normalized()
	_ragdoll(push)
	var t := create_tween()
	t.tween_property(_eye_light, "light_energy", 0.0, 2.2)
	# the body lies around for a moment, then dissolves into pink sparks
	await get_tree().create_timer(2.6).timeout
	_start_dissolve()
	await get_tree().create_timer(0.9).timeout
	_burst()
	if is_instance_valid(_body):
		_body.queue_free()
	queue_free()


## Hand the model over to a free-tumbling RigidBody3D: it is knocked back by the shot, spins,
## falls under gravity, bounces off the level and slides to rest. It only collides with the
## world (layer 1), so it never blocks the player or the crates.
func _ragdoll(push: Vector3) -> void:
	var scene := get_tree().current_scene
	if scene == null or _model == null:
		return
	_body = RigidBody3D.new()
	_body.collision_layer = 0
	_body.collision_mask = 1
	_body.mass = 4.0
	_body.linear_damp = 0.4
	_body.angular_damp = 0.7
	_body.continuous_cd = true
	var pm := PhysicsMaterial.new()
	pm.bounce = 0.45
	pm.friction = 0.8
	_body.physics_material_override = pm
	var cs := CollisionShape3D.new()
	var sph := SphereShape3D.new()
	sph.radius = 0.5
	cs.shape = sph
	_body.add_child(cs)
	scene.add_child(_body)
	_body.global_transform = global_transform
	# move the model (and its eye light) across, keeping the same world pose
	var mt := _model.global_transform
	remove_child(_model)
	_body.add_child(_model)
	_model.global_transform = mt
	if _eye_light != null:
		var lt := _eye_light.global_transform
		remove_child(_eye_light)
		_body.add_child(_eye_light)
		_eye_light.global_transform = lt
	var kick := push * 7.0 + Vector3.UP * 3.0
	_body.linear_velocity = kick
	_body.angular_velocity = Vector3(randf_range(-6.0, 6.0), randf_range(-4.0, 4.0), randf_range(-6.0, 6.0))


static func _get_noise() -> NoiseTexture2D:
	if _dissolve_noise == null:
		var n := FastNoiseLite.new()
		n.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
		n.frequency = 0.02
		_dissolve_noise = NoiseTexture2D.new()
		_dissolve_noise.noise = n
		_dissolve_noise.width = 256
		_dissolve_noise.height = 256
		_dissolve_noise.seamless = true
	return _dissolve_noise


func _start_dissolve() -> void:
	if _model == null:
		return
	var shader := load("res://assets/shaders/dissolve.gdshader") as Shader
	var mats: Array[ShaderMaterial] = []
	for mi: MeshInstance3D in Game.collect_meshes(_model):
		mi.material_overlay = null
		if mi.mesh == null:
			continue
		for s in mi.mesh.get_surface_count():
			var sm := ShaderMaterial.new()
			sm.shader = shader
			sm.set_shader_parameter("noise_tex", _get_noise())
			var base := mi.get_active_material(s) as BaseMaterial3D
			if base != null:
				sm.set_shader_parameter("albedo", base.albedo_color)
				sm.set_shader_parameter("metallic_v", base.metallic)
				sm.set_shader_parameter("roughness_v", base.roughness)
				if base.emission_enabled:
					sm.set_shader_parameter("emission_color", base.emission)
					sm.set_shader_parameter("emission_energy", base.emission_energy_multiplier)
			mi.set_surface_override_material(s, sm)
			mats.append(sm)
	var step := func(v: float) -> void:
		for m: ShaderMaterial in mats:
			m.set_shader_parameter("progress", v)
	var tw := create_tween()
	tw.tween_method(step, 0.0, 1.0, 0.85)


func _burst() -> void:
	var scene := get_tree().current_scene
	if scene == null:
		return
	var p := CPUParticles3D.new()
	p.one_shot = true
	p.amount = 42
	p.lifetime = 0.9
	p.explosiveness = 1.0
	p.direction = Vector3.UP
	p.spread = 180.0
	p.initial_velocity_min = 3.0
	p.initial_velocity_max = 8.0
	p.gravity = Vector3(0.0, -5.0, 0.0)
	var m := SphereMesh.new()
	m.radius = 0.05
	m.height = 0.1
	m.radial_segments = 6
	m.rings = 3
	m.material = Game.glow_material(Color("#f5c2e7"), 6.0)
	p.mesh = m
	p.emitting = true
	scene.add_child(p)
	p.global_position = _body.global_position if is_instance_valid(_body) else global_position
	get_tree().create_timer(1.6).timeout.connect(p.queue_free)
