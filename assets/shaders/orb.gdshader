shader_type spatial;
// Daemon projectile: a fresnel-rimmed energy orb with swirling interior bands.
render_mode unshaded, blend_add, depth_draw_never;

uniform vec4 core_color : source_color = vec4(0.80, 0.65, 0.97, 1.0);
uniform vec4 rim_color : source_color = vec4(0.96, 0.76, 0.91, 1.0);
uniform float energy = 1.6;

void fragment() {
	float f = pow(1.0 - clamp(dot(NORMAL, VIEW), 0.0, 1.0), 2.5);
	float swirl = 0.5 + 0.5 * sin(UV.x * 20.0 + TIME * 10.0 + sin(UV.y * 12.0 + TIME * 6.0) * 2.0);
	vec3 c = mix(core_color.rgb, rim_color.rgb, f);
	ALBEDO = c * (energy + swirl * 1.4 + f * 2.0);
	ALPHA = 1.0;
}
