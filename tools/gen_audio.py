#!/usr/bin/env python3
"""
Procedural audio for PASTEL PROTOCOL (stdlib only).

    python tools/gen_audio.py            # writes assets/audio/*.wav

All sounds are synthesised: filtered noise, sine sweeps, soft pads.
"""
import math
import os
import random
import struct
import wave

SR = 44100
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "audio")
random.seed(1337)


def write(name, samples, sr=SR, gain=0.9):
    os.makedirs(OUT, exist_ok=True)
    peak = max(1e-9, max(abs(s) for s in samples))
    scale = min(1.0, gain / peak) if peak > gain else 1.0
    path = os.path.join(OUT, name + ".wav")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, s * scale)) * 32767)) for s in samples))
    print(f"[audio] {path}  {len(samples) / sr:.2f}s")


def n(sec):
    return int(sec * SR)


def lowpass(xs, cutoff):
    a = 1 - math.exp(-2 * math.pi * cutoff / SR)
    y, out = 0.0, []
    for x in xs:
        y += a * (x - y)
        out.append(y)
    return out


def highpass(xs, cutoff):
    lp = lowpass(xs, cutoff)
    return [x - l for x, l in zip(xs, lp)]


def noise(sec):
    return [random.uniform(-1, 1) for _ in range(n(sec))]


def env_exp(count, decay):
    return [math.exp(-i / SR * decay) for i in range(count)]


def sweep(f0, f1, sec, curve=3.0):
    out, ph = [], 0.0
    c = n(sec)
    for i in range(c):
        t = i / c
        f = f1 + (f0 - f1) * (1 - t) ** curve if f0 > f1 else f0 + (f1 - f0) * t ** curve
        ph += 2 * math.pi * f / SR
        out.append(math.sin(ph))
    return out


def mix(*tracks):
    ln = max(len(t) for t in tracks)
    return [sum(t[i] for t in tracks if i < len(t)) for i in range(ln)]


def place(total_sec, events):
    """events: list of (start_sec, samples)"""
    out = [0.0] * n(total_sec)
    for st, xs in events:
        o = n(st)
        for i, x in enumerate(xs):
            if o + i < len(out):
                out[o + i] += x
    return out


def mul(xs, ys):
    return [x * y for x, y in zip(xs, ys)]


def scale(xs, k):
    return [x * k for x in xs]


def tick(freq=1800, sec=0.03, decay=140, nz=0.6):
    c = n(sec)
    e = env_exp(c, decay)
    s = sweep(freq, freq * 0.6, sec, 1.0)
    nz_ = highpass(noise(sec), 1500)
    return mul([a * (1 - nz) + b * nz for a, b in zip(s, nz_)], e)


def thud(freq=90, sec=0.14, decay=28):
    c = n(sec)
    return mul(sweep(freq * 1.8, freq, sec, 3), env_exp(c, decay))


# ---------------------------------------------------------------------------
def gen_shoot():
    sec = 0.32
    c = n(sec)
    crack = mul(highpass(noise(sec), 900), env_exp(c, 38))
    body = mul(lowpass(noise(sec), 2400), env_exp(c, 17))
    boom = mul(sweep(240, 55, sec, 4), env_exp(c, 14))
    pew = mul(sweep(2400, 380, 0.12, 2.5), env_exp(n(0.12), 26))        # cute "pew" layer
    write("shoot", mix(scale(crack, 0.9), scale(body, 0.7), scale(boom, 1.0), scale(pew, 0.35)))


def gen_reload():
    # timings match the Blender 'reload' action (1.75 s): no rack, the slide stays forward
    ev = [
        (0.30, scale(tick(1300, 0.04, 90), 0.8)),                      # mag release
        (0.55, mix(scale(thud(110, 0.18, 22), 0.5), scale(tick(900, 0.05, 80), 0.5))),   # mag falls
        (1.02, mix(scale(thud(150, 0.12, 40), 0.7), scale(tick(2200, 0.03, 160), 0.8))), # mag slaps in
        (1.28, scale(tick(1800, 0.02, 200), 0.3)),                     # hand lets go
    ]
    write("reload", place(1.75, ev))


