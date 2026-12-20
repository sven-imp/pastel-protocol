extends Node3D
## Builds the whole level in code (CSG rooms + props) and wires up the game flow.
##
##   BOOT  ->  corridor  ->  PUZZLE ROOM  ->  door 1  ->  ARENA  ->  door 2  ->  THE HEAP  ->  terminal
##   (tutorial)            (2 plates, crates)           (5 daemons)             (bhop gaps)
##
## Forward is -Z. All rooms are CSG shells with openings cut through the walls.

const T := 1.0                         # wall thickness
const KILL_Y := -9.0                   # touching the pink sea teleports you to the checkpoint

var player: Player
var hud: Hud

var _checkpoint := Transform3D(Basis.IDENTITY, Vector3(0.0, 0.05, 2.0))
var _arena_left := 0
var _door1: Door
var _door2: Door
var _mats: Dictionary = {}
var _pulse: ShaderMaterial


func _ready() -> void:
	add_to_group("level")
	Input.mouse_mode = Input.MOUSE_MODE_CAPTURED
	_make_materials()
	_make_environment()
	_build_world()
	# CSG collision is built on the next idle frame - hold the dynamic stuff back until it exists.
	await get_tree().create_timer(0.3).timeout
	_spawn_player()
	_spawn_dynamic()
	_wire_flow()
	hud.set_objective("Head north.  Jump the steps (SPACE).")


func _process(_delta: float) -> void:
	if _pulse != null and player != null:
		_pulse.set_shader_parameter("origin", player.global_position)


func _physics_process(_delta: float) -> void:
	if player == null or player.dead:
		return
	if player.global_position.y < KILL_Y:
		player.global_transform = _checkpoint
		player.velocity = Vector3.ZERO
		var dmg := mini(10, player.health - 1)
		if dmg > 0:
			player.take_damage(dmg)
		Game.toast.emit("kernel panic - back to checkpoint")


# ==========================================================================
# Materials + environment
# ==========================================================================
func _noise_tex(freq: float, as_normal := false, strength := 2.0) -> NoiseTexture2D:
	var n := FastNoiseLite.new()
	n.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	n.frequency = freq
	var t := NoiseTexture2D.new()
	t.noise = n
	t.width = 512
	t.height = 512
	t.seamless = true
	t.as_normal_map = as_normal
	t.bump_strength = strength
	return t


func _grid_texture(line: Color, size := 128, border := 2) -> ImageTexture:
	var img := Image.create_empty(size, size, true, Image.FORMAT_RGBA8)
	img.fill(Color.WHITE)
	for i in size:
		for b in border:
			img.set_pixel(i, b, line)
			img.set_pixel(b, i, line)
	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)


func _pbr(albedo: Color, metallic: float, rough: float, tile := 0.5) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = albedo
	m.metallic = metallic
	m.roughness = rough
	m.uv1_triplanar = true
	m.uv1_world_triplanar = true
	m.uv1_scale = Vector3.ONE * tile
	m.normal_enabled = true
	m.normal_texture = _noise_tex(0.02, true, 2.5)
	m.normal_scale = 0.6
	m.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS_ANISOTROPIC
	return m


func _make_materials() -> void:
	var wall := _pbr(Color("#6c6f93"), 0.12, 0.55, 0.5)
	wall.albedo_texture = _grid_texture(Color(0.62, 0.62, 0.7))
	_mats["wall"] = wall

	# rings of light that ripple out from the player across every wall (and floor)
	_pulse = ShaderMaterial.new()
	_pulse.shader = load("res://assets/shaders/wall_pulse.gdshader") as Shader
	wall.next_pass = _pulse

	var floor_m := _pbr(Color("#26263a"), 0.25, 0.2, 0.25)
	floor_m.albedo_texture = _grid_texture(Color(0.95, 0.55, 0.8), 128, 2)
	_mats["floor"] = floor_m

	_mats["platform"] = _pbr(Color("#b4befe"), 0.25, 0.35, 0.5)
	_mats["cover"] = _pbr(Color("#45475a"), 0.55, 0.4, 0.5)
	_mats["desk"] = _pbr(Color("#cba6f7"), 0.1, 0.5, 0.8)
	_mats["rim"] = Game.glow_material(Color("#f5c2e7"), 3.5)
	_mats["lamp"] = Game.glow_material(Color("#fff0f6"), 4.0)
	var screen := ShaderMaterial.new()
	screen.shader = load("res://assets/shaders/screen.gdshader") as Shader
	_mats["screen"] = screen
	var sea := ShaderMaterial.new()
	sea.shader = load("res://assets/shaders/sea.gdshader") as Shader
	sea.set_shader_parameter("noise_tex", _noise_tex(0.01))
	_mats["sea"] = sea


