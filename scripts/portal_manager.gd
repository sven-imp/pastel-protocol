class_name PortalManager
extends Node
## Owns the two portals of the portal gun:
##  * placement (ray + "does the opening fit flat on this surface" test)
##  * a live view through each portal (a second camera per portal, rendered into a SubViewport)
##  * traversal: the player and loose crates are carried through, with velocity and look
##    direction rotated into the exit portal's frame.
##
## The level is static CSG, so a body cannot be given a "hole" in the wall. Instead, while a body is
## inside a portal's capture zone, its collision with the world (layer 1) is switched off, and
## gravity is paused for wall portals. It is turned back on as soon as it leaves the zone.

const COLORS := [Color("#89b4fa"), Color("#fab387")]       # Catppuccin blue / peach
const WORLD_LAYER := 1
const FLIP := Basis(Vector3.UP, PI)

var player: Player
var portals: Array[Portal] = [null, null]

var _vps: Array[SubViewport] = [null, null]
var _cams: Array[Camera3D] = [null, null]
var _state: Dictionary = {}          # instance id -> {body, prev, ghost, mask, grav}
var _scale := 0.6


func setup(p: Player) -> void:
	player = p
	add_to_group("portal_manager")
	process_priority = 1000
	process_physics_priority = 1000
	for i in 2:
		var vp := SubViewport.new()
		vp.render_target_update_mode = SubViewport.UPDATE_DISABLED
		vp.msaa_3d = Viewport.MSAA_DISABLED
		vp.size = Vector2i(960, 540)
		add_child(vp)
		var cam := Camera3D.new()
		cam.cull_mask = ((1 << 20) - 1) & ~Portal.VISUAL_LAYER
		cam.far = 300.0
		vp.add_child(cam)
		_vps[i] = vp
		_cams[i] = cam


# ---------------------------------------------------------------------------
# Placement
# ---------------------------------------------------------------------------
## Fire portal `index` along the player's view. Returns true if a portal was placed.
func fire(index: int) -> bool:
	var cam := player.camera
	var origin := cam.global_position
	var dir := -cam.global_basis.z
	var space := player.get_world_3d().direct_space_state
	var q := PhysicsRayQueryParameters3D.create(origin, origin + dir * 120.0, WORLD_LAYER)
	var r := space.intersect_ray(q)
	if r.is_empty():
		return false
	var n: Vector3 = (r.normal as Vector3).normalized()
	var hit: Vector3 = r.position
	var floor_like := absf(n.y) > 0.7
	var up := Vector3.UP
	if floor_like:
		up = Vector3(dir.x, 0.0, dir.z)
		if up.length() < 0.05:
			up = -cam.global_basis.y if n.y > 0.0 else cam.global_basis.y
			up.y = 0.0
		up = up.normalized()
		# snap to the nearest cardinal so the opening lines up with the level
		up = Vector3(signf(up.x), 0.0, 0.0) if absf(up.x) > absf(up.z) else Vector3(0.0, 0.0, signf(up.z))
	else:
		up = (Vector3.UP - n * Vector3.UP.dot(n)).normalized()
	var right := up.cross(n).normalized()
	var other := portals[1 - index]

	for off: Vector2 in [Vector2(0, 0), Vector2(0, 0.25), Vector2(0, -0.25), Vector2(0.25, 0), Vector2(-0.25, 0),
			Vector2(0, 0.5), Vector2(0, -0.5), Vector2(0.5, 0), Vector2(-0.5, 0), Vector2(0, 0.75), Vector2(0, -0.75)]:
		var c := hit + right * off.x + up * off.y
		if not _fits(space, c, n, up, right):
			continue
		if other != null and other.global_position.distance_to(c) < 1.4 and other.normal().dot(n) > 0.9:
			continue
		_place(index, c, n, up)
		return true
	Game.play_2d("portal_fizzle", -6.0)
	return false


