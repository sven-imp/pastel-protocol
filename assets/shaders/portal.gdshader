shader_type spatial;
// Portal surface. The interior shows what the LINKED portal sees, rendered by a second camera into
// `view_tex` with the same projection as the main camera, so it is sampled in screen space.
render_mode unshaded, cull_disabled, blend_mix, depth_draw_opaque;

uniform sampler2D view_tex : source_color, filter_linear, hint_default_black;
uniform vec4 portal_color : source_color = vec4(0.54, 0.71, 0.98, 1.0);
uniform float open_t = 0.0;                 // 0 -> 1 when the portal is created
uniform float linked = 0.0;                 // 1 when the other portal exists
uniform vec2 radii = vec2(0.77, 0.87);      // inner ellipse in quad-UV space (quad is 1.3 x 2.3 m)

void fragment() {
	vec2 p = UV * 2.0 - 1.0;
	float o = clamp(open_t, 0.0, 1.0);
	vec2 q = p / (radii * max(o, 0.001));
	float r = length(q);
	float ang = atan(q.y, q.x);
	float t = TIME;
	float wob = 0.025 * sin(ang * 7.0 + t * 5.0) + 0.018 * sin(ang * 13.0 - t * 7.0) + 0.012 * sin(ang * 3.0 + t * 2.0);

	float inner = smoothstep(1.0 + wob, 0.95 + wob, r);
	float ring = smoothstep(0.80 + wob, 1.0 + wob, r) * smoothstep(1.17 + wob, 1.02 + wob, r);
	float halo = smoothstep(1.45, 1.0, r) * (1.0 - inner);

	vec3 view = texture(view_tex, SCREEN_UV).rgb;
	float swirl = 0.5 + 0.5 * sin(ang * 3.0 + r * 9.0 - t * 3.0);
	vec3 empty = portal_color.rgb * (0.10 + 0.22 * swirl * (1.0 - r * 0.5));
	vec3 interior = mix(empty, view + portal_color.rgb * 0.05 * ring, linked);

	vec3 col = interior * inner + portal_color.rgb * (ring * 3.2 + halo * 0.7);
	ALBEDO = col;
	ALPHA = clamp(inner + ring + halo * 0.45, 0.0, 1.0) * step(0.002, o);
}