def gen_reload_empty():
    # timings match the Blender 'reload_empty' action (2.0 s): slide locked back, released at ~1.35
    ev = [
        (0.30, scale(tick(1300, 0.04, 90), 0.8)),
        (0.55, mix(scale(thud(110, 0.18, 22), 0.5), scale(tick(900, 0.05, 80), 0.5))),
        (1.02, mix(scale(thud(150, 0.12, 40), 0.7), scale(tick(2200, 0.03, 160), 0.8))),
        (1.34, mix(scale(thud(180, 0.1, 45), 0.8), scale(tick(2600, 0.03, 200), 0.8), scale(highpass(noise(0.05), 900), 0.5))),  # slide release
    ]
    write("reload_empty", place(2.0, ev))


def gen_shotgun():
    sec = 0.7
    c = n(sec)
    crack = mul(highpass(noise(sec), 500), env_exp(c, 20))
    body = mul(lowpass(noise(sec), 1500), env_exp(c, 8))
    boom = mul(sweep(150, 38, sec, 4), env_exp(c, 7))
    tail = mul(lowpass(noise(sec), 500), env_exp(c, 4))
    pew = mul(sweep(1800, 220, 0.2, 2.5), env_exp(n(0.2), 18))
    write("shotgun", mix(scale(crack, 0.9), scale(body, 0.9), scale(boom, 1.3), scale(tail, 0.35), scale(pew, 0.3)))


def gen_pump():
    ev = [
        (0.05, mix(scale(thud(140, 0.1, 40), 0.6), scale(tick(900, 0.05, 80), 0.7), scale(highpass(noise(0.05), 800), 0.3))),   # slide back
        (0.28, mix(scale(thud(190, 0.1, 45), 0.8), scale(tick(2000, 0.03, 160), 0.9), scale(highpass(noise(0.04), 1200), 0.3))),  # slide forward, chambers
    ]
    write("pump", place(0.5, ev))


def gen_shell_in():
    ev = [
        (0.08, scale(tick(1500, 0.03, 110), 0.5)),
        (0.30, mix(scale(thud(170, 0.08, 50), 0.5), scale(tick(2400, 0.025, 200), 0.7))),
    ]
    write("shell_in", place(0.55, ev))


def gen_portal():
    # blue = rising whoomp, orange = slightly lower; both: filtered noise + sine sweep
    for name, f0, f1 in (("portal_blue", 260, 920), ("portal_orange", 200, 700)):
        sec = 0.45
        c = n(sec)
        sw = mul(sweep(f0, f1, sec, 2.0), env_exp(c, 5))
        air = mul(lowpass(noise(sec), 2200), env_exp(c, 9))
        write(name, mix(scale(sw, 0.8), scale(air, 0.5)))
    sec = 0.25
    c = n(sec)
    write("portal_pass", mix(scale(mul(sweep(700, 240, sec, 2.5), env_exp(c, 12)), 0.7),
                             scale(mul(lowpass(noise(sec), 1800), env_exp(c, 14)), 0.5)))
    sec = 0.3
    write("portal_fizzle", mix(scale(mul(sweep(420, 90, sec, 3), env_exp(n(sec), 11)), 0.6),
                               scale(mul(highpass(noise(sec), 1500), env_exp(n(sec), 22)), 0.4)))


def gen_empty():
    write("empty", scale(tick(1500, 0.05, 90), 0.8))


def gen_hit():
    write("hit", mul(mix(sweep(1400, 1900, 0.06, 1), scale(highpass(noise(0.06), 3000), 0.4)), env_exp(n(0.06), 70)))


def gen_enemy_shoot():
    sec = 0.28
    s = mul(sweep(1100, 220, sec, 2.2), env_exp(n(sec), 9))
    s2 = mul(sweep(1650, 330, sec, 2.2), env_exp(n(sec), 11))
    write("enemy_shoot", mix(scale(s, 0.6), scale(s2, 0.35), scale(mul(highpass(noise(sec), 2500), env_exp(n(sec), 30)), 0.25)))


