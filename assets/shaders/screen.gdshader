shader_type spatial;
// Fake terminal screen: rows of scrolling "text" blocks, scanlines and flicker.
// Used on Sven's desk monitor and on the end-of-level terminal.
render_mode unshaded;

uniform vec4 color : source_color = vec4(0.58, 0.89, 0.84, 1.0);
uniform float rows = 8.0;
uniform float uv_scale = 1.0;

void fragment() {
	vec2 uv = UV * uv_scale;
	float row = floor(uv.y * rows);
	float r = fract(sin(row * 12.9898 + floor(TIME * 0.6 + row * 0.37) * 4.1) * 43758.5453);
	float cell = fract(uv.y * rows);
	float line = step(0.18, cell) * step(cell, 0.62);
	float len = 0.25 + 0.7 * r;
	float x = fract(uv.x);
	float glyph = step(fract(uv.x * 34.0 + r * 9.0), 0.62);
	float txt = line * step(x, len) * glyph * step(0.04, x);
	float scan = 0.82 + 0.18 * sin(UV.y * 420.0 - TIME * 6.0);
	float flicker = 0.96 + 0.04 * sin(TIME * 37.0);
	ALBEDO = color.rgb * (0.12 + txt * 1.5) * scan * flicker;
}
