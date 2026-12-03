"""MacStageBar Opus promo - procedural assets (wallpaper, light, icons, app windows, UI sprites)."""
import math
import random
import functools
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops

from timeline import W, H, WIN_W, WIN_H

FONT_PATHS = {
    'cn_bold': r'C:\Windows\Fonts\msyhbd.ttc',
    'cn': r'C:\Windows\Fonts\msyh.ttc',
    'cn_light': r'C:\Windows\Fonts\msyhl.ttc',
    'ui': r'C:\Windows\Fonts\segoeui.ttf',
    'ui_sb': r'C:\Windows\Fonts\seguisb.ttf',
    'ui_b': r'C:\Windows\Fonts\segoeuib.ttf',
    'ui_light': r'C:\Windows\Fonts\segoeuil.ttf',
    'ui_sl': r'C:\Windows\Fonts\segoeuisl.ttf',
    'mono': r'C:\Windows\Fonts\CascadiaMono.ttf',
}


@functools.lru_cache(maxsize=None)
def font(key, size):
    return ImageFont.truetype(FONT_PATHS[key], max(1, int(round(size))))


def rgb(hexs):
    hexs = hexs.lstrip('#')
    return tuple(int(hexs[i:i + 2], 16) for i in (0, 2, 4))


def lin_grad(w, h, c0, c1, angle=90.0, c_mid=None):
    a = math.radians(angle)
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    p = xs * math.cos(a) + ys * math.sin(a)
    p = (p - p.min()) / max(1e-6, float(p.max() - p.min()))
    c0 = np.array(c0, np.float32)
    c1 = np.array(c1, np.float32)
    if c_mid is None:
        arr = c0 + (c1 - c0) * p[..., None]
    else:
        cm = np.array(c_mid, np.float32)
        q = p[..., None]
        arr = np.where(q < 0.5, c0 + (cm - c0) * (q * 2), cm + (c1 - cm) * (q * 2 - 1))
    return Image.fromarray(arr.clip(0, 255).astype(np.uint8), 'RGB')


@functools.lru_cache(maxsize=None)
def squircle_mask(size, n=5.0, ss=4):
    S = size * ss
    c = (S - 1) / 2
    ys, xs = np.mgrid[0:S, 0:S].astype(np.float32)
    u = np.abs((xs - c) / (S / 2))
    v = np.abs((ys - c) / (S / 2))
    m = (u ** n + v ** n) <= 1.0
    return Image.fromarray((m * 255).astype(np.uint8), 'L').resize((size, size), Image.LANCZOS)


@functools.lru_cache(maxsize=256)
def rr_mask(w, h, r, ss=4):
    im = Image.new('L', (w * ss, h * ss), 0)
    ImageDraw.Draw(im).rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=max(0, r * ss), fill=255)
    return im.resize((w, h), Image.LANCZOS)


def poly_line(d, pts, width, fill):
    d.line(pts, fill=fill, width=int(round(width)), joint='curve')
    r = width / 2
    for x, y in (pts[0], pts[-1]):
        d.ellipse([x - r, y - r, x + r, y + r], fill=fill)


# ----------------------------------------------------------------------------
# App icons (vector, supersampled)
# ----------------------------------------------------------------------------
ICON_GRAD = {
    'code': ('#5b9bff', '#1f3fbf', 125),
    'browser': ('#3ee0f0', '#0a72d8', 120),
    'term': ('#454b5c', '#121419', 115),
    'music': ('#ff7a8f', '#cf1f6b', 120),
    'photos': ('#ffffff', '#e9ecf4', 100),
    'stage': ('#8a63ff', '#18c8f2', 130),
}


@functools.lru_cache(maxsize=None)
def make_icon(kind, size):
    ss = 4
    S = size * ss
    c0, c1, ang = ICON_GRAD[kind]
    base = lin_grad(S, S, rgb(c0), rgb(c1), ang).convert('RGBA')
    d = ImageDraw.Draw(base, 'RGBA')
    U = lambda x, y: (x * S, y * S)
    white = (255, 255, 255, 255)
    if kind == 'code':
        lw = 0.075 * S
        poly_line(d, [U(0.37, 0.32), U(0.21, 0.5), U(0.37, 0.68)], lw, white)
        poly_line(d, [U(0.63, 0.32), U(0.79, 0.5), U(0.63, 0.68)], lw, white)
        poly_line(d, [U(0.555, 0.27), U(0.445, 0.73)], lw * 0.85, (255, 255, 255, 215))
    elif kind == 'browser':
        lw = 0.045 * S
        cx, cy, r = 0.5 * S, 0.5 * S, 0.29 * S
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=white, width=int(lw))
        d.ellipse([cx - r * 0.42, cy - r, cx + r * 0.42, cy + r], outline=white, width=int(lw * 0.85))
        d.line([cx - r, cy, cx + r, cy], fill=white, width=int(lw * 0.85))
        for dy in (-0.5, 0.5):
            yy = cy + dy * r
            hw = math.sqrt(max(0, r * r - (dy * r) ** 2)) * 0.97
            d.line([cx - hw, yy, cx + hw, yy], fill=(255, 255, 255, 220), width=int(lw * 0.7))
    elif kind == 'term':
        lw = 0.075 * S
        poly_line(d, [U(0.26, 0.33), U(0.43, 0.5), U(0.26, 0.67)], lw, (120, 255, 178, 255))
        poly_line(d, [U(0.5, 0.67), U(0.74, 0.67)], lw, white)
    elif kind == 'music':
        for (ex, ey) in ((0.36, 0.69), (0.66, 0.63)):
            d.ellipse([ (ex - 0.095) * S, (ey - 0.072) * S, (ex + 0.095) * S, (ey + 0.072) * S], fill=white)
        d.rectangle([0.415 * S, 0.30 * S, 0.455 * S, 0.69 * S], fill=white)
        d.rectangle([0.715 * S, 0.24 * S, 0.755 * S, 0.63 * S], fill=white)
        d.polygon([U(0.415, 0.30), U(0.755, 0.24), U(0.755, 0.34), U(0.415, 0.40)], fill=white)
    elif kind == 'photos':
        cols = ['#ff9f0a', '#ffd60a', '#30d158', '#64d2ff', '#0a84ff', '#bf5af2', '#ff375f', '#ff6b2c']
        for i, col in enumerate(cols):
            lay = Image.new('RGBA', (S, S), (0, 0, 0, 0))
            ld = ImageDraw.Draw(lay)
            r0 = rgb(col)
            ld.ellipse([0.42 * S, 0.14 * S, 0.58 * S, 0.5 * S], fill=r0 + (205,))
            lay = lay.rotate(-i * 45, resample=Image.BICUBIC, center=(S / 2, S / 2))
            base = Image.alpha_composite(base, lay)
        d = ImageDraw.Draw(base, 'RGBA')
    elif kind == 'stage':
        wa = (255, 255, 255, 175)
        for i, yy in enumerate((0.25, 0.43, 0.61)):
            h0 = 0.14
            d.polygon([U(0.17, yy), U(0.33, yy + 0.015), U(0.33, yy + h0 - 0.015), U(0.17, yy + h0)], fill=wa)
        d.rounded_rectangle([0.41 * S, 0.24 * S, 0.83 * S, 0.76 * S], radius=0.06 * S, fill=(255, 255, 255, 245))
        d.rounded_rectangle([0.41 * S, 0.24 * S, 0.83 * S, 0.33 * S], radius=0.06 * S, fill=(255, 255, 255, 255))
        d.rectangle([0.41 * S, 0.30 * S, 0.83 * S, 0.33 * S], fill=(220, 228, 255, 255))
    # gloss
    gl = Image.new('L', (S, S), 0)
    ImageDraw.Draw(gl).ellipse([-0.3 * S, -0.9 * S, 1.3 * S, 0.5 * S], fill=40)
    gl = gl.filter(ImageFilter.GaussianBlur(S * 0.04))
    white_l = Image.new('RGBA', (S, S), (255, 255, 255, 0))
    white_l.putalpha(gl)
    base = Image.alpha_composite(base, white_l)
    im = base.resize((size, size), Image.LANCZOS)
    m = squircle_mask(size)
    a = ImageChops.multiply(im.getchannel('A'), m)
    im.putalpha(a)
    return im


