class_name Hud
extends CanvasLayer
## All UI is built in code: Catppuccin-Mocha-Pink palette.

const PINK := Color("#f5c2e7")
const MAUVE := Color("#cba6f7")
const LAVENDER := Color("#b4befe")
const TEXT := Color("#cdd6f4")
const RED := Color("#f38ba8")
const BASE := Color("#1e1e2e")
const SURFACE := Color("#313244")

var player: Player

var _health_bar: ProgressBar
var _health_label: Label
var _ammo_label: Label
var _reserve_label: Label
var _speed_label: Label
var _objective: Label
var _hint: Label
var _toast: Label
var _crosshair: Control
var _hit_marker: Control
var _post: ColorRect
var _post_mat: ShaderMaterial
var _overlay: Control
var _overlay_title: Label
var _overlay_body: RichTextLabel
var _overlay_sub: Label
var _mono: SystemFont

var _hurt := 0.0
var _hit_t := 0.0
var _hit_kill := false
var _toast_t := 0.0
var state := "play"   # play | pause | dead | win


func setup(p: Player) -> void:
	player = p
	layer = 10
	process_mode = Node.PROCESS_MODE_ALWAYS
	_mono = SystemFont.new()
	_mono.font_names = PackedStringArray(["JetBrains Mono", "Fira Code", "DejaVu Sans Mono", "monospace"])

	_build_post()
	_build_play_ui()
	_build_overlay()

	player.health_changed.connect(_on_health)
	player.damaged.connect(_on_damaged)
	player.weapon.ammo_changed.connect(_on_ammo)
	player.weapon.hit_marker.connect(_on_hit_marker)
	Game.toast.connect(show_toast)
	Game.pause_changed.connect(_on_pause)
	_on_health(player.health)
	_on_ammo(player.weapon.mag, player.weapon.reserve)


# --------------------------------------------------------------------------
# Construction
# --------------------------------------------------------------------------
func _label(text: String, size: int, color: Color, mono := true) -> Label:
	var l := Label.new()
	l.text = text
	l.add_theme_font_size_override("font_size", size)
	l.add_theme_color_override("font_color", color)
	l.add_theme_color_override("font_outline_color", Color(0.05, 0.04, 0.08, 0.9))
	l.add_theme_constant_override("outline_size", 6)
	if mono:
		l.add_theme_font_override("font", _mono)
	l.mouse_filter = Control.MOUSE_FILTER_IGNORE
	return l


func _build_post() -> void:
	var post_layer := CanvasLayer.new()
	post_layer.layer = 5
	post_layer.process_mode = Node.PROCESS_MODE_ALWAYS
	add_child(post_layer)
	_post = ColorRect.new()
	_post.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_post_mat = ShaderMaterial.new()
	_post_mat.shader = load("res://assets/shaders/post.gdshader") as Shader
	_post.material = _post_mat
	post_layer.add_child(_post)
	_post.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)


func _place(c: Control, preset: Control.LayoutPreset, l: float, t: float, r: float, b: float) -> void:
	## Anchor to a preset, then set offsets *relative to that anchor*.
	c.set_anchors_preset(preset)
	c.offset_left = l
	c.offset_top = t
	c.offset_right = r
	c.offset_bottom = b


