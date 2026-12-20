class_name Player
extends CharacterBody3D
## First-person controller with Source-engine style movement:
##  - ground friction + acceleration, capped air acceleration (air-strafing / bunny-hopping)
##  - hold SPACE to auto-bhop (toggle with B)
##  - crouch with stand-up ceiling check, walk modifier
##  - physics crate pickup / drop / throw (E, LMB)

signal died
signal health_changed(health: int)
signal damaged(amount: int)

const STAND_HEIGHT := 1.8
const CROUCH_HEIGHT := 1.1
const RADIUS := 0.38
const EYE_STAND := 1.62
const EYE_CROUCH := 0.95

@export var fov := 74.0                     # vertical FOV: ~103 deg horizontal at 16:9, ~120 at 21:9
@export var max_speed := 7.2                # m/s ground target (~320 u/s in Source terms)
@export var walk_mult := 0.5
@export var crouch_mult := 0.34
@export var ground_accel := 10.0
@export var air_accel := 12.0
@export var air_cap := 0.75                 # wishspeed cap used for air acceleration (the bhop trick)
@export var friction := 6.0
@export var stop_speed := 2.2
@export var gravity := 20.0
@export var jump_velocity := 6.4
@export var auto_bhop := true
@export var max_health := 100

var health := 100
var dead := false
var crouching := false
var horizontal_speed := 0.0
var interact_hint := ""
var fire_lockout := 0.0
var held: RigidBody3D = null
var portal_nograv := false      # set by PortalManager while passing through a wall portal

var head: Node3D
var camera: Camera3D
var weapon: Weapon

var _capsule: CapsuleShape3D
var _shape_node: CollisionShape3D
var _pitch := 0.0
var _recoil := Vector2.ZERO
var _jump_buffer := 0.0
var _bob_t := 0.0
var _step_dist := 0.0
var _was_on_floor := true
var _land_dip := 0.0
var _death_roll := 0.0
var _held_gravity_scale := 1.0


func _ready() -> void:
	add_to_group("player")
	add_to_group("pressable")
	collision_layer = 2
	collision_mask = 1 | 8
	floor_max_angle = deg_to_rad(46.0)
	floor_snap_length = 0.4
	floor_stop_on_slope = false

	_capsule = CapsuleShape3D.new()
	_capsule.radius = RADIUS
	_capsule.height = STAND_HEIGHT
	_shape_node = CollisionShape3D.new()
	_shape_node.shape = _capsule
	_shape_node.position.y = STAND_HEIGHT * 0.5
	add_child(_shape_node)

	head = Node3D.new()
	head.name = "Head"
	head.position.y = EYE_STAND
	add_child(head)

	camera = Camera3D.new()
	camera.name = "Camera"
	camera.fov = fov
	camera.near = 0.03
	camera.far = 300.0
	head.add_child(camera)
	camera.make_current()

	var body := PlayerBody.new()
	body.name = "Body"
	add_child(body)
	body.setup(self)

	weapon = Weapon.new()
	weapon.name = "Weapon"
	add_child(weapon)
	weapon.setup(self, camera)

	health = max_health
	health_changed.emit(health)


func _unhandled_input(event: InputEvent) -> void:
	if dead:
		return
	if event is InputEventMouseMotion and Input.mouse_mode == Input.MOUSE_MODE_CAPTURED:
		var rel := (event as InputEventMouseMotion).relative
		rotate_y(-rel.x * Game.sensitivity)
		_pitch = clampf(_pitch - rel.y * Game.sensitivity, -deg_to_rad(89.0), deg_to_rad(89.0))
		weapon.add_look_delta(rel)
	elif event.is_action_pressed("use"):
		_use()
	elif event.is_action_pressed("toggle_bhop"):
		auto_bhop = not auto_bhop
		Game.toast.emit("Auto-bhop: %s" % ("ON" if auto_bhop else "OFF"))


func _process(delta: float) -> void:
	_recoil = _recoil.lerp(Vector2.ZERO, 1.0 - exp(-13.0 * delta))
	head.rotation.x = _pitch + _recoil.x

	var eye := EYE_CROUCH if crouching else EYE_STAND
	var target_y := eye - _land_dip
	if dead:
		target_y = 0.3
	head.position.y = lerpf(head.position.y, target_y, 1.0 - exp(-16.0 * delta))
	_land_dip = lerpf(_land_dip, 0.0, 1.0 - exp(-9.0 * delta))

	var side := Input.get_axis("move_left", "move_right") if not dead else 0.0
	var roll_target := -side * deg_to_rad(1.8) + _death_roll
	camera.rotation.z = lerp_angle(camera.rotation.z, roll_target, 1.0 - exp(-9.0 * delta))

	var bob_amt := clampf(horizontal_speed / max_speed, 0.0, 1.2) if is_on_floor() and not dead else 0.0
	camera.position.y = lerpf(camera.position.y, sin(_bob_t * 2.0) * 0.017 * bob_amt, 1.0 - exp(-14.0 * delta))
	camera.position.x = lerpf(camera.position.x, cos(_bob_t) * 0.009 * bob_amt, 1.0 - exp(-14.0 * delta))

	var fov_target := fov + clampf(horizontal_speed - max_speed, 0.0, 12.0) * 0.9
	camera.fov = lerpf(camera.fov, fov_target, 1.0 - exp(-6.0 * delta))


