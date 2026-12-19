shader_type spatial;
// Death effect for Daemons: the surface eats itself away along a noise field with a
// glowing pink rim at the burn edge. Enemy.gd swaps this in for each surface on death
// and copies the original colours into the uniforms below.
render_mode cull_disabled;

uniform vec4 albedo : source_color = vec4(1.0);
uniform vec4 emission_color : source_color = vec4(0.0, 0.0, 0.0, 1.0);
uniform float emission_energy = 1.0;
uniform float metallic_v : hint_range(0.0, 1.0) = 0.0;
uniform float roughness_v : hint_range(0.0, 1.0) = 0.5;
uniform sampler2D noise_tex : repeat_enable, filter_linear_mipmap;
uniform float progress : hint_range(0.0, 1.0) = 0.0;
uniform vec4 edge_color : source_color = vec4(1.0, 0.45, 0.8, 1.0);
uniform float edge_width = 0.09;
uniform float noise_scale = 1.6;

varying vec3 lpos;

void vertex() {
	lpos = VERTEX;
}

void fragment() {
	float n = texture(noise_tex, lpos.xy * noise_scale + lpos.zz * vec2(0.7, 1.1)).r;
	float thresh = progress * (1.0 + edge_width);
	if (n < thresh - edge_width) {
		discard;
	}
	float edge = 1.0 - smoothstep(0.0, edge_width, n - (thresh - edge_width));
	ALBEDO = albedo.rgb;
	METALLIC = metallic_v;
	ROUGHNESS = roughness_v;
	EMISSION = emission_color.rgb * emission_energy + edge_color.rgb * edge * 6.0 * step(0.001, progress);
}