func _build_play_ui() -> void:
	var root := Control.new()
	root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(root)
	root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)

	# crosshair + hit marker (custom draw so it reacts to weapon spread)
	_crosshair = Control.new()
	_crosshair.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_crosshair.draw.connect(_draw_crosshair)
	root.add_child(_crosshair)
	_crosshair.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)

	_hit_marker = Control.new()
	_hit_marker.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_hit_marker.draw.connect(_draw_hit_marker)
	root.add_child(_hit_marker)
	_hit_marker.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)

	# health (bottom-left)
	var hp_box := VBoxContainer.new()
	hp_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(hp_box)
	_place(hp_box, Control.PRESET_BOTTOM_LEFT, 48, -130, 388, -30)
	_health_label = _label("♥ 100", 44, PINK)
	hp_box.add_child(_health_label)
	_health_bar = ProgressBar.new()
	_health_bar.custom_minimum_size = Vector2(320, 12)
	_health_bar.show_percentage = false
	_health_bar.max_value = 100
	var bg := StyleBoxFlat.new()
	bg.bg_color = Color(SURFACE, 0.8)
	bg.set_corner_radius_all(6)
	var fg := StyleBoxFlat.new()
	fg.bg_color = PINK
	fg.set_corner_radius_all(6)
	_health_bar.add_theme_stylebox_override("background", bg)
	_health_bar.add_theme_stylebox_override("fill", fg)
	hp_box.add_child(_health_bar)

	# ammo (bottom-right)
	var ammo_box := HBoxContainer.new()
	ammo_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	ammo_box.alignment = BoxContainer.ALIGNMENT_END
	root.add_child(ammo_box)
	_place(ammo_box, Control.PRESET_BOTTOM_RIGHT, -388, -130, -48, -30)
	_ammo_label = _label("12", 64, TEXT)
	ammo_box.add_child(_ammo_label)
	_reserve_label = _label(" / 48", 30, LAVENDER)
	_reserve_label.size_flags_vertical = Control.SIZE_SHRINK_END
	ammo_box.add_child(_reserve_label)

	# speedometer (bottom-centre)
	_speed_label = _label("0 u/s", 26, MAUVE)
	_speed_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	root.add_child(_speed_label)
	_place(_speed_label, Control.PRESET_CENTER_BOTTOM, -120, -88, 120, -50)

	# objective (top-left)
	_objective = _label("", 22, TEXT)
	root.add_child(_objective)
	_place(_objective, Control.PRESET_TOP_LEFT, 48, 36, 1100, 80)

	# interaction hint (just under the crosshair)
	_hint = _label("", 24, PINK)
	_hint.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	root.add_child(_hint)
	_place(_hint, Control.PRESET_CENTER, -300, 70, 300, 110)

	# toast (top-centre)
	_toast = _label("", 26, LAVENDER)
	_toast.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	root.add_child(_toast)
	_place(_toast, Control.PRESET_CENTER_TOP, -400, 90, 400, 130)
	_toast.modulate.a = 0.0

	var help := _label("WASD move   SPACE jump (hold = auto-bhop, B toggles)   CTRL crouch   LMB fire   R reload   F inspect   1-3 / wheel weapons   LMB/RMB portals   Q clear portals   E use/carry   - / = sensitivity   ESC pause", 14, Color(TEXT, 0.45))
	help.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	root.add_child(help)
	_place(help, Control.PRESET_CENTER_BOTTOM, -700, -30, 700, -8)


func _build_overlay() -> void:
	_overlay = Control.new()
	_overlay.visible = false
	_overlay.mouse_filter = Control.MOUSE_FILTER_STOP
	add_child(_overlay)
	_overlay.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)

	var dim := ColorRect.new()
	dim.color = Color(0.07, 0.07, 0.11, 0.78)
	dim.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_overlay.add_child(dim)
	dim.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)

	var box := VBoxContainer.new()
	box.alignment = BoxContainer.ALIGNMENT_CENTER
	box.add_theme_constant_override("separation", 18)
	_overlay.add_child(box)
	box.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)

	_overlay_title = _label("", 72, PINK)
	_overlay_title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	box.add_child(_overlay_title)

	_overlay_body = RichTextLabel.new()
	_overlay_body.bbcode_enabled = true
	_overlay_body.fit_content = true
	_overlay_body.scroll_active = false
	_overlay_body.custom_minimum_size = Vector2(760, 0)
	_overlay_body.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	_overlay_body.add_theme_font_override("normal_font", _mono)
	_overlay_body.add_theme_font_size_override("normal_font_size", 22)
	_overlay_body.mouse_filter = Control.MOUSE_FILTER_IGNORE
	box.add_child(_overlay_body)

	_overlay_sub = _label("", 24, LAVENDER)
	_overlay_sub.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	box.add_child(_overlay_sub)


# --------------------------------------------------------------------------
# Updates
# --------------------------------------------------------------------------
func _process(delta: float) -> void:
	if player == null:
		return
	_speed_label.text = "%d u/s" % int(player.horizontal_speed * 10.0)
	var over := maxf(player.horizontal_speed - player.max_speed, 0.0)
	_speed_label.add_theme_color_override("font_color", PINK.lerp(Color("#f9e2af"), clampf(over / 8.0, 0.0, 1.0)))
	_hint.text = player.interact_hint

	_hurt = maxf(_hurt - delta * 1.8, 0.0)
	_post_mat.set_shader_parameter("hurt", _hurt)
	_post_mat.set_shader_parameter("aberration", 0.0012 + clampf(over / 12.0, 0.0, 1.0) * 0.003)
	_post_mat.set_shader_parameter("speed_blur", clampf((player.horizontal_speed - 9.0) / 10.0, 0.0, 1.0) * 0.8)

	if _toast_t > 0.0:
		_toast_t -= delta
		_toast.modulate.a = clampf(_toast_t / 0.5, 0.0, 1.0)

	_hit_t = maxf(_hit_t - delta, 0.0)
	_crosshair.queue_redraw()
	_hit_marker.queue_redraw()


func _draw_crosshair() -> void:
	var c := _crosshair.size * 0.5
	var spread_px := 7.0 + player.weapon.spread_now * 1400.0
	var col := PINK if state == "play" else Color(PINK, 0.0)
	var seg := 9.0
	for dir in [Vector2.LEFT, Vector2.RIGHT, Vector2.UP, Vector2.DOWN]:
		var d: Vector2 = dir
		_crosshair.draw_line(c + d * spread_px, c + d * (spread_px + seg), Color(0, 0, 0, 0.5), 5.0)
		_crosshair.draw_line(c + d * spread_px, c + d * (spread_px + seg), col, 2.5)
	_crosshair.draw_circle(c, 2.0, col)