def gen_enemy_die():
    sec = 0.9
    c = n(sec)
    s = sweep(1100, 60, sec, 1.6)
    # glitchy amplitude chop
    chop = [1.0 if int(i / SR * 28) % 2 == 0 else 0.25 for i in range(c)]
    body = mul(mul(s, env_exp(c, 3.2)), chop)
    fizz = mul(highpass(noise(sec), 3500), env_exp(c, 4))
    write("enemy_die", mix(scale(body, 0.8), scale(fizz, 0.35)))


def gen_enemy_alert():
    ev = [(0.0, mul(sweep(500, 900, 0.09, 1.0), env_exp(n(0.09), 18))),
          (0.1, mul(sweep(700, 1300, 0.12, 1.0), env_exp(n(0.12), 14)))]
    write("enemy_alert", scale(place(0.3, ev), 0.5))


def gen_hurt():
    sec = 0.35
    c = n(sec)
    write("hurt", mix(scale(mul(sweep(160, 60, sec, 3), env_exp(c, 12)), 1.0),
                      scale(mul(lowpass(noise(sec), 1200), env_exp(c, 14)), 0.6)))


def gen_pickup():
    notes = [659.25, 830.61, 987.77, 1318.5]   # E5 G#5 B5 E6
    ev = [(i * 0.07, mul(sweep(f, f, 0.25, 1), env_exp(n(0.25), 11))) for i, f in enumerate(notes)]
    write("pickup", scale(place(0.6, ev), 0.5))


def gen_step(name, f):
    sec = 0.1
    c = n(sec)
    write(name, mix(scale(mul(lowpass(noise(sec), f), env_exp(c, 40)), 0.7), scale(thud(70, sec, 35), 0.35)), gain=0.45)


def gen_jump():
    sec = 0.16
    write("jump", scale(mix(mul(lowpass(noise(sec), 800), env_exp(n(sec), 22)), thud(120, sec, 30)), 0.5), gain=0.5)


def gen_land():
    sec = 0.2
    write("land", scale(mix(mul(lowpass(noise(sec), 600), env_exp(n(sec), 22)), thud(80, sec, 22)), 0.9), gain=0.6)


def gen_plate(name, f0, f1):
    write(name, scale(mix(tick(1000, 0.06, 60), mul(sweep(f0, f1, 0.18, 1.5), env_exp(n(0.18), 14))), 0.7))


def gen_door():
    sec = 0.95
    c = n(sec)
    servo = mul(sweep(110, 190, sec, 1.0), [min(1, i / 2000) * min(1, (c - i) / 4000) for i in range(c)])
    air = mul(lowpass(highpass(noise(sec), 300), 2600), [min(1, i / 8000) * min(1, (c - i) / 12000) for i in range(c)])
    write("door", mix(scale(servo, 0.5), scale(air, 0.55), place(sec, [(0.0, scale(thud(70, 0.2, 18), 0.8)),
                                                                       (sec - 0.12, scale(thud(90, 0.15, 24), 0.8))])))


def gen_button():
    write("button", scale(mix(tick(900, 0.07, 55), thud(140, 0.1, 40)), 0.8))


def gen_checkpoint():
    notes = [523.25, 659.25, 783.99]
    ev = [(i * 0.12, mul(sweep(f, f, 0.5, 1), env_exp(n(0.5), 6))) for i, f in enumerate(notes)]
    write("checkpoint", scale(place(0.9, ev), 0.45))


def gen_win():
    notes = [(0.0, 523.25), (0.13, 659.25), (0.26, 783.99), (0.39, 1046.5), (0.6, 1318.5)]
    ev = []
    for t, f in notes:
        s = mix(mul(sweep(f, f, 0.9, 1), env_exp(n(0.9), 3.5)), scale(mul(sweep(f * 2, f * 2, 0.9, 1), env_exp(n(0.9), 6)), 0.3))
        ev.append((t, s))
    write("win", scale(place(1.8, ev), 0.5))


