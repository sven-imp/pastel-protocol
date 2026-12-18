shader_type canvas_item;
// Full-screen post pass: chromatic aberration that scales with speed, soft vignette,
// pastel colour grade and a pink "hurt" flash. Drawn by a ColorRect in hud.gd.

uniform sampler2D screen_tex : hint_screen_texture, repeat_disable, filter_linear;
uniform float hurt : hint_range(0.0, 1.0) = 0.0;
uniform float aberration : hint_range(0.0, 0.02) = 0.0012;
uniform float vignette : hint_range(0.0, 1.0) = 0.35;
uniform vec4 hurt_color : source_color = vec4(0.95, 0.35, 0.55, 1.0);

void fragment() {
	vec2 uv = SCREEN_UV;
	vec2 c = uv - 0.5;
	float d = dot(c, c);

	float ab = aberration * (0.35 + d * 3.5) + hurt * 0.008;
	vec3 col;
	col.r = texture(screen_tex, uv + c * ab).r;
	col.g = texture(screen_tex, uv).g;
	col.b = texture(screen_tex, uv - c * ab).b;

	// vignette
	col *= 1.0 - smoothstep(0.18, 0.75, d * 1.9) * vignette;

	// hurt flash from the edges
	col = mix(col, hurt_color.rgb, hurt * smoothstep(0.05, 0.7, d * 2.2) * 0.75);

	// gentle pastel grade: lift shadows toward mauve, warm highlights a hair
	float l = dot(col, vec3(0.299, 0.587, 0.114));
	col += (1.0 - l) * vec3(0.012, 0.006, 0.022);
	col = mix(col, col * vec3(1.03, 0.99, 1.05), 0.6);

	COLOR = vec4(col, 1.0);
}