func _fits(space: PhysicsDirectSpaceState3D, c: Vector3, n: Vector3, up: Vector3, right: Vector3) -> bool:
	for s: Vector2 in [Vector2(0, 0), Vector2(0.5, 0), Vector2(-0.5, 0), Vector2(0, 1.0), Vector2(0, -1.0),
			Vector2(0.36, 0.72), Vector2(-0.36, 0.72), Vector2(0.36, -0.72), Vector2(-0.36, -0.72)]:
		var p := c + right * s.x + up * s.y
		var q := PhysicsRayQueryParameters3D.create(p + n * 0.35, p - n * 0.25, WORLD_LAYER)
		var r := space.intersect_ray(q)
		if r.is_empty():
			return false
		if (r.normal as Vector3).dot(n) < 0.97:
			return false
		if absf((r.position as Vector3).distance_to(p + n * 0.35) - 0.35) > 0.04:
			return false
	return true


func _place(index: int, pos: Vector3, n: Vector3, up: Vector3) -> void:
	var old := portals[index]
	if old != null:
		old.queue_free()
	var p := Portal.new()
	p.setup(index, COLORS[index])
	p.is_floor_like = absf(n.y) > 0.7
	get_tree().current_scene.add_child(p)
	p.global_transform = Transform3D(Basis.looking_at(-n, up), pos)
	portals[index] = p
	p.open()
	Game.play_2d("portal_blue" if index == 0 else "portal_orange", -3.0)
	_refresh_links()


func clear_portals() -> void:
	for i in 2:
		if portals[i] != null:
			portals[i].queue_free()
			portals[i] = null
	_refresh_links()


func _refresh_links() -> void:
	var both := is_instance_valid(portals[0]) and is_instance_valid(portals[1])
	for i in 2:
		if is_instance_valid(portals[i]):
			portals[i].set_view(_vps[i].get_texture(), both)


# ---------------------------------------------------------------------------
# Live view: portal i shows what the camera "behind" the OTHER portal sees.
# ---------------------------------------------------------------------------
func _process(_delta: float) -> void:
	if player == null:
		return
	var main_size := Vector2(get_viewport().get_visible_rect().size)
	var want := Vector2i(maxi(int(main_size.x * _scale), 320), maxi(int(main_size.y * _scale), 180))
	var cam := player.camera
	var cam_xf := cam.global_transform
	for i in 2:
		var a := portals[i]
		var b := portals[1 - i]
		var vp := _vps[i]
		if not is_instance_valid(a) or not is_instance_valid(b):
			vp.render_target_update_mode = SubViewport.UPDATE_DISABLED
			continue
		# only render portals the player can plausibly see
		var to_a := a.global_position - cam_xf.origin
		var front := to_a.dot(a.normal()) < 0.3
		var ahead := to_a.dot(-cam_xf.basis.z) > -0.8
		if not (front and ahead and to_a.length() < 90.0):
			vp.render_target_update_mode = SubViewport.UPDATE_DISABLED
			continue
		if vp.size != want:
			vp.size = want
		var virt := b.global_transform * Transform3D(FLIP, Vector3.ZERO) * a.global_transform.affine_inverse() * cam_xf
		var c := _cams[i]
		c.global_transform = virt
		c.fov = cam.fov
		# clip everything between the virtual camera and the exit portal's plane (it is the wall itself)
		var local := b.global_transform.affine_inverse() * virt.origin
		var fwd := b.global_transform.affine_inverse().basis * (-virt.basis.z)
		var t := 50.0
		if fwd.z > 0.05:
			t = -local.z / fwd.z
		c.near = clampf(t - 0.12, 0.03, 200.0)
		vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS


# ---------------------------------------------------------------------------
# Traversal
# ---------------------------------------------------------------------------
func _physics_process(_delta: float) -> void:
	if player == null:
		return
	var bodies: Array[Node3D] = []
	if not player.dead:
		bodies.append(player)
	for n in get_tree().get_nodes_in_group("grabbable"):
		var rb := n as RigidBody3D
		if rb != null and rb != player.held:
			bodies.append(rb)

	var live := {}
	for b in bodies:
		live[b.get_instance_id()] = true
		_update_body(b)
	for id in _state.keys():
		if not live.has(id):
			_release(id)