# ----------------------------------------------------------------------------
# 2x drawing helper (draw at S scale then downsample for AA)
# ----------------------------------------------------------------------------
class G:
    def __init__(self, w, h, bg, S=2):
        self.S = S
        self.w, self.h = w, h
        self.im = Image.new('RGB', (w * S, h * S), bg)
        self.d = ImageDraw.Draw(self.im, 'RGBA')

    def _b(self, x0, y0, x1, y1):
        S = self.S
        return [x0 * S, y0 * S, x1 * S - 1, y1 * S - 1]

    def rr(self, x0, y0, x1, y1, r, fill=None, outline=None, width=1):
        self.d.rounded_rectangle(self._b(x0, y0, x1, y1), radius=r * self.S, fill=fill, outline=outline,
                                 width=int(round(width * self.S)) if outline else 0)

    def rect(self, x0, y0, x1, y1, fill):
        self.d.rectangle(self._b(x0, y0, x1, y1), fill=fill)

    def ellipse(self, x0, y0, x1, y1, fill=None, outline=None, width=1):
        self.d.ellipse(self._b(x0, y0, x1, y1), fill=fill, outline=outline,
                       width=int(round(width * self.S)) if outline else 0)

    def text(self, x, y, s, key, size, fill, anchor='ls'):
        self.d.text((x * self.S, y * self.S), s, font=font(key, size * self.S), fill=fill, anchor=anchor)

    def tlen(self, s, key, size):
        return font(key, size * self.S).getlength(s) / self.S

    def mixed(self, x, y, s, size, fill, latin='mono', cjk='cn'):
        """Baseline text mixing a latin font with a CJK font."""
        runs = []
        for ch in s:
            k = cjk if ord(ch) > 0x2E7F else latin
            if runs and runs[-1][0] == k:
                runs[-1][1] += ch
            else:
                runs.append([k, ch])
        for k, txt in runs:
            sz = size * (0.95 if k == cjk else 1.0)
            self.text(x, y, txt, k, sz, fill, 'ls')
            x += self.tlen(txt, k, sz)
        return x

    def line(self, pts, fill, width):
        S = self.S
        self.d.line([(x * S, y * S) for x, y in pts], fill=fill, width=max(1, int(round(width * S))), joint='curve')

    def cap_line(self, pts, fill, width):
        S = self.S
        poly_line(self.d, [(x * S, y * S) for x, y in pts], width * S, fill)

    def paste(self, img, x, y):
        self.im.paste(img, (int(round(x * self.S)), int(round(y * self.S))), img if img.mode == 'RGBA' else None)

    def icon(self, kind, x, y, size):
        self.paste(make_icon(kind, int(size * self.S)), x, y)

    def grad_rr(self, x0, y0, x1, y1, r, c0, c1, angle=90):
        S = self.S
        w, h = int((x1 - x0) * S), int((y1 - y0) * S)
        g = lin_grad(w, h, c0, c1, angle)
        self.im.paste(g, (int(x0 * S), int(y0 * S)), rr_mask(w, h, int(r * S), ss=1))

    def result(self):
        return self.im.resize((self.w, self.h), Image.LANCZOS)


def win_controls(g, W_, title_h, color, close_hover=False):
    cy = title_h / 2
    x = W_ - 115
    g.line([(x - 5.5, cy), (x + 5.5, cy)], color, 1.1)
    x = W_ - 69
    g.rr(x - 5, cy - 5, x + 5, cy + 5, 1.5, outline=color, width=1.1)
    x = W_ - 23
    g.line([(x - 5, cy - 5), (x + 5, cy + 5)], color, 1.1)
    g.line([(x - 5, cy + 5), (x + 5, cy - 5)], color, 1.1)


def title_bar(g, title, icon_kind, bg, fg, h=44):
    g.rect(0, 0, g.w, h, bg)
    g.icon(icon_kind, 14, (h - 18) / 2, 18)
    x = 42
    g.mixed(x, h / 2 + 5, title, 13, fg, latin='ui', cjk='cn')
    win_controls(g, g.w, h, fg)


# ----------------------------------------------------------------------------
# App window contents (1120 x 700)
# ----------------------------------------------------------------------------
CODE_LINES = [
    '#include "stage.h"',
    '#include "raster3d.h"',
    '',
    '// 双向 3D 交错飞行：卡片飞上舞台，旧窗口飞回调度栏',
    'static void stage_fly(Card *in, Card *out, float t)',
    '{',
    '    float e = spring_ease(t, 0.84f);',
    '    Rect  a = in->slot_rect, b = g_stage.rect;',
    '',
    '    in->pos   = arc_lerp(a, b, e, +48.0f);',
    '    in->tilt  = lerpf(STRIP_TILT, 0.0f, e);',
    '    out->pos  = arc_lerp(b, out->slot_rect, e, -36.0f);',
    '    out->tilt = lerpf(0.0f, STRIP_TILT, e);',
    '',
    '    raster3d_quad(&g_ctx, out->thumb, out->pos, out->tilt);',
    '    raster3d_quad(&g_ctx, in->thumb,  in->pos,  in->tilt);',
    '}',
    '',
    '// 最小化：窗口缩小并 3D 倾斜飞入调度栏首位',
    'static void stage_minimize(Card *c)',
    '{',
    '    strip_insert(&g_strip, c, 0);      // 原有卡片下移',
    '    anim_start(&c->anim, ANIM_TO_STRIP, 0.42f);',
    '}',
]

import re
_TOK = re.compile(r'//.*|"[^"]*"|#\w+|\d+\.\d+f?|\d+|[A-Za-z_]\w*|\s+|.')
KW = {'static', 'void', 'float', 'return', 'const', 'if', 'for', 'int', 'struct'}
TYPES = {'Card', 'Rect'}


def code_color(tok, nxt):
    if tok.startswith('//'):
        return (118, 128, 158)
    if tok.startswith('"'):
        return (166, 227, 161)
    if tok.startswith('#'):
        return (243, 139, 168)
    if tok in KW:
        return (203, 166, 247)
    if tok in TYPES or tok.isupper() and len(tok) > 2:
        return (249, 226, 175)
    if re.match(r'\d', tok):
        return (250, 179, 135)
    if re.match(r'[A-Za-z_]', tok):
        return (137, 180, 250) if nxt == '(' else (205, 214, 244)
    return (148, 156, 187)


