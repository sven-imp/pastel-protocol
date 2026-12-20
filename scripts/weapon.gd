class_name Weapon
extends Node
## SYSCALL-9 pistol. Owns:
##  - the viewmodel, rendered in its own SubViewport/World3D (own FOV, never clips into walls)
##  - hitscan firing, spread, tracers, impact particles + bullet-hole decals
##  - ammo / reload logic (animations come from assets/models/weapon.glb, made in Blender)

signal ammo_changed(mag: int, reserve: int)
signal hit_marker(killed: bool)

enum Kind { PISTOL, SHOTGUN, PORTAL }

## Per-weapon tuning. `mag` / `reserve` below always mirror the CURRENT weapon; the others are
## parked in _mag_store / _res_store while it is holstered.
const DEFS := {
	Kind.PISTOL: {
		"name": "SYSCALL-9", "model": "res://assets/models/weapon.glb", "damage": 20, "interval": 0.15,
		"mag": 12, "max_reserve": 96, "start_reserve": 48, "pellets": 1, "spread": 0.0035,
		"recoil": 0.017, "sfx": "shoot", "pos": Vector3(0.2, -0.21, -0.42),
		"flash_pos": Vector3(0.0, 0.04, -0.2), "flash_size": 0.22, "flash_light": 5.0,
	},
	Kind.SHOTGUN: {
		"name": "SYSCALL-12", "model": "res://assets/models/shotgun.glb", "damage": 9, "interval": 1.0,
		"mag": 6, "max_reserve": 48, "start_reserve": 18, "pellets": 8, "spread": 0.032,
		"recoil": 0.05, "sfx": "shotgun", "pos": Vector3(0.17, -0.19, -0.40),
		"flash_pos": Vector3(0.0, 0.016, -0.63), "flash_size": 0.42, "flash_light": 9.0,
	},
	Kind.PORTAL: {
		"name": "ASHPD-7  portal device", "model": "res://assets/models/portal_gun.glb", "damage": 0, "interval": 0.35,
		"mag": 0, "max_reserve": 0, "start_reserve": 0, "pellets": 0, "spread": 0.0,
		"recoil": 0.012, "sfx": "", "pos": Vector3(0.2, -0.22, -0.46),
		"flash_pos": Vector3(0.0, 0.0, -0.225), "flash_size": 0.2, "flash_light": 0.0,
	},
}

@export var reload_time := 1.5

var damage := 20
var fire_interval := 0.15
var mag_size := 12
var max_reserve := 96
var base_spread := 0.0035
var current := Kind.PISTOL

var mag := 12
var reserve := 48
var reloading := false
var spread_now := 0.0

var player: Player
var camera: Camera3D

var _cooldown := 0.0
var _reload_token := 0
var _vp: SubViewport
var _vm_cam: Camera3D
var _vm_root: Node3D
var _vm_model: Node3D
var _anim: AnimationPlayer
var _models: Dictionary = {}
var _anims: Dictionary = {}
var _mag_store: Dictionary = {}
var _res_store: Dictionary = {}
var _vm_pos := Vector3(0.2, -0.21, -0.42)
var _vm_env: Environment
var _was_carrying := false
var _vm_key: DirectionalLight3D
var _world_lights: Array[OmniLight3D] = []
var _light_scan := 0.0
var _lit_amb := Color("#c3b4e6")
var _lit_key_col := Color("#fff0f6")
var _lit_key_energy := 1.5
var _lit_key_dir := Vector3(0.0, 0.0, -1.0)         # camera-space direction light travels

const BASE_AMBIENT := Color("#8f84b8")
const BASE_KEY_DIR := Vector3(-0.45, -0.6, -0.65)
var _flash_light: OmniLight3D
var _flash_quad: MeshInstance3D
var _flash_mat: ShaderMaterial
var _look := Vector2.ZERO
var _bob_t := 0.0
var _decals: Array = []
var _decal_tex: GradientTexture2D
var _impact_mat: StandardMaterial3D
var _tracer_mat: StandardMaterial3D
var _dust_mat: StandardMaterial3D



func setup(p: Player, cam: Camera3D) -> void:
	player = p
	camera = cam
	for k: int in DEFS:
		_mag_store[k] = DEFS[k].mag
		_res_store[k] = DEFS[k].start_reserve
	_apply_cfg()
	mag = _mag_store[current]
	reserve = _res_store[current]
	_build_materials()
	_build_viewmodel_world()
	_emit_ammo()