func _center(body: Node3D) -> Vector3:
	return body.global_position + (Vector3(0.0, 0.9, 0.0) if body is Player else Vector3.ZERO)


func _update_body(body: Node3D) -> void:
	var id := body.get_instance_id()
	var c := _center(body)
	var st: Dictionary = _state.get(id, {"prev": c, "ghost": false, "mask": 0, "grav": 1.0})
	var prev: Vector3 = st.prev
	var linked := is_instance_valid(portals[0]) and is_instance_valid(portals[1])

	if linked:
		for i in 2:
			var a := portals[i]
			var inv := a.global_transform.affine_inverse()
			var lp := inv * c
			var pp := inv * prev
			if pp.z > 0.0 and lp.z <= 0.0:
				var s := pp.z / (pp.z - lp.z)
				var cross := pp.lerp(lp, s)
				if absf(cross.x) < Portal.HALF.x + 0.05 and absf(cross.y) < Portal.HALF.y + 0.05:
					_teleport(body, a, portals[1 - i])
					c = _center(body)
					break

	# capture zone: collision with the level is off, gravity paused for wall portals
	var in_zone := false
	var wall_zone := false
	if linked:
		for i in 2:
			var a := portals[i]
			var lp := a.global_transform.affine_inverse() * c
			var top := 1.3 if a.is_floor_like else 0.9
			if absf(lp.x) < Portal.HALF.x and absf(lp.y) < Portal.HALF.y + 0.05 and lp.z > -0.4 and lp.z < top:
				in_zone = true
				if not a.is_floor_like:
					wall_zone = true
	_set_ghost(body, st, in_zone, wall_zone)
	st.prev = c
	_state[id] = st


func _set_ghost(body: Node3D, st: Dictionary, ghost: bool, wall: bool) -> void:
	if ghost and not st.ghost:
		st.ghost = true
		if body is Player:
			st.mask = (body as Player).collision_mask
			(body as Player).collision_mask = st.mask & ~WORLD_LAYER
		else:
			var rb := body as RigidBody3D
			st.mask = rb.collision_mask
			st.grav = rb.gravity_scale
			rb.collision_mask = st.mask & ~WORLD_LAYER
	elif not ghost and st.ghost:
		_restore(body, st)
	if st.ghost:
		if body is Player:
			(body as Player).portal_nograv = wall
		else:
			(body as RigidBody3D).gravity_scale = 0.0 if wall else float(st.grav)


func _restore(body: Node3D, st: Dictionary) -> void:
	st.ghost = false
	if body is Player:
		(body as Player).collision_mask = st.mask
		(body as Player).portal_nograv = false
	else:
		var rb := body as RigidBody3D
		rb.collision_mask = st.mask
		rb.gravity_scale = float(st.grav)


func _release(id: int) -> void:
	var st: Dictionary = _state[id]
	var body := instance_from_id(id) as Node3D
	if body != null and st.ghost:
		_restore(body, st)
	_state.erase(id)


func _teleport(body: Node3D, from: Portal, to: Portal) -> void:
	var xf := to.global_transform * Transform3D(FLIP, Vector3.ZERO) * from.global_transform.affine_inverse()
	var n := to.normal()
	if body is Player:
		var pl := body as Player
		var centre := xf * (pl.global_position + Vector3(0.0, 0.9, 0.0))
		var vel := xf.basis * pl.velocity
		if n.y > 0.7:                                   # popping out of a floor: make sure we clear it
			var along := vel.dot(n)
			if along < 6.5:
				vel += n * (6.5 - along)
		var fwd := xf.basis * (-pl.camera.global_basis.z)
		pl.portal_teleport(centre - Vector3(0.0, 0.9, 0.0), vel, fwd)
	else:
		var rb := body as RigidBody3D
		rb.global_transform = xf * rb.global_transform
		rb.linear_velocity = xf.basis * rb.linear_velocity
		rb.angular_velocity = xf.basis * rb.angular_velocity
	Game.play_2d("portal_pass", -4.0)