func _physics_process(delta: float) -> void:
	fire_lockout = maxf(fire_lockout - delta, 0.0)

	if dead:
		velocity.y -= gravity * delta
		velocity.x = move_toward(velocity.x, 0.0, 8.0 * delta)
		velocity.z = move_toward(velocity.z, 0.0, 8.0 * delta)
		move_and_slide()
		return

	_update_crouch(delta)

	_jump_buffer = maxf(_jump_buffer - delta, 0.0)
	if Input.is_action_just_pressed("jump"):
		_jump_buffer = 0.12
	var wants_jump := _jump_buffer > 0.0 or (auto_bhop and Input.is_action_pressed("jump"))

	var captured := Input.mouse_mode == Input.MOUSE_MODE_CAPTURED
	var input_dir := Input.get_vector("move_left", "move_right", "move_forward", "move_back") if captured else Vector2.ZERO
	var wish := global_transform.basis * Vector3(input_dir.x, 0.0, input_dir.y)
	wish.y = 0.0
	wish = wish.normalized()
	var wish_speed := max_speed * input_dir.length()
	if crouching:
		wish_speed *= crouch_mult
	elif Input.is_action_pressed("walk"):
		wish_speed *= walk_mult

	var fall_speed := velocity.y
	var on_floor := is_on_floor()
	if on_floor and wants_jump and captured:
		# Jump *before* friction is applied: this is what makes bunny hopping keep its speed.
		velocity.y = jump_velocity
		_jump_buffer = 0.0
		Game.play_2d("jump", -8.0)
		_air_move(wish, wish_speed, delta)
	elif on_floor:
		_apply_friction(delta)
		_accelerate(wish, wish_speed, ground_accel, delta, INF)
		velocity.y = minf(velocity.y, 0.0)
	else:
		if not portal_nograv:
			velocity.y -= gravity * delta
		_air_move(wish, wish_speed, delta)

	floor_snap_length = 0.0 if velocity.y > 0.1 else 0.4
	move_and_slide()

	horizontal_speed = Vector2(velocity.x, velocity.z).length()
	_push_rigid_bodies(delta)

	# landing feedback
	var now_floor := is_on_floor()
	if now_floor and not _was_on_floor and fall_speed < -3.5:
		_land_dip = clampf(-fall_speed * 0.012, 0.02, 0.2)
		Game.play_2d("land", clampf(-fall_speed * 0.5 - 12.0, -12.0, -2.0))
	_was_on_floor = now_floor

	# footsteps + view bob phase
	if now_floor and horizontal_speed > 1.0:
		_bob_t += delta * horizontal_speed * 1.45
		_step_dist += horizontal_speed * delta
		var stride := 2.6 if crouching else 3.4
		if _step_dist > stride:
			_step_dist = 0.0
			if not crouching and not Input.is_action_pressed("walk"):
				Game.play_2d("step1" if randf() < 0.5 else "step2", -7.0, randf_range(0.9, 1.1))

	_update_interact()
	_update_held(delta)


# --------------------------------------------------------------------------
# Source-style movement helpers
# --------------------------------------------------------------------------
func _apply_friction(delta: float) -> void:
	var speed := Vector2(velocity.x, velocity.z).length()
	if speed < 0.01:
		velocity.x = 0.0
		velocity.z = 0.0
		return
	var drop := maxf(speed, stop_speed) * friction * delta
	var scale_f := maxf(speed - drop, 0.0) / speed
	velocity.x *= scale_f
	velocity.z *= scale_f


func _accelerate(wish_dir: Vector3, wish_speed: float, accel: float, delta: float, cap: float) -> void:
	if wish_dir == Vector3.ZERO:
		return
	var capped := minf(wish_speed, cap)
	var current := Vector3(velocity.x, 0.0, velocity.z).dot(wish_dir)
	var add_speed := capped - current
	if add_speed <= 0.0:
		return
	var accel_speed := minf(accel * wish_speed * delta, add_speed)
	velocity.x += wish_dir.x * accel_speed
	velocity.z += wish_dir.z * accel_speed


func _air_move(wish_dir: Vector3, wish_speed: float, delta: float) -> void:
	_accelerate(wish_dir, wish_speed, air_accel, delta, air_cap)


func _push_rigid_bodies(delta: float) -> void:
	for i in get_slide_collision_count():
		var c := get_slide_collision(i)
		var body := c.get_collider() as RigidBody3D
		if body == null or body == held:
			continue
		var push_dir := -c.get_normal()
		push_dir.y = 0.0
		if push_dir.length() < 0.01:
			continue
		body.apply_central_impulse(push_dir.normalized() * body.mass * 9.0 * delta)