func _make_environment() -> void:
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color("#11111b")
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color("#8e82c4")
	env.ambient_light_energy = 0.35
	env.tonemap_mode = Environment.TONE_MAPPER_ACES
	env.tonemap_white = 6.0

	# Forward+ eye candy
	env.sdfgi_enabled = true
	env.sdfgi_use_occlusion = true
	env.sdfgi_bounce_feedback = 0.5
	env.sdfgi_cascades = 4
	env.sdfgi_min_cell_size = 0.25
	env.ssao_enabled = true
	env.ssao_radius = 1.4
	env.ssao_intensity = 2.0
	env.ssr_enabled = true
	env.ssr_max_steps = 48
	env.glow_enabled = true
	env.glow_intensity = 0.8
	env.glow_bloom = 0.08
	env.glow_hdr_threshold = 1.0
	env.glow_blend_mode = Environment.GLOW_BLEND_MODE_SCREEN
	env.volumetric_fog_enabled = true
	env.volumetric_fog_density = 0.014
	env.volumetric_fog_albedo = Color("#c7b8ff")
	env.volumetric_fog_length = 80.0
	env.volumetric_fog_gi_inject = 1.0
	env.volumetric_fog_anisotropy = 0.45
	env.adjustment_enabled = true
	env.adjustment_saturation = 1.08
	env.adjustment_contrast = 1.04

	var we := WorldEnvironment.new()
	we.environment = env
	add_child(we)


# ==========================================================================
# Build helpers
# ==========================================================================
func _room(label: String, mn: Vector3, mx: Vector3, openings: Array = [], floor_overlay := true) -> void:
	var comb := CSGCombiner3D.new()
	comb.name = label
	comb.use_collision = true
	add_child(comb)
	var size := mx - mn
	var center := (mn + mx) * 0.5
	var wall: Material = _mats["wall"]

	var outer := CSGBox3D.new()
	outer.size = size + Vector3.ONE * T * 2.0
	outer.position = center
	outer.material = wall
	comb.add_child(outer)

	var inner := CSGBox3D.new()
	inner.operation = CSGShape3D.OPERATION_SUBTRACTION
	inner.size = size
	inner.position = center
	inner.material = wall
	comb.add_child(inner)

	for o: Dictionary in openings:
		var side: String = o["side"]
		var pos: float = o["pos"]
		var w: float = o.get("w", 4.0)
		var h: float = o.get("h", 4.6)
		var y0: float = o.get("y", mn.y)
		var cut := CSGBox3D.new()
		cut.operation = CSGShape3D.OPERATION_SUBTRACTION
		cut.material = wall
		var cy := y0 + h * 0.5
		match side:
			"n":
				cut.size = Vector3(w, h + 0.01, T + 0.4)
				cut.position = Vector3(pos, cy, mn.z - T * 0.5)
			"s":
				cut.size = Vector3(w, h + 0.01, T + 0.4)
				cut.position = Vector3(pos, cy, mx.z + T * 0.5)
			"e":
				cut.size = Vector3(T + 0.4, h + 0.01, w)
				cut.position = Vector3(mx.x + T * 0.5, cy, pos)
			"w":
				cut.size = Vector3(T + 0.4, h + 0.01, w)
				cut.position = Vector3(mn.x - T * 0.5, cy, pos)
		comb.add_child(cut)

	if floor_overlay:
		var fm := (_mats["floor"] as StandardMaterial3D).duplicate() as StandardMaterial3D
		fm.uv1_scale = Vector3(size.x / 4.0, size.z / 4.0, 1.0)
		fm.uv1_triplanar = false
		fm.next_pass = _pulse
		var pm := PlaneMesh.new()
		pm.size = Vector2(size.x, size.z)
		pm.material = fm
		var mi := MeshInstance3D.new()
		mi.mesh = pm
		mi.position = Vector3(center.x, mn.y + 0.004, center.z)
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(mi)