# --------------------------------------------------------------------------
# Viewmodel world
# --------------------------------------------------------------------------
func _build_viewmodel_world() -> void:
	var layer := CanvasLayer.new()
	layer.layer = 1
	add_child(layer)

	var container := SubViewportContainer.new()
	container.stretch = true
	container.mouse_filter = Control.MOUSE_FILTER_IGNORE
	layer.add_child(container)
	container.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)

	_vp = SubViewport.new()
	_vp.own_world_3d = true
	_vp.transparent_bg = true
	_vp.msaa_3d = Viewport.MSAA_4X
	_vp.handle_input_locally = false
	_vp.gui_disable_input = true
	_vp.size = Vector2i(1920, 1080)
	container.add_child(_vp)

	_vm_cam = Camera3D.new()
	_vm_cam.fov = 58.0
	_vm_cam.near = 0.01
	_vm_cam.far = 6.0
	_vp.add_child(_vm_cam)

	var env := Environment.new()
	env.background_mode = Environment.BG_CLEAR_COLOR
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color("#c3b4e6")
	env.ambient_light_energy = 1.0
	_vm_env = env
	env.tonemap_mode = Environment.TONE_MAPPER_ACES
	var we := WorldEnvironment.new()
	we.environment = env
	_vp.add_child(we)

	var key := DirectionalLight3D.new()
	key.light_color = Color("#fff0f6")
	key.light_energy = 1.5
	key.rotation_degrees = Vector3(-38.0, -28.0, 0.0)
	_vp.add_child(key)
	_vm_key = key
	var rim := DirectionalLight3D.new()
	rim.light_color = Color("#b4befe")
	rim.light_energy = 0.7
	rim.rotation_degrees = Vector3(-10.0, 150.0, 0.0)
	_vp.add_child(rim)

	_flash_light = OmniLight3D.new()
	_flash_light.light_color = Color("#ffc6ec")
	_flash_light.omni_range = 2.0
	_flash_light.light_energy = 0.0
	_flash_light.position = Vector3(0.18, -0.15, -0.85)
	_vp.add_child(_flash_light)

	_vm_root = Node3D.new()
	_vm_root.position = _vm_pos
	_vm_root.rotation_degrees = Vector3(0.0, 1.5, 0.0)
	_vp.add_child(_vm_root)

	for k: int in DEFS:
		var scene := load(DEFS[k].model as String) as PackedScene
		if scene == null:
			push_warning("%s missing - run blender/build_assets.py" % DEFS[k].model)
			continue
		var m := scene.instantiate() as Node3D
		m.visible = k == current
		_vm_root.add_child(m)
		_models[k] = m
		var ap := Game.find_node_of_type(m, "AnimationPlayer") as AnimationPlayer
		if ap != null:
			for loop_name: String in ["idle", "idle_empty"]:
				if ap.has_animation(loop_name):
					ap.get_animation(loop_name).loop_mode = Animation.LOOP_LINEAR
			ap.animation_finished.connect(_on_anim_finished.bind(k))
			_anims[k] = ap
	_vm_model = _models.get(current) as Node3D
	_anim = _anims.get(current) as AnimationPlayer
	_play("draw")

	# billboard starburst at the muzzle
	_flash_mat = ShaderMaterial.new()
	_flash_mat.shader = load("res://assets/shaders/muzzle_flash.gdshader") as Shader
	_flash_mat.set_shader_parameter("intensity", 0.0)
	var qm := QuadMesh.new()
	qm.size = Vector2(0.22, 0.22)
	_flash_quad = MeshInstance3D.new()
	_flash_quad.mesh = qm
	_flash_quad.material_override = _flash_mat
	_flash_quad.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_flash_quad.position = DEFS[current].flash_pos
	_flash_quad.visible = false
	_vm_root.add_child(_flash_quad)
	_apply_cfg()


