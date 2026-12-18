shader_type spatial;
// Additive hit-flash, used as `material_overlay` on enemy meshes.
render_mode unshaded, blend_add, cull_back, depth_draw_never;

uniform vec4 flash_color : source_color = vec4(1.0, 0.55, 0.85, 1.0);
uniform float flash : hint_range(0.0, 1.0) = 0.0;

void fragment() {
	ALBEDO = flash_color.rgb * flash * 1.2;
	ALPHA = 1.0;
}