func _corridor(label: String, z_from: float, z_to: float, x := 0.0) -> void:
	# inner volume 4 wide x 4.6 tall; open at both ends
	var mn := Vector3(x - 2.0, 0.0, minf(z_from, z_to))
	var mx := Vector3(x + 2.0, 4.6, maxf(z_from, z_to))
	_room(label, mn, mx, [
		{"side": "n", "pos": x, "w": 4.04, "h": 4.62},
		{"side": "s", "pos": x, "w": 4.04, "h": 4.62},
	])


func _box(center: Vector3, size: Vector3, mat_name: String) -> StaticBody3D:
	var body := StaticBody3D.new()
	body.collision_layer = 1
	body.position = center
	var bm := BoxMesh.new()
	bm.size = size
	bm.material = _mats[mat_name]
	var mi := MeshInstance3D.new()
	mi.mesh = bm
	body.add_child(mi)
	var cs := CollisionShape3D.new()
	var bs := BoxShape3D.new()
	bs.size = size
	cs.shape = bs
	body.add_child(cs)
	add_child(body)
	return body


func _platform(top_center: Vector3, size: Vector2, light := true) -> void:
	_box(top_center + Vector3(0.0, -0.5, 0.0), Vector3(size.x, 1.0, size.y), "platform")
	var rim := MeshInstance3D.new()
	var rm := BoxMesh.new()
	rm.size = Vector3(size.x + 0.05, 0.05, size.y + 0.05)
	rm.material = _mats["rim"]
	rim.mesh = rm
	rim.position = top_center + Vector3(0.0, -0.03, 0.0)
	rim.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(rim)
	if light:
		_omni(top_center + Vector3(0.0, 2.2, 0.0), Color("#f5c2e7"), 0.9, 9.0, false)


func _omni(pos: Vector3, color: Color, energy: float, rng: float, shadows: bool) -> OmniLight3D:
	var l := OmniLight3D.new()
	l.position = pos
	l.light_color = color
	l.light_energy = energy
	l.omni_range = rng
	l.shadow_enabled = shadows
	add_child(l)
	return l


func _lamp(pos: Vector3, color := Color("#ffe8f4"), energy := 1.6, rng := 14.0, shadows := false) -> void:
	var mi := MeshInstance3D.new()
	var bm := BoxMesh.new()
	bm.size = Vector3(2.2, 0.08, 0.5)
	bm.material = _mats["lamp"]
	mi.mesh = bm
	mi.position = pos
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(mi)
	_omni(pos + Vector3(0.0, -0.4, 0.0), color, energy, rng, shadows)


func _sign(text: String, pos: Vector3, yaw_deg := 0.0, color := Color("#f5c2e7"), pixel := 0.012) -> void:
	var l := Label3D.new()
	l.text = text
	l.pixel_size = pixel
	l.font_size = 64
	l.modulate = color * 1.6
	l.outline_size = 0
	l.shaded = false
	l.double_sided = false
	l.position = pos
	l.rotation_degrees.y = yaw_deg
	add_child(l)


func _trigger(center: Vector3, size: Vector3, cb: Callable) -> void:
	var a := Area3D.new()
	a.collision_layer = 0
	a.collision_mask = 2
	a.position = center
	var cs := CollisionShape3D.new()
	var b := BoxShape3D.new()
	b.size = size
	cs.shape = b
	a.add_child(cs)
	add_child(a)
	a.body_entered.connect(func(body: Node3D) -> void:
		if body is Player and a.monitoring:
			a.set_deferred("monitoring", false)
			cb.call())


func _checkpoint_at(feet: Vector3, size: Vector3, objective := "") -> void:
	_trigger(feet + Vector3.UP * (size.y * 0.5), size, func() -> void:
		_checkpoint = Transform3D(Basis.IDENTITY, feet + Vector3.UP * 0.05)
		Game.toast.emit("checkpoint saved")
		Game.play_2d("checkpoint", -8.0)
		if objective != "":
			hud.set_objective(objective))