# --------------------------------------------------------------------------
# Crouching
# --------------------------------------------------------------------------
func _update_crouch(delta: float) -> void:
	var want := Input.is_action_pressed("crouch")
	if want and not crouching:
		crouching = true
	elif not want and crouching and _can_stand():
		crouching = false
	var target_h := CROUCH_HEIGHT if crouching else STAND_HEIGHT
	_capsule.height = lerpf(_capsule.height, target_h, 1.0 - exp(-20.0 * delta))
	_shape_node.position.y = _capsule.height * 0.5


func _can_stand() -> bool:
	var q := PhysicsShapeQueryParameters3D.new()
	var s := CapsuleShape3D.new()
	s.radius = RADIUS - 0.02
	s.height = STAND_HEIGHT - 0.05
	q.shape = s
	q.transform = Transform3D(Basis.IDENTITY, global_position + Vector3.UP * (STAND_HEIGHT * 0.5 + 0.03))
	q.collision_mask = 1
	return get_world_3d().direct_space_state.intersect_shape(q, 1).is_empty()


# --------------------------------------------------------------------------
# Interaction / crate carrying
# --------------------------------------------------------------------------
func _look_ray(distance: float) -> Dictionary:
	var from := camera.global_position
	var to := from - camera.global_basis.z * distance
	var q := PhysicsRayQueryParameters3D.create(from, to, 1 | 8 | 16)
	return get_world_3d().direct_space_state.intersect_ray(q)


func _update_interact() -> void:
	interact_hint = ""
	if held != null:
		interact_hint = "[E] Drop    [LMB] Throw"
		return
	var r := _look_ray(3.2)
	if r.is_empty():
		return
	var hint: Variant = r.collider.get("hint_text")
	if hint is String:
		interact_hint = hint


func _use() -> void:
	if held != null:
		_drop_held()
		return
	var r := _look_ray(3.2)
	if r.is_empty():
		return
	var col: Object = r.collider
	if col is RigidBody3D and (col as Node).is_in_group("grabbable"):
		_grab(col as RigidBody3D)
	elif col.has_method("interact"):
		col.call("interact")


func _grab(body: RigidBody3D) -> void:
	held = body
	_held_gravity_scale = body.gravity_scale
	body.gravity_scale = 0.0
	body.add_collision_exception_with(self)
	add_collision_exception_with(body)
	Game.play_2d("button", -6.0, 1.3)


func _drop_held() -> void:
	if held == null:
		return
	held.gravity_scale = _held_gravity_scale
	held.remove_collision_exception_with(self)
	remove_collision_exception_with(held)
	held = null
	fire_lockout = 0.25


func _update_held(_delta: float) -> void:
	if held == null:
		return
	if not is_instance_valid(held):
		held = null
		return
	var target := camera.global_position - camera.global_basis.z * 1.75 + Vector3.DOWN * 0.15
	var diff := target - held.global_position
	if diff.length() > 2.8:
		_drop_held()
		return
	held.linear_velocity = (diff * 16.0).limit_length(14.0)
	held.angular_velocity = held.angular_velocity * 0.6
	if Input.is_action_just_pressed("fire"):
		var b := held
		_drop_held()
		b.linear_velocity = -camera.global_basis.z * 15.0 + velocity * 0.5
		b.angular_velocity = Vector3(randf_range(-2, 2), randf_range(-2, 2), randf_range(-2, 2))
		Game.play_2d("jump", -3.0, 0.7)


# --------------------------------------------------------------------------
# Health
# --------------------------------------------------------------------------
## Called by PortalManager: move to the exit portal, keeping momentum and look direction.
func portal_teleport(feet: Vector3, vel: Vector3, forward: Vector3) -> void:
	global_position = feet
	velocity = vel
	var f := forward.normalized()
	rotation = Vector3(0.0, atan2(-f.x, -f.z), 0.0)
	_pitch = clampf(asin(clampf(f.y, -1.0, 1.0)), -deg_to_rad(89.0), deg_to_rad(89.0))
	head.rotation.x = _pitch
	reset_physics_interpolation()


func take_damage(amount: int, _from := Vector3.ZERO) -> void:
	if dead:
		return
	health = maxi(health - amount, 0)
	Game.play_2d("hurt", -2.0)
	health_changed.emit(health)
	damaged.emit(amount)
	camera.rotation.z += randf_range(-0.05, 0.05)
	_recoil.x += 0.02
	if health <= 0:
		_die()


func heal(amount: int) -> bool:
	if health >= max_health:
		return false
	health = mini(health + amount, max_health)
	health_changed.emit(health)
	return true


func add_recoil(pitch: float, yaw: float) -> void:
	_recoil.x += pitch
	rotate_y(yaw)


func _die() -> void:
	dead = true
	_drop_held()
	Game.deaths += 1
	Game.play_2d("death")
	_death_roll = deg_to_rad(randf_range(18.0, 28.0)) * (1.0 if randf() < 0.5 else -1.0)
	weapon.on_player_died()
	died.emit()


func respawn(at: Transform3D) -> void:
	global_transform = at
	velocity = Vector3.ZERO
	dead = false
	crouching = false
	_pitch = 0.0
	_death_roll = 0.0
	_capsule.height = STAND_HEIGHT
	head.position.y = EYE_STAND
	health = max_health
	health_changed.emit(health)
	weapon.on_player_respawn()
