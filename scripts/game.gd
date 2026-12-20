extends Node
## Autoload "Game": input map, audio helpers, shared run stats and tiny utilities.
## Registered in project.godot as `Game`.

signal toast(text: String)
signal pause_changed(paused: bool)

const SFX_NAMES := [
	"shoot", "shotgun", "portal_blue", "portal_orange", "portal_pass", "portal_fizzle", "pump", "shell_in", "reload", "reload_empty", "empty", "hit", "enemy_shoot", "enemy_die", "enemy_alert",
	"hurt", "pickup", "step1", "step2", "jump", "land", "plate_down", "plate_up",
	"door", "button", "checkpoint", "win", "death", "enemy_charge",
]

var sensitivity := 0.0022
var kills := 0
var shots := 0
var hits := 0
var deaths := 0
var run_time := 0.0
var running := true     # run timer on/off
var locked := false     # true on the win screen (no un-pausing by clicking)
var sfx: Dictionary = {}
var _music: AudioStreamPlayer


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	_setup_input()
	for sfx_name: String in SFX_NAMES:
		var path := "res://assets/audio/%s.wav" % sfx_name
		if ResourceLoader.exists(path):
			sfx[sfx_name] = load(path)
	_start_music()


func _process(delta: float) -> void:
	if running and not get_tree().paused:
		run_time += delta
	if Input.is_action_just_pressed("sens_up"):
		sensitivity = minf(sensitivity * 1.15, 0.02)
		toast.emit("Sensitivity %.2f" % (sensitivity * 1000.0))
	if Input.is_action_just_pressed("sens_down"):
		sensitivity = maxf(sensitivity / 1.15, 0.0003)
		toast.emit("Sensitivity %.2f" % (sensitivity * 1000.0))


func _input(event: InputEvent) -> void:
	if locked:
		return
	if event.is_action_pressed("pause"):
		set_paused(not get_tree().paused)
	elif get_tree().paused and event is InputEventMouseButton and event.pressed:
		set_paused(false)


func set_paused(value: bool) -> void:
	get_tree().paused = value
	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE if value else Input.MOUSE_MODE_CAPTURED
	pause_changed.emit(value)


func restart() -> void:
	kills = 0
	shots = 0
	hits = 0
	deaths = 0
	run_time = 0.0
	running = true
	locked = false
	get_tree().paused = false
	get_tree().reload_current_scene()


# --------------------------------------------------------------------------
# Input map (built in code so project.godot stays readable)
# --------------------------------------------------------------------------
func _setup_input() -> void:
	_key("move_forward", KEY_W)
	_key("move_forward", KEY_UP)
	_key("move_back", KEY_S)
	_key("move_back", KEY_DOWN)
	_key("move_left", KEY_A)
	_key("move_left", KEY_LEFT)
	_key("move_right", KEY_D)
	_key("move_right", KEY_RIGHT)
	_key("jump", KEY_SPACE)
	_key("crouch", KEY_CTRL)
	_key("crouch", KEY_C)
	_key("walk", KEY_SHIFT)
	_key("reload", KEY_R)
	_key("use", KEY_E)
	_key("pause", KEY_ESCAPE)
	_key("confirm", KEY_ENTER)
	_key("confirm", KEY_KP_ENTER)
	_key("sens_up", KEY_EQUAL)
	_key("sens_down", KEY_MINUS)
	_key("toggle_bhop", KEY_B)
	_key("inspect", KEY_F)
	_key("weapon_1", KEY_1)
	_key("weapon_2", KEY_2)
	_key("weapon_3", KEY_3)
	_key("clear_portals", KEY_Q)
	_mouse("fire", MOUSE_BUTTON_LEFT)
	_mouse("fire2", MOUSE_BUTTON_RIGHT)


func _key(action: String, keycode: Key) -> void:
	if not InputMap.has_action(action):
		InputMap.add_action(action, 0.2)
	var ev := InputEventKey.new()
	ev.physical_keycode = keycode
	InputMap.action_add_event(action, ev)


func _mouse(action: String, button: MouseButton) -> void:
	if not InputMap.has_action(action):
		InputMap.add_action(action, 0.2)
	var ev := InputEventMouseButton.new()
	ev.button_index = button
	InputMap.action_add_event(action, ev)


# --------------------------------------------------------------------------
# Audio
# --------------------------------------------------------------------------
func _start_music() -> void:
	var path := "res://assets/audio/music.wav"
	if not ResourceLoader.exists(path):
		return
	var stream := load(path) as AudioStreamWAV
	if stream == null:
		return
	stream.loop_mode = AudioStreamWAV.LOOP_FORWARD
	stream.loop_begin = 0
	stream.loop_end = int(stream.get_length() * stream.mix_rate)
	_music = AudioStreamPlayer.new()
	_music.stream = stream
	_music.volume_db = -10.0
	add_child(_music)
	_music.play()


func play_2d(sfx_name: String, volume_db := 0.0, pitch := 1.0) -> void:
	var stream: AudioStream = sfx.get(sfx_name)
	if stream == null:
		return
	var p := AudioStreamPlayer.new()
	p.stream = stream
	p.volume_db = volume_db
	p.pitch_scale = pitch
	p.finished.connect(p.queue_free)
	add_child(p)
	p.play()


func play_3d(sfx_name: String, pos: Vector3, volume_db := 0.0, pitch := 1.0) -> void:
	var stream: AudioStream = sfx.get(sfx_name)
	var scene := get_tree().current_scene
	if stream == null or scene == null:
		return
	var p := AudioStreamPlayer3D.new()
	p.stream = stream
	p.volume_db = volume_db
	p.pitch_scale = pitch
	p.unit_size = 9.0
	p.max_distance = 80.0
	p.finished.connect(p.queue_free)
	scene.add_child(p)
	p.global_position = pos
	p.play()


# --------------------------------------------------------------------------
# Utilities
# --------------------------------------------------------------------------
func glow_material(color: Color, energy := 3.0) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = color.darkened(0.4)
	m.emission_enabled = true
	m.emission = color
	m.emission_energy_multiplier = energy
	return m


func find_node_of_type(root: Node, type_name: String) -> Node:
	if root.is_class(type_name):
		return root
	for child in root.get_children():
		var found := find_node_of_type(child, type_name)
		if found != null:
			return found
	return null


func collect_meshes(root: Node, out: Array = []) -> Array:
	if root is MeshInstance3D:
		out.append(root)
	for child in root.get_children():
		collect_meshes(child, out)
	return out