func _build_materials() -> void:
	_impact_mat = Game.glow_material(Color("#f5c2e7"), 5.0)
	_tracer_mat = Game.glow_material(Color("#ffb3e6"), 9.0)
	_dust_mat = StandardMaterial3D.new()
	_dust_mat.albedo_color = Color(0.85, 0.8, 0.95, 0.35)
	_dust_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_dust_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_dust_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	var g := Gradient.new()
	g.colors = PackedColorArray([Color(0.04, 0.02, 0.07, 0.95), Color(0.04, 0.02, 0.07, 0.0)])
	g.offsets = PackedFloat32Array([0.0, 1.0])
	_decal_tex = GradientTexture2D.new()
	_decal_tex.gradient = g
	_decal_tex.fill = GradientTexture2D.FILL_RADIAL
	_decal_tex.fill_from = Vector2(0.5, 0.5)
	_decal_tex.fill_to = Vector2(1.0, 0.5)
	_decal_tex.width = 64
	_decal_tex.height = 64


func _apply_cfg() -> void:
	var c: Dictionary = DEFS[current]
	damage = c.damage
	fire_interval = c.interval
	mag_size = c.mag
	max_reserve = c.max_reserve
	base_spread = c.spread
	_vm_pos = c.pos
	if _flash_quad != null:
		_flash_quad.position = c.flash_pos
		(_flash_quad.mesh as QuadMesh).size = Vector2.ONE * float(c.flash_size)


func _emit_ammo() -> void:
	ammo_changed.emit(-1 if current == Kind.PORTAL else mag, reserve)


func _sync_store() -> void:
	_mag_store[current] = mag
	_res_store[current] = reserve


func switch_to(kind: int) -> void:
	if kind == current or not _models.has(kind) or player.dead or player.held != null:
		return
	_reload_token += 1
	reloading = false
	_sync_store()
	(_models[current] as Node3D).visible = false
	current = kind as Kind
	_apply_cfg()
	mag = _mag_store[current]
	reserve = _res_store[current]
	(_models[current] as Node3D).visible = true
	_vm_root.position = _vm_pos + Vector3(0.0, -0.12, 0.0)
	_anim = _anims.get(current) as AnimationPlayer
	_cooldown = 0.45
	_play("draw")
	Game.toast.emit(String(DEFS[current].name))
	_emit_ammo()


func _unhandled_input(event: InputEvent) -> void:
	var mb := event as InputEventMouseButton
	if mb != null and mb.pressed and Input.mouse_mode == Input.MOUSE_MODE_CAPTURED:
		if mb.button_index == MOUSE_BUTTON_WHEEL_UP or mb.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			var order: Array = [Kind.PISTOL, Kind.SHOTGUN, Kind.PORTAL]
			var step := -1 if mb.button_index == MOUSE_BUTTON_WHEEL_UP else 1
			switch_to(order[posmod(order.find(current) + step, order.size())])


func _idle_name() -> String:
	return "idle_empty" if (mag <= 0 and current == Kind.PISTOL) else "idle"


func _play(anim_name: String, restart := true) -> void:
	if _anim == null or not _anim.has_animation(anim_name):
		return
	if restart or _anim.current_animation != anim_name:
		var snappy := anim_name == "fire" or anim_name == "fire_last" or anim_name == "dry"
		_anim.play(anim_name, 0.0 if snappy else 0.08)
		if snappy:
			_anim.seek(0.0, true)


func _anim_len(clip: String, fallback: float) -> float:
	if _anim != null and _anim.has_animation(clip):
		return _anim.get_animation(clip).length
	return fallback


func _on_anim_finished(anim_name: StringName, kind: int) -> void:
	if kind != current or reloading:
		return
	if current == Kind.SHOTGUN and anim_name == &"fire" and mag > 0:
		_play("pump")
		Game.play_2d("pump", -3.0)
		return
	if anim_name != &"idle" and anim_name != &"idle_empty":
		_play(_idle_name())


func inspect() -> void:
	if reloading or _anim == null or not _anim.has_animation("inspect"):
		return
	_play("inspect")


func add_look_delta(rel: Vector2) -> void:
	_look += rel