# ==========================================================================
# Static world
# ==========================================================================
func _build_world() -> void:
	# ---- ROOM 1: BOOT --------------------------------------------------------
	_room("Boot", Vector3(-9, 0, -18), Vector3(9, 7, 6), [{"side": "n", "pos": 0.0}])
	for z in [0.0, -8.0, -15.0]:
		_lamp(Vector3(0.0, 6.9, z), Color("#ffe8f4"), 1.7, 14.0, z == -8.0)
	# parkour steps (each needs a jump)
	_box(Vector3(6.5, 0.25, -6.0), Vector3(4.0, 0.5, 3.0), "platform")
	_box(Vector3(6.5, 0.5, -9.0), Vector3(4.0, 1.0, 3.0), "platform")
	_box(Vector3(6.5, 0.75, -12.0), Vector3(4.0, 1.5, 3.0), "platform")
	# Sven's desk: ultrawide, a stack of empty Thai tea cans
	_box(Vector3(-7.4, 0.4, -4.0), Vector3(1.7, 0.8, 3.8), "desk")
	_box(Vector3(-8.0, 1.35, -4.0), Vector3(0.08, 0.75, 2.2), "screen")
	_box(Vector3(-7.9, 0.95, -4.0), Vector3(0.12, 0.3, 0.3), "cover")
	for i in 3:
		var can := Props.instance_model("res://assets/models/tea_can.glb")
		can.scale = Vector3.ONE * 2.6
		can.position = Vector3(-6.9, 0.8 + (0.0 if i < 2 else 0.43), -3.1 - (i % 2) * 0.45)
		add_child(can)
	_sign("sven-imp@endeavouros ~ $ ./pastel-protocol\n> daemons detected: 9\n> arch, btw", Vector3(-7.94, 1.38, -4.0), 90.0, Color("#94e2d5"), 0.006)
	_sign("~/pastel-protocol $ _", Vector3(-3.5, 4.2, -17.95), 0.0, Color("#f5c2e7"), 0.018)
	_sign("men snälla... don't die", Vector3(-3.5, 3.5, -17.95), 0.0, Color("#b4befe"), 0.009)
	_sign("SPACE to jump - HOLD it to auto-bhop\nstrafe in the air to keep your speed", Vector3(4.0, 4.4, -17.95), 0.0, Color("#cba6f7"), 0.007)

	# ---- CORRIDOR 1 ----------------------------------------------------------
	_corridor("Corridor1", -27.0, -19.0)
	_lamp(Vector3(0.0, 4.5, -23.0), Color("#cba6f7"), 1.4, 10.0)

	# ---- ROOM 2: PUZZLE ------------------------------------------------------
	_room("Puzzle", Vector3(-10, 0, -52), Vector3(10, 8, -28), [
		{"side": "s", "pos": 0.0},
		{"side": "n", "pos": 0.0},
	])
	for p in [Vector3(-5, 7.9, -35), Vector3(5, 7.9, -35), Vector3(-5, 7.9, -46), Vector3(5, 7.9, -46)]:
		_lamp(p, Color("#ffe8f4"), 1.5, 15.0, p.x < 0.0 and p.z > -40.0)
	_box(Vector3(-9.4, 2.5, -45.0), Vector3(1.2, 5.0, 3.0), "cover")
	_box(Vector3(9.4, 2.5, -33.5), Vector3(1.2, 5.0, 3.0), "cover")
	_box(Vector3(0.0, 0.9, -40.0), Vector3(2.0, 1.8, 2.0), "cover")
	_sign("STAND ON ONE.\nCARRY A CRATE TO THE OTHER.", Vector3(-5.0, 4.3, -51.95), 0.0, Color("#f5c2e7"), 0.011)
	_sign("[E] pick up  -  [LMB] throw", Vector3(-5.0, 3.4, -51.95), 0.0, Color("#b4befe"), 0.008)

	# ---- CORRIDOR 2 (door 1 lives here) -----------------------------------
	_corridor("Corridor2", -61.0, -53.0)
	_lamp(Vector3(0.0, 4.5, -58.0), Color("#f38ba8"), 1.2, 9.0)

	# ---- ROOM 3: ARENA -------------------------------------------------------
	_room("Arena", Vector3(-14, 0, -86), Vector3(14, 12, -62), [
		{"side": "s", "pos": 0.0},
		{"side": "n", "pos": 0.0},
	])
	for p in [Vector3(-8, 11.9, -68), Vector3(8, 11.9, -68), Vector3(-8, 11.9, -80), Vector3(8, 11.9, -80), Vector3(0, 11.9, -74)]:
		_lamp(p, Color("#e7d6ff"), 2.2, 20.0, p.x == 0.0)
	for px in [-7.0, 7.0]:
		for pz in [-70.0, -79.0]:
			_box(Vector3(px, 6.0, pz), Vector3(2.0, 12.0, 2.0), "cover")
	_box(Vector3(0.0, 0.6, -74.0), Vector3(7.0, 1.2, 1.0), "cover")
	_box(Vector3(-11.5, 0.6, -66.0), Vector3(3.0, 1.2, 1.0), "cover")
	_box(Vector3(11.5, 0.6, -66.0), Vector3(3.0, 1.2, 1.0), "cover")
	_sign("$ pkill -9 daemon", Vector3(0.0, 8.5, -85.95), 0.0, Color("#f38ba8"), 0.03)

	# ---- CORRIDOR 3 (door 2) ---------------------------------------------------
	_corridor("Corridor3", -95.0, -87.0)
	_lamp(Vector3(0.0, 4.5, -92.0), Color("#94e2d5"), 1.2, 9.0)

	# ---- ROOM 4: THE HEAP ----------------------------------------------------
	_room("Heap", Vector3(-12, -12, -160), Vector3(12, 16, -96), [
		{"side": "s", "pos": 0.0, "y": 0.0},
	], false)
	_lamp(Vector3(0, 15.9, -108), Color("#e7d6ff"), 2.4, 26.0)
	_lamp(Vector3(0, 15.9, -128), Color("#e7d6ff"), 2.4, 26.0)
	_lamp(Vector3(0, 15.9, -148), Color("#e7d6ff"), 2.4, 26.0)
	# entry ledge, then the gap course (edge-to-edge gaps of 3-4.2 m; rises limited to 0.25 m)
	_box(Vector3(0.0, -6.0, -98.5), Vector3(10.0, 12.0, 5.0), "platform")
	_platform(Vector3(0.0, 0.0, -106.0), Vector2(5, 4))
	_platform(Vector3(3.0, 0.0, -113.0), Vector2(4, 4))
	_platform(Vector3(-3.0, 0.25, -121.0), Vector2(4, 4))
	_platform(Vector3(2.0, 0.25, -129.2), Vector2(4, 4))
	_platform(Vector3(-2.0, 0.25, -137.4), Vector2(4, 4))
	_platform(Vector3(0.0, 0.25, -146.2), Vector2(12, 6))
	# the pink sea (purely visual; KILL_Y teleports you before you touch it)
	var sea := MeshInstance3D.new()
	var sp := PlaneMesh.new()
	sp.size = Vector2(24, 64)
	sp.subdivide_width = 48
	sp.subdivide_depth = 128
	sp.material = _mats["sea"]
	sea.mesh = sp
	sea.position = Vector3(0.0, KILL_Y - 0.2, -128.0)
	sea.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(sea)
	_omni(Vector3(0.0, KILL_Y + 2.0, -112.0), Color("#f38ba8"), 2.0, 22.0, false)
	_omni(Vector3(0.0, KILL_Y + 2.0, -134.0), Color("#f38ba8"), 2.0, 22.0, false)
	_sign("HOLD SPACE.  STRAFE IN THE AIR.", Vector3(0.0, 4.2, -108.5), 0.0, Color("#f5c2e7"), 0.012)
	_sign("SYSTEM CLEAN?", Vector3(0.0, 5.5, -159.95), 0.0, Color("#a6e3a1"), 0.03)

	# ---- Doors -------------------------------------------------------------------
	_door1 = Door.new()
	_door1.position = Vector3(0.0, 0.0, -55.0)
	add_child(_door1)
	_door2 = Door.new()
	_door2.position = Vector3(0.0, 0.0, -89.0)
	add_child(_door2)


