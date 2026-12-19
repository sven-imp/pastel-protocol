shader_type canvas_item;
// Full-screen post pass: chromatic aberration that scales with speed, radial speed blur,
// soft vignette, pastel colour grade, film grain and a pink "hurt" flash. Drawn by a
// ColorRect in hud.gd.

uniform sampler2D screen_tex : hint_screen_texture, repeat_disable, filter_linear;
uniform float hurt : hint_range(0.0, 1.0) = 0.0;
uniform float aberration : hint_range(0.0, 0.02) = 0.0012;
uniform float vignette : hint_range(0.0, 1.0) = 0.35;
uniform float speed_blur : hint_range(0.0, 1.0) = 0.0;
uniform float grain : hint_range(0.0, 0.1) = 0.022;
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

	// radial speed blur: stronger toward the screen edges, nothing in the centre
	if (speed_blur > 0.001) {
		vec3 acc = col;
		for (int i = 1; i < 7; i++) {
			float k = float(i) / 7.0;
			acc += texture(screen_tex, uv - c * k * speed_blur * 0.07).rgb;
		}
		acc /= 7.0;
		col = mix(col, acc, smoothstep(0.02, 0.18, d));
	}

	col *= 1.0 - smoothstep(0.18, 0.75, d * 1.9) * vignette;
	col = mix(col, hurt_color.rgb, hurt * smoothstep(0.05, 0.7, d * 2.2) * 0.75);

	float l = dot(col, vec3(0.299, 0.587, 0.114));
	col += (1.0 - l) * vec3(0.012, 0.006, 0.022);
	col = mix(col, col * vec3(1.03, 0.99, 1.05), 0.6);

	float g = fract(sin(dot(uv * vec2(1920.0, 1080.0) + fract(TIME) * 100.0, vec2(12.9898, 78.233))) * 43758.5453);
	col += (g - 0.5) * grain;

	COLOR = vec4(col, 1.0);
}