# --------------------------------------------------------------------------
# Per-frame: sway, bob, firing
# --------------------------------------------------------------------------
func _process(delta: float) -> void:
	_cooldown = maxf(_cooldown - delta, 0.0)
	_update_viewmodel(delta)

	if player.dead or player.held != null:
		return
	var captured := Input.mouse_mode == Input.MOUSE_MODE_CAPTURED
	if captured and Input.is_action_just_pressed("weapon_1"):
		switch_to(Kind.PISTOL)
	if captured and Input.is_action_just_pressed("weapon_2"):
		switch_to(Kind.SHOTGUN)
	if captured and Input.is_action_just_pressed("weapon_3"):
		switch_to(Kind.PORTAL)
	if captured and Input.is_action_just_pressed("clear_portals"):
		var pm0 := get_tree().get_first_node_in_group("portal_manager") as PortalManager
		if pm0 != null:
			pm0.clear_portals()
	if current == Kind.PORTAL:
		if captured and player.fire_lockout <= 0.0 and _cooldown <= 0.0:
			if Input.is_action_just_pressed("fire"):
				_fire_portal(0)
			elif Input.is_action_just_pressed("fire2"):
				_fire_portal(1)
		return
	var interrupt := current == Kind.SHOTGUN and reloading and mag > 0     # shells can be interrupted
	if captured and player.fire_lockout <= 0.0 and Input.is_action_pressed("fire") \
			and _cooldown <= 0.0 and (not reloading or interrupt):
		if reloading:
			_reload_token += 1
			reloading = false
		_fire()
	if captured and Input.is_action_just_pressed("reload"):
		reload()
	if captured and Input.is_action_just_pressed("inspect") and not reloading:
		inspect()


## The viewmodel lives in its own World3D, so the level's lights don't reach it. Instead, every frame
## the nearby OmniLight3Ds of the real level (lamps, door glow, pickups, enemy projectiles, portals...)
## are summed at the camera and fed into the viewmodel world: their colour tints the ambient light,
## and the key light is aimed from the strongest direction with a matching colour and strength.
func _update_lighting(delta: float) -> void:
	if _vm_env == null or _vm_key == null or camera == null:
		return
	_light_scan -= delta
	if _light_scan <= 0.0:
		_light_scan = 0.5
		_world_lights.clear()
		var scene := get_tree().current_scene
		if scene != null:
			for n in scene.find_children("*", "OmniLight3D", true, false):
				_world_lights.append(n as OmniLight3D)
	var pos := camera.global_position
	var sum := Color(0.0, 0.0, 0.0)
	var dir_acc := Vector3.ZERO
	for l in _world_lights:
		if not is_instance_valid(l) or not l.is_visible_in_tree() or l.light_energy <= 0.01:
			continue
		var to := l.global_position - pos
		var d := to.length()
		if d >= l.omni_range or d < 0.05:
			continue
		var a := 1.0 - d / l.omni_range
		var w := a * a * l.light_energy
		sum += l.light_color * w
		dir_acc += to / d * w * maxf(l.light_color.get_luminance(), 0.1)
	var strength := clampf(sum.get_luminance(), 0.0, 3.0)

	var amb := BASE_AMBIENT + Color(sum.r, sum.g, sum.b) * 0.35
	amb = Color(minf(amb.r, 1.6), minf(amb.g, 1.6), minf(amb.b, 1.6))
	var key_dir := BASE_KEY_DIR.normalized()
	var key_col := Color("#fff0f6")
	var key_energy := 0.5
	if dir_acc.length() > 0.001:
		var to_light := camera.global_basis.inverse() * dir_acc.normalized()
		key_dir = key_dir.lerp(-to_light, clampf(strength * 0.8, 0.0, 1.0)).normalized()
		var tint := Color(sum.r, sum.g, sum.b) / maxf(strength, 0.001)
		key_col = key_col.lerp(Color(minf(tint.r, 1.0), minf(tint.g, 1.0), minf(tint.b, 1.0)), clampf(strength * 0.7, 0.0, 0.85))
		key_energy = 0.5 + strength * 1.1
	var k := 1.0 - exp(-6.0 * delta)
	_lit_amb = _lit_amb.lerp(amb, k)
	_lit_key_col = _lit_key_col.lerp(key_col, k)
	_lit_key_energy = lerpf(_lit_key_energy, key_energy, k)
	_lit_key_dir = _lit_key_dir.lerp(key_dir, k).normalized()
	_vm_env.ambient_light_color = _lit_amb
	_vm_key.light_color = _lit_key_col
	_vm_key.light_energy = _lit_key_energy
	var up := Vector3.UP if absf(_lit_key_dir.dot(Vector3.UP)) < 0.98 else Vector3.RIGHT
	_vm_key.basis = Basis.looking_at(_lit_key_dir, up)


