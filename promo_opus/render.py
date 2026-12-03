"""MacStageBar Opus promo - per-frame compositor."""
import math
import os
import functools
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageChops

import timeline as TL
from timeline import (W, H, FPS, T, clamp, lerp, seg, smooth, ease_out_cubic, ease_out_quint, ease_in_cubic,
                      ease_in_out_cubic, spring, project, bbox, pill_layout, strip_scale, handle_x, STRIP_CY,
                      CARD_W0, ENTITIES, CAPTIONS, KEYCAPS, CLICKS, CAPTION_X, STAGE, WIN_W, WIN_H)
import assets as A

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, 'cache')
TASKBAR_H = 48


# ----------------------------------------------------------------------------
# Shared context (built once per process)
# ----------------------------------------------------------------------------

def build_cache():
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, 'bg.npz')
    if os.path.exists(p):
        return
    wall = np.asarray(A.make_wallpaper())
    hero = np.asarray(A.make_hero_bg())
    bh_a = A.make_beams(W, H, (960, -260), 11, tint=(165, 185, 255), reach=1250)
    bh_b = A.make_beams(W, H, (980, -240), 23, tint=(185, 170, 255), reach=1250)
    bd_a = A.make_beams(W, H, (260, -420), 5, tint=(190, 200, 255), reach=1500, nrays=6)
    bd_b = A.make_beams(W, H, (300, -380), 17, tint=(230, 190, 255), reach=1500, nrays=6)
    np.savez(p, wall=wall, hero=hero, bh_a=bh_a, bh_b=bh_b, bd_a=bd_a, bd_b=bd_b)


class Ctx:
    def __init__(self):
        build_cache()
        z = np.load(os.path.join(CACHE, 'bg.npz'))
        self.wall = Image.fromarray(z['wall'])
        self.hero_bg = Image.fromarray(z['hero'])
        self.bh = (z['bh_a'].astype(np.uint16), z['bh_b'].astype(np.uint16))
        self.bd = (z['bd_a'].astype(np.uint16), z['bd_b'].astype(np.uint16))
        self.sprites = {}
        for e in ENTITIES.values():
            if e['app'] not in self.sprites:
                self.sprites[e['app']] = A.WindowSprite(e['app'])
        self.cursor = {k: A.make_cursor(k) for k in ('arrow', 'resize')}
        self.cursor_small = A.make_cursor('arrow', 0.88)
        self.taskbar, self.taskbar_pos = A.make_taskbar_overlay()
        # caption scrim
        sc = np.zeros((300, W), np.float32)
        yy = np.linspace(0, 1, 300)[:, None]
        xx = np.linspace(0, 1, W)[None, :]
        sc[:] = (yy ** 1.6) * (0.55 + 0.45 * np.exp(-((xx - CAPTION_X / W) / 0.45) ** 2)) * 150
        self.scrim = Image.new('RGBA', (W, 300), (4, 5, 14, 0))
        self.scrim.putalpha(Image.fromarray(sc.clip(0, 255).astype(np.uint8), 'L'))
        self.glow_violet = A.make_glow(820, (120, 90, 255), 150)
        self.glow_cyan = A.make_glow(620, (40, 200, 255), 90)
        self.glow_handle = A.make_glow(120, (90, 170, 255), 200)
        rnd = np.random.default_rng(42)
        self.particles = [(rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(1.2, 3.4), rnd.uniform(6, 22),
                           rnd.uniform(0, 6.28)) for _ in range(70)]
        self.dots = {}
        for r in range(2, 10):
            self.dots[r] = A.make_glow(r * 4, (255, 255, 255), 255).getchannel('A')
        self.hero_letters = build_title_letters(150)
        self.lock_letters = build_title_letters(104)
        self.hero_icon = A.make_icon('stage', 380)
        self.chips_hero = [make_chip('164 KB 原生 C11', 'chip'), make_chip('< 1ms 单帧渲染', 'bolt')]
        self.chips_lock = [make_chip('164 KB 原生 C11', 'chip', 46, 19), make_chip('< 1ms 单帧渲染', 'bolt', 46, 19),
                           make_chip('零依赖 · Win32 + DWM', 'layers', 46, 19)]
        self.tiles = [make_tile(*x) for x in FEATURES]
        self.black = Image.new('RGB', (W, H), (0, 0, 0))


FEATURES = [
    ('fly', '双向 3D 交错飞行', '新旧窗口空中交错换位', ((124, 92, 255), (60, 140, 255))),
    ('min', '一键最小化入栏', '3D 倾斜飞入调度栏首位', ((40, 160, 255), (30, 210, 220))),
    ('merge', '合并多应用舞台', 'Shift + 点击 / +', ((60, 200, 140), (30, 170, 200))),
    ('split', '拆分叠放页面', 'Alt + 点击 / 拆分按钮', ((255, 170, 40), (255, 110, 70))),
    ('resize', '拖拽无级缩放', '110 – 280 px · 百分比 HUD', ((255, 90, 140), (190, 80, 255))),
    ('float', '无边框悬浮穿透', '逐像素 Alpha · 间隙穿透', ((150, 120, 255), (90, 200, 255))),
]

