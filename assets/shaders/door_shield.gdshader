shader_type spatial;
// Hex-grid energy shield drawn on a quad over a locked door. `open_amount` (0..1) dissolves it
// outward from the centre line as the door opens; `color` goes pink -> green when unlocked.
render_mode unshaded, blend_add, cull_disabled, depth_draw_never;

uniform vec4 color : source_color = vec4(0.95, 0.40, 0.60, 1.0);
uniform float open_amount : hint_range(0.0, 1.0) = 0.0;
uniform float intensity = 1.4;
uniform vec2 size_m = vec2(4.0, 4.3);
uniform float hex_scale = 1.3;

float hex_dist(vec2 p) {
	p = abs(p);
	return max(dot(p, vec2(0.5, 0.8660254)), p.x);
}

// returns (angle, distance-from-edge, cell id xy)
vec4 hex_coords(vec2 uv) {
	vec2 r = vec2(1.0, 1.7320508);
	vec2 h = r * 0.5;
	vec2 a = mod(uv, r) - h;
	vec2 b = mod(uv - h, r) - h;
	vec2 gv = dot(a, a) < dot(b, b) ? a : b;
	float x = atan(gv.x, gv.y);
	float y = 0.5 - hex_dist(gv);
	vec2 id = uv - gv;
	return vec4(x, y, id.x, id.y);
}

void fragment() {
	vec2 p = UV * size_m * hex_scale;
	vec4 hc = hex_coords(p);
	float edge = 1.0 - smoothstep(0.02, 0.07, hc.y);
	float rnd = fract(sin(dot(hc.zw, vec2(12.9898, 78.233))) * 43758.5453);
	float pulse = 0.5 + 0.5 * sin(TIME * 2.2 + rnd * 6.2831);
	float scan = 0.5 + 0.5 * sin(UV.y * 70.0 - TIME * 4.0);
	float sweep = exp(-pow(fract(UV.y - TIME * 0.2) * 8.0, 2.0)) * 0.6;
	float a = edge * 0.9 + rnd * pulse * 0.16 + scan * 0.04 + sweep * 0.25;

	float border = smoothstep(0.0, 0.06, UV.x) * smoothstep(1.0, 0.94, UV.x)
			* smoothstep(0.0, 0.04, UV.y) * smoothstep(1.0, 0.96, UV.y);
	float d = abs(UV.x - 0.5) * 2.0;
	float visible = smoothstep(open_amount * 1.3 - 0.3, open_amount * 1.3, d);

	ALBEDO = color.rgb * a * intensity * border * visible;
	ALPHA = 1.0;
}
