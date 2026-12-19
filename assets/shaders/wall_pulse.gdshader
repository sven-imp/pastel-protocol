shader_type spatial;
// Additive second pass for the level walls: a faint 2 m panel grid, plus rings of light that
// ripple outward from the player. Triplanar in world space, so it works on any CSG surface.
render_mode unshaded, blend_add, depth_draw_never;

uniform vec3 origin = vec3(0.0);
uniform vec4 color : source_color = vec4(0.96, 0.76, 0.91, 1.0);
uniform float cell = 2.0;
uniform float ring_speed = 14.0;
uniform float ring_period = 30.0;
uniform float base_glow = 0.05;

varying vec3 wp;
varying vec3 wn;

void vertex() {
	wp = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	wn = normalize((MODEL_MATRIX * vec4(NORMAL, 0.0)).xyz);
}

void fragment() {
	vec3 an = abs(wn);
	vec2 p = an.x > an.y && an.x > an.z ? wp.yz : (an.y > an.z ? wp.xz : wp.xy);
	vec2 g = abs(fract(p / cell - 0.5) - 0.5) * cell;
	float line = 1.0 - smoothstep(0.0, 0.035, min(g.x, g.y));

	float d = distance(wp, origin);
	float k = fract((TIME * ring_speed - d) / ring_period);
	float band = pow(k, 18.0) * exp(-d * 0.035);

	ALBEDO = color.rgb * line * (base_glow + band * 1.6);
	ALPHA = 1.0;
}
