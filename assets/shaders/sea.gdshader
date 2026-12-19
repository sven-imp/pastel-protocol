shader_type spatial;
// The pink "kernel panic" sea under the heap: vertex waves with analytic normals,
// glowing noise veins, fresnel rim and foam on the wave crests.
render_mode cull_disabled;

uniform vec4 deep_color : source_color = vec4(0.10, 0.02, 0.09, 1.0);
uniform vec4 glow_color : source_color = vec4(0.95, 0.35, 0.55, 1.0);
uniform vec4 foam_color : source_color = vec4(1.0, 0.82, 0.92, 1.0);
uniform float wave_height = 0.35;
uniform float wave_speed = 0.7;
uniform float emission_energy = 1.6;
uniform sampler2D noise_tex : repeat_enable, filter_linear_mipmap;

varying vec3 world_pos;
varying float wave_h;

float waves(vec2 p, float t) {
	float h = sin(p.x * 0.35 + t * 1.1) * 0.5;
	h += sin(p.y * 0.27 - t * 0.8 + p.x * 0.11) * 0.4;
	h += sin((p.x + p.y) * 0.6 + t * 1.7) * 0.2;
	return h;
}

void vertex() {
	vec3 w = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	float t = TIME * wave_speed;
	float e = 0.4;
	float h = waves(w.xz, t);
	float hx = waves(w.xz + vec2(e, 0.0), t);
	float hz = waves(w.xz + vec2(0.0, e), t);
	VERTEX.y += h * wave_height;
	NORMAL = normalize(vec3(-(hx - h) / e * wave_height, 1.0, -(hz - h) / e * wave_height));
	world_pos = w;
	wave_h = h;
}

void fragment() {
	vec2 uv = world_pos.xz * 0.06;
	float n1 = texture(noise_tex, uv + vec2(TIME * 0.02, TIME * 0.013)).r;
	float n2 = texture(noise_tex, uv * 2.7 - vec2(TIME * 0.03, -TIME * 0.02)).r;
	float n = n1 * 0.6 + n2 * 0.4;
	float vein = 1.0 - smoothstep(0.0, 0.07, abs(n - 0.5));
	float fres = pow(1.0 - clamp(dot(NORMAL, VIEW), 0.0, 1.0), 3.0);
	float crest = smoothstep(0.70, 1.05, wave_h);

	ALBEDO = mix(deep_color.rgb, glow_color.rgb, n * 0.3);
	ROUGHNESS = 0.18;
	METALLIC = 0.2;
	EMISSION = glow_color.rgb * (0.25 + vein * 1.2 + fres * 0.9) * emission_energy + foam_color.rgb * crest * 0.5;
}