# ==========================================================================
# Dynamic stuff
# ==========================================================================
func _spawn_player() -> void:
	player = Player.new()
	player.position = _checkpoint.origin
	add_child(player)
	hud = Hud.new()
	add_child(hud)
	hud.setup(player)
	var pm := PortalManager.new()
	pm.name = "PortalManager"
	add_child(pm)
	pm.setup(player)
	player.died.connect(func() -> void:
		await get_tree().create_timer(1.1).timeout
		if player.dead:
			hud.show_death())


func _pickup(kind: Pickup.Kind, pos: Vector3, amount: int) -> void:
	var p := Pickup.new()
	p.kind = kind
	p.amount = amount
	p.position = pos
	add_child(p)


func _daemon(pos: Vector3, in_arena := false) -> void:
	var d := Daemon.new()
	d.position = pos
	add_child(d)
	if in_arena:
		_arena_left += 1
		d.died.connect(_on_arena_daemon_died)


func _spawn_dynamic() -> void:
	# boot room
	_pickup(Pickup.Kind.AMMO, Vector3(-4.0, 0.0, -12.0), 24)
	_pickup(Pickup.Kind.HEALTH, Vector3(4.0, 0.0, -14.0), 25)

	# puzzle room
	for cx in [-2.0, 2.0]:
		var c := Crate.new()
		c.position = Vector3(cx, 0.42, -32.5)
		add_child(c)
	var plate_a := PressurePlate.new()
	plate_a.position = Vector3(-7.0, 0.0, -38.0)
	add_child(plate_a)
	var plate_b := PressurePlate.new()
	plate_b.position = Vector3(7.0, 0.0, -46.0)
	add_child(plate_b)
	_door1.link_plates([plate_a, plate_b])
	_pickup(Pickup.Kind.AMMO, Vector3(8.0, 0.0, -30.0), 24)
	_pickup(Pickup.Kind.HEALTH, Vector3(-8.0, 0.0, -49.0), 25)
	_daemon(Vector3(-6.0, 5.5, -48.0))
	_daemon(Vector3(7.0, 6.0, -36.0))

	# arena
	_pickup(Pickup.Kind.AMMO, Vector3(-3.0, 0.0, -64.5), 24)
	_pickup(Pickup.Kind.AMMO, Vector3(3.0, 0.0, -64.5), 24)
	_pickup(Pickup.Kind.HEALTH, Vector3(-11.5, 0.0, -64.0), 25)
	_pickup(Pickup.Kind.HEALTH, Vector3(11.5, 0.0, -64.0), 25)
	for p in [Vector3(-10, 4, -69), Vector3(10, 5, -73), Vector3(-9, 7, -81), Vector3(9, 4.5, -82), Vector3(0, 8, -84)]:
		_daemon(p, true)

	# heap
	_pickup(Pickup.Kind.HEALTH, Vector3(-3.0, 0.0, -99.0), 25)
	_pickup(Pickup.Kind.AMMO, Vector3(3.0, 0.0, -99.0), 24)
	_daemon(Vector3(-7.0, 4.0, -118.0))
	_daemon(Vector3(7.0, 5.0, -134.0))

	# terminal on the far platform, facing the player (+Z)
	var term := Terminal.new()
	term.position = Vector3(0.0, 0.25, -148.2)
	term.rotation_degrees.y = 180.0
	add_child(term)
	term.activated.connect(_win)