_CTX = None


def ctx():
    global _CTX
    if _CTX is None:
        _CTX = Ctx()
    return _CTX


# ----------------------------------------------------------------------------
# Sprite builders
# ----------------------------------------------------------------------------

def build_title_letters(size, text='MacStageBar'):
    f = A.font('ui_sb', size)
    asc, desc = f.getmetrics()
    pad = int(size * 0.18)
    letters = []
    for i, ch in enumerate(text):
        x = f.getlength(text[:i])
        cw = f.getlength(ch)
        w, h = int(cw) + 2 * pad + 10, asc + desc + 2 * pad
        m = Image.new('L', (w, h), 0)
        ImageDraw.Draw(m).text((pad, pad), ch, font=f, fill=255)
        spr = A.lin_grad(w, h, (255, 255, 255), (176, 186, 214), 90).convert('RGBA')
        spr.putalpha(m)
        letters.append((spr, x))
    total = f.getlength(text)
    fw, fh = int(total) + 2 * pad + 10, asc + desc + 2 * pad
    full = Image.new('L', (fw, fh), 0)
    ImageDraw.Draw(full).text((pad, pad), text, font=f, fill=255)
    return dict(letters=letters, total=total, asc=asc, pad=pad, full=full, size=size)


def make_chip(text, glyph, h=54, fs=21):
    f = A.font('cn_bold', fs)
    tw = int(f.getlength(text))
    w = tw + h + 26
    ss = 3
    im = Image.new('RGBA', (w * ss, h * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=h * ss / 2, fill=(255, 255, 255, 22),
                        outline=(255, 255, 255, 70), width=ss)
    cx, cy, r = h * ss / 2 + 2 * ss, h * ss / 2, h * ss * 0.3
    col = {'chip': (150, 120, 255, 255), 'bolt': (60, 210, 255, 255), 'layers': (255, 150, 90, 255)}[glyph]
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)
    k = r * 0.5
    wcol = (255, 255, 255, 255)
    if glyph == 'chip':
        d.rounded_rectangle([cx - k, cy - k, cx + k, cy + k], radius=k * 0.25, outline=wcol, width=int(ss * 1.6))
        for o in (-0.45, 0.45):
            for sgn in (-1, 1):
                d.line([cx + o * k, cy + sgn * k, cx + o * k, cy + sgn * k * 1.45], fill=wcol, width=int(ss * 1.6))
                d.line([cx + sgn * k, cy + o * k, cx + sgn * k * 1.45, cy + o * k], fill=wcol, width=int(ss * 1.6))
    elif glyph == 'bolt':
        d.polygon([(cx + 0.15 * r, cy - 0.7 * r), (cx - 0.45 * r, cy + 0.1 * r), (cx - 0.02 * r, cy + 0.1 * r),
                   (cx - 0.18 * r, cy + 0.72 * r), (cx + 0.45 * r, cy - 0.12 * r), (cx + 0.03 * r, cy - 0.12 * r)], fill=wcol)
    else:
        for i in range(3):
            yo = (i - 1) * 0.36 * r
            d.polygon([(cx - 0.6 * r, cy + yo), (cx, cy + yo - 0.26 * r), (cx + 0.6 * r, cy + yo), (cx, cy + yo + 0.26 * r)],
                      outline=wcol, width=int(ss * 1.4))
    d.text(((h + 8) * ss, h * ss / 2 + ss), text, font=A.font('cn_bold', fs * ss), fill=(255, 255, 255, 255), anchor='lm')
    return im.resize((w, h), Image.LANCZOS)