func _update_viewmodel(delta: float) -> void:
	if _vm_root == null:
		return
	_update_lighting(delta)
	var carrying := player.held != null
	_vm_root.visible = not player.dead and not carrying
	if _was_carrying and not carrying and not player.dead:
		# put the weapon back up after dropping / throwing a crate
		_reload_token += 1
		reloading = false
		_vm_root.position = _vm_pos + Vector3(0.0, -0.12, 0.0)
		_cooldown = maxf(_cooldown, 0.45)
		_play("draw")
	_was_carrying = carrying

	_look = _look.lerp(Vector2.ZERO, 1.0 - exp(-12.0 * delta))
	var sway := Vector3(-_look.x, _look.y, 0.0) * 0.0006
	sway = sway.limit_length(0.045)

	var speed := player.horizontal_speed
	var grounded := player.is_on_floor()
	var move_amt := clampf(speed / player.max_speed, 0.0, 1.2) if grounded else 0.0
	_bob_t += delta * speed * 1.45
	var bob := Vector3(cos(_bob_t) * 0.0045, sin(_bob_t * 2.0) * 0.0035, 0.0) * move_amt
	var air := Vector3(0.0, clampf(-player.velocity.y * 0.0022, -0.02, 0.02), 0.0)
	var local_vel := player.global_transform.basis.inverse() * player.velocity
	var roll := clampf(-local_vel.x * 0.003, -0.05, 0.05)
	var lower := Vector3(0.0, -0.02 if player.crouching else 0.0, 0.0)

	var target_pos := _vm_pos + sway + bob + air + lower
	_vm_root.position = _vm_root.position.lerp(target_pos, 1.0 - exp(-18.0 * delta))
	_vm_root.rotation.z = lerpf(_vm_root.rotation.z, roll + sway.x * 1.6, 1.0 - exp(-12.0 * delta))
	_vm_root.rotation.x = lerpf(_vm_root.rotation.x, sway.y * 1.4, 1.0 - exp(-12.0 * delta))

	spread_now = base_spread + speed * 0.0012 + (0.012 if not grounded else 0.0)
	if player.crouching:
		spread_now *= 0.6


# --------------------------------------------------------------------------
# Firing
# --------------------------------------------------------------------------
func _fire_portal(index: int) -> void:
	var pm := get_tree().get_first_node_in_group("portal_manager") as PortalManager
	if pm == null:
		return
	_cooldown = fire_interval
	_play("fire")
	player.add_recoil(0.012, 0.0)
	var col: Color = PortalManager.COLORS[index]
	_flash_light.light_color = col
	_flash_light.light_energy = 3.0
	var t := create_tween()
	t.tween_property(_flash_light, "light_energy", 0.0, 0.12)
	pm.fire(index)


func _fire() -> void:
	if mag <= 0:
		_cooldown = 0.28
		Game.play_2d("empty", -4.0)
		if reserve > 0:
			reload()
		else:
			_play("dry")
		return
	mag -= 1
	_cooldown = fire_interval
	Game.shots += 1
	_play("fire_last" if (mag == 0 and current == Kind.PISTOL) else "fire")
	Game.play_2d(String(DEFS[current].sfx), -3.0, randf_range(0.96, 1.05))
	_muzzle_flash()
	var rec: float = DEFS[current].recoil
	player.add_recoil(rec, randf_range(-0.0015, 0.0015) * (rec / 0.017))
	_emit_ammo()
	_hitscan()


func _muzzle_flash() -> void:
	_flash_light.light_color = Color("#ffc6ec")
	_flash_light.light_energy = float(DEFS[current].flash_light)
	var t := create_tween()
	t.tween_property(_flash_light, "light_energy", 0.0, 0.06)
	if _flash_mat != null:
		_flash_mat.set_shader_parameter("rot", randf() * TAU)
		_flash_mat.set_shader_parameter("intensity", 1.0)
		_flash_quad.visible = true
		var t2 := create_tween()
		t2.tween_property(_flash_mat, "shader_parameter/intensity", 0.0, 0.07)
		t2.tween_callback(func() -> void: _flash_quad.visible = false)


