class_name EnemyProjectile
extends Node3D
## Slow glowing packet fired by Daemons. Ray-swept every physics tick so it never tunnels.
## It's slow enough to dodge by strafing / hopping.

var velocity := Vector3.FORWARD
var damage := 9
var _life := 7.0
var _popped := false


func _ready() -> void:
	var mi := MeshInstance3D.new()
	var sm := SphereMesh.new()
	sm.radius = 0.13
	sm.height = 0.26
	var orb := ShaderMaterial.new()
	orb.shader = load("res://assets/shaders/orb.gdshader") as Shader
	sm.material = orb
	mi.mesh = sm
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(mi)

	var l := OmniLight3D.new()
	l.light_color = Color("#f5c2e7")
	l.omni_range = 5.0
	l.light_energy = 1.6
	add_child(l)

	var tr := CPUParticles3D.new()
	tr.amount = 16
	tr.lifetime = 0.4
	tr.local_coords = false
	tr.emission_shape = CPUParticles3D.EMISSION_SHAPE_SPHERE
	tr.emission_sphere_radius = 0.06
	tr.gravity = Vector3.ZERO
	tr.initial_velocity_max = 0.3
	var tm := SphereMesh.new()
	tm.radius = 0.04
	tm.height = 0.08
	tm.radial_segments = 6
	tm.rings = 3
	tm.material = Game.glow_material(Color("#cba6f7"), 4.0)
	tr.mesh = tm
	tr.scale_amount_curve = _fade_curve()
	add_child(tr)


func _fade_curve() -> Curve:
	var c := Curve.new()
	c.add_point(Vector2(0.0, 1.0))
	c.add_point(Vector2(1.0, 0.0))
	return c


func _physics_process(delta: float) -> void:
	_life -= delta
	if _life <= 0.0:
		queue_free()
		return
	var from := global_position
	var to := from + velocity * delta
	var q := PhysicsRayQueryParameters3D.create(from, to, 1 | 2 | 8)
	var r := get_world_3d().direct_space_state.intersect_ray(q)
	if not r.is_empty():
		var p := r.collider as Player
		if p != null:
			p.take_damage(damage, from)
		_pop(r.position)
		return
	global_position = to


func take_damage(_amount: int, _point := Vector3.ZERO, _normal := Vector3.UP) -> void:
	_pop(global_position)


func _pop(at: Vector3) -> void:
	if _popped:
		return
	_popped = true
	var scene := get_tree().current_scene
	if scene != null:
		var p := CPUParticles3D.new()
		p.one_shot = true
		p.amount = 16
		p.lifetime = 0.45
		p.explosiveness = 1.0
		p.spread = 180.0
		p.initial_velocity_min = 1.5
		p.initial_velocity_max = 4.0
		p.gravity = Vector3.ZERO
		var m := SphereMesh.new()
		m.radius = 0.03
		m.height = 0.06
		m.radial_segments = 6
		m.rings = 3
		m.material = Game.glow_material(Color("#f5c2e7"), 6.0)
		p.mesh = m
		p.emitting = true
		scene.add_child(p)
		p.global_position = at
		get_tree().create_timer(1.0).timeout.connect(p.queue_free)
	queue_free()