def make_code_window():
    g = G(WIN_W, WIN_H, (30, 30, 46))
    title_bar(g, 'stage_anim.c — MacStageBar', 'code', (24, 24, 37), (205, 214, 244))
    # activity bar
    g.rect(0, 44, 48, WIN_H - 26, (24, 24, 37))
    for i in range(4):
        y = 64 + i * 46
        col = (205, 214, 244, 230) if i == 0 else (120, 126, 156, 200)
        g.rr(14, y, 34, y + 20, 4, outline=col, width=1.6)
    g.rect(0, 62, 2.5, 88, (137, 180, 250))
    # sidebar
    g.rect(48, 44, 270, WIN_H - 26, (27, 27, 41))
    g.text(66, 72, 'EXPLORER', 'ui_sb', 11, (150, 156, 186))
    tree = [('v  MACSTAGEBAR', 0, False), ('v  src', 1, False), ('main.c', 2, False), ('stage.c', 2, False),
            ('stage_anim.c', 2, True), ('raster3d.c', 2, False), ('dwm_layer.c', 2, False), ('hotkeys.c', 2, False),
            ('>  res', 1, False), ('build.ps1', 1, False), ('README.md', 1, False)]
    y = 100
    for name, lvl, sel in tree:
        if sel:
            g.rect(48, y - 16, 270, y + 6, (49, 50, 74))
        x = 62 + lvl * 14
        if name.endswith('.c'):
            g.rr(x, y - 11, x + 12, y + 1, 2, fill=(108, 160, 250, 255))
            g.text(x + 6, y - 5, 'C', 'ui_b', 8, (20, 24, 40), 'mm')
            x += 18
        elif name.endswith('.md') or name.endswith('.ps1'):
            g.rr(x, y - 11, x + 12, y + 1, 2, fill=(160, 170, 200, 255))
            x += 18
        g.text(x, y, name, 'ui', 13, (225, 230, 250) if sel else (180, 186, 212))
        y += 26
    # tabs
    g.rect(270, 44, WIN_W, 80, (24, 24, 37))
    g.rect(270, 44, 420, 80, (30, 30, 46))
    g.rect(270, 44, 420, 46, (137, 180, 250))
    g.text(290, 67, 'stage_anim.c', 'ui', 13, (225, 230, 250))
    g.text(400, 66, '×', 'ui', 14, (150, 156, 186), 'mm')
    g.text(440, 67, 'raster3d.c', 'ui', 13, (130, 136, 166))
    # editor
    y = 108
    for i, ln in enumerate(CODE_LINES):
        g.text(318, y, str(i + 1), 'mono', 12.5, (88, 92, 118), 'rs')
        if i == 9:
            g.rect(270, y - 16, WIN_W - 70, y + 6, (42, 43, 64))
        x = 338.0
        toks = _TOK.findall(ln)
        for j, tk in enumerate(toks):
            nxt = toks[j + 1] if j + 1 < len(toks) else ''
            col = code_color(tk, nxt)
            x = g.mixed(x, y, tk, 13.5, col, latin='mono', cjk='cn')
        y += 22.5
    # cursor caret
    g.rect(610, 108 + 9 * 22.5 - 15, 612, 108 + 9 * 22.5 + 4, (245, 224, 220))
    # minimap
    g.rect(WIN_W - 70, 80, WIN_W, WIN_H - 26, (27, 27, 41))
    rnd = random.Random(3)
    for i in range(60):
        ww = rnd.randint(8, 46)
        col = rnd.choice([(137, 180, 250, 120), (203, 166, 247, 110), (166, 227, 161, 100), (148, 156, 187, 90)])
        g.rect(WIN_W - 62, 88 + i * 9, WIN_W - 62 + ww, 88 + i * 9 + 4, col)
    g.rect(WIN_W - 70, 88, WIN_W, 200, (255, 255, 255, 14))
    # status
    g.rect(0, WIN_H - 26, WIN_W, WIN_H, (124, 92, 255))
    g.text(14, WIN_H - 8, 'main', 'ui_sb', 12, (255, 255, 255))
    g.text(80, WIN_H - 8, '0 errors · 0 warnings', 'ui', 12, (235, 230, 255))
    g.text(WIN_W - 14, WIN_H - 8, 'C11  ·  UTF-8  ·  Ln 10, Col 42  ·  frame 0.78 ms', 'ui', 12, (255, 255, 255), 'rs')
    return g.result()


def make_browser_window():
    g = G(WIN_W, WIN_H, (255, 255, 255))
    # tab strip
    g.rect(0, 0, WIN_W, 44, (225, 229, 238))
    g.rr(10, 8, 300, 50, 9, fill=(255, 255, 255))
    g.icon('stage', 22, 17, 16)
    g.mixed(46, 31, 'MacStageBar — 台前调度', 13, (40, 44, 58), latin='ui', cjk='cn')
    g.text(280, 26, '×', 'ui', 14, (110, 116, 130), 'mm')
    g.text(318, 27, '+', 'ui', 20, (100, 106, 120), 'mm')
    win_controls(g, WIN_W, 44, (50, 54, 66))
    # toolbar
    g.rect(0, 44, WIN_W, 88, (255, 255, 255))
    col = (90, 96, 112)
    g.cap_line([(30, 66), (22, 66)], col, 1.6)
    g.cap_line([(26, 61), (21, 66), (26, 71)], col, 1.6)
    g.cap_line([(56, 61), (61, 66), (56, 71)], (180, 184, 194), 1.6)
    g.ellipse(80, 59, 94, 73, outline=col, width=1.6)
    g.rr(112, 52, WIN_W - 70, 80, 14, fill=(240, 242, 247))
    g.rr(128, 61, 136, 70, 2, fill=(110, 116, 130))
    g.ellipse(129, 56, 135, 64, outline=(110, 116, 130), width=1.4)
    g.text(146, 71, 'github.com/', 'ui', 14, (120, 126, 140))
    g.text(146 + g.tlen('github.com/', 'ui', 14), 71, 'macstagebar/macstagebar', 'ui', 14, (30, 34, 46))
    for i in range(3):
        g.ellipse(WIN_W - 46 + i * 0, 60 + i * 6, WIN_W - 42 + i * 0, 64 + i * 6, fill=col)
    g.rect(0, 88, WIN_W, 89, (226, 229, 236))
    # hero band
    g.grad_rr(0, 89, WIN_W, 380, 0, (88, 70, 255), (20, 190, 240), 20)
    g.text(70, 178, 'MacStageBar', 'ui_sb', 50, (255, 255, 255))
    g.text(72, 222, 'Windows 上的 macOS 台前调度', 'cn', 21, (235, 240, 255))
    g.text(72, 254, '164 KB 原生 C11 · 零依赖 · < 1ms 单帧渲染', 'cn', 14.5, (220, 230, 255))
    g.rr(72, 282, 214, 324, 21, fill=(255, 255, 255))
    g.text(143, 309, '下载 v2.0', 'cn_bold', 15, (70, 60, 220), 'ms')
    g.rr(228, 282, 368, 324, 21, outline=(255, 255, 255, 220), width=1.5)
    g.text(298, 309, '查看源码', 'cn_bold', 15, (255, 255, 255), 'ms')
    # mini desktop illustration
    mx, my = 640, 120
    g.rr(mx, my, mx + 420, my + 236, 14, fill=(20, 22, 48, 120))
    for i in range(3):
        yy = my + 34 + i * 62
        g.d.polygon([(mx * 2 + 24 * 2, yy * 2), (mx * 2 + 104 * 2, (yy + 5) * 2), (mx * 2 + 104 * 2, (yy + 40) * 2), (mx * 2 + 24 * 2, (yy + 46) * 2)],
                    fill=(255, 255, 255, 150))
    g.rr(mx + 136, my + 30, mx + 396, my + 206, 9, fill=(255, 255, 255, 235))
    g.rr(mx + 136, my + 30, mx + 396, my + 50, 9, fill=(235, 238, 250))
    for i in range(4):
        g.rr(mx + 152, my + 66 + i * 30, mx + 152 + [210, 160, 190, 120][i], my + 80 + i * 30, 5, fill=(200, 206, 230))
    # feature cards
    feats = [('3D 交错飞行', '卡片沿弧线飞上舞台', (124, 92, 255)), ('合并 / 拆分', 'Shift / Alt + 点击', (20, 170, 230)),
             ('164 KB 原生', 'C11 · Win32 · DWM', (255, 120, 90))]
    for i, (t1, t2, c) in enumerate(feats):
        x0 = 60 + i * 340
        g.rr(x0, 412, x0 + 310, 600, 14, fill=(248, 249, 252), outline=(228, 231, 240), width=1)
        g.rr(x0 + 22, 434, x0 + 62, 474, 10, fill=c + (255,))
        g.rr(x0 + 32, 444, x0 + 52, 464, 4, outline=(255, 255, 255), width=2)
        g.text(x0 + 22, 506, t1, 'cn_bold', 19, (28, 32, 44))
        g.text(x0 + 22, 534, t2, 'cn', 14, (110, 116, 132))
        g.rr(x0 + 22, 556, x0 + 262, 564, 4, fill=(230, 233, 241))
        g.rr(x0 + 22, 574, x0 + 200, 582, 4, fill=(230, 233, 241))
    g.rect(0, 630, WIN_W, WIN_H, (246, 247, 250))
    g.text(60, 672, '© 2026 MacStageBar  ·  MIT License', 'ui', 13, (140, 146, 160))
    return g.result()