func _draw_hit_marker() -> void:
	if _hit_t <= 0.0:
		return
	var c := _hit_marker.size * 0.5
	var a := clampf(_hit_t / 0.15, 0.0, 1.0)
	var col := (RED if _hit_kill else Color("#ffffff"))
	col.a = a
	var o := 12.0
	var l := 9.0
	for s in [Vector2(1, 1), Vector2(1, -1), Vector2(-1, 1), Vector2(-1, -1)]:
		var sv: Vector2 = s
		_hit_marker.draw_line(c + sv * o, c + sv * (o + l), col, 3.0)


func show_toast(text: String) -> void:
	_toast.text = text
	_toast.modulate.a = 1.0
	_toast_t = 2.6


func set_objective(text: String) -> void:
	_objective.text = "▸ " + text


func _on_health(hp: int) -> void:
	_health_label.text = "♥ %d" % hp
	_health_bar.value = hp
	var low := hp <= 30
	_health_label.add_theme_color_override("font_color", RED if low else PINK)


func _on_damaged(amount: int) -> void:
	_hurt = clampf(_hurt + 0.35 + amount * 0.03, 0.0, 1.0)


func _on_ammo(mag: int, reserve: int) -> void:
	if mag < 0:                                   # portal device: no ammo
		_ammo_label.text = "--"
		_ammo_label.add_theme_color_override("font_color", TEXT)
		_reserve_label.text = ""
		return
	_ammo_label.text = "%02d" % mag
	_ammo_label.add_theme_color_override("font_color", RED if mag <= 3 else TEXT)
	_reserve_label.text = " / %d" % reserve


func _on_hit_marker(killed: bool) -> void:
	_hit_t = 0.15
	_hit_kill = killed
	Game.play_2d("hit", -8.0, 1.5 if killed else 1.0)


# --------------------------------------------------------------------------
# Overlays: pause / death / win
# --------------------------------------------------------------------------
func _on_pause(paused: bool) -> void:
	if state == "dead" or state == "win":
		return
	if paused:
		state = "pause"
		_show_overlay("PAUSED", "[center][color=#a6adc8]click to resume[/color][/center]", "sens %.2f   |   auto-bhop %s" % [Game.sensitivity * 1000.0, "on" if player.auto_bhop else "off"])
	else:
		state = "play"
		_overlay.visible = false


func show_death() -> void:
	state = "dead"
	var lines := ["helvete.", "men snälla...", "nej nej nej.", "det där var inte meningen."]
	_show_overlay(lines[randi() % lines.size()].to_upper(), "[center][color=#a6adc8]a daemon deleted you. it happens.[/color][/center]", "press ENTER to respawn at last checkpoint")


func hide_death() -> void:
	state = "play"
	_overlay.visible = false


func show_win() -> void:
	state = "win"
	var acc := 0.0 if Game.shots == 0 else 100.0 * float(Game.hits) / float(Game.shots)
	var secs := int(Game.run_time)
	var body := ""
	body += "[color=#f5c2e7]sven-imp[/color]@[color=#f5c2e7]endeavouros[/color]\n"
	body += "[color=#6c7086]─────────────────────[/color]\n"
	body += "[color=#cba6f7]OS[/color]        EndeavourOS x86_64 (Arch, btw)\n"
	body += "[color=#cba6f7]WM[/color]        kwin_wayland\n"
	body += "[color=#cba6f7]Theme[/color]     Catppuccin Mocha Pink\n"
	body += "[color=#cba6f7]Shell[/color]     fish\n"
	body += "[color=#cba6f7]Drink[/color]     Thai tea (3 cans, stacked)\n"
	body += "\n"
	body += "[color=#b4befe]Uptime[/color]    %d:%02d\n" % [secs / 60, secs % 60]
	body += "[color=#b4befe]Kills[/color]     %d daemons\n" % Game.kills
	body += "[color=#b4befe]Accuracy[/color]  %.0f%%  (%d/%d)\n" % [acc, Game.hits, Game.shots]
	body += "[color=#b4befe]Deaths[/color]    %d\n" % Game.deaths
	_show_overlay("SYSTEM CLEAN", body, "ENTER to run it again   —   sötnos.")


func _show_overlay(title: String, body: String, sub: String) -> void:
	_overlay_title.text = title
	_overlay_body.text = body
	_overlay_sub.text = sub
	_overlay.visible = true


func _unhandled_input(event: InputEvent) -> void:
	if state == "play" or state == "pause":
		return
	if event.is_action_pressed("confirm"):
		if state == "win":
			Game.restart()
		elif state == "dead":
			if get_tree().paused:
				Game.set_paused(false)
			get_tree().call_group("level", "respawn_player")
