class_name Props
extends RefCounted
## Tiny helpers shared by the interactive props (door, plate, terminal, crate, pickups).

static func instance_model(path: String) -> Node3D:
	var scene := load(path) as PackedScene
	if scene == null:
		push_warning("Missing model %s - run blender/build_assets.py" % path)
		return Node3D.new()
	return scene.instantiate() as Node3D


static func set_glow(model: Node, mesh_name: String, color: Color, energy := 3.0) -> void:
	var mi := model.find_child(mesh_name, true, false) as MeshInstance3D
	if mi != null:
		mi.material_override = Game.glow_material(color, energy)