TERM_CONTENT = {
    'term1': ('PowerShell — build', [
        ('PS E:\\macos侧边页面栏> ', (120, 200, 255), '.\\build.ps1', (240, 240, 245)),
        ('[cc]  ', (130, 140, 170), 'src\\main.c              -O2 -std=c11', (220, 224, 235)),
        ('[cc]  ', (130, 140, 170), 'src\\stage.c', (220, 224, 235)),
        ('[cc]  ', (130, 140, 170), 'src\\stage_anim.c', (220, 224, 235)),
        ('[cc]  ', (130, 140, 170), 'src\\raster3d.c          SSE2 perspective rasterizer', (220, 224, 235)),
        ('[cc]  ', (130, 140, 170), 'src\\dwm_layer.c', (220, 224, 235)),
        ('[rc]  ', (130, 140, 170), 'res\\app.rc', (220, 224, 235)),
        ('[ld]  ', (130, 140, 170), 'MacStageBar.exe', (220, 224, 235)),
        ('', None, '', None),
        ('OK  ', (110, 240, 160), 'Build succeeded in 1.42 s', (110, 240, 160)),
        ('    ', None, 'Output   MacStageBar.exe     164 KB', (250, 214, 120)),
        ('    ', None, 'Deps     user32 gdi32 gdiplus dwmapi   (no runtime)', (200, 204, 220)),
        ('', None, '', None),
        ('PS E:\\macos侧边页面栏> ', (120, 200, 255), '_', (240, 240, 245)),
    ]),
    'term2': ('PowerShell — bench', [
        ('PS> ', (120, 200, 255), '.\\MacStageBar.exe --bench 600', (240, 240, 245)),
        ('  ', None, 'frames         600', (220, 224, 235)),
        ('  ', None, 'raster3d       0.21 ms', (220, 224, 235)),
        ('  ', None, 'composite      0.34 ms', (220, 224, 235)),
        ('  ', None, 'dwm present    0.23 ms', (220, 224, 235)),
        ('  ', None, '----------------------------', (110, 116, 140)),
        ('  ', None, 'frame avg      0.78 ms    p99 0.97 ms', (110, 240, 160)),
        ('  ', None, 'memory         3.1 MB', (220, 224, 235)),
        ('  ', None, 'cpu idle       0.4 %', (220, 224, 235)),
        ('PS> ', (120, 200, 255), '_', (240, 240, 245)),
    ]),
    'term3': ('PowerShell — git', [
        ('PS> ', (120, 200, 255), 'git log --oneline -7', (240, 240, 245)),
        ('a3f9c1e  ', (250, 200, 100), 'feat: 双向 3D 交错飞行', (220, 224, 235)),
        ('7be20d4  ', (250, 200, 100), 'feat: Alt+点击 拆分合并页面', (220, 224, 235)),
        ('c41e8a9  ', (250, 200, 100), 'feat: 拖拽手柄实时缩放 + HUD', (220, 224, 235)),
        ('9d02b6f  ', (250, 200, 100), 'perf: SSE2 透视光栅器 < 1ms', (220, 224, 235)),
        ('e18f3a7  ', (250, 200, 100), 'feat: Shift+点击 多应用合并舞台', (220, 224, 235)),
        ('52ac0b1  ', (250, 200, 100), 'fix:  最小化拦截与首位插入', (220, 224, 235)),
        ('0f7d6c2  ', (250, 200, 100), 'init: Win32 + DWM 分层窗口', (220, 224, 235)),
        ('PS> ', (120, 200, 255), '_', (240, 240, 245)),
    ]),
}


def make_term_window(key):
    title, lines = TERM_CONTENT[key]
    g = G(WIN_W, WIN_H, (14, 15, 22))
    g.rect(0, 0, WIN_W, 44, (30, 31, 42))
    g.rr(10, 8, 270, 50, 8, fill=(14, 15, 22))
    g.icon('term', 22, 17, 16)
    g.mixed(46, 31, title, 13, (225, 228, 240), latin='ui', cjk='cn')
    g.text(252, 26, '×', 'ui', 14, (140, 146, 170), 'mm')
    win_controls(g, WIN_W, 44, (210, 214, 228))
    y = 92
    for pre, pc, body, bc in lines:
        x = 28
        if pre:
            x = g.mixed(x, y, pre, 15, pc or (220, 224, 235))
        if body:
            if body == '_':
                g.rect(x, y - 15, x + 9, y + 3, (240, 240, 245))
            else:
                g.mixed(x, y, body, 15, bc)
        y += 27
    # subtle glow
    return g.result()