def gen_death():
    sec = 1.4
    c = n(sec)
    write("death", mix(scale(mul(sweep(330, 55, sec, 1.8), env_exp(c, 2.6)), 0.9),
                       scale(mul(sweep(495, 82, sec, 1.8), env_exp(c, 3.4)), 0.5)))


def gen_charge():
    sec = 0.5
    c = n(sec)
    write("enemy_charge", scale(mul(sweep(220, 1400, sec, 2.0), [(i / c) ** 1.5 * 0.9 for i in range(c)]), 0.35))


# ---------------------------------------------------------------------------
# music: 4-chord pastel pad, 32 s loop, 22.05 kHz
# ---------------------------------------------------------------------------
def gen_music():
    sr = 22050
    bpm = 72
    beat = 60.0 / bpm
    bars = 8                        # 8 bars * 4 beats = 32 beats ~= 26.7 s
    total = bars * 4 * beat
    c = int(total * sr)
    out = [0.0] * c

    def mtof(m):
        return 440.0 * 2 ** ((m - 69) / 12)

    # Fmaj7 - Em7 - Dm9 - Cmaj9 (soft, "late night coding")
    chords = [(53, [57, 60, 64, 67]), (52, [55, 59, 62, 67]), (50, [57, 60, 64, 65]), (48, [55, 59, 62, 64])]
    for bar in range(bars):
        root, notes = chords[bar % 4]
        t0 = bar * 4 * beat
        dur = 4 * beat
        a, b = int(t0 * sr), int((t0 + dur + 0.6) * sr)
        # pad (slightly detuned triple saw-ish via summed sines)
        for m in notes:
            f = mtof(m)
            for det in (-0.0035, 0.0, 0.0035):
                ff = f * (1 + det)
                for i in range(a, min(b, c * 2)):
                    t = (i - a) / sr
                    amp = min(1.0, t / 0.9) * math.exp(-max(0, t - dur) * 5.0) * 0.045
                    val = math.sin(2 * math.pi * ff * t) + 0.35 * math.sin(4 * math.pi * ff * t)
                    out[i % c] += val * amp
        # bass
        f = mtof(root - 12)
        for i in range(a, min(b, c * 2)):
            t = (i - a) / sr
            amp = min(1.0, t / 0.05) * math.exp(-max(0, t - dur) * 6.0) * 0.16 * (0.75 + 0.25 * math.exp(-t * 1.2))
            out[i % c] += math.sin(2 * math.pi * f * t) * amp
        # sparkly bell arpeggio
        arp = [notes[0] + 12, notes[2] + 12, notes[3] + 12, notes[1] + 24, notes[3] + 12, notes[2] + 12, notes[1] + 12, notes[0] + 24]
        for k, m in enumerate(arp):
            if (bar + k) % 3 == 2:
                continue
            st = t0 + k * beat * 0.5
            f = mtof(m)
            for i in range(int(st * sr), min(int((st + 1.3) * sr), c * 2)):
                t = (i / sr) - st
                amp = math.exp(-t * 3.6) * 0.05
                out[i % c] += (math.sin(2 * math.pi * f * t) + 0.4 * math.sin(2 * math.pi * f * 2.76 * t) * math.exp(-t * 6)) * amp
    out = lowpass(out, 3800) if False else out
    write("music", out, sr=sr, gain=0.55)


def main():
    gen_shoot(); gen_reload(); gen_reload_empty(); gen_shotgun(); gen_portal(); gen_pump(); gen_shell_in(); gen_empty(); gen_hit(); gen_enemy_shoot(); gen_enemy_die()
    gen_enemy_alert(); gen_hurt(); gen_pickup(); gen_step("step1", 900); gen_step("step2", 700)
    gen_jump(); gen_land(); gen_plate("plate_down", 220, 140); gen_plate("plate_up", 140, 260)
    gen_door(); gen_button(); gen_checkpoint(); gen_win(); gen_death(); gen_charge(); gen_music()


if __name__ == "__main__":
    main()
