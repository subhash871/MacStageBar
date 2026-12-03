import math
import os
import subprocess
import sys
import time
import wave
import numpy as np
import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# =============================================================================
# MacStageBar Official 1080p 60fps Promotional Video Generator
# =============================================================================

W, H = 1920, 1080
FPS = 60
DURATION = 24.0
TOTAL_FRAMES = int(FPS * DURATION)

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMO_DIR = os.path.join(ROOT_DIR, "promo")
OUT_VIDEO = os.path.join(ROOT_DIR, "MacStageBar_Promo.mp4")
AUDIO_WAV = os.path.join(PROMO_DIR, "audio.wav")

FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_REG = r"C:\Windows\Fonts\msyh.ttc"
FONT_SEGOE_BOLD = r"C:\Windows\Fonts\segoeuib.ttf"
FONT_SEGOE = r"C:\Windows\Fonts\segoeui.ttf"


def clamp(v, lo=0.0, hi=1.0):
    return lo if v < lo else (hi if v > hi else v)


def lerp(a, b, t):
    return a + (b - a) * t


def smoothstep(t):
    t = clamp(t)
    return t * t * (3.0 - 2.0 * t)


def ease_out_cubic(t):
    t = clamp(t)
    return 1.0 - (1.0 - t) ** 3


def ease_out_quint(t):
    t = clamp(t)
    return 1.0 - (1.0 - t) ** 5


def ease_in_out_cubic(t):
    t = clamp(t)
    return 4 * t * t * t if t < 0.5 else 1 - ((-2 * t + 2) ** 3) / 2


def seg_t(t, t0, t1):
    if t1 <= t0:
        return 1.0 if t >= t1 else 0.0
    return clamp((t - t0) / (t1 - t0))


def load_font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.load_default()


# -----------------------------------------------------------------------------
# 1. Lush Apple-Keynote-Style Ambient Audio + Frame-Synced UI SFX Synthesizer
# -----------------------------------------------------------------------------
def generate_audio(wav_path):
    sr = 48000
    n_samples = int(DURATION * sr)
    t = np.linspace(0.0, DURATION, n_samples, endpoint=False, dtype=np.float64)

    left = np.zeros(n_samples, dtype=np.float64)
    right = np.zeros(n_samples, dtype=np.float64)

    # Warm lush chord progression (4s per bar x 6 bars = 24s)
    # Fmaj7 -> G6 -> Em7 -> Am9 -> Fmaj7 -> Cadd9 (bright uplifting resolve)
    chords = [
        (0.0,  4.0, [174.61, 220.00, 261.63, 329.63, 392.00]),  # Fmaj7(9)
        (4.0,  8.0, [196.00, 246.94, 293.66, 329.63, 392.00]),  # G6
        (8.0, 12.0, [164.81, 196.00, 246.94, 293.66, 392.00]),  # Em7
        (12.0, 16.0, [220.00, 261.63, 329.63, 392.00, 493.88]), # Am9
        (16.0, 20.0, [174.61, 220.00, 261.63, 329.63, 440.00]), # Fmaj7
        (20.0, 24.0, [130.81, 196.00, 261.63, 293.66, 329.63, 523.25]), # Cadd9 finale
    ]

    for c_start, c_end, freqs in chords:
        i0 = int(c_start * sr)
        i1 = min(n_samples, int((c_end + 0.8) * sr))
        lt = t[i0:i1] - c_start
        dur = c_end - c_start

        # Smooth pad envelope
        att = np.clip(lt / 0.65, 0.0, 1.0) ** 1.6
        rel = np.clip((c_end + 0.8 - (c_start + lt)) / 0.95, 0.0, 1.0) ** 1.5
        env = att * rel

        # Subtle rhythmic breathing pulse (120 BPM quarter-note gentle swell)
        pulse = 0.86 + 0.14 * np.sin(2.0 * np.pi * 1.0 * lt - np.pi * 0.5)

        pad_l = np.zeros_like(lt)
        pad_r = np.zeros_like(lt)
        for idx, f in enumerate(freqs):
            detune = 0.0028 * ((idx % 3) - 1)
            f_l = f * (1.0 - detune)
            f_r = f * (1.0 + detune)
            # Warm electric-pad harmonics (fundamental + soft 2nd + whisper 3rd)
            amp = 0.11 if idx == 0 else (0.065 / (1.0 + 0.12 * idx))
            w_l = np.sin(2.0 * np.pi * f_l * lt) + 0.28 * np.sin(4.0 * np.pi * f_l * lt) + 0.06 * np.sin(6.0 * np.pi * f_l * lt)
            w_r = np.sin(2.0 * np.pi * f_r * lt) + 0.28 * np.sin(4.0 * np.pi * f_r * lt) + 0.06 * np.sin(6.0 * np.pi * f_r * lt)
            pan = 0.35 + 0.30 * (idx / max(1, len(freqs) - 1))
            pad_l += w_l * amp * (1.0 - pan * 0.35)
            pad_r += w_r * amp * (0.65 + pan * 0.35)

        # Deep warm sub-bass on root
        sub = 0.11 * np.sin(2.0 * np.pi * (freqs[0] * 0.5) * lt)
        left[i0:i1] += (pad_l * pulse + sub) * env
        right[i0:i1] += (pad_r * pulse + sub) * env

        # Delicate Rhodes-like crystalline arpeggio notes during active demo scenes (3.5s..20.5s)
        if 3.0 <= c_start < 20.0:
            step_notes = [freqs[1] * 2, freqs[2] * 2, freqs[3] * 2, freqs[4] * 2, freqs[2] * 2, freqs[3] * 2, freqs[4] * 2, freqs[1] * 2]
            for k, nf in enumerate(step_notes):
                nt0 = c_start + k * 0.5
                ni0 = int(nt0 * sr)
                ni1 = min(n_samples, ni0 + int(0.85 * sr))
                if ni1 <= ni0:
                    continue
                nt = np.linspace(0.0, (ni1 - ni0) / sr, ni1 - ni0, endpoint=False)
                n_env = np.clip(nt / 0.012, 0.0, 1.0) * np.exp(-nt * 4.5)
                tone = (np.sin(2.0 * np.pi * nf * nt) + 0.22 * np.sin(4.0 * np.pi * nf * nt)) * 0.036 * n_env
                p = 0.35 if (k % 2 == 0) else 0.65
                left[ni0:ni1] += tone * (1.0 - p * 0.4)
                right[ni0:ni1] += tone * (0.6 + p * 0.4)

    # Helper: soft glass chime SFX
    def add_chime(start_s, freqs, gain=0.09, decay=2.8):
        i0 = int(start_s * sr)
        i1 = min(n_samples, i0 + int(2.2 * sr))
        if i1 <= i0:
            return
        nt = np.linspace(0.0, (i1 - i0) / sr, i1 - i0, endpoint=False)
        env = np.clip(nt / 0.01, 0.0, 1.0) * np.exp(-nt * decay)
        for idx, f in enumerate(freqs):
            sig = np.sin(2.0 * np.pi * f * nt) * gain * env / len(freqs)
            left[i0:i1] += sig * (0.95 if idx % 2 == 0 else 0.75)
            right[i0:i1] += sig * (0.75 if idx % 2 == 0 else 0.95)

    # Helper: silky stereo UI whoosh SFX (pan_start -> pan_end in [0=left, 1=right])
    def add_whoosh(start_s, dur_s, pan_start, pan_end, freq_start, freq_end, gain=0.075):
        i0 = int(start_s * sr)
        i1 = min(n_samples, i0 + int(dur_s * sr))
        if i1 <= i0:
            return
        n = i1 - i0
        nt = np.linspace(0.0, dur_s, n, endpoint=False)
        u = nt / dur_s
        env = np.sin(np.pi * u) ** 1.5
        # Soft filtered noise + subtle tonal sweep
        rng = np.random.default_rng(int(start_s * 1000))
        noise = rng.standard_normal(n)
        # Simple 2-pass moving-average lowpass for silky air whoosh
        kernel = np.ones(48) / 48.0
        air = np.convolve(noise, kernel, mode="same")
        air = np.convolve(air, kernel, mode="same") * 1.8
        # Pitch sweep
        inst_f = freq_start + (freq_end - freq_start) * u
        phase = 2.0 * np.pi * np.cumsum(inst_f) / sr
        sweep = np.sin(phase) * 0.45
        sig = (air + sweep) * env * gain
        pan = pan_start + (pan_end - pan_start) * u
        left[i0:i1] += sig * (1.0 - 0.65 * pan)
        right[i0:i1] += sig * (0.35 + 0.65 * pan)

    # Helper: crisp soft UI click tap
    def add_click(start_s, pan=0.5, gain=0.11):
        i0 = int(start_s * sr)
        i1 = min(n_samples, i0 + int(0.045 * sr))
        if i1 <= i0:
            return
        nt = np.linspace(0.0, (i1 - i0) / sr, i1 - i0, endpoint=False)
        env = np.exp(-nt * 120.0)
        sig = (np.sin(2.0 * np.pi * 1350.0 * nt) + 0.5 * np.sin(2.0 * np.pi * 2400.0 * nt)) * env * gain
        left[i0:i1] += sig * (1.0 - 0.5 * pan)
        right[i0:i1] += sig * (0.5 + 0.5 * pan)

    # Frame-synced SFX matching storyboard timestamps!
    add_chime(0.20, [523.25, 659.25, 783.99, 1046.50], gain=0.10, decay=2.0)   # Hero logo reveal
    add_whoosh(4.10, 0.55, 0.0, 0.35, 220, 460, gain=0.06)                     # Strip glides in
    add_click(9.10, pan=0.15, gain=0.11)                                       # Click Design Studio card
    add_whoosh(9.12, 0.48, 0.1, 0.7, 260, 620, gain=0.085)                     # Dual crossing flight!
    add_click(13.55, pan=0.72, gain=0.11)                                      # Click Minimize button
    add_whoosh(13.58, 0.46, 0.7, 0.1, 560, 220, gain=0.085)                    # Shrink into left strip!
    add_click(17.15, pan=0.22, gain=0.07)                                      # Grab resize handle
    add_chime(20.75, [523.25, 659.25, 783.99, 1046.50, 1318.51], gain=0.11, decay=1.4) # Finale chime

    # Master fade in / out & soft limiter
    fade_in = np.clip(t / 0.4, 0.0, 1.0)
    fade_out = np.clip((DURATION - t) / 1.2, 0.0, 1.0)
    master = fade_in * fade_out
    left = np.tanh(left * master * 1.15) * 0.88
    right = np.tanh(right * master * 1.15) * 0.88

    stereo = np.stack([left, right], axis=1)
    pcm = np.clip(stereo * 32767.0, -32767, 32767).astype(np.int16)

    os.makedirs(os.path.dirname(wav_path), exist_ok=True)
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