def landscape(w, h, seed):
    rnd = random.Random(seed)
    pal = rnd.choice([
        ((255, 154, 98), (120, 70, 160), (40, 30, 70)),
        ((120, 200, 255), (40, 110, 200), (20, 40, 80)),
        ((255, 210, 140), (230, 110, 120), (60, 40, 90)),
        ((160, 240, 210), (40, 150, 160), (14, 50, 70)),
        ((250, 190, 220), (150, 110, 230), (40, 30, 90)),
    ])
    im = lin_grad(w, h, pal[0], pal[1], 90)
    d = ImageDraw.Draw(im, 'RGBA')
    sx, sy, sr = rnd.uniform(0.2, 0.8) * w, rnd.uniform(0.2, 0.45) * h, rnd.uniform(0.08, 0.14) * w
    d.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(255, 245, 225, 200))
    for layer in range(3):
        base_y = h * (0.55 + layer * 0.13)
        pts = [(0, h)]
        x = 0
        while x <= w:
            pts.append((x, base_y - rnd.uniform(0, h * 0.18)))
            x += rnd.uniform(w * 0.08, w * 0.2)
        pts.append((w, base_y))
        pts.append((w, h))
        c = tuple(int(lerp_c) for lerp_c in np.array(pal[2]) * (0.6 + 0.2 * layer) + np.array(pal[1]) * (0.3 - 0.1 * layer))
        d.polygon(pts, fill=c + (255,))
    return im


def make_photos_window():
    g = G(WIN_W, WIN_H, (22, 23, 28))
    title_bar(g, '照片', 'photos', (30, 31, 37), (230, 232, 240))
    g.text(32, 92, '照片', 'cn_bold', 26, (245, 246, 250))
    g.text(104, 90, '2026 年 11 月  ·  128 项', 'cn', 14, (150, 154, 168))
    for i, lab in enumerate(['全部', '收藏', '相册', '人物']):
        x = WIN_W - 330 + i * 76
        g.rr(x, 66, x + 66, 96, 15, fill=(70, 120, 255, 255) if i == 0 else (44, 46, 54, 255))
        g.text(x + 33, 86, lab, 'cn', 13, (255, 255, 255), 'ms')
    cols, rows = 4, 3
    tw, th, gap = 252, 176, 12
    x0, y0 = 32, 120
    S = g.S
    for r in range(rows):
        for c in range(cols):
            im = landscape(tw * S, th * S, r * 7 + c * 3 + 11)
            m = rr_mask(tw * S, th * S, 10 * S, ss=1)
            g.im.paste(im, (int((x0 + c * (tw + gap)) * S), int((y0 + r * (th + gap)) * S)), m)
    return g.result()


def make_music_window():
    g = G(WIN_W, WIN_H, (16, 12, 28))
    bg = lin_grad(WIN_W * 2, WIN_H * 2, (52, 20, 70), (12, 10, 26), 60)
    g.im.paste(bg, (0, 0))
    title_bar(g, '音乐', 'music', (30, 16, 42), (236, 228, 246))
    # album art
    S = g.S
    art = lin_grad(320 * S, 320 * S, (255, 96, 140), (90, 60, 230), 135).convert('RGBA')
    ad = ImageDraw.Draw(art, 'RGBA')
    for i, (cx, cy, r, a) in enumerate([(0.3, 0.35, 0.32, (255, 170, 110, 120)), (0.72, 0.62, 0.38, (60, 210, 255, 100)),
                                        (0.55, 0.28, 0.16, (255, 255, 255, 90))]):
        ad.ellipse([(cx - r) * 320 * S, (cy - r) * 320 * S, (cx + r) * 320 * S, (cy + r) * 320 * S], fill=a)
    art = art.filter(ImageFilter.GaussianBlur(6))
    ad = ImageDraw.Draw(art, 'RGBA')
    ad.text((24 * S, 290 * S), 'NEON DRIFT', font=font('ui_b', 26 * S), fill=(255, 255, 255, 230))
    g.im.paste(art, (40 * S, 76 * S), rr_mask(320 * S, 320 * S, 16 * S, ss=1))
    g.text(40, 440, 'Neon Drift', 'ui_sb', 30, (250, 246, 255))
    g.text(40, 470, 'Aurora Lane  ·  Midnight Stage', 'ui', 16, (190, 176, 214))
    g.rr(40, 500, 360, 505, 3, fill=(255, 255, 255, 50))
    g.rr(40, 500, 230, 505, 3, fill=(255, 120, 170, 255))
    g.ellipse(224, 496, 236, 508, fill=(255, 255, 255))
    g.text(40, 528, '2:14', 'ui', 12, (170, 160, 196))
    g.text(360, 528, '3:42', 'ui', 12, (170, 160, 196), 'rs')
    cx = 200
    g.ellipse(cx - 30, 548, cx + 30, 608, fill=(255, 255, 255))
    g.rect(cx - 9, 566, cx - 3, 590, (40, 20, 60))
    g.rect(cx + 3, 566, cx + 9, 590, (40, 20, 60))
    for dx, sgn in ((-80, -1), (80, 1)):
        x = cx + dx
        g.d.polygon([((x + sgn * 10) * S, 578 * S), ((x - sgn * 4) * S, 568 * S), ((x - sgn * 4) * S, 588 * S)], fill=(240, 236, 250))
        g.rect(x - sgn * 8 - 1.5, 568, x - sgn * 8 + 1.5, 588, (240, 236, 250))
    # playlist
    g.text(420, 100, '播放列表', 'cn_bold', 20, (250, 246, 255))
    tracks = [('Neon Drift', '3:42'), ('Glass Horizon', '4:05'), ('Stage Lights', '3:18'), ('Midnight Window', '4:31'),
              ('Soft Focus', '3:56'), ('Aurora', '5:02'), ('Afterglow', '3:27'), ('Center Stage', '4:12')]
    for i, (nm, du) in enumerate(tracks):
        y = 132 + i * 52
        if i == 0:
            g.rr(408, y, WIN_W - 30, y + 44, 10, fill=(255, 255, 255, 26))
        g.grad_rr(420, y + 6, 452, y + 38, 6, (255, 100, 150) if i % 2 == 0 else (110, 90, 250), (90, 70, 220), 135)
        g.text(468, y + 28, nm, 'ui_sb' if i == 0 else 'ui', 15, (255, 255, 255) if i == 0 else (210, 200, 228))
        g.text(WIN_W - 46, y + 28, du, 'ui', 13, (170, 160, 196), 'rs')
    # visualizer
    rnd = random.Random(9)
    for i in range(64):
        hgt = 6 + abs(math.sin(i * 0.37) * 34) + rnd.uniform(0, 14)
        x = 420 + i * 10.5
        g.rr(x, 676 - hgt, x + 6, 676, 3, fill=(255, 110 + i, 190, 200))
    return g.result()


APP_BUILDERS = {
    'code': make_code_window, 'browser': make_browser_window, 'music': make_music_window, 'photos': make_photos_window,
    'term1': lambda: make_term_window('term1'), 'term2': lambda: make_term_window('term2'),
    'term3': lambda: make_term_window('term3'),
}
APP_ICON = {'code': 'code', 'browser': 'browser', 'music': 'music', 'photos': 'photos', 'term1': 'term',
            'term2': 'term', 'term3': 'term'}
APP_NAME = {'code': 'Code', 'browser': '浏览器', 'music': '音乐', 'photos': '照片', 'term1': '终端',
            'term2': '终端', 'term3': '终端'}
DARK_APPS = {'code', 'music', 'photos', 'term1', 'term2', 'term3'}

# ----------------------------------------------------------------------------
# Window sprite store with mips + per-radius masks
# ----------------------------------------------------------------------------
MIP_WIDTHS = [1120, 560, 280, 140]
PAD = 2


