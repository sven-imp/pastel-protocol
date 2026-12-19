shader_type spatial;
// Billboarded starburst for the pistol muzzle flash (lives in the viewmodel viewport).
// weapon.gd sets `intensity` to 1 and a random `rot` on every shot, then tweens it to 0.
render_mode unshaded, blend_add, cull_disabled, depth_draw_never;

uniform float intensity : hint_range(0.0, 1.0) = 0.0;
uniform float rot = 0.0;
uniform vec4 color : source_color = vec4(1.0, 0.75, 0.95, 1.0);

void vertex() {
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(INV_VIEW_MATRIX[0], INV_VIEW_MATRIX[1], INV_VIEW_MATRIX[2], MODEL_MATRIX[3]);
}

void fragment() {
	vec2 p = UV * 2.0 - 1.0;
	float c = cos(rot);
	float s = sin(rot);
	p = vec2(c * p.x - s * p.y, s * p.x + c * p.y);
	float r = length(p);
	float ang = atan(p.y, p.x);

	float core = exp(-r * r * 18.0);
	float rays = pow(abs(cos(ang * 3.0)), 12.0) * exp(-r * 3.0);
	float rays2 = pow(abs(cos(ang * 5.0 + 0.6)), 20.0) * exp(-r * 4.5) * 0.6;
	float glow = exp(-r * r * 5.0) * 0.35;
	float v = (core * 2.0 + rays * 1.2 + rays2 + glow) * intensity * smoothstep(1.0, 0.7, r);

	ALBEDO = color.rgb * v;
	// additive blending also adds alpha into the transparent viewport; alpha 1 over black = opaque black square
	ALPHA = clamp(v, 0.0, 1.0);
}