def make_tile(icon, title, sub, cols):
    w, h = 262, 176
    ss = 2
    im = Image.new('RGBA', (w * ss, h * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=22 * ss, fill=(255, 255, 255, 24),
                        outline=(255, 255, 255, 60), width=ss)
    g = A.lin_grad(52 * ss, 52 * ss, cols[0], cols[1], 135).convert('RGBA')
    g.putalpha(A.squircle_mask(52 * ss))
    im.alpha_composite(g, (24 * ss, 24 * ss))
    ic = A.feature_icon(icon, 34 * ss)
    im.alpha_composite(ic, (33 * ss, 33 * ss))
    d.text((24 * ss, 118 * ss), title, font=A.font('cn_bold', 21 * ss), fill=(255, 255, 255, 255), anchor='ls')
    d.text((24 * ss, 148 * ss), sub, font=A.font('cn', 14.5 * ss), fill=(196, 204, 228, 255), anchor='ls')
    return im.resize((w, h), Image.LANCZOS)


# ----------------------------------------------------------------------------
# Primitive compositing helpers
# ----------------------------------------------------------------------------

def paste_op(canvas, spr, x, y, op=1.0):
    if op <= 0.003:
        return
    x, y = int(round(x)), int(round(y))
    if op >= 0.997:
        canvas.paste(spr, (x, y), spr)
    else:
        a = spr.getchannel('A').point(lambda v: int(v * op + 0.5))
        canvas.paste(spr, (x, y), a)


def paste_scaled(canvas, spr, cx, cy, scale, op=1.0):
    if scale <= 0.01 or op <= 0.003:
        return
    if abs(scale - 1) > 0.002:
        w = max(1, int(round(spr.width * scale)))
        h = max(1, int(round(spr.height * scale)))
        spr = spr.resize((w, h), Image.BICUBIC)
    paste_op(canvas, spr, cx - spr.width / 2, cy - spr.height / 2, op)


def add_light(canvas, pair, wa, wb):
    """Additive volumetric light (wa, wb in 0..1)."""
    ia, ib = int(wa * 256), int(wb * 256)
    if ia + ib <= 2:
        return canvas
    arr = np.asarray(canvas).astype(np.uint16)
    arr += (pair[0] * ia + pair[1] * ib) >> 8
    np.minimum(arr, 255, out=arr)
    return Image.fromarray(arr.astype(np.uint8), 'RGB')


def persp_coeffs(dst, src):
    A_ = []
    B_ = []
    for (x, y), (u, v) in zip(dst, src):
        A_.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        B_.append(u)
        A_.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        B_.append(v)
    return np.linalg.solve(np.array(A_, float), np.array(B_, float)).tolist()


def draw_shadow(canvas, quad, blur, alpha, dy, color=(4, 5, 16)):
    if alpha < 2:
        return
    k = 4
    pad = int(blur * 2.4) + 6
    bx0, by0, bx1, by1 = bbox(quad)
    x0, y0 = int(bx0) - pad, int(by0 + dy) - pad
    x1, y1 = int(bx1) + pad, int(by1 + dy) + pad
    sw, sh = (x1 - x0) // k + 1, (y1 - y0) // k + 1
    m = Image.new('L', (sw, sh), 0)
    ImageDraw.Draw(m).polygon([((x - x0) / k, (y + dy - y0) / k) for x, y in quad], fill=int(clamp(alpha, 0, 255)))
    m = m.filter(ImageFilter.GaussianBlur(max(0.5, blur / k)))
    m = m.resize((sw * k, sh * k), Image.BILINEAR)
    canvas.paste(color, (x0, y0, x0 + sw * k, y0 + sh * k), m)


def warp_sprite(canvas, spr, sw, sh, quad, op=1.0, bright=1.0):
    bx0, by0, bx1, by1 = bbox(quad)
    x0, y0 = max(0, int(math.floor(bx0)) - 1), max(0, int(math.floor(by0)) - 1)
    x1, y1 = min(W, int(math.ceil(bx1)) + 1), min(H, int(math.ceil(by1)) + 1)
    bw, bh = x1 - x0, y1 - y0
    if bw <= 1 or bh <= 1:
        return
    P = A.PAD
    dst = [(x - x0, y - y0) for x, y in quad]
    src = [(P, P), (P + sw, P), (P + sw, P + sh), (P, P + sh)]
    c = persp_coeffs(dst, src)
    out = spr.transform((bw, bh), Image.PERSPECTIVE, c, Image.BICUBIC)
    if bright < 0.995:
        v = int(255 * bright)
        rgb = ImageChops.multiply(out.convert('RGB'), Image.new('RGB', out.size, (v, v, v)))
        out = Image.merge('RGBA', (*rgb.split(), out.getchannel('A')))
    mask = out.getchannel('A')
    if op < 0.997:
        mask = mask.point(lambda a: int(a * op + 0.5))
    canvas.paste(out, (x0, y0), mask)


def glass_panel(canvas, x0, y0, w, h, r, tint=(18, 20, 32), tint_a=0.5, op=1.0, border=60):
    x0, y0 = int(round(x0)), int(round(y0))
    if op <= 0.003:
        return
    cx0, cy0, cx1, cy1 = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
    if cx1 <= cx0 or cy1 <= cy0:
        return
    region = canvas.crop((x0, y0, x0 + w, y0 + h))
    small = region.resize((max(1, w // 5), max(1, h // 5)), Image.BILINEAR).filter(ImageFilter.GaussianBlur(2.2))
    blur = small.resize((w, h), Image.BICUBIC)
    tinted = Image.blend(blur, Image.new('RGB', (w, h), tint), tint_a)
    mask = A.rr_mask(w, h, r)
    if op < 0.997:
        mask = mask.point(lambda a: int(a * op))
    canvas.paste(tinted, (x0, y0), mask)
    ring = _ring(w, h, r, border)
    paste_op(canvas, ring, x0, y0, op)


@functools.lru_cache(maxsize=64)
def _ring(w, h, r, a):
    ss = 3
    im = Image.new('RGBA', (w * ss, h * ss), (255, 255, 255, 0))
    ImageDraw.Draw(im).rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=r * ss, outline=(255, 255, 255, a), width=ss)
    return im.resize((w, h), Image.LANCZOS)


@functools.lru_cache(maxsize=None)
def scaled_icon(kind, size):
    return A.make_icon(kind, max(8, size))


# ----------------------------------------------------------------------------
# Desktop scene
# ----------------------------------------------------------------------------

def entity_visual(p, t):
    """Return (quad, stripness) for an entity pose."""
    quad = project(p['cx'], p['cy'], p['w'], p['rot'])
    s = strip_scale(t)
    ratio = p['w'] / (CARD_W0 * s)
    stripness = 1 - clamp((ratio - 1.15) / 0.6)
    return quad, stripness


def draw_entity(canvas, p, t, c, overlays):
    name = p['name']
    app = ENTITIES[name]['app']
    spr_store = c.sprites[app]
    w, op = p['w'], p.get('op', 1.0)
    if w < 6 or op <= 0.004:
        return
    quad, stripness = entity_visual(p, t)
    mv = p.get('moving', 0.0)
    # shadow
    blur = (6 + w * 0.03) * (1 + 0.5 * mv)
    dy = (4 + w * 0.022) * (1 + 0.7 * mv)
    alpha = lerp(150, 120, stripness) * op * (1 - 0.15 * mv)
    if name in ('C2', 'C3') and t < T['split']:
        alpha *= 0.6
    draw_shadow(canvas, quad, blur, alpha, dy)
    need_w = bbox(quad)[2] - bbox(quad)[0]
    r_disp = 9.0
    spr, sw, sh = spr_store.get(max(need_w, w), r_disp)
    at_rest = abs(p['rot']) < 0.01 and abs(w - WIN_W) < 0.05 and op > 0.997 and p.get('b', 1) > 0.997
    if at_rest:
        x0 = int(round(p['cx'] - WIN_W / 2)) - A.PAD
        y0 = int(round(p['cy'] - WIN_H / 2)) - A.PAD
        canvas.paste(spr, (x0, y0), spr)
    else:
        warp_sprite(canvas, spr, sw, sh, quad, op, p.get('b', 1.0))
    k = p['w'] / CARD_W0
    # overlays (drawn after all entities)
    hv = p.get('hover', 0.0)
    if stripness > 0.01:
        show_icon = 1.0
        if name in ('C2', 'C3'):
            mvs = [m for m in ENTITIES[name]['moves']]
            show_icon = seg(t, mvs[0][0] + 0.25, mvs[0][0] + 0.6)
        if show_icon > 0:
            overlays.append(('icon', app, quad, k, stripness * show_icon * op))
        if name == 'C1':
            bs = 1 - ease_in_cubic(seg(t, T['split'], T['split'] + 0.16))
            if bs > 0.01:
                overlays.append(('badge', quad, k, bs * stripness * op))
    if hv > 0.01:
        overlays.append(('hover', name, app, quad, hv))


def draw_overlay(canvas, ov, t, cur):
    kind = ov[0]
    if kind == 'icon':
        _, app, quad, k, a = ov
        size = int(round(34 * clamp(k, 0.6, 1.6) / 2)) * 2
        ic = scaled_icon(A.APP_ICON[app], size)
        x3, y3 = quad[3]
        paste_op(canvas, ic, x3 - size * 0.28, y3 - size * 0.62, a)
    elif kind == 'badge':
        _, quad, k, a = ov
        size = int(round(24 * clamp(k, 0.7, 1.5)))
        b = A.count_badge(3, 48).resize((size, size), Image.LANCZOS)
        sc = 0.6 + 0.4 * a
        x0, y0 = quad[0]
        paste_scaled(canvas, b, x0 + 17 * k, y0 + 17 * k, sc, min(1, a * 1.5))
    elif kind == 'hover':
        _, name, app, quad, h = ov
        lay = pill_layout(quad)
        sc = 0.82 + 0.18 * ease_out_cubic(h)
        tp = A.title_pill(app)
        tx, ty = lay['title']
        paste_scaled(canvas, tp, tx, ty + (1 - h) * 6, 1.0, h)
        btns = ['close', 'plus'] + (['split'] if name == 'C1' and t < T['split'] + 0.05 else [])
        for i, b in enumerate(btns):
            bx, by = lay[b]
            near = cur is not None and math.hypot(cur[0] - bx, cur[1] - by) < 15
            spr = A.action_button(b, 26)
            hs = 1.14 if near else 1.0
            pressed = any(0 <= t - tc < 0.12 for tc in CLICKS) and near
            if pressed:
                hs = 0.92
            if near:
                g = A.make_glow(64, (255, 190, 80) if b == 'split' else (255, 255, 255), 120)
                paste_scaled(canvas, g, bx, by, 1.0, h)
            hb = clamp(h * 1.6 - i * 0.18)
            paste_scaled(canvas, spr, bx, by, sc * hs, hb)


def draw_handle_hud(canvas, t, c):
    a = ease_out_cubic(seg(t, T['handle_in'], T['handle_in'] + 0.25)) * (1 - ease_in_out_cubic(seg(t, 23.75, 24.05)))
    if a <= 0.003:
        return
    s = strip_scale(t)
    hx = handle_x(s)
    grab = seg(t, T['drag_start'], T['drag_start'] + 0.12) * (1 - seg(t, T['drag_end'], T['drag_end'] + 0.2))
    if grab > 0:
        paste_scaled(canvas, c.glow_handle, hx, STRIP_CY, 1.0 + 0.2 * grab, a * grab)
    hh = int(96 + 16 * grab)
    pill = A.glass_pill_sprite(8, hh, 4, fill=(255, 255, 255, int(170 + 70 * grab)), border=(255, 255, 255, 255))
    paste_op(canvas, pill, hx - 4, STRIP_CY - hh / 2, a)
    # HUD
    ah = ease_out_cubic(seg(t, 20.4, 20.68)) * (1 - ease_in_out_cubic(seg(t, 23.68, 23.95)))
    if ah <= 0.003:
        return
    pct = int(round(s * 100))
    bw, bhh = 190, 96
    x0 = hx + 34
    y0 = STRIP_CY - bhh / 2 - 6 * (1 - ah)
    glass_panel(canvas, x0, y0, bw, bhh, 18, tint=(14, 16, 28), tint_a=0.58, op=ah, border=70)
    ts, pad, asc = A.text_sprite(f'{pct}%', 'ui_sb', 38)
    paste_op(canvas, ts, x0 + 20 - pad, y0 + 48 - pad - asc, ah)
    lab, lp, la = A.text_sprite(f'{int(round(CARD_W0 * s))} px', 'ui', 15, (190, 198, 222))
    paste_op(canvas, lab, x0 + bw - 20 - lab.width + lp, y0 + 44 - lp - la, ah)
    # bar
    frac = clamp((CARD_W0 * s - 110) / 170)
    d = ImageDraw.Draw(canvas, 'RGBA')
    bx0, by0 = x0 + 20, y0 + 66
    d.rounded_rectangle([bx0, by0, bx0 + 150, by0 + 6], radius=3, fill=(255, 255, 255, int(45 * ah)))
    d.rounded_rectangle([bx0, by0, bx0 + max(6, 150 * frac), by0 + 6], radius=3, fill=(100, 180, 255, int(255 * ah)))
    cap, cp, ca = A.text_sprite('110', 'ui', 11, (150, 158, 186))
    paste_op(canvas, cap, bx0 - cp, by0 + 22 - cp - ca, ah)
    cap2, cp2, ca2 = A.text_sprite('280 px', 'ui', 11, (150, 158, 186))
    paste_op(canvas, cap2, bx0 + 150 - cap2.width + cp2, by0 + 22 - cp2 - ca2, ah)


def draw_taskbar(canvas, t, c, poses):
    y0 = H - TASKBAR_H
    region = canvas.crop((0, y0, W, H))
    small = region.resize((W // 8, TASKBAR_H // 8 + 1), Image.BILINEAR).filter(ImageFilter.GaussianBlur(1.5))
    blur = small.resize((W, TASKBAR_H), Image.BICUBIC)
    glass = Image.blend(blur, Image.new('RGB', (W, TASKBAR_H), (16, 18, 30)), 0.62)
    canvas.paste(glass, (0, y0))
    canvas.paste(c.taskbar, (0, y0), c.taskbar)
    d = ImageDraw.Draw(canvas, 'RGBA')
    staged = set()
    for p in poses:
        if p.get('moving', 0) < 0.05 and p['w'] > 500:
            staged.add(A.APP_ICON[ENTITIES[p['name']]['app']])
    for app, x in c.taskbar_pos.items():
        if app in staged:
            d.rounded_rectangle([x - 9, H - 5, x + 9, H - 2], radius=1.5, fill=(100, 190, 255, 255))
        else:
            d.rounded_rectangle([x - 3, H - 5, x + 3, H - 2], radius=1.5, fill=(200, 205, 220, 200))


def draw_captions(canvas, t):
    for (t0, t1, step, title, sub) in CAPTIONS:
        if t < t0 - 0.01 or t > t1 + 0.25:
            continue
        lines = [(step, 'cn_bold', 17, (130, 180, 255), 868, 0.0, 3.0),
                 (title, 'cn_bold', 40, (255, 255, 255), 922, 0.06, 0.0),
                 (sub, 'cn', 20, (206, 212, 232), 962, 0.12, 0.0)]
        out = ease_in_out_cubic(seg(t, t1, t1 + 0.2))
        for txt, key, size, col, base, dl, tr in lines:
            u = seg(t, t0 + dl, t0 + dl + 0.55)
            a = ease_out_cubic(u) * (1 - out)
            if a <= 0.003:
                continue
            dy = 18 * (1 - ease_out_quint(u)) - 10 * out
            spr, pad, asc = A.text_sprite(txt, key, size, col, shadow=6, tracking=tr)
            paste_op(canvas, spr, CAPTION_X - spr.width / 2, base - pad - asc + dy, a)


def draw_cursor(canvas, t, c):
    x, y, op, kind = TL.cursor_state(t)
    if op <= 0.003:
        return None
    # click ripples
    for tc in CLICKS + [T['drag_start']]:
        u = (t - tc) / 0.5
        if 0 <= u < 1:
            r = 6 + 30 * ease_out_cubic(u)
            a = int(170 * (1 - u) ** 1.5 * op)
            ss = 3
            sz = int(2 * r + 8)
            m = Image.new('L', (sz * ss, sz * ss), 0)
            ImageDraw.Draw(m).ellipse([4 * ss, 4 * ss, (sz - 4) * ss, (sz - 4) * ss], outline=a, width=int(2.2 * ss))
            m = m.resize((sz, sz), Image.LANCZOS)
            canvas.paste((255, 255, 255), (int(x - sz / 2), int(y - sz / 2), int(x - sz / 2) + sz, int(y - sz / 2) + sz), m)
    pressed = any(0 <= t - tc < 0.13 for tc in CLICKS)
    if kind == 'arrow':
        spr, hot = c.cursor_small if pressed else c.cursor['arrow']
    else:
        spr, hot = c.cursor['resize']
    paste_op(canvas, spr, x - hot[0], y - hot[1], op)
    for t0, t1, label in KEYCAPS:
        if t0 <= t <= t1:
            a = ease_out_cubic(seg(t, t0, t0 + 0.18)) * (1 - ease_in_out_cubic(seg(t, t1 - 0.2, t1)))
            sc = 0.85 + 0.15 * spring(seg(t, t0, t0 + 0.45), 0.6)
            kc = A.keycap(label)
            paste_scaled(canvas, kc, x + 30 + kc.width / 2, y + 44, sc, a)
    return (x, y)


def draw_min_button_hover(canvas, t, poses):
    if not (11.62 <= t <= 12.1):
        return
    for p in poses:
        if p['name'] == 'B' and abs(p['w'] - WIN_W) < 0.1 and abs(p['rot']) < 0.01:
            a = ease_out_cubic(seg(t, 11.62, 11.75)) * (1 - seg(t, 12.04, 12.1))
            pressed = 12.0 <= t <= 12.1
            x0 = p['cx'] + WIN_W / 2 - 138
            y0 = p['cy'] - WIN_H / 2
            d = ImageDraw.Draw(canvas, 'RGBA')
            d.rectangle([x0, y0, x0 + 46, y0 + 44], fill=(0, 0, 0, int((36 if pressed else 22) * a)))


def render_desktop(t, c, with_cursor=True):
    ox = int(round(40 + 34 * math.sin(t * 0.13)))
    oy = int(round(25 + 20 * math.sin(t * 0.09 + 1.0)))
    canvas = c.wall.crop((ox, oy, ox + W, oy + H))
    ph = t * 0.45
    k = 0.30
    canvas = add_light(canvas, c.bd, k * (0.5 + 0.5 * math.sin(ph)), k * (0.5 - 0.5 * math.sin(ph)))
    poses = TL.all_poses(t)
    cur_xy = TL.cursor_state(t)[:2]
    overlays = []
    for p in sorted(poses, key=lambda q: q['z']):
        draw_entity(canvas, p, t, c, overlays)
    draw_min_button_hover(canvas, t, poses)
    for ov in overlays:
        draw_overlay(canvas, ov, t, cur_xy)
    draw_handle_hud(canvas, t, c)
    canvas.paste(c.scrim, (0, H - TASKBAR_H - 300), c.scrim)
    draw_taskbar(canvas, t, c, poses)
    draw_captions(canvas, t)
    if with_cursor:
        draw_cursor(canvas, t, c)
    return canvas


# ----------------------------------------------------------------------------
# Hero & finale
# ----------------------------------------------------------------------------

def draw_particles(canvas, t, c, intensity):
    if intensity <= 0.01:
        return
    bl = c.bh[0]
    for (x0, y0, sz, sp, ph) in c.particles:
        x = (x0 + 24 * math.sin(t * 0.35 + ph)) % W
        y = (y0 - sp * t) % H
        lum = bl[int(y) % H, int(x) % W, 0] / 255.0
        a = intensity * (0.25 + 1.6 * lum) * (0.6 + 0.4 * math.sin(t * 1.3 + ph * 3))
        if a <= 0.02:
            continue
        r = int(clamp(round(sz), 2, 9))
        m = c.dots[r]
        if a < 0.999:
            m = m.point(lambda v: int(v * min(1.0, a)))
        canvas.paste((235, 240, 255), (int(x - r * 2), int(y - r * 2), int(x - r * 2) + m.width, int(y - r * 2) + m.height), m)


def draw_title(canvas, t, L, cx, baseline, t0, stagger=0.05, rise=46, track=7.0, blur_max=10):
    n = len(L['letters'])
    x_start = cx - L['total'] / 2
    pad, asc = L['pad'], L['asc']
    settled = True
    for i, (spr, x) in enumerate(L['letters']):
        u = seg(t, t0 + i * stagger, t0 + i * stagger + 0.85)
        if u <= 0:
            settled = False
            continue
        if u < 1:
            settled = False
        op = ease_out_cubic(clamp(u * 2.2))
        dy = (1 - spring(u, 0.72)) * rise
        dx = (i - (n - 1) / 2) * track * (1 - ease_out_quint(u))
        br = blur_max * (1 - ease_out_cubic(clamp(u * 1.7)))
        s = spr.filter(ImageFilter.GaussianBlur(br)) if br > 0.35 else spr
        paste_op(canvas, s, x_start + x - pad + dx, baseline - asc - pad + dy, op)
    return settled


def draw_shine(canvas, L, cx, baseline, u, strength=0.8):
    if u <= 0 or u >= 1:
        return
    full = L['full']
    w, h = full.size
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    c = -250 + (w + 500) * ease_in_out_cubic(u)
    band = np.exp(-((xs + 0.45 * ys - c) / (L['size'] * 0.42)) ** 2) * strength
    m = (np.asarray(full).astype(np.float32) * band).clip(0, 255).astype(np.uint8)
    x0 = int(round(cx - L['total'] / 2 - L['pad']))
    y0 = int(round(baseline - L['asc'] - L['pad']))
    canvas.paste((255, 255, 255), (x0, y0, x0 + w, y0 + h), Image.fromarray(m, 'L'))


def zoom(img, z):
    if abs(z - 1) < 1e-4:
        return img
    cw, ch = W / z, H / z
    x0, y0 = (W - cw) / 2, (H - ch) / 2
    return img.resize((W, H), Image.BICUBIC, box=(x0, y0, x0 + cw, y0 + ch))


def render_hero(t, c):
    canvas = c.hero_bg.copy()
    k = ease_out_cubic(seg(t, 0.0, 1.6)) * 0.8
    ph = t * 0.6
    canvas = add_light(canvas, c.bh, k * (0.55 + 0.45 * math.sin(ph)), k * (0.55 - 0.45 * math.sin(ph)))
    draw_particles(canvas, t, c, k * 0.8)
    # icon
    u = seg(t, T['hero_icon'], T['hero_icon'] + 1.1)
    if u > 0:
        sp = spring(u, 0.58)
        op = ease_out_cubic(seg(t, T['hero_icon'], T['hero_icon'] + 0.3))
        icx, icy = 960, 318 + (1 - sp) * 40
        pulse = 0.85 + 0.15 * math.sin(t * 1.6)
        paste_scaled(canvas, c.glow_violet, icx - 60, icy + 10, 1.0, op * 0.75 * pulse)
        paste_scaled(canvas, c.glow_cyan, icx + 90, icy + 20, 1.0, op * 0.6 * pulse)
        size = 190 * lerp(0.5, 1.0, sp)
        ic = c.hero_icon.resize((max(2, int(size)), max(2, int(size))), Image.LANCZOS)
        br = 8 * (1 - ease_out_cubic(clamp(u * 2.5)))
        if br > 0.4:
            ic = ic.filter(ImageFilter.GaussianBlur(br))
        # soft shadow
        sh = Image.new('L', (int(size * 1.3), int(size * 0.4)), 0)
        ImageDraw.Draw(sh).ellipse([size * 0.15, size * 0.08, size * 1.15, size * 0.32], fill=int(140 * op))
        sh = sh.filter(ImageFilter.GaussianBlur(size * 0.07))
        canvas.paste((0, 0, 0), (int(icx - sh.width / 2), int(icy + size * 0.42), int(icx - sh.width / 2) + sh.width,
                                 int(icy + size * 0.42) + sh.height), sh)
        paste_op(canvas, ic, icx - ic.width / 2, icy - ic.height / 2, op)
    # title
    L = c.hero_letters
    draw_title(canvas, t, L, 960, 588, T['hero_title'])
    draw_shine(canvas, L, 960, 588, seg(t, T['hero_shine'], T['hero_shine'] + 0.95))
    # subtitle
    u = seg(t, T['hero_sub'], T['hero_sub'] + 0.7)
    if u > 0:
        spr, pad, asc = A.text_sprite('Windows 上的 macOS 台前调度', 'cn_light', 44, (208, 216, 240), tracking=2.0)
        paste_op(canvas, spr, 960 - spr.width / 2, 668 - pad - asc + 16 * (1 - ease_out_quint(u)), ease_out_cubic(u))
    # chips
    chips = c.chips_hero
    gap = 22
    tw = sum(ch.width for ch in chips) + gap * (len(chips) - 1)
    x = 960 - tw / 2
    for i, ch in enumerate(chips):
        t0 = T['hero_chip1'] if i == 0 else T['hero_chip2']
        u = seg(t, t0, t0 + 0.7)
        if u > 0:
            sc = lerp(0.86, 1.0, spring(u, 0.6))
            paste_scaled(canvas, ch, x + ch.width / 2, 764, sc, ease_out_cubic(clamp(u * 2)))
        x += ch.width + gap
    return canvas


def render_finale(t, c):
    b = ease_in_out_cubic(seg(t, T['outro'], T['outro'] + 0.9))
    base = render_desktop(t, c, with_cursor=True)
    small = base.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(0.4 + 5 * b))
    blurred = small.resize((W, H), Image.BICUBIC)
    img = Image.blend(base, blurred, min(1.0, b * 1.7))
    img = zoom(img, 1 + 0.04 * b)
    img = Image.blend(img, c.hero_bg, 0.66 * b)
    ph = t * 0.6
    img = add_light(img, c.bh, 0.75 * b * (0.55 + 0.45 * math.sin(ph)), 0.75 * b * (0.55 - 0.45 * math.sin(ph)))
    draw_particles(img, t, c, 0.6 * b)
    oy = 30
    # lockup icon
    u = seg(t, T['lockup'], T['lockup'] + 1.0)
    if u > 0:
        sp = spring(u, 0.6)
        op = ease_out_cubic(clamp(u * 3))
        icx, icy = 960, 236 + oy + (1 - sp) * 30
        paste_scaled(img, c.glow_violet, icx - 50, icy, 0.8, op * 0.7)
        paste_scaled(img, c.glow_cyan, icx + 70, icy + 10, 0.8, op * 0.5)
        size = int(136 * lerp(0.6, 1.0, sp))
        ic = c.hero_icon.resize((max(2, size), max(2, size)), Image.LANCZOS)
        paste_op(img, ic, icx - size / 2, icy - size / 2, op)
    L = c.lock_letters
    draw_title(img, t, L, 960, 404 + oy, T['lockup'] + 0.18, stagger=0.035, rise=30, track=10, blur_max=8)
    draw_shine(img, L, 960, 404 + oy, seg(t, T['lock_shine'], T['lock_shine'] + 1.0))
    u = seg(t, T['lockup'] + 0.5, T['lockup'] + 1.15)
    if u > 0:
        spr, pad, asc = A.text_sprite('Windows 上的 macOS 台前调度', 'cn_light', 32, (208, 216, 240), tracking=1.5)
        paste_op(img, spr, 960 - spr.width / 2, 470 + oy - pad - asc + 12 * (1 - ease_out_quint(u)), ease_out_cubic(u))
    # tiles
    tw, gap = 262, 18
    x0 = (W - (6 * tw + 5 * gap)) / 2
    for i, tile in enumerate(c.tiles):
        u = seg(t, T['tiles'] + i * 0.08, T['tiles'] + i * 0.08 + 0.85)
        if u <= 0:
            continue
        dy = (1 - spring(u, 0.72)) * 40
        tx = x0 + i * (tw + gap)
        ty = 552 + oy + dy
        a = ease_out_cubic(clamp(u * 2))
        glass_panel(img, tx, ty, tw, 176, 22, tint=(30, 34, 60), tint_a=0.35, op=a, border=0)
        paste_op(img, tile, tx, ty, a)
    # chips
    chips = c.chips_lock
    g2 = 18
    cw = sum(ch.width for ch in chips) + g2 * (len(chips) - 1)
    x = 960 - cw / 2
    for i, ch in enumerate(chips):
        u = seg(t, T['chips'] + i * 0.1, T['chips'] + i * 0.1 + 0.7)
        if u > 0:
            sc = lerp(0.88, 1.0, spring(u, 0.62))
            paste_scaled(img, ch, x + ch.width / 2, 818 + oy, sc, ease_out_cubic(clamp(u * 2)))
        x += ch.width + g2
    return img


def render_frame(fi):
    c = ctx()
    t = fi / FPS
    if t < T['to_desk']:
        img = render_hero(t, c)
    elif t < T['desk_full']:
        v = seg(t, T['to_desk'], T['desk_full'])
        a = ease_in_out_cubic(seg(t, T['to_desk'], T['to_desk'] + 0.45))
        b = ease_in_out_cubic(seg(t, T['to_desk'] + 0.28, T['desk_full']))
        img = c.black
        if a < 0.999:
            img = Image.blend(zoom(render_hero(t, c), 1 + 0.24 * ease_in_cubic(v)), c.black, a)
        if b > 0.001:
            img = Image.blend(img, zoom(render_desktop(t, c), 1.07 - 0.07 * ease_out_cubic(v)), b)
    elif t < T['outro']:
        img = render_desktop(t, c)
    else:
        img = render_finale(t, c)
    fo = seg(t, T['fade_out'], TL.DURATION - 0.02)
    if fo > 0:
        img = Image.blend(img, c.black, ease_in_out_cubic(fo))
    fi_ = 1 - seg(t, 0, 0.35)
    if fi_ > 0:
        img = Image.blend(img, c.black, fi_)
    return img