# -----------------------------------------------------------------------------
# 2. High-Craft Visual Assets (Aurora Wallpaper, App Icons, Detailed Windows)
# -----------------------------------------------------------------------------
def build_aurora_wallpaper(w=W, h=H):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = xx / w
    ny = yy / h

    # Base obsidian-midnight gradient
    r = 8.0 + 18.0 * ny + 14.0 * (1.0 - nx)
    g = 12.0 + 16.0 * ny + 10.0 * nx
    b = 26.0 + 38.0 * ny + 26.0 * (1.0 - nx)

    # Flowing Sequoia aurora ribbons (vibrant teal, royal indigo, warm magenta-rose)
    wave1 = np.exp(-((ny - (0.34 + 0.14 * np.sin(nx * 3.6 + 0.4))) / 0.22) ** 2)
    wave2 = np.exp(-((ny - (0.62 + 0.12 * np.cos(nx * 2.9 - 0.8))) / 0.26) ** 2)
    glow1 = np.exp(-(((nx - 0.18) / 0.36) ** 2 + ((ny - 0.28) / 0.36) ** 2))
    glow2 = np.exp(-(((nx - 0.82) / 0.40) ** 2 + ((ny - 0.70) / 0.38) ** 2))
    glow3 = np.exp(-(((nx - 0.52) / 0.32) ** 2 + ((ny - 0.48) / 0.28) ** 2))

    r += wave1 * 18.0 + wave2 * 96.0 + glow1 * 20.0 + glow2 * 78.0 + glow3 * 45.0
    g += wave1 * 112.0 + wave2 * 36.0 + glow1 * 88.0 + glow2 * 32.0 + glow3 * 70.0
    b += wave1 * 145.0 + wave2 * 135.0 + glow1 * 165.0 + glow2 * 145.0 + glow3 * 130.0

    # Subtle micro-grain to eliminate H.264 banding
    rng = np.random.default_rng(42)
    grain = rng.uniform(-1.5, 1.5, size=(h, w)).astype(np.float32)
    r = np.clip(r + grain, 0, 255).astype(np.uint8)
    g = np.clip(g + grain, 0, 255).astype(np.uint8)
    b = np.clip(b + grain, 0, 255).astype(np.uint8)
    a = np.full((h, w), 255, dtype=np.uint8)
    return Image.fromarray(np.dstack([r, g, b, a]), "RGBA")