func _wire_flow() -> void:
	_checkpoint_at(Vector3(0.0, 0.0, -22.0), Vector3(4.0, 4.0, 1.5))
	_trigger(Vector3(0.0, 2.0, -30.0), Vector3(6.0, 4.0, 1.5), func() -> void:
		hud.set_objective("Hold one plate with YOU, the other with a CRATE.  (daemons are watching)"))
	_checkpoint_at(Vector3(0.0, 0.0, -29.0), Vector3(5.0, 4.0, 1.0))
	_door1.opened.connect(func() -> void:
		Game.toast.emit("door unlocked")
		hud.set_objective("Door open.  Go north - the arena is next."))
	_checkpoint_at(Vector3(0.0, 0.0, -63.5), Vector3(6.0, 4.0, 1.0), "Clear the arena: %d daemons left." % _arena_left)
	_checkpoint_at(Vector3(0.0, 0.0, -98.0), Vector3(6.0, 4.0, 1.0), "Cross the heap.  Hold SPACE, strafe in the air.  Find the terminal.")
	_checkpoint_at(Vector3(0.0, 0.25, -143.8), Vector3(8.0, 4.0, 1.0), "Press the terminal.  [E]")


func _on_arena_daemon_died(_d: Daemon) -> void:
	_arena_left -= 1
	if _arena_left > 0:
		hud.set_objective("Clear the arena: %d daemons left." % _arena_left)
	else:
		hud.set_objective("Arena clear.  Door unlocked - north.")
		Game.toast.emit("arena clear - door unlocked")
		_door2.latch_open()


func _win() -> void:
	Game.running = false
	Game.locked = true
	Game.play_2d("win")
	await get_tree().create_timer(0.9).timeout
	get_tree().paused = true
	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	hud.show_win()


func respawn_player() -> void:
	if player == null:
		return
	player.respawn(_checkpoint)
	hud.hide_death()