func _hitscan() -> void:
	var pellets: int = DEFS[current].pellets
	var multi := pellets > 1
	var hit := false
	var killed := false
	for i in pellets:
		var r := _trace_pellet(multi)
		if r > 0:
			hit = true
		if r == 2:
			killed = true
	if hit:
		Game.hits += 1
		hit_marker.emit(killed)


## One ray. Returns 0 = nothing living hit, 1 = hit a Daemon, 2 = killed a Daemon.
func _trace_pellet(light_fx: bool) -> int:
	var origin := camera.global_position
	var b := camera.global_basis
	var dir := (-b.z + b.x * randf_range(-spread_now, spread_now) + b.y * randf_range(-spread_now, spread_now)).normalized()
	var q := PhysicsRayQueryParameters3D.create(origin, origin + dir * 220.0, 1 | 4 | 8 | 16)
	var r := player.get_world_3d().direct_space_state.intersect_ray(q)
	var muzzle := camera.global_transform * (Vector3(0.17, -0.14, -0.6) if current == Kind.PISTOL else Vector3(0.14, -0.13, -1.0))
	if r.is_empty():
		_spawn_tracer(muzzle, origin + dir * 120.0)
		return 0

	var pos: Vector3 = r.position
	var normal: Vector3 = r.normal
	var col: Object = r.collider
	_spawn_tracer(muzzle, pos)

	var daemon := col as Daemon
	if daemon != null:
		var was_alive := daemon.state != Daemon.State.DEAD
		daemon.take_damage(damage, pos, normal)
		_spawn_impact(pos, normal, true, light_fx)
		return 2 if (was_alive and daemon.state == Daemon.State.DEAD) else 1
	if col is RigidBody3D:
		(col as RigidBody3D).apply_impulse(dir * (1.0 if light_fx else 3.5), pos - (col as Node3D).global_position)
	elif col.has_method("take_damage"):
		col.call("take_damage", damage, pos, normal)
	_spawn_impact(pos, normal, false, light_fx)
	return 0


func _spawn_tracer(from: Vector3, to: Vector3) -> void:
	var scene := get_tree().current_scene
	var length := from.distance_to(to)
	if scene == null or length < 0.5:
		return
	var mi := MeshInstance3D.new()
	var bm := BoxMesh.new()
	bm.size = Vector3(0.012, 0.012, length)
	bm.material = _tracer_mat
	mi.mesh = bm
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	scene.add_child(mi)
	mi.global_position = (from + to) * 0.5
	var d := (to - from).normalized()
	var up := Vector3.UP if absf(d.dot(Vector3.UP)) < 0.98 else Vector3.RIGHT
	mi.look_at(to, up)
	var t := create_tween()
	t.tween_property(mi, "scale", Vector3(0.05, 0.05, 1.0), 0.08)
	t.tween_callback(mi.queue_free)


func _make_burst(dir: Vector3, count: int, life: float, vmin: float, vmax: float, radius: float,
		material: Material) -> CPUParticles3D:
	var p := CPUParticles3D.new()
	p.emitting = false
	p.one_shot = true
	p.local_coords = false
	p.amount = count
	p.lifetime = life
	p.explosiveness = 1.0
	p.direction = Vector3(0.0, 0.0, -1.0)          # local -Z == surface normal (see looking_at above)
	p.spread = 50.0
	p.initial_velocity_min = vmin
	p.initial_velocity_max = vmax
	p.gravity = Vector3(0.0, -9.0, 0.0)
	p.scale_amount_min = 0.6
	p.scale_amount_max = 1.2
	p.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var m := SphereMesh.new()
	m.radius = radius
	m.height = radius * 2.0
	m.radial_segments = 8
	m.rings = 4
	m.material = material
	p.mesh = m
	return p