def draw_rounded_mask(w, h, radius):
    mask = Image.new("L", (w * 2, h * 2), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle([0, 0, w * 2 - 1, h * 2 - 1], radius=radius * 2, fill=255)
    return mask.resize((w, h), Image.Resampling.LANCZOS)


def make_squircle_icon(size, top_rgb, bot_rgb, kind):
    # Render at 2x for razor-sharp anti-aliasing
    s = size * 2
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    yy = np.linspace(0, 1, s, dtype=np.float32)[:, None]
    r = (top_rgb[0] * (1 - yy) + bot_rgb[0] * yy).astype(np.uint8)
    g = (top_rgb[1] * (1 - yy) + bot_rgb[1] * yy).astype(np.uint8)
    b = (top_rgb[2] * (1 - yy) + bot_rgb[2] * yy).astype(np.uint8)
    grad = np.broadcast_to(np.dstack([r, g, b, np.full((s, 1), 255, np.uint8)]), (s, s, 4)).copy()
    grad_img = Image.fromarray(grad, "RGBA")
    mask = draw_rounded_mask(s, s, int(s * 0.24))
    img.paste(grad_img, (0, 0), mask)

    d = ImageDraw.Draw(img)
    # Subtle top specular highlight
    d.rounded_rectangle([3, 3, s - 4, s - 4], radius=int(s * 0.24), outline=(255, 255, 255, 85), width=3)

    if kind == "stage":
        # Iconic MacStageBar logo (3 left cards + right main stage)
        for idx, ry in enumerate([0.23, 0.44, 0.65]):
            d.rounded_rectangle([int(s * 0.16), int(s * ry), int(s * 0.33), int(s * (ry + 0.14))],
                                radius=int(s * 0.04), fill=(255, 255, 255, 235))
        d.rounded_rectangle([int(s * 0.42), int(s * 0.24), int(s * 0.84), int(s * 0.76)],
                            radius=int(s * 0.08), fill=(255, 255, 255, 248))
    elif kind == "code":
        # "</>" brackets
        f = load_font(FONT_SEGOE_BOLD, int(s * 0.42))
        d.text((s * 0.5, s * 0.48), "</>", fill=(255, 255, 255, 245), font=f, anchor="mm")
    elif kind == "design":
        # Overlapping crisp vector shapes
        d.ellipse([int(s * 0.22), int(s * 0.24), int(s * 0.64), int(s * 0.66)], fill=(255, 255, 255, 225))
        d.rounded_rectangle([int(s * 0.40), int(s * 0.40), int(s * 0.78), int(s * 0.78)],
                            radius=int(s * 0.08), fill=(255, 225, 130, 235))
    elif kind == "browser":
        # Compass circle + needle
        d.ellipse([int(s * 0.18), int(s * 0.18), int(s * 0.82), int(s * 0.82)], outline=(255, 255, 255, 235), width=int(s * 0.055))
        d.polygon([(s * 0.50, s * 0.26), (s * 0.60, s * 0.52), (s * 0.50, s * 0.74), (s * 0.40, s * 0.48)], fill=(255, 255, 255, 245))
    elif kind == "notes":
        d.rounded_rectangle([int(s * 0.22), int(s * 0.20), int(s * 0.78), int(s * 0.80)],
                            radius=int(s * 0.08), fill=(255, 255, 255, 240))
        for ly in [0.36, 0.50, 0.64]:
            d.rounded_rectangle([int(s * 0.32), int(s * ly), int(s * 0.68), int(s * (ly + 0.055))],
                                radius=4, fill=(240, 175, 45, 245))
    elif kind == "music":
        # Equalizer bars
        bars = [(0.24, 0.44), (0.39, 0.26), (0.54, 0.36), (0.69, 0.50)]
        for bx, by in bars:
            d.rounded_rectangle([int(s * bx), int(s * by), int(s * (bx + 0.09)), int(s * 0.76)],
                                radius=int(s * 0.045), fill=(255, 255, 255, 245))

    return img.resize((size, size), Image.Resampling.LANCZOS)


def make_app_window(kind, w=1120, h=700):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    if kind == "code":
        bg = (22, 24, 32, 252)
        title_bg = (30, 33, 44, 255)
        title = "stage_renderer.c — Code Studio"
        is_dark = True
    elif kind == "design":
        bg = (28, 27, 36, 252)
        title_bg = (36, 35, 48, 255)
        title = "MacStageBar UI Kit — Design Studio"
        is_dark = True
    elif kind == "browser":
        bg = (246, 248, 252, 253)
        title_bg = (232, 236, 244, 255)
        title = "MacStageBar — 产品主页"
        is_dark = False
    elif kind == "notes":
        bg = (252, 250, 244, 253)
        title_bg = (244, 239, 226, 255)
        title = "产品发布计划 — Notes"
        is_dark = False
    else:  # music
        bg = (24, 20, 34, 252)
        title_bg = (34, 28, 46, 255)
        title = "Focus Flow — Music"
        is_dark = True

    # Window fill + titlebar
    d.rectangle([0, 0, w, h], fill=bg)
    d.rectangle([0, 0, w, 46], fill=title_bg)
    d.line([0, 46, w, 46], fill=(255, 255, 255, 22) if is_dark else (0, 0, 0, 20), width=1)

    # Window title + Windows 11 style Min / Max / Close buttons (right) so Minimize click feels authentic!
    ft = load_font(FONT_REG, 16)
    txt_col = (225, 230, 242, 240) if is_dark else (34, 38, 48, 240)
    d.text((22, 23), title, fill=txt_col, font=ft, anchor="lm")

    # Right window controls: Minimize (w-132..w-92), Maximize (w-88..w-48), Close (w-44..w-6)
    btn_col = (205, 212, 228, 220) if is_dark else (60, 66, 80, 220)
    # Minimize line (center at w-112, 23)
    d.line([w - 120, 23, w - 104, 23], fill=btn_col, width=2)
    # Maximize box
    d.rectangle([w - 76, 16, w - 62, 30], outline=btn_col, width=2)
    # Close X
    d.line([w - 32, 16, w - 18, 30], fill=btn_col, width=2)
    d.line([w - 18, 16, w - 32, 30], fill=btn_col, width=2)

    # Rich realistic window body content
    if kind == "code":
        # Left file tree sidebar
        d.rectangle([0, 47, 220, h], fill=(17, 19, 26, 255))
        d.line([220, 47, 220, h], fill=(255, 255, 255, 18), width=1)
        f_sm = load_font(FONT_SEGOE, 15)
        files = ["src/", "  app.h", "  main.c", "  stage_manager.c", "  stage_renderer.c", "  fly_anim.c", "build.ps1"]
        for i, fn in enumerate(files):
            fy = 74 + i * 32
            if "stage_renderer" in fn:
                d.rounded_rectangle([12, fy - 12, 208, fy + 16], radius=6, fill=(10, 132, 255, 55))
            d.text((24, fy), fn, fill=(210, 220, 245, 235) if "renderer" in fn else (140, 150, 172, 220), font=f_sm)

        # Syntax-highlighted code lines
        code_lines = [
            [(90, 165, 255), "static void ", (245, 210, 110), "StageRenderer_Present", (220, 226, 240), "(AppState* app) {"],
            [(135, 148, 175), "    // Pre-baked 3D perspective card + GPU slide (< 1ms)"],
            [(200, 135, 255), "    float ", (220, 226, 240), "eased = 1.0f - powf(1.0f - t, 3.0f);"],
            [(200, 135, 255), "    for ", (220, 226, 240), "(int i = 0; i < app->groupCount; ++i) {"],
            [(115, 225, 175), "        GpBitmap* ", (220, 226, 240), "card = EnsureBakedCard(app, tw, w, h);"],
            [(245, 210, 110), "        GdipDrawImageRect", (220, 226, 240), "(g, card, x0, y0, cw, ch);"],
            [(220, 226, 240), "    }"],
            [(245, 210, 110), "    UpdateLayeredWindow", (220, 226, 240), "(app->hwnd, dc, &pt, &sz, ...);"],
            [(220, 226, 240), "}"],
        ]
        f_code = load_font(FONT_SEGOE, 17)
        for row, segs in enumerate(code_lines):
            cy = 82 + row * 38
            d.text((246, cy), f"{row + 42}", fill=(85, 94, 115, 200), font=f_sm)
            cx = 288
            for k in range(0, len(segs), 2):
                col = segs[k] + (245,)
                txt = segs[k + 1]
                d.text((cx, cy), txt, fill=col, font=f_code)
                bbox = d.textbbox((cx, cy), txt, font=f_code)
                cx = bbox[2]

        # Bottom terminal panel
        d.rectangle([221, h - 180, w, h], fill=(15, 17, 23, 255))
        d.line([221, h - 180, w, h - 180], fill=(255, 255, 255, 20), width=1)
        d.text((246, h - 156), "TERMINAL  ·  powershell", fill=(140, 152, 176, 220), font=f_sm)
        d.text((246, h - 118), "> .\\build.ps1", fill=(210, 222, 245, 235), font=f_code)
        d.text((246, h - 84), "Build succeeded: MacStageBar.exe (159.9 KB)  ·  0 warnings", fill=(78, 224, 146, 245), font=f_code)
        d.text((246, h - 50), "Frame render time: 0.78 ms  (60 FPS locked)", fill=(95, 185, 255, 240), font=f_code)

    elif kind == "design":
        # Sleek Design Canvas with colorful artboard & inspector
        d.rectangle([0, 47, 74, h], fill=(22, 21, 30, 255))
        for i in range(6):
            ty = 82 + i * 54
            col = (10, 132, 255, 220) if i == 1 else (255, 255, 255, 40)
            d.rounded_rectangle([18, ty, 56, ty + 38], radius=10, fill=col)

        # Right inspector
        d.rectangle([w - 250, 47, w, h], fill=(23, 22, 31, 255))
        d.line([w - 250, 47, w - 250, h], fill=(255, 255, 255, 18), width=1)
        f_sm = load_font(FONT_BOLD, 15)
        d.text((w - 228, 76), "3D Stage Inspector", fill=(225, 230, 245, 235), font=f_sm)
        props = [("Perspective Yaw", "14°", 0.72, (10, 132, 255)),
                 ("Corner Radius", "10 px", 0.58, (150, 110, 255)),
                 ("Shadow Softness", "15 px", 0.80, (255, 105, 180)),
                 ("Card Scale", "112%", 0.66, (62, 214, 168))]
        for idx, (lbl, val, pct, col) in enumerate(props):
            py = 132 + idx * 86
            d.text((w - 228, py), lbl, fill=(155, 164, 184, 230), font=load_font(FONT_SEGOE, 14))
            d.text((w - 30, py), val, fill=(235, 240, 252, 240), font=load_font(FONT_SEGOE_BOLD, 14), anchor="ra")
            d.rounded_rectangle([w - 228, py + 30, w - 28, py + 40], radius=5, fill=(255, 255, 255, 24))
            d.rounded_rectangle([w - 228, py + 30, w - 228 + int(200 * pct), py + 40], radius=5, fill=col + (245,))

        # Center vibrant gradient UI showcase artboard
        ab_x0, ab_y0, ab_x1, ab_y1 = 136, 106, w - 310, h - 88
        d.rounded_rectangle([ab_x0, ab_y0, ab_x1, ab_y1], radius=22, fill=(38, 36, 56, 255), outline=(255, 255, 255, 40), width=2)
        # Hero colorful cards inside artboard
        d.rounded_rectangle([ab_x0 + 34, ab_y0 + 34, ab_x1 - 34, ab_y0 + 230], radius=18, fill=(28, 86, 215, 240))
        d.ellipse([ab_x0 + 68, ab_y0 + 54, ab_x0 + 210, ab_y0 + 196], fill=(115, 225, 255, 140))
        d.ellipse([ab_x0 + 160, ab_y0 + 82, ab_x0 + 310, ab_y0 + 220], fill=(255, 110, 210, 140))
        d.text((ab_x0 + 68, ab_y0 + 96), "Stage Manager", fill=(255, 255, 255, 250), font=load_font(FONT_SEGOE_BOLD, 34))
        d.text((ab_x0 + 68, ab_y0 + 148), "Fluid 3D Desktop Workspace", fill=(225, 240, 255, 230), font=load_font(FONT_SEGOE, 18))

        # Mini bento cards inside artboard
        card_cols = [(52, 54, 78, 255), (62, 48, 82, 255), (42, 66, 76, 255)]
        cw_b = (ab_x1 - ab_x0 - 68 - 32) // 3
        for i in range(3):
            cx0 = ab_x0 + 34 + i * (cw_b + 16)
            d.rounded_rectangle([cx0, ab_y0 + 258, cx0 + cw_b, ab_y1 - 34], radius=16, fill=card_cols[i])
            d.rounded_rectangle([cx0 + 18, ab_y0 + 278, cx0 + cw_b - 18, ab_y0 + 356], radius=10, fill=(255, 255, 255, 32))
            d.rounded_rectangle([cx0 + 18, ab_y0 + 378, cx0 + cw_b - 48, ab_y0 + 394], radius=6, fill=(255, 255, 255, 70))
            d.rounded_rectangle([cx0 + 18, ab_y0 + 406, cx0 + cw_b - 82, ab_y0 + 420], radius=6, fill=(255, 255, 255, 40))

    elif kind == "browser":
        # Address bar
        d.rounded_rectangle([180, 64, w - 180, 102], radius=19, fill=(255, 255, 255, 255), outline=(210, 218, 232, 255), width=1)
        d.text((w // 2, 83), "macstagebar.app  ·  Windows 台前调度", fill=(86, 96, 118, 235), font=load_font(FONT_REG, 15), anchor="mm")
        # Clean Apple-style hero webpage
        d.text((w // 2, 186), "优雅的多任务切换体验", fill=(24, 28, 38, 250), font=load_font(FONT_BOLD, 42), anchor="mm")
        d.text((w // 2, 240), "原生 C11 引擎 · 零依赖 · 60 FPS GPU 顺滑合成", fill=(95, 105, 128, 240), font=load_font(FONT_REG, 20), anchor="mm")
        d.rounded_rectangle([w // 2 - 110, 276, w // 2 + 110, 324], radius=24, fill=(0, 122, 255, 255))
        d.text((w // 2, 300), "立即体验", fill=(255, 255, 255, 255), font=load_font(FONT_BOLD, 18), anchor="mm")
        # Feature cards
        for i in range(3):
            bx = 110 + i * 310
            d.rounded_rectangle([bx, 370, bx + 280, 620], radius=20, fill=(255, 255, 255, 255), outline=(224, 230, 242, 255), width=2)
            acc = [(0, 122, 255), (120, 88, 255), (42, 188, 146)][i]
            d.rounded_rectangle([bx + 24, 396, bx + 256, 510], radius=14, fill=acc + (38,))
            d.rounded_rectangle([bx + 24, 532, bx + 190, 550], radius=7, fill=(40, 48, 66, 200))
            d.rounded_rectangle([bx + 24, 564, bx + 230, 578], radius=6, fill=(130, 142, 165, 150))

    elif kind == "notes":
        d.rectangle([0, 47, 250, h], fill=(247, 242, 230, 255))
        d.text((28, 86), "全部备忘录", fill=(130, 118, 92, 240), font=load_font(FONT_BOLD, 18))
        for i, nt in enumerate(["MacStageBar 发布", "3D 透视参数记录", "性能压测 < 1ms"]):
            ny = 136 + i * 74
            if i == 0:
                d.rounded_rectangle([16, ny - 12, 234, ny + 48], radius=12, fill=(255, 214, 102, 120))
            d.text((30, ny), nt, fill=(48, 44, 36, 245), font=load_font(FONT_BOLD, 16))
            d.text((30, ny + 24), "今天 17:50", fill=(140, 130, 108, 220), font=load_font(FONT_REG, 13))
        d.text((300, 96), "MacStageBar v2 发布清单", fill=(38, 34, 28, 250), font=load_font(FONT_BOLD, 30))
        items = ["✓  无底框全透明悬浮 & 原生鼠标穿透", "✓  3D 透视倾斜 + 按应用叠放分组", "✓  点击最小化丝滑飞入左侧调度栏", "✓  点击卡片双向交错飞出舞台", "✓  自由拖拽手柄调整调度栏大小"]
        for i, it in enumerate(items):
            d.text((300, 168 + i * 54), it, fill=(66, 60, 50, 240), font=load_font(FONT_REG, 21))

    else:  # music
        # Album art gradient square
        d.rounded_rectangle([88, 120, 428, 460], radius=24, fill=(235, 68, 120, 255))
        d.ellipse([148, 180, 368, 400], fill=(255, 180, 95, 180))
        d.text((488, 180), "Midnight Focus", fill=(248, 246, 255, 250), font=load_font(FONT_SEGOE_BOLD, 38))
        d.text((488, 238), "Ambient Workspace Mix", fill=(175, 168, 198, 235), font=load_font(FONT_SEGOE, 22))
        # Waveform bars
        for i in range(28):
            bh = int(28 + 62 * abs(math.sin(i * 0.55 + 0.8)))
            bx = 488 + i * 19
            col = (255, 108, 162, 245) if i < 16 else (255, 255, 255, 55)
            d.rounded_rectangle([bx, 380 - bh, bx + 11, 380], radius=5, fill=col)
        # Progress & transport
        d.rounded_rectangle([88, 540, w - 88, 548], radius=4, fill=(255, 255, 255, 40))
        d.rounded_rectangle([88, 540, int(w * 0.58), 548], radius=4, fill=(255, 108, 162, 245))

    # Apply crisp rounded window corners + subtle specular border
    mask = draw_rounded_mask(w, h, 18)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    od = ImageDraw.Draw(out)
    od.rounded_rectangle([0, 0, w - 1, h - 1], radius=18,
                         outline=(255, 255, 255, 58) if is_dark else (0, 0, 0, 32), width=2)
    return out


def make_cursor_sprite():
    # Crisp macOS-style black pointer with white stroke + soft shadow
    s = 64
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    pts = [(10, 6), (10, 44), (20, 35), (27, 50), (33, 47), (26, 32), (38, 32)]
    sh = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(sh).polygon([(x + 2, y + 4) for x, y in pts], fill=(0, 0, 0, 120))
    sh = sh.filter(ImageFilter.GaussianBlur(3))
    img.alpha_composite(sh)
    d = ImageDraw.Draw(img)
    d.polygon(pts, fill=(18, 20, 26, 255), outline=(255, 255, 255, 255))
    # Thicken white outline cleanly
    for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
        d.line(pts + [pts[0]], fill=(255, 255, 255, 245), width=2)
    d.polygon(pts, fill=(18, 20, 26, 255))
    return img  # hotspot at (10, 6)


def find_perspective_coeffs(dst_pts, src_pts):
    # Solve homography mapping destination (x,y) -> source (u,v) for PIL.Image.transform
    matrix = []
    rhs = []
    for (x, y), (u, v) in zip(dst_pts, src_pts):
        matrix.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        matrix.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        rhs.extend([u, v])
    A = np.array(matrix, dtype=np.float64)
    B = np.array(rhs, dtype=np.float64)
    res = np.linalg.solve(A, B)
    return tuple(res.tolist())


def render_tilted_card_with_shadow(src_win_rgba, w, h, tilt=1.0, shadow_alpha=115, dim=1.0):
    """Render a crisp 3D perspective-tilted Stage Manager card + soft drop shadow."""
    pad = 28
    cw, ch = int(round(w)), int(round(h))
    if cw < 16 or ch < 12:
        return Image.new("RGBA", (32, 32), (0, 0, 0, 0)), pad

    out_w = cw + pad * 2
    out_h = ch + pad * 2
    taper = 0.135 * tilt
    inset_y = ch * taper * 0.5

    # Quad corners in output image coordinates (left side tall, right side tilted inward)
    dst_pts = [
        (pad, pad),
        (pad + cw, pad + inset_y),
        (pad + cw, pad + ch - inset_y),
        (pad, pad + ch),
    ]
    sw, sh = src_win_rgba.size
    src_pts = [(0, 0), (sw, 0), (sw, sh), (0, sh)]
    coeffs = find_perspective_coeffs(dst_pts, src_pts)
    warped = src_win_rgba.transform((out_w, out_h), Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC)

    if dim < 0.99:
        arr = np.array(warped, dtype=np.float32)
        arr[:, :, :3] *= dim
        warped = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")

    # Soft floating shadow derived from warped alpha channel
    alpha = warped.getchannel("A")
    sh_img = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
    sh_fill = Image.new("RGBA", (out_w, out_h), (4, 8, 18, int(shadow_alpha)))
    sh_img.paste(sh_fill, (0, 7), alpha)
    sh_img = sh_img.filter(ImageFilter.GaussianBlur(11))

    sh_img.alpha_composite(warped)
    return sh_img, pad


def paste_alpha(canvas, sprite, x, y, opacity=1.0):
    if opacity <= 0.01:
        return
    if opacity < 0.995:
        s = sprite.copy()
        a = s.getchannel("A")
        a = a.point(lambda p: int(p * opacity))
        s.putalpha(a)
    else:
        s = sprite
    ix, iy = int(round(x)), int(round(y))
    # Clip safely to canvas bounds
    cw, ch = canvas.size
    sw, sh = s.size
    x0 = max(0, ix)
    y0 = max(0, iy)
    x1 = min(cw, ix + sw)
    y1 = min(ch, iy + sh)
    if x1 <= x0 or y1 <= y0:
        return
    crop = s.crop((x0 - ix, y0 - iy, x1 - ix, y1 - iy))
    canvas.alpha_composite(crop, (x0, y0))


def make_glass_pill(text, font, bg_rgba=(18, 22, 34, 215), border_rgba=(255, 255, 255, 65),
                    txt_rgba=(245, 248, 255, 250), pad_x=22, pad_y=11, radius=None):
    tmp = Image.new("RGBA", (4, 4))
    td = ImageDraw.Draw(tmp)
    bb = td.textbbox((0, 0), text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pw, ph = tw + pad_x * 2, th + pad_y * 2 + 4
    r = (ph // 2) if radius is None else radius
    img = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=r, fill=bg_rgba, outline=border_rgba, width=2)
    d.text((pw // 2, ph // 2), text, fill=txt_rgba, font=font, anchor="mm")
    return img


def make_taskbar():
    tb = Image.new("RGBA", (W, 56), (0, 0, 0, 0))
    d = ImageDraw.Draw(tb)
    d.rectangle([0, 0, W, 56], fill=(16, 20, 32, 185))
    d.line([0, 0, W, 0], fill=(255, 255, 255, 36), width=1)
    # Centered sleek Win11-style icon dock pills
    cx = W // 2
    cols = [(10, 132, 255), (160, 90, 255), (42, 196, 150), (248, 178, 52), (240, 82, 136), (72, 175, 255)]
    start_x = cx - (len(cols) * 48) // 2
    for i, c in enumerate(cols):
        ix = start_x + i * 48 + 8
        d.rounded_rectangle([ix, 11, ix + 32, 43], radius=9, fill=c + (230,))
        if i == 0:
            d.rounded_rectangle([ix + 10, 48, ix + 22, 52], radius=2, fill=(110, 200, 255, 255))
    # Right clock + tray MacStageBar mini icon
    f = load_font(FONT_SEGOE, 14)
    d.text((W - 36, 28), "17:52", fill=(230, 236, 248, 225), font=f, anchor="rm")
    d.rounded_rectangle([W - 108, 17, W - 86, 39], radius=6, fill=(10, 132, 255, 240))
    return tb


# -----------------------------------------------------------------------------
# 3. Main 60fps Video Compositor & ffmpeg Pipe
# -----------------------------------------------------------------------------
def render_video():
    t_start = time.time()
    print("[1/3] Synthesizing Apple-style ambient soundtrack & UI SFX...")
    generate_audio(AUDIO_WAV)

    print("[2/3] Pre-rendering high-craft 1080p visual assets...")
    wallpaper = build_aurora_wallpaper(W, H)
    # Pre-blurred dark wallpaper for Hero & Finale scenes
    dark_aurora = wallpaper.filter(ImageFilter.GaussianBlur(28))
    dark_overlay = Image.new("RGBA", (W, H), (6, 9, 18, 135))
    dark_aurora = Image.alpha_composite(dark_aurora, dark_overlay)

    taskbar = make_taskbar()
    cursor = make_cursor_sprite()

    # App Icons
    icon_stage_lg = make_squircle_icon(148, (32, 152, 255), (92, 90, 245), "stage")
    icon_code     = make_squircle_icon(48,  (24, 140, 255), (14, 92, 220), "code")
    icon_design   = make_squircle_icon(48,  (175, 88, 255), (242, 76, 156), "design")
    icon_browser  = make_squircle_icon(48,  (48, 198, 245), (18, 118, 240), "browser")
    icon_notes    = make_squircle_icon(48,  (255, 204, 64), (235, 148, 28), "notes")
    icon_music    = make_squircle_icon(48,  (255, 78, 138), (205, 42, 108), "music")

    # Full-res crisp app windows (1120x700)
    win_code    = make_app_window("code")
    win_design  = make_app_window("design")
    win_browser = make_app_window("browser")
    win_notes   = make_app_window("notes")
    win_music   = make_app_window("music")

    # Downscaled thumbnails (460x288) for ultra-fast perspective warping during flight & resize
    thumb_code    = win_code.resize((460, 288), Image.Resampling.LANCZOS)
    thumb_design  = win_design.resize((460, 288), Image.Resampling.LANCZOS)
    thumb_browser = win_browser.resize((460, 288), Image.Resampling.LANCZOS)
    thumb_notes   = win_notes.resize((460, 288), Image.Resampling.LANCZOS)
    thumb_music   = win_music.resize((460, 288), Image.Resampling.LANCZOS)

    # Pre-baked desktop center window shadows
    def with_desktop_shadow(win_img):
        pad = 36
        sw, sh = win_img.size
        out = Image.new("RGBA", (sw + pad * 2, sh + pad * 2), (0, 0, 0, 0))
        sh_box = Image.new("RGBA", (sw + pad * 2, sh + pad * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(sh_box)
        d.rounded_rectangle([pad, pad + 14, pad + sw, pad + sh + 14], radius=20, fill=(0, 0, 0, 145))
        sh_box = sh_box.filter(ImageFilter.GaussianBlur(22))
        out.alpha_composite(sh_box)
        out.alpha_composite(win_img, (pad, pad))
        return out, pad

    win_code_sh, win_pad = with_desktop_shadow(win_code)
    win_design_sh, _     = with_desktop_shadow(win_design)

    # Fonts
    f_hero    = load_font(FONT_SEGOE_BOLD, 82)
    f_sub     = load_font(FONT_BOLD, 34)
    f_tag     = load_font(FONT_REG, 22)
    f_callout = load_font(FONT_BOLD, 26)
    f_pill_sm = load_font(FONT_REG, 16)
    f_hud     = load_font(FONT_SEGOE_BOLD, 19)
    f_bento_t = load_font(FONT_BOLD, 24)
    f_bento_s = load_font(FONT_REG, 17)

    # Pre-built callout pills
    pill_s2 = make_glass_pill("无底框全透明悬浮  ·  3D 透视叠放", f_callout, pad_x=28, pad_y=13)
    pill_s3 = make_glass_pill("点击即飞出舞台  ·  双向交错换场", f_callout, pad_x=28, pad_y=13)
    pill_s4 = make_glass_pill("点击最小化  ·  丝滑缩入左侧调度栏", f_callout, pad_x=28, pad_y=13)
    pill_s5 = make_glass_pill("自由拖动缩放  ·  Ctrl + 滚轮无级调节", f_callout, pad_x=28, pad_y=13)

    # Pre-built static cards at standard width (200x128) for fast compositing
    BASE_CW, BASE_CH = 200.0, 128.0
    CARD_GAP = 32.0
    STRIP_X = 34.0
    STAGE_X, STAGE_Y = 470.0, 155.0  # Center-right main stage window position
    STAGE_W, STAGE_H = 1120.0, 700.0

    # Cache standard tilted cards (for speed when scale == 1.0 and tilt == 1.0)
    card_cache = {}
    def get_card(key, src_thumb, cw, ch, tilt=1.0, dim=1.0):
        # Quantize slightly to hit cache during static frames
        ck = (key, int(round(cw)), int(round(ch)), int(round(tilt * 20)), int(round(dim * 20)))
        if ck not in card_cache:
            if len(card_cache) > 96:
                card_cache.clear()
            card_cache[ck] = render_tilted_card_with_shadow(src_thumb, cw, ch, tilt=tilt, dim=dim)
        return card_cache[ck]

    def draw_stage_card(canvas, key, src_thumb, icon_img, x, y, cw, ch, tilt=1.0,
                        stacked=False, hov=0.0, title_txt="", alpha=1.0):
        if alpha <= 0.01:
            return
        scale = 1.0 + 0.085 * hov
        dcw = cw * scale
        dch = ch * scale
        dx = x + 10.0 * hov
        dy = y + (ch - dch) * 0.5
        eff_tilt = tilt * (1.0 - 0.50 * hov)

        if stacked:
            rw, rh = dcw * 0.91, dch * 0.91
            rear_img, rpad = get_card(key + "_r", thumb_notes if key == "browser" else src_thumb, rw, rh, eff_tilt, 0.78)
            paste_alpha(canvas, rear_img, dx + 15.0 + 5.0 * hov - rpad, dy - 11.0 - 3.0 * hov - rpad, alpha * 0.95)

        front_img, fpad = get_card(key, src_thumb, dcw, dch, eff_tilt, 1.0)
        paste_alpha(canvas, front_img, dx - fpad, dy - fpad, alpha)

        # Overlapping app icon badge (bottom-left)
        isz = int(round(42 * (cw / BASE_CW) * (1.0 + 0.07 * hov)))
        isz = max(28, min(64, isz))
        ic = icon_img.resize((isz, isz), Image.Resampling.LANCZOS)
        ix = dx - 8
        iy = dy + dch - isz + 10
        paste_alpha(canvas, ic, ix, iy, alpha)

        if stacked:
            # Crisp '2' count pill badge
            d = ImageDraw.Draw(canvas)
            bx, by = int(ix + isz - 8), int(iy + isz - 22)
            d.ellipse([bx, by, bx + 24, by + 24], fill=(32, 36, 48, int(235 * alpha)), outline=(255, 255, 255, int(115 * alpha)), width=2)
            d.text((bx + 12, by + 12), "2", fill=(245, 248, 255, int(245 * alpha)), font=load_font(FONT_SEGOE_BOLD, 13), anchor="mm")

        # Hover title pill + '+' / 'x' circular buttons
        if hov > 0.06:
            ha = hov * alpha
            tp = make_glass_pill(title_txt, f_pill_sm, bg_rgba=(20, 24, 34, 222),
                                 border_rgba=(255, 255, 255, 72), pad_x=14, pad_y=6)
            paste_alpha(canvas, tp, dx + (dcw - tp.size[0]) * 0.5 + 10, dy + dch + 8, ha)
            # '+' and 'x' circles at top-right
            d = ImageDraw.Draw(canvas)
            bsz = 26
            cx_x = int(dx + dcw - bsz + 4)
            cx_p = cx_x - bsz - 6
            cy_b = int(dy - 8)
            d.ellipse([cx_p, cy_b, cx_p + bsz, cy_b + bsz], fill=(10, 132, 255, int(235 * ha)), outline=(255, 255, 255, int(120 * ha)), width=1)
            d.text((cx_p + bsz // 2, cy_b + bsz // 2 - 1), "+", fill=(255, 255, 255, int(250 * ha)), font=load_font(FONT_SEGOE_BOLD, 17), anchor="mm")
            d.ellipse([cx_x, cy_b, cx_x + bsz, cy_b + bsz], fill=(42, 46, 58, int(225 * ha)), outline=(255, 255, 255, int(100 * ha)), width=1)
            d.text((cx_x + bsz // 2, cy_b + bsz // 2 - 1), "×", fill=(255, 255, 255, int(245 * ha)), font=load_font(FONT_SEGOE_BOLD, 16), anchor="mm")

    def draw_click_ripple(canvas, cx, cy, rt):
        if rt <= 0.0 or rt >= 1.0:
            return
        rad = int(10 + 38 * ease_out_cubic(rt))
        a = int(190 * (1.0 - rt) ** 1.5)
        ov = Image.new("RGBA", (rad * 2 + 12, rad * 2 + 12), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        c = rad + 6
        od.ellipse([c - rad, c - rad, c + rad, c + rad], outline=(110, 200, 255, a), width=3)
        paste_alpha(canvas, ov, cx - c, cy - c)

    # Start ffmpeg H.264 High Profile encoder pipe (using bundled static imageio_ffmpeg binary)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    print(f"[3/3] Rendering {TOTAL_FRAMES} frames ({W}x{H} @ {FPS}fps) -> {OUT_VIDEO} ...")
    ffmpeg_cmd = [
        ffmpeg_exe, "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS),
        "-i", "-",
        "-i", AUDIO_WAV,
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "medium", "-crf", "17",
        "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        "-shortest",
        OUT_VIDEO,
    ]
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    # Helper to compute vertically centered card Ys for N slots
    def slot_y_list(count, ch, gap):
        total = count * ch + max(0, count - 1) * gap
        start = (H - 56 - total) * 0.5
        return [start + i * (ch + gap) for i in range(count)]

    # Pre-built hero/finale badge pills
    hero_pills = [
        make_glass_pill("159 KB 原生 C11", f_tag, pad_x=22, pad_y=10),
        make_glass_pill("60 FPS 硬件顺滑", f_tag, pad_x=22, pad_y=10),
        make_glass_pill("Windows 10 / 11", f_tag, pad_x=22, pad_y=10),
    ]

    for frame_idx in range(TOTAL_FRAMES):
        t = frame_idx / FPS

        # =====================================================================
        # SCENE 1 (0.0s – 3.5s): APPLE KEYNOTE OPENING HERO REVEAL
        # =====================================================================
        if t < 3.5:
            frame = dark_aurora.copy()
            d = ImageDraw.Draw(frame)

            # Subtle expanding radial aurora bloom behind logo
            bloom_t = ease_out_cubic(seg_t(t, 0.0, 1.4))
            exit_a = 1.0 - ease_in_out_cubic(seg_t(t, 3.0, 3.5))

            # Logo icon scale-in
            ic_e = ease_out_quint(seg_t(t, 0.15, 1.05))
            ic_sz = int(round(148 * (0.72 + 0.28 * ic_e)))
            ic = icon_stage_lg.resize((ic_sz, ic_sz), Image.Resampling.LANCZOS)
            # Soft blue halo behind icon
            halo = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
            ImageDraw.Draw(halo).ellipse([40, 40, 260, 260], fill=(10, 132, 255, int(75 * bloom_t * exit_a)))
            halo = halo.filter(ImageFilter.GaussianBlur(36))
            paste_alpha(frame, halo, W // 2 - 150, 290 - 150)
            paste_alpha(frame, ic, W // 2 - ic_sz // 2, 290 - ic_sz // 2, ic_e * exit_a)

            # Title kinetic rise
            tt_e = ease_out_cubic(seg_t(t, 0.45, 1.25))
            ty = 468 + (1.0 - tt_e) * 28
            d.text((W // 2, ty), "MacStageBar", fill=(248, 250, 255, int(255 * tt_e * exit_a)), font=f_hero, anchor="mm")

            st_e = ease_out_cubic(seg_t(t, 0.78, 1.55))
            sy = 556 + (1.0 - st_e) * 24
            d.text((W // 2, sy), "Windows 上的 macOS 台前调度", fill=(182, 206, 245, int(245 * st_e * exit_a)), font=f_sub, anchor="mm")

            # 3 feature pills gliding up staggered
            total_pw = sum(p.size[0] for p in hero_pills) + 36
            px_cur = (W - total_pw) // 2
            for idx, hp in enumerate(hero_pills):
                pe = ease_out_cubic(seg_t(t, 1.10 + idx * 0.14, 1.75 + idx * 0.14))
                paste_alpha(frame, hp, px_cur, 646 + (1.0 - pe) * 22, pe * exit_a)
                px_cur += hp.size[0] + 18

        # =====================================================================
        # SCENES 2–5 (3.5s – 20.5s): LIVE INTERACTIVE DESKTOP SHOWCASE
        # =====================================================================
        elif t < 20.5:
            frame = wallpaper.copy()
            enter_a = ease_out_cubic(seg_t(t, 3.5, 4.15))

            # -----------------------------------------------------------------
            # SCENE 2 (3.5s – 8.0s): Desktop Reveal & Floating 3D Stage Strip
            # -----------------------------------------------------------------
            if t < 8.0:
                # Center Stage: Code Studio window gently scales in
                ws = 0.94 + 0.06 * ease_out_cubic(seg_t(t, 3.5, 4.3))
                if ws < 0.998:
                    sw = int(win_code_sh.size[0] * ws)
                    sh = int(win_code_sh.size[1] * ws)
                    w_scaled = win_code_sh.resize((sw, sh), Image.Resampling.BILINEAR)
                    paste_alpha(frame, w_scaled,
                                STAGE_X + STAGE_W * 0.5 - sw * 0.5,
                                STAGE_Y + STAGE_H * 0.5 - sh * 0.5, enter_a)
                else:
                    paste_alpha(frame, win_code_sh, STAGE_X - win_pad, STAGE_Y - win_pad, enter_a)

                # Left Floating 3D Stage Cards glide in smoothly staggered!
                ys = slot_y_list(4, BASE_CH, CARD_GAP)
                cards_s2 = [
                    ("design",  thumb_design,  icon_design,  False, "Design Studio"),
                    ("browser", thumb_browser, icon_browser, True,  "Browser"),
                    ("notes",   thumb_notes,   icon_notes,   False, "Notes"),
                    ("music",   thumb_music,   icon_music,   False, "Music"),
                ]
                for idx, (k, th, ic, stk, title) in enumerate(cards_s2):
                    ge = ease_out_quint(seg_t(t, 4.05 + idx * 0.12, 4.95 + idx * 0.12))
                    cx = lerp(-240.0, STRIP_X, ge)
                    # Gentle showcase hover sweep on stacked Browser card at 5.8s..7.4s
                    hov = 0.0
                    if idx == 1:
                        hov = smoothstep(seg_t(t, 5.7, 6.1)) * (1.0 - smoothstep(seg_t(t, 7.2, 7.6)))
                    draw_stage_card(frame, k, th, ic, cx, ys[idx], BASE_CW, BASE_CH,
                                    tilt=1.0, stacked=stk, hov=hov, title_txt=title, alpha=ge)

                # Cursor gently hovers Browser card during 5.4s..7.8s
                if t >= 5.2:
                    c_in = ease_in_out_cubic(seg_t(t, 5.2, 5.9))
                    c_to_top = ease_in_out_cubic(seg_t(t, 7.3, 8.0))
                    cur_x = lerp(520.0, STRIP_X + 110.0, c_in)
                    cur_y = lerp(420.0, ys[1] + 64.0, c_in)
                    if c_to_top > 0.0:
                        cur_y = lerp(cur_y, ys[0] + 64.0, c_to_top)
                    paste_alpha(frame, cursor, cur_x - 10, cur_y - 6, smoothstep(seg_t(t, 5.2, 5.5)))

                # Top-right callout pill
                ca = smoothstep(seg_t(t, 4.6, 5.1)) * (1.0 - smoothstep(seg_t(t, 7.5, 7.95)))
                paste_alpha(frame, pill_s2, W - pill_s2.size[0] - 48, 38 + (1.0 - ca) * 10, ca)

            # -----------------------------------------------------------------
            # SCENE 3 (8.0s – 12.5s): Dual Crossing Flight (Strip <-> Screen!)
            # -----------------------------------------------------------------
            elif t < 12.5:
                ys = slot_y_list(4, BASE_CH, CARD_GAP)
                hov_top = smoothstep(seg_t(t, 8.1, 8.45)) * (1.0 - smoothstep(seg_t(t, 9.08, 9.18)))

                # Flight window: 9.12s -> 9.85s (0.73s cinematic slow-clarity macOS crossing flight!)
                fly_t = seg_t(t, 9.12, 9.85)
                fly_e = ease_in_out_cubic(fly_t)

                # Bottom 3 cards stay calm in strip
                for idx, (k, th, ic, stk, title) in enumerate([
                    ("browser", thumb_browser, icon_browser, True,  "Browser"),
                    ("notes",   thumb_notes,   icon_notes,   False, "Notes"),
                    ("music",   thumb_music,   icon_music,   False, "Music"),
                ], start=1):
                    draw_stage_card(frame, k, th, ic, STRIP_X, ys[idx], BASE_CW, BASE_CH,
                                    tilt=1.0, stacked=stk, hov=0.0, title_txt=title, alpha=1.0)

                if t < 9.12:
                    # Before click: Code Studio on stage, Design Studio hovered in slot 0
                    paste_alpha(frame, win_code_sh, STAGE_X - win_pad, STAGE_Y - win_pad)
                    draw_stage_card(frame, "design", thumb_design, icon_design, STRIP_X, ys[0],
                                    BASE_CW, BASE_CH, tilt=1.0, hov=hov_top, title_txt="Design Studio")
                elif t < 9.85:
                    # MID-AIR DUAL CROSSING FLIGHT!
                    # 1) Outgoing Code Studio shrinks & 3D-tilts from Stage -> Slot 0!
                    arc_in = math.sin(fly_t * math.pi) * 34.0
                    c_x = lerp(STAGE_X, STRIP_X, fly_e)
                    c_y = lerp(STAGE_Y, ys[0], fly_e) + arc_in
                    c_w = lerp(STAGE_W, BASE_CW, fly_e)
                    c_h = lerp(STAGE_H, BASE_CH, fly_e)
                    code_fly, cpad = render_tilted_card_with_shadow(thumb_code, c_w, c_h, tilt=fly_e, shadow_alpha=125)
                    paste_alpha(frame, code_fly, c_x - cpad, c_y - cpad)
                    if fly_e > 0.55:
                        ia = clamp((fly_e - 0.55) / 0.45)
                        ic_s = icon_code.resize((42, 42), Image.Resampling.LANCZOS)
                        paste_alpha(frame, ic_s, c_x - 8, c_y + c_h - 42 + 10, ia)

                    # 2) Incoming Design Studio lifts from Slot 0, un-tilts & blooms onto Stage!
                    arc_out = -math.sin(fly_t * math.pi) * 44.0
                    d_x = lerp(STRIP_X, STAGE_X, fly_e)
                    d_y = lerp(ys[0], STAGE_Y, fly_e) + arc_out
                    d_w = lerp(BASE_CW, STAGE_W, fly_e)
                    d_h = lerp(BASE_CH, STAGE_H, fly_e)
                    des_fly, dpad = render_tilted_card_with_shadow(thumb_design, d_w, d_h, tilt=1.0 - fly_e, shadow_alpha=135)
                    paste_alpha(frame, des_fly, d_x - dpad, d_y - dpad)
                else:
                    # Landed cleanly! Design Studio on Stage, Code Studio settled in Slot 0
                    paste_alpha(frame, win_design_sh, STAGE_X - win_pad, STAGE_Y - win_pad)
                    draw_stage_card(frame, "code", thumb_code, icon_code, STRIP_X, ys[0],
                                    BASE_CW, BASE_CH, tilt=1.0, title_txt="Code Studio")

                # Animated cursor clicking Design Studio -> then gliding toward Minimize button!
                cur_x = STRIP_X + 110.0
                cur_y = ys[0] + 64.0
                if t > 10.6:
                    cm = ease_in_out_cubic(seg_t(t, 10.6, 12.5))
                    cur_x = lerp(cur_x, STAGE_X + STAGE_W - 112.0, cm)
                    cur_y = lerp(cur_y, STAGE_Y + 23.0, cm)
                draw_click_ripple(frame, STRIP_X + 110.0, ys[0] + 64.0, seg_t(t, 9.08, 9.52))
                paste_alpha(frame, cursor, cur_x - 10, cur_y - 6)

                ca = smoothstep(seg_t(t, 8.2, 8.7)) * (1.0 - smoothstep(seg_t(t, 12.0, 12.45)))
                paste_alpha(frame, pill_s3, W - pill_s3.size[0] - 48, 38 + (1.0 - ca) * 10, ca)

            # -----------------------------------------------------------------
            # SCENE 4 (12.5s – 16.5s): Click Minimize -> Shrink Into Top Slot!
            # -----------------------------------------------------------------
            elif t < 16.5:
                ys4 = slot_y_list(4, BASE_CH, CARD_GAP)
                ys5 = slot_y_list(5, BASE_CH, CARD_GAP)
                min_x = STAGE_X + STAGE_W - 112.0
                min_y = STAGE_Y + 23.0

                # Minimize click at 13.55s; fly-in 13.58s -> 14.32s
                fly_t = seg_t(t, 13.58, 14.32)
                fly_e = ease_out_cubic(fly_t)
                reflow_e = ease_out_cubic(seg_t(t, 13.58, 14.25))

                # Existing 4 cards smoothly slide down from ys4[0..3] -> ys5[1..4] to open Top Slot!
                existing = [
                    ("code",    thumb_code,    icon_code,    False, "Code Studio"),
                    ("browser", thumb_browser, icon_browser, True,  "Browser"),
                    ("notes",   thumb_notes,   icon_notes,   False, "Notes"),
                    ("music",   thumb_music,   icon_music,   False, "Music"),
                ]
                for idx, (k, th, ic, stk, title) in enumerate(existing):
                    cy = lerp(ys4[idx], ys5[idx + 1], reflow_e)
                    draw_stage_card(frame, k, th, ic, STRIP_X, cy, BASE_CW, BASE_CH,
                                    tilt=1.0, stacked=stk, title_txt=title)

                if t < 13.58:
                    paste_alpha(frame, win_design_sh, STAGE_X - win_pad, STAGE_Y - win_pad)
                    # Subtle macOS/Win highlight glow on Minimize button before click
                    hb = smoothstep(seg_t(t, 12.7, 13.1))
                    if hb > 0.01:
                        hl = Image.new("RGBA", (42, 34), (255, 255, 255, int(42 * hb)))
                        paste_alpha(frame, hl, min_x - 21, min_y - 17)
                elif t < 14.32:
                    # Design Studio shrinks along graceful upward arc straight into Top Slot ys5[0]!
                    arc_y = -math.sin(fly_t * math.pi) * 42.0
                    dx = lerp(STAGE_X, STRIP_X, fly_e)
                    dy = lerp(STAGE_Y, ys5[0], fly_e) + arc_y
                    dw = lerp(STAGE_W, BASE_CW, fly_e)
                    dh = lerp(STAGE_H, BASE_CH, fly_e)
                    des_fly, dpad = render_tilted_card_with_shadow(thumb_design, dw, dh, tilt=fly_e, shadow_alpha=130)
                    paste_alpha(frame, des_fly, dx - dpad, dy - dpad)
                    if fly_e > 0.55:
                        ia = clamp((fly_e - 0.55) / 0.45)
                        ic_s = icon_design.resize((42, 42), Image.Resampling.LANCZOS)
                        paste_alpha(frame, ic_s, dx - 8, dy + dh - 42 + 10, ia)
                else:
                    # Settled in Top Slot!
                    draw_stage_card(frame, "design", thumb_design, icon_design, STRIP_X, ys5[0],
                                    BASE_CW, BASE_CH, tilt=1.0, title_txt="Design Studio")

                # Cursor clicks minimize -> then glides over to inner drag-resize handle!
                cur_x, cur_y = min_x, min_y
                if t > 14.9:
                    cm = ease_in_out_cubic(seg_t(t, 14.9, 16.5))
                    cur_x = lerp(min_x, STRIP_X + BASE_CW + 34.0, cm)
                    cur_y = lerp(min_y, (H - 56) * 0.5, cm)
                draw_click_ripple(frame, min_x, min_y, seg_t(t, 13.52, 13.98))
                paste_alpha(frame, cursor, cur_x - 10, cur_y - 6)

                ca = smoothstep(seg_t(t, 12.7, 13.2)) * (1.0 - smoothstep(seg_t(t, 16.0, 16.45)))
                paste_alpha(frame, pill_s4, W - pill_s4.size[0] - 48, 38 + (1.0 - ca) * 10, ca)

            # -----------------------------------------------------------------
            # SCENE 5 (16.5s – 20.5s): Interactive Drag-Resize & Live Size HUD!
            # -----------------------------------------------------------------
            else:
                # Smooth live scale keyframes: 1.00 -> 1.32 -> 0.88 -> 1.12
                if t < 17.15:
                    s_factor = 1.00
                elif t < 18.35:
                    s_factor = lerp(1.00, 1.32, ease_in_out_cubic(seg_t(t, 17.15, 18.35)))
                elif t < 19.35:
                    s_factor = lerp(1.32, 0.88, ease_in_out_cubic(seg_t(t, 18.35, 19.35)))
                else:
                    s_factor = lerp(0.88, 1.12, ease_in_out_cubic(seg_t(t, 19.35, 20.15)))

                cw = BASE_CW * s_factor
                ch = BASE_CH * s_factor
                gap = max(20.0, ch * 0.23)
                ys = slot_y_list(5, ch, gap)

                all5 = [
                    ("design",  thumb_design,  icon_design,  False, "Design Studio"),
                    ("code",    thumb_code,    icon_code,    False, "Code Studio"),
                    ("browser", thumb_browser, icon_browser, True,  "Browser"),
                    ("notes",   thumb_notes,   icon_notes,   False, "Notes"),
                    ("music",   thumb_music,   icon_music,   False, "Music"),
                ]
                for idx, (k, th, ic, stk, title) in enumerate(all5):
                    draw_stage_card(frame, k, th, ic, STRIP_X, ys[idx], cw, ch,
                                    tilt=1.0, stacked=stk, title_txt=title)

                # Glowing macOS Blue vertical drag-resize handle + live percentage HUD pill!
                handle_x = STRIP_X + cw + 34.0
                handle_cy = (H - 56) * 0.5
                dragging = t >= 17.15
                d = ImageDraw.Draw(frame)
                h_col = (10, 132, 255, 245) if dragging else (235, 242, 255, 185)
                pw_h = 8 if dragging else 6
                ph_h = 84 if dragging else 64
                d.rounded_rectangle([int(handle_x - pw_h // 2), int(handle_cy - ph_h // 2),
                                     int(handle_x + pw_h // 2), int(handle_cy + ph_h // 2)],
                                    radius=pw_h // 2, fill=h_col)

                # Live percentage HUD capsule
                pct = int(round(s_factor * 100))
                hud_pill = make_glass_pill(f"{pct}%", f_hud,
                                           bg_rgba=(20, 24, 36, 238),
                                           border_rgba=(10, 132, 255, 210),
                                           txt_rgba=(248, 250, 255, 255),
                                           pad_x=18, pad_y=8)
                paste_alpha(frame, hud_pill, handle_x + 18, handle_cy - hud_pill.size[1] * 0.5)

                # Horizontal resize arrows indicator around cursor while dragging
                d.text((int(handle_x), int(handle_cy - ph_h // 2 - 22)), "↔", fill=(130, 200, 255, 235),
                       font=load_font(FONT_SEGOE_BOLD, 24), anchor="mm")
                paste_alpha(frame, cursor, handle_x - 10, handle_cy - 6)

                ca = smoothstep(seg_t(t, 16.7, 17.2)) * (1.0 - smoothstep(seg_t(t, 20.0, 20.45)))
                paste_alpha(frame, pill_s5, W - pill_s5.size[0] - 48, 38 + (1.0 - ca) * 10, ca)

            # Bottom sleek Windows taskbar on all desktop scenes
            paste_alpha(frame, taskbar, 0, H - 56, enter_a)

            # Smooth transition fade to Finale at 20.15s..20.5s
            if t > 20.15:
                fade_f = ease_in_out_cubic(seg_t(t, 20.15, 20.5))
                frame = Image.blend(frame, dark_aurora, fade_f)

        # =====================================================================
        # SCENE 6 (20.5s – 24.0s): FEATURE BENTO & APPLE-STYLE FINALE
        # =====================================================================
        else:
            frame = dark_aurora.copy()
            d = ImageDraw.Draw(frame)
            end_fade = 1.0 - ease_in_out_cubic(seg_t(t, 23.3, 24.0))

            # 4 sleek frosted bento feature cards across upper half (zero emoji glyphs — crisp accent dots!)
            features = [
                ((10, 132, 255), "< 1ms 单帧渲染", "预烘焙 3D 缓存 · 纯 GPU 滑出"),
                ((52, 211, 153), "异步抓图零卡顿", "后台线程捕获 · 主界面丝滑响应"),
                ((168, 115, 255), "智能遮挡避让", "全屏自动隐藏 · 贴边瞬间呼出"),
                ((255, 168, 66), "高度自由定制", "深浅双主题 · 左右停靠 · 自由缩放"),
            ]
            bw, bh = 392, 118
            total_bw = bw * 4 + 24 * 3
            bx0 = (W - total_bw) // 2
            for idx, (accent_rgb, ftitle, fsub) in enumerate(features):
                fe = ease_out_cubic(seg_t(t, 20.55 + idx * 0.08, 21.15 + idx * 0.08))
                by = int(166 + (1.0 - fe) * 26)
                bx = bx0 + idx * (bw + 24)
                card = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
                cd = ImageDraw.Draw(card)
                cd.rounded_rectangle([0, 0, bw - 1, bh - 1], radius=20,
                                     fill=(255, 255, 255, 22), outline=(255, 255, 255, 58), width=2)
                # Sleek glowing accent indicator pill on left of title
                cd.rounded_rectangle([24, 34, 32, 60], radius=4, fill=accent_rgb + (245,))
                cd.text((46, 33), ftitle, fill=(246, 249, 255, 248), font=f_bento_t)
                cd.text((26, 76), fsub, fill=(176, 192, 224, 225), font=f_bento_s)
                paste_alpha(frame, card, bx, by, fe * end_fade)

            # Final Hero Lockup (Logo + MacStageBar + Tagline)
            le = ease_out_quint(seg_t(t, 20.85, 21.65))
            halo = Image.new("RGBA", (320, 320), (0, 0, 0, 0))
            ImageDraw.Draw(halo).ellipse([40, 40, 280, 280], fill=(10, 132, 255, int(72 * le * end_fade)))
            halo = halo.filter(ImageFilter.GaussianBlur(38))
            paste_alpha(frame, halo, W // 2 - 160, 470 - 160)

            ic_sz = int(round(132 * (0.82 + 0.18 * le)))
            ic = icon_stage_lg.resize((ic_sz, ic_sz), Image.Resampling.LANCZOS)
            paste_alpha(frame, ic, W // 2 - ic_sz // 2, 470 - ic_sz // 2, le * end_fade)

            d.text((W // 2, 608 + (1.0 - le) * 18), "MacStageBar",
                   fill=(248, 250, 255, int(255 * le * end_fade)), font=f_hero, anchor="mm")
            d.text((W // 2, 694 + (1.0 - le) * 16), "让 Windows 桌面，如 macOS 般优雅有序",
                   fill=(186, 210, 248, int(245 * le * end_fade)), font=f_sub, anchor="mm")

            sub_pill = make_glass_pill("MacStageBar.exe  ·  仅 159 KB  ·  零依赖即点即用",
                                       f_tag, bg_rgba=(10, 132, 255, 52), border_rgba=(110, 190, 255, 130),
                                       pad_x=28, pad_y=11)
            paste_alpha(frame, sub_pill, W // 2 - sub_pill.size[0] // 2, 766 + (1.0 - le) * 16, le * end_fade)

        # Write RGB24 frame bytes directly to ffmpeg stdin
        proc.stdin.write(frame.convert("RGB").tobytes())

        if (frame_idx + 1) % 240 == 0 or frame_idx + 1 == TOTAL_FRAMES:
            elapsed = time.time() - t_start
            pct_done = (frame_idx + 1) * 100.0 / TOTAL_FRAMES
            print(f"  Progress: {frame_idx + 1}/{TOTAL_FRAMES} ({pct_done:.0f}%) - {elapsed:.1f}s elapsed", flush=True)

    proc.stdin.close()
    stderr_out = proc.stderr.read().decode("utf-8", errors="ignore")
    ret = proc.wait()
    if ret != 0:
        print("ffmpeg error:", stderr_out)
        sys.exit(ret)

    size_mb = os.path.getsize(OUT_VIDEO) / (1024 * 1024)
    print(f"SUCCESS: {OUT_VIDEO} ({size_mb:.2f} MB) rendered in {time.time() - t_start:.1f}s!")


if __name__ == "__main__":
    render_video()