class WindowSprite:
    def __init__(self, app):
        self.app = app
        full = APP_BUILDERS[app]()
        self.mips = {}
        for mw in MIP_WIDTHS:
            mh = int(round(mw * WIN_H / WIN_W))
            im = full if mw == WIN_W else full.resize((mw, mh), Image.LANCZOS)
            arr = np.asarray(im.convert('RGB'))
            arr = np.pad(arr, ((PAD, PAD), (PAD, PAD), (0, 0)), mode='edge')
            self.mips[mw] = (arr, mw, mh)
        self.border = (255, 255, 255, 46) if app in DARK_APPS else (0, 0, 0, 40)
        self._cache = {}

    def get(self, need_w, r_disp):
        mw = MIP_WIDTHS[0]
        for m in MIP_WIDTHS:
            if m >= need_w * 0.98:
                mw = m
        arr, w, h = self.mips[mw]
        r_src = r_disp * mw / max(1.0, need_w)
        rq = round(r_src * 2) / 2
        key = (mw, rq)
        if key in self._cache:
            return self._cache[key]
        ss = 3 if mw <= 560 else 2
        big = Image.new('L', ((w + 2 * PAD) * ss, (h + 2 * PAD) * ss), 0)
        bd = ImageDraw.Draw(big)
        box = [PAD * ss, PAD * ss, (PAD + w) * ss - 1, (PAD + h) * ss - 1]
        bd.rounded_rectangle(box, radius=rq * ss, fill=255)
        mask = big.resize((w + 2 * PAD, h + 2 * PAD), Image.LANCZOS)
        ring = Image.new('L', big.size, 0)
        rd = ImageDraw.Draw(ring)
        bw = max(1, int(round(ss * (1.0 if mw >= 560 else 0.8))))
        rd.rounded_rectangle(box, radius=rq * ss, outline=255, width=bw)
        ring = ring.resize(mask.size, Image.LANCZOS)
        base = Image.fromarray(arr, 'RGB')
        col = Image.new('RGB', base.size, self.border[:3])
        ra = ring.point(lambda v: v * self.border[3] // 255)
        base = Image.composite(col, base, ra)
        base.putalpha(mask)
        self._cache[key] = (base, w, h)
        if len(self._cache) > 40:
            self._cache.pop(next(iter(self._cache)))
        return self._cache[key]


# ----------------------------------------------------------------------------
# Backgrounds & light
# ----------------------------------------------------------------------------

def make_wallpaper(w=2000, h=1130, seed=7):
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    X = xs / w
    Y = ys / h
    top = np.array([9, 10, 30], np.float32)
    bot = np.array([22, 10, 38], np.float32)
    img = top + (bot - top) * Y[..., None]
    acc = np.zeros((h, w, 3), np.float32)

    def blob(cx, cy, rx, ry, col, k=1.0):
        g = np.exp(-(((X - cx) / rx) ** 2 + ((Y - cy) / ry) ** 2))
        acc[:] += g[..., None] * np.array(col, np.float32) * k

    blob(0.78, 0.38, 0.38, 0.42, (80, 40, 190), 1.0)
    blob(0.98, 0.1, 0.25, 0.3, (20, 120, 220), 0.9)
    blob(0.25, 0.95, 0.4, 0.3, (150, 30, 120), 0.7)
    blob(0.5, 0.55, 0.3, 0.3, (40, 50, 160), 0.6)

    def ribbon(phase, amp, freq, base, width, c0, c1, k):
        yc = base + amp * np.sin(X * freq * 2 * np.pi + phase) + 0.18 * (X - 0.5)
        width_x = width * (0.55 + 0.45 * np.sin(X * 3.1 + phase * 1.7) ** 2)
        d = (Y - yc) / width_x
        core = np.exp(-d * d)
        halo = np.exp(-(d / 3.2) ** 2) * 0.35
        fq = np.clip((X + 0.05) / 0.5, 0, 1)
        fade = fq * fq * (3 - 2 * fq) * (0.6 + 0.4 * X)
        cmix = np.array(c0, np.float32) + (np.array(c1, np.float32) - np.array(c0, np.float32)) * X[..., None]
        acc[:] += ((core * 0.9 + halo) * fade)[..., None] * cmix * k
        # specular edge
        edge = np.exp(-((d - 0.55) / 0.12) ** 2) * fade
        acc[:] += edge[..., None] * np.array([255, 230, 255], np.float32) * 0.18 * k

    ribbon(0.3, 0.09, 0.85, 0.7, 0.05, (255, 70, 160), (120, 90, 255), 1.15)
    ribbon(1.9, 0.11, 0.7, 0.58, 0.035, (90, 120, 255), (40, 220, 255), 1.0)
    ribbon(3.6, 0.07, 1.1, 0.82, 0.03, (255, 140, 90), (255, 70, 170), 0.8)
    ribbon(5.1, 0.13, 0.55, 0.45, 0.022, (150, 100, 255), (120, 200, 255), 0.7)
    img = img + 255 * (1 - np.exp(-acc / 255.0 * 1.1))
    # vignette
    vig = 1 - 0.35 * (((X - 0.55) / 0.9) ** 2 + ((Y - 0.45) / 0.8) ** 2)
    img = img * np.clip(vig, 0.5, 1)[..., None]
    rnd = np.random.default_rng(seed)
    img += rnd.normal(0, 1.6, img.shape).astype(np.float32)
    return Image.fromarray(img.clip(0, 255).astype(np.uint8), 'RGB')


def make_beams(w, h, src, seed, tint=(170, 195, 255), reach=1300, nrays=7):
    rnd = np.random.default_rng(seed)
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    dx = xs - src[0]
    dy = ys - src[1]
    th = np.arctan2(dx, dy)
    r = np.sqrt(dx * dx + dy * dy)
    p = np.zeros_like(th)
    for _ in range(nrays):
        f = rnd.uniform(6, 22)
        ph = rnd.uniform(0, 2 * np.pi)
        p += rnd.uniform(0.5, 1.0) * np.cos(th * f + ph)
    p = np.clip(p / nrays * 2.2, 0, None) ** 2.2
    fall = np.exp(-r / reach) * np.clip(r / 300.0, 0, 1)
    cone = np.exp(-(th / 0.75) ** 2)
    I = p * fall * cone
    I = I / (I.max() + 1e-6)
    im = Image.fromarray((I * 255).astype(np.uint8), 'L').filter(ImageFilter.GaussianBlur(5))
    I = np.asarray(im).astype(np.float32) / 255.0
    out = (I[..., None] * np.array(tint, np.float32)).clip(0, 255).astype(np.uint8)
    return out


def make_hero_bg():
    ys, xs = np.mgrid[0:H, 0:W].astype(np.float32)
    X, Y = xs / W, ys / H
    r = np.sqrt(((X - 0.5) * 1.6) ** 2 + (Y - 0.36) ** 2)
    c0 = np.array([26, 30, 66], np.float32)
    c1 = np.array([3, 4, 10], np.float32)
    k = np.clip(r / 0.9, 0, 1) ** 0.8
    img = c0 + (c1 - c0) * k[..., None]
    g1 = np.exp(-(((X - 0.36) / 0.22) ** 2 + ((Y - 0.32) / 0.25) ** 2))
    g2 = np.exp(-(((X - 0.66) / 0.22) ** 2 + ((Y - 0.40) / 0.25) ** 2))
    img += g1[..., None] * np.array([60, 30, 120], np.float32) * 0.55
    img += g2[..., None] * np.array([10, 80, 120], np.float32) * 0.5
    img += np.random.default_rng(3).normal(0, 1.5, img.shape).astype(np.float32)
    return Image.fromarray(img.clip(0, 255).astype(np.uint8), 'RGB')


def make_glow(size, col, alpha=255):
    ys, xs = np.mgrid[0:size, 0:size].astype(np.float32)
    c = (size - 1) / 2
    r = np.sqrt((xs - c) ** 2 + (ys - c) ** 2) / (size / 2)
    a = np.exp(-(r * 2.3) ** 2) * alpha
    im = Image.new('RGBA', (size, size), col + (0,))
    im.putalpha(Image.fromarray(a.clip(0, 255).astype(np.uint8), 'L'))
    return im


# ----------------------------------------------------------------------------
# Cursor sprites
# ----------------------------------------------------------------------------

def make_cursor(kind='arrow', scale=1.0):
    ss = 4
    if kind == 'arrow':
        pts = [(0, 0), (0, 23), (5.6, 17.6), (9.6, 26.6), (13.4, 25), (9.4, 16.2), (17, 16.2)]
        w, h = 30, 36
        off = (4, 3)
    else:
        pts = [(0, 7), (7, 0), (7, 4.2), (19, 4.2), (19, 0), (26, 7), (19, 14), (19, 9.8), (7, 9.8), (7, 14)]
        w, h = 38, 24
        off = (6, 5)
    S = ss * scale
    im = Image.new('RGBA', (int(w * S), int(h * S)), (0, 0, 0, 0))
    P = [((x + off[0]) * S, (y + off[1]) * S) for x, y in pts]
    sh = Image.new('L', im.size, 0)
    ImageDraw.Draw(sh).polygon([(x + 1.5 * S, y + 2.5 * S) for x, y in P], fill=120)
    sh = sh.filter(ImageFilter.GaussianBlur(2 * S))
    black = Image.new('RGBA', im.size, (0, 0, 0, 255))
    im.paste(black, (0, 0), sh)
    d = ImageDraw.Draw(im)
    d.line(P + [P[0], P[1]], fill=(255, 255, 255, 255), width=int(3.4 * S), joint='curve')
    d.polygon(P, fill=(255, 255, 255, 255))
    d.polygon(P, fill=(12, 12, 14, 255))
    out = im.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    hot = (off[0] * scale, off[1] * scale) if kind == 'arrow' else ((off[0] + 13) * scale, (off[1] + 7) * scale)
    return out, hot


# ----------------------------------------------------------------------------
# Small UI sprites
# ----------------------------------------------------------------------------

@functools.lru_cache(maxsize=None)
def text_sprite(text, key, size, color=(255, 255, 255), shadow=0, tracking=0.0, stroke=0):
    f = font(key, size)
    if tracking:
        widths = [f.getlength(ch) for ch in text]
        tw = sum(widths) + tracking * (len(text) - 1)
    else:
        tw = f.getlength(text)
    asc, desc = f.getmetrics()
    pad = int(6 + shadow * 2.5)
    w, h = int(math.ceil(tw)) + 2 * pad, asc + desc + 2 * pad
    im = Image.new('RGBA', (w, h), color + (0,))
    lay = Image.new('L', (w, h), 0)
    d = ImageDraw.Draw(lay)
    if tracking:
        x = pad
        for ch, cw in zip(text, widths):
            d.text((x, pad), ch, font=f, fill=255)
            x += cw + tracking
    else:
        d.text((pad, pad), text, font=f, fill=255)
    col = Image.new('RGBA', (w, h), color + (255,))
    col.putalpha(lay)
    if shadow:
        sh = lay.filter(ImageFilter.GaussianBlur(shadow)).point(lambda v: int(v * 0.55))
        base = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        base.putalpha(sh)
        im = Image.alpha_composite(base, col)
    else:
        im = col
    return im, pad, asc


def glass_pill_sprite(w, h, r, fill=(24, 26, 36, 200), border=(255, 255, 255, 60)):
    ss = 3
    im = Image.new('RGBA', (w * ss, h * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=r * ss, fill=fill, outline=border, width=ss)
    return im.resize((w, h), Image.LANCZOS)


@functools.lru_cache(maxsize=None)
def action_button(kind, size=26):
    ss = 4
    S = size * ss
    im = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if kind == 'split':
        fill, fg = (255, 176, 32, 250), (60, 34, 0, 255)
    elif kind == 'plus':
        fill, fg = (245, 247, 252, 240), (30, 34, 46, 255)
    else:
        fill, fg = (40, 42, 54, 225), (240, 242, 250, 255)
    d.ellipse([0, 0, S - 1, S - 1], fill=fill, outline=(255, 255, 255, 90), width=ss)
    c = S / 2
    lw = 0.1 * S
    if kind == 'plus':
        poly_line(d, [(c - 0.24 * S, c), (c + 0.24 * S, c)], lw, fg)
        poly_line(d, [(c, c - 0.24 * S), (c, c + 0.24 * S)], lw, fg)
    elif kind == 'close':
        k = 0.17 * S
        poly_line(d, [(c - k, c - k), (c + k, c + k)], lw, fg)
        poly_line(d, [(c - k, c + k), (c + k, c - k)], lw, fg)
    else:
        lw = 0.085 * S
        poly_line(d, [(c - 0.06 * S, c), (c - 0.3 * S, c)], lw, fg)
        poly_line(d, [(c - 0.2 * S, c - 0.1 * S), (c - 0.3 * S, c), (c - 0.2 * S, c + 0.1 * S)], lw, fg)
        poly_line(d, [(c + 0.06 * S, c), (c + 0.3 * S, c)], lw, fg)
        poly_line(d, [(c + 0.2 * S, c - 0.1 * S), (c + 0.3 * S, c), (c + 0.2 * S, c + 0.1 * S)], lw, fg)
    return im.resize((size, size), Image.LANCZOS)


@functools.lru_cache(maxsize=None)
def count_badge(n, size=24):
    ss = 4
    S = size * ss
    im = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([0, 0, S - 1, S - 1], fill=(10, 132, 255, 255), outline=(255, 255, 255, 230), width=int(1.6 * ss))
    d.text((S / 2, S / 2 + ss * 0.5), str(n), font=font('ui_b', 14 * ss * size / 24), fill=(255, 255, 255, 255), anchor='mm')
    return im.resize((size, size), Image.LANCZOS)


@functools.lru_cache(maxsize=None)
def title_pill(app):
    name = APP_NAME[app]
    f = font('cn_bold' if ord(name[0]) > 0x2E7F else 'ui_sb', 14)
    tw = int(f.getlength(name))
    w, h = tw + 46, 30
    im = glass_pill_sprite(w, h, 15)
    ic = make_icon(APP_ICON[app], 18)
    im.alpha_composite(ic, (8, 6))
    d = ImageDraw.Draw(im)
    d.text((32, h / 2 + 1), name, font=f, fill=(255, 255, 255, 255), anchor='lm')
    return im


@functools.lru_cache(maxsize=None)
def keycap(label):
    f = font('ui_sb', 17)
    tw = int(f.getlength(label))
    w, h = tw + 30, 34
    ss = 3
    im = Image.new('RGBA', (w * ss, (h + 4) * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 3 * ss, w * ss - 1, (h + 4) * ss - 1], radius=8 * ss, fill=(10, 12, 18, 160))
    d.rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=8 * ss, fill=(246, 247, 251, 245), outline=(255, 255, 255, 255), width=ss)
    d.text((w * ss / 2, h * ss / 2), label, font=font('ui_sb', 17 * ss), fill=(30, 34, 46, 255), anchor='mm')
    return im.resize((w, h + 4), Image.LANCZOS)


def make_taskbar_overlay():
    """Static taskbar icons/text (transparent background)."""
    th = 48
    im = Image.new('RGBA', (W, th), (0, 0, 0, 0))
    ss = 3
    big = Image.new('RGBA', (W * ss, th * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    d.line([(0, 0), (W * ss, 0)], fill=(255, 255, 255, 40), width=ss)
    cx0 = W / 2 - 3.5 * 48
    # start button (4 squares)
    x = cx0
    for i, (ox, oy) in enumerate(((0, 0), (1, 0), (0, 1), (1, 1))):
        x0 = (x - 11 + ox * 11.5) * ss
        y0 = (13 + oy * 11.5) * ss
        d.rectangle([x0, y0, x0 + 10 * ss, y0 + 10 * ss], fill=(90, 180, 255, 255))
    # search
    x = cx0 + 48
    d.ellipse([(x - 9) * ss, 14 * ss, (x + 5) * ss, 28 * ss], outline=(235, 238, 248, 255), width=int(2 * ss))
    d.line([((x + 3.5) * ss, 26.5 * ss), ((x + 9) * ss, 32 * ss)], fill=(235, 238, 248, 255), width=int(2.2 * ss))
    big = big.resize((W, th), Image.LANCZOS)
    im.alpha_composite(big)
    apps = ['code', 'browser', 'term', 'music', 'photos', 'stage']
    pos = {}
    for i, a in enumerate(apps):
        x = cx0 + (i + 2) * 48
        ic = make_icon(a, 28)
        im.alpha_composite(ic, (int(x - 14), 9))
        pos[a] = x
    d = ImageDraw.Draw(im)
    d.text((W - 24, 18), '19:27', font=font('ui', 12), fill=(240, 242, 250, 255), anchor='rm')
    d.text((W - 24, 34), '2026/12/1', font=font('ui', 12), fill=(240, 242, 250, 255), anchor='rm')
    # tray glyphs
    tx = W - 110
    d.arc([tx - 9, 14, tx + 9, 32], 225, 315, fill=(240, 242, 250, 255), width=2)
    d.arc([tx - 5, 19, tx + 5, 29], 225, 315, fill=(240, 242, 250, 255), width=2)
    d.polygon([(tx + 22, 21), (tx + 26, 21), (tx + 31, 16), (tx + 31, 32), (tx + 26, 27), (tx + 22, 27)], fill=(240, 242, 250, 255))
    return im, pos


# ----------------------------------------------------------------------------
# Feature tile icons for the finale (line icons)
# ----------------------------------------------------------------------------

def feature_icon(kind, size=56):
    ss = 4
    S = size * ss
    im = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    wcol = (255, 255, 255, 255)
    lw = 0.06 * S
    U = lambda x, y: (x * S, y * S)
    if kind == 'fly':
        d.rounded_rectangle([0.08 * S, 0.56 * S, 0.36 * S, 0.76 * S], radius=0.04 * S, outline=wcol, width=int(lw * 0.8))
        d.rounded_rectangle([0.5 * S, 0.18 * S, 0.92 * S, 0.48 * S], radius=0.05 * S, outline=wcol, width=int(lw * 0.8))
        poly_line(d, [U(0.3, 0.5), U(0.36, 0.34), U(0.46, 0.28)], lw * 0.8, wcol)
        poly_line(d, [U(0.62, 0.56), U(0.56, 0.7), U(0.44, 0.74)], lw * 0.8, (255, 255, 255, 170))
    elif kind == 'min':
        d.rounded_rectangle([0.36 * S, 0.14 * S, 0.92 * S, 0.52 * S], radius=0.05 * S, outline=wcol, width=int(lw * 0.8))
        poly_line(d, [U(0.54, 0.33), U(0.74, 0.33)], lw, wcol)
        for i in range(3):
            y = 0.5 + i * 0.15
            d.rounded_rectangle([0.08 * S, y * S, 0.26 * S, (y + 0.1) * S], radius=0.03 * S, fill=(255, 255, 255, 230 - i * 60))
        poly_line(d, [U(0.5, 0.62), U(0.34, 0.62)], lw * 0.8, wcol)
        poly_line(d, [U(0.4, 0.55), U(0.33, 0.62), U(0.4, 0.69)], lw * 0.8, wcol)
    elif kind == 'merge':
        d.rounded_rectangle([0.06 * S, 0.24 * S, 0.46 * S, 0.66 * S], radius=0.05 * S, outline=wcol, width=int(lw * 0.8))
        d.rounded_rectangle([0.54 * S, 0.34 * S, 0.94 * S, 0.76 * S], radius=0.05 * S, outline=wcol, width=int(lw * 0.8))
        poly_line(d, [U(0.5, 0.06), U(0.5, 0.22)], lw, (255, 255, 255, 230))
        poly_line(d, [U(0.42, 0.14), U(0.58, 0.14)], lw, (255, 255, 255, 230))
    elif kind == 'split':
        d.rounded_rectangle([0.3 * S, 0.2 * S, 0.7 * S, 0.5 * S], radius=0.05 * S, outline=wcol, width=int(lw * 0.8))
        poly_line(d, [U(0.44, 0.72), U(0.12, 0.72)], lw, wcol)
        poly_line(d, [U(0.22, 0.62), U(0.12, 0.72), U(0.22, 0.82)], lw, wcol)
        poly_line(d, [U(0.56, 0.72), U(0.88, 0.72)], lw, wcol)
        poly_line(d, [U(0.78, 0.62), U(0.88, 0.72), U(0.78, 0.82)], lw, wcol)
    elif kind == 'resize':
        d.rounded_rectangle([0.46 * S, 0.12 * S, 0.54 * S, 0.88 * S], radius=0.04 * S, fill=wcol)
        poly_line(d, [U(0.36, 0.5), U(0.08, 0.5)], lw, wcol)
        poly_line(d, [U(0.18, 0.4), U(0.08, 0.5), U(0.18, 0.6)], lw, wcol)
        poly_line(d, [U(0.64, 0.5), U(0.92, 0.5)], lw, wcol)
        poly_line(d, [U(0.82, 0.4), U(0.92, 0.5), U(0.82, 0.6)], lw, wcol)
    elif kind == 'float':
        for i in range(3):
            o = i * 0.13
            d.polygon([U(0.12 + o, 0.2 + o * 0.6), U(0.62 + o, 0.26 + o * 0.6), U(0.62 + o, 0.56 + o * 0.6), U(0.12 + o, 0.62 + o * 0.6)],
                      outline=(255, 255, 255, 255 - i * 70), width=int(lw * 0.75))
    return im.resize((size, size), Image.LANCZOS)