func _spawn_impact(pos: Vector3, normal: Vector3, flesh: bool, light := false) -> void:
	var scene := get_tree().current_scene
	if scene == null:
		return
	# Build the emitter first, put it AT the impact point, and only then start it, so the
	# burst can never be emitted from the scene origin. World-space particles fly out of the
	# surface along its normal.
	var up := Vector3.UP if absf(normal.dot(Vector3.UP)) < 0.98 else Vector3.RIGHT
	var p := _make_burst(normal, (5 if light else (18 if flesh else 14)), 0.55, 2.5, 7.0, 0.03, _impact_mat)
	scene.add_child(p)
	p.global_transform = Transform3D(Basis.looking_at(normal, up), pos + normal * 0.02)
	p.restart()
	p.emitting = true
	get_tree().create_timer(1.5).timeout.connect(p.queue_free)
	if not flesh and not light:
		var dust := _make_burst(normal, 8, 0.7, 0.4, 1.6, 0.11, _dust_mat)
		dust.gravity = Vector3(0.0, 0.6, 0.0)
		scene.add_child(dust)
		dust.global_transform = Transform3D(Basis.looking_at(normal, up), pos + normal * 0.03)
		dust.restart()
		dust.emitting = true
		get_tree().create_timer(1.6).timeout.connect(dust.queue_free)

	if flesh:
		return
	var d := Decal.new()
	d.size = Vector3(0.2, 0.3, 0.2)
	d.texture_albedo = _decal_tex
	scene.add_child(d)
	d.global_position = pos
	d.global_basis = Basis(Quaternion(Vector3.UP, normal)).rotated(normal, randf() * TAU)
	_decals.append(d)
	if _decals.size() > 64:
		var old: Node = _decals.pop_front()
		if is_instance_valid(old):
			old.queue_free()


# --------------------------------------------------------------------------
# Reload / ammo
# --------------------------------------------------------------------------
func reload() -> void:
	if current == Kind.PORTAL or reloading or mag >= mag_size or reserve <= 0:
		return
	reloading = true
	_reload_token += 1
	var token := _reload_token
	if current == Kind.SHOTGUN:
		_reload_shotgun(token)
		return
	var empty := mag <= 0
	var clip := "reload_empty" if empty else "reload"
	_play(clip)
	Game.play_2d(clip, -2.0)
	var length := _anim_len(clip, reload_time)
	# the fresh magazine seats at ~1.06 s into either clip
	var seat := minf(1.06, length)
	await get_tree().create_timer(seat).timeout
	if token != _reload_token:
		return
	var take := mini(mag_size - mag, reserve)
	mag += take
	reserve -= take
	_emit_ammo()
	await get_tree().create_timer(maxf(length - seat, 0.0)).timeout
	if token != _reload_token:
		return
	reloading = false
	_play(_idle_name())


## Pump-action: tilt the gun, thumb shells in one at a time, then (if the chamber was empty) pump.
func _reload_shotgun(token: int) -> void:
	var was_empty := mag <= 0
	_play("reload_start")
	await get_tree().create_timer(_anim_len("reload_start", 0.4)).timeout
	if token != _reload_token:
		return
	var shell_len := _anim_len("reload_shell", 0.55)
	while mag < mag_size and reserve > 0:
		_play("reload_shell")
		Game.play_2d("shell_in", -3.0)
		await get_tree().create_timer(0.30).timeout
		if token != _reload_token:
			return
		mag += 1
		reserve -= 1
		_emit_ammo()
		await get_tree().create_timer(maxf(shell_len - 0.30, 0.0)).timeout
		if token != _reload_token:
			return
	_play("reload_end")
	await get_tree().create_timer(_anim_len("reload_end", 0.4)).timeout
	if token != _reload_token:
		return
	if was_empty:
		_play("pump")
		Game.play_2d("pump", -3.0)
		await get_tree().create_timer(_anim_len("pump", 0.5)).timeout
		if token != _reload_token:
			return
	reloading = false
	_play(_idle_name())


func add_ammo(amount: int) -> bool:
	_sync_store()
	var added := false
	for k: int in DEFS:
		var cap: int = DEFS[k].max_reserve
		var give := amount if k == Kind.PISTOL else maxi(2, amount / 6)
		if int(_res_store[k]) < cap:
			_res_store[k] = mini(int(_res_store[k]) + give, cap)
			added = true
	reserve = _res_store[current]
	_emit_ammo()
	return added


func on_player_died() -> void:
	_reload_token += 1
	reloading = false


func on_player_respawn() -> void:
	_sync_store()
	for k: int in DEFS:
		_mag_store[k] = DEFS[k].mag
		_res_store[k] = maxi(int(_res_store[k]), DEFS[k].start_reserve * 3 / 4)
	mag = _mag_store[current]
	reserve = _res_store[current]
	reloading = false
	_reload_token += 1
	_play("draw")
	_emit_ammo()
