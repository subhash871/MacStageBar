"""MacStageBar Opus promo - shared timeline, easing, 3D geometry and choreography.

Everything time-related lives here so video and audio stay frame-synced.
"""
import math

W, H = 1920, 1080
FPS = 60
DURATION = 29.5
NFRAMES = int(round(DURATION * FPS))

# ----------------------------------------------------------------------------
# Easing
# ----------------------------------------------------------------------------

def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def lerp(a, b, t):
    return a + (b - a) * t


def seg(t, t0, t1):
    if t1 <= t0:
        return 1.0 if t >= t1 else 0.0
    return clamp((t - t0) / (t1 - t0))


def smooth(u):
    u = clamp(u)
    return u * u * (3 - 2 * u)


def ease_out_cubic(u):
    u = clamp(u)
    return 1 - (1 - u) ** 3


def ease_out_quint(u):
    u = clamp(u)
    return 1 - (1 - u) ** 5


def ease_in_cubic(u):
    u = clamp(u)
    return u ** 3


def ease_in_out_cubic(u):
    u = clamp(u)
    return 4 * u ** 3 if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2


def ease_in_out_sine(u):
    u = clamp(u)
    return -(math.cos(math.pi * u) - 1) / 2


def spring(u, zeta=0.78):
    """Critically-tuned damped spring, normalised so it is settled at u=1."""
    if u <= 0:
        return 0.0
    if u >= 1:
        return 1.0
    w = 6.4 / zeta
    wd = w * math.sqrt(1 - zeta * zeta)
    env = math.exp(-zeta * w * u)
    return 1 - env * (math.cos(wd * u) + (zeta * w / wd) * math.sin(wd * u))


EASES = {
    'enter': lambda u: spring(u, 0.72),
    'fly': lambda u: spring(u, 0.84),
    'min': lambda u: spring(u, 0.9),
    'reflow': lambda u: spring(u, 0.86),
    'split': lambda u: spring(u, 0.62),
}

# ----------------------------------------------------------------------------
# Key times (seconds) - shared with audio
# ----------------------------------------------------------------------------
T = dict(
    hero_icon=0.35, hero_title=1.0, hero_sub=1.85, hero_chip1=2.35, hero_chip2=2.52,
    hero_shine=2.75, to_desk=3.45, desk_full=4.25, strip_in=3.95,
    click1=8.6, fly1=8.63, min_click=12.0, min_start=12.03,
    click3=13.9, restore=13.93, click4=15.6, merge=15.63, click5=17.9, split=17.93,
    handle_in=19.95, drag_start=20.45, drag_end=23.6,
    outro=24.4, lockup=24.9, tiles=25.55, chips=26.45, lock_shine=26.9, fade_out=28.9,
)
CLICKS = [T['click1'], T['min_click'], T['click3'], T['click4'], T['click5']]
RESIZE_SEGS = [(20.5, 21.4, 1.00, 1.32), (21.6, 22.6, 1.32, 0.92), (22.8, 23.5, 0.92, 1.10)]


def strip_scale(t):
    s = 1.0
    for t0, t1, a, b in RESIZE_SEGS:
        if t >= t0:
            s = lerp(a, b, ease_in_out_cubic(seg(t, t0, t1)))
    return s

# ----------------------------------------------------------------------------
# Geometry
# ----------------------------------------------------------------------------
WIN_W, WIN_H = 1120, 700
ASPECT = WIN_H / WIN_W
CARD_W0 = 196.0
STRIP_X = 46.0
STRIP_CY = 505.0
STRIP_ROT = 28.0
STAGE = dict(cx=1110.0, cy=440.0, w=1120.0, rot=0.0)
STAGE_L = dict(cx=932.0, cy=432.0, w=760.0, rot=0.0)
STAGE_R = dict(cx=1468.0, cy=508.0, w=700.0, rot=0.0)
CAPTION_X = 1110


def slot_pose(i, s):
    cw = CARD_W0 * s
    ch = cw * ASPECT
    pitch = ch + 26.0 * s
    total = 5 * pitch - 26.0 * s
    top = STRIP_CY - total / 2
    return dict(cx=STRIP_X + cw / 2, cy=top + i * pitch + ch / 2, w=cw, rot=STRIP_ROT)


def handle_x(s):
    return STRIP_X + CARD_W0 * s + 18.0


def project(cx, cy, w, rot, h=None):
    if h is None:
        h = w * ASPECT
    f = max(700.0, 3.4 * w)
    a = math.radians(rot)
    ca, sa = math.cos(a), math.sin(a)
    pts = []
    for x, y in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)):
        X, Z = x * ca, x * sa
        k = f / (f + Z)
        pts.append((cx + X * k, cy + y * k))
    return pts


def bbox(quad):
    xs = [p[0] for p in quad]
    ys = [p[1] for p in quad]
    return min(xs), min(ys), max(xs), max(ys)


def pill_layout(quad):
    x0, y0, x1, y1 = bbox(quad)
    return dict(close=(x1 - 17, y0 + 17), plus=(x1 - 47, y0 + 17), split=(x1 - 77, y0 + 17),
                title=((x0 + x1) / 2, y1 - 24))

# ----------------------------------------------------------------------------
# Choreography: entities with symbolic pose tracks
# ----------------------------------------------------------------------------
# move = (t0, dur, to_ref, kind, arc, z)
ENTITIES = {
    'A': dict(app='code', init=('stage',), moves=[
        (T['fly1'], 1.1, ('slot', 0), 'fly', -0.8, 4.0),
        (T['min_start'] + 0.05, 0.75, ('slot', 1), 'reflow', 0, 2.0),
        (T['restore'] + 0.03, 0.7, ('slot', 0), 'reflow', 0, 2.0)]),
    'B': dict(app='browser', init=('enter', 0), moves=[
        (T['strip_in'], 0.95, ('slot', 0), 'enter', 0, 2.0),
        (T['fly1'], 1.1, ('stage',), 'fly', 1.0, 5.0),
        (T['min_start'], 0.85, ('slot', 0), 'min', 0.5, 5.0),
        (T['restore'], 0.85, ('stage',), 'fly', 0.7, 5.0),
        (T['merge'], 0.95, ('stage_l',), 'fly', 0.25, 4.0)]),
    'C1': dict(app='term1', init=('enter', 1), moves=[
        (T['strip_in'] + 0.07, 0.95, ('slot', 1), 'enter', 0, 2.0),
        (T['min_start'] + 0.09, 0.75, ('slot', 2), 'reflow', 0, 2.0),
        (T['restore'] + 0.06, 0.7, ('slot', 1), 'reflow', 0, 2.0)]),
    'C2': dict(app='term2', init=('follow', 'C1', 1), moves=[
        (T['split'] + 0.03, 0.85, ('slot', 2), 'split', 0, 1.9)]),
    'C3': dict(app='term3', init=('follow', 'C1', 2), moves=[
        (T['split'] + 0.11, 0.85, ('slot', 3), 'split', 0, 1.8)]),
    'D': dict(app='music', init=('enter', 2), moves=[
        (T['strip_in'] + 0.14, 0.95, ('slot', 2), 'enter', 0, 2.0),
        (T['min_start'] + 0.13, 0.75, ('slot', 3), 'reflow', 0, 2.0),
        (T['restore'] + 0.09, 0.7, ('slot', 2), 'reflow', 0, 2.0),
        (T['merge'], 0.95, ('stage_r',), 'fly', 0.8, 5.0)]),
    'E': dict(app='photos', init=('enter', 3), moves=[
        (T['strip_in'] + 0.21, 0.95, ('slot', 3), 'enter', 0, 2.0),
        (T['min_start'] + 0.17, 0.75, ('slot', 4), 'reflow', 0, 2.0),
        (T['restore'] + 0.12, 0.7, ('slot', 3), 'reflow', 0, 2.0),
        (T['merge'] + 0.15, 0.75, ('slot', 2), 'reflow', 0, 2.0),
        (T['split'] + 0.05, 0.8, ('slot', 4), 'reflow', 0, 2.0)]),
}
ENTITY_ORDER = ['A', 'B', 'C3', 'C2', 'C1', 'D', 'E']

HOVERS = {
    'B': [(5.85, 7.0), (8.22, 8.64), (13.38, 13.92)],
    'C1': [(7.22, 8.12), (17.42, 17.94)],
    'D': [(15.22, 15.64)],
}


def hover_amount(name, t):
    h = 0.0
    for t0, t1 in HOVERS.get(name, ()):
        if t0 - 0.01 <= t <= t1 + 0.3:
            v = ease_out_cubic(seg(t, t0, t0 + 0.22)) * (1 - ease_in_out_cubic(seg(t, t1, t1 + 0.24)))
            h = max(h, v)
    return h


REST_Z = {'stage': 1.0, 'stage_l': 1.0, 'stage_r': 1.2, 'slot': 2.0, 'enter': 2.0}


def _base_ref_pose(ref, t, s, cache):
    kind = ref[0]
    if kind == 'stage':
        p = dict(STAGE)
    elif kind == 'stage_l':
        p = dict(STAGE_L)
    elif kind == 'stage_r':
        p = dict(STAGE_R)
    elif kind == 'slot':
        p = slot_pose(ref[1], s)
    elif kind == 'enter':
        p = slot_pose(ref[1], s)
        p['cx'] -= 330
        p['rot'] = 68.0
        p['op'] = 0.0
    elif kind == 'follow':
        par = entity_pose(ref[1], t, cache)
        d = ref[2]
        k = par['w'] / CARD_W0
        p = dict(cx=par['cx'] + 8 * d * k, cy=par['cy'] - 8 * d * k, w=par['w'] * (1 - 0.075 * d),
                 rot=par['rot'], op=par['op'], b=1 - 0.2 * d, z=par['z'] - 0.01 * d)
        return p
    else:
        raise ValueError(ref)
    p.setdefault('op', 1.0)
    p.setdefault('b', 1.0)
    p.setdefault('z', REST_Z.get(kind, 2.0))
    return p


def _ref_pose_hover(name, ref, t, s, cache):
    p = _base_ref_pose(ref, t, s, cache)
    if ref[0] == 'slot':
        h = hover_amount(name, t)
        if h > 0:
            w0 = p['w']
            p['w'] = w0 * (1 + 0.09 * h)
            p['cx'] += (p['w'] - w0) / 2 + 9 * h
            p['rot'] *= (1 - 0.74 * h)
            p['hover'] = h
    return p


def entity_pose(name, t, cache=None):
    if cache is None:
        cache = {}
    if name in cache:
        return cache[name]
    s = strip_scale(t)
    e = ENTITIES[name]
    prev = e['init']
    active = None
    for mv in e['moves']:
        t0, dur = mv[0], mv[1]
        if t >= t0 + dur:
            prev = mv[2]
        elif t >= t0:
            active = (prev, mv)
            break
        else:
            break
    if active is None:
        p = _ref_pose_hover(name, prev, t, s, cache)
        p['moving'] = 0.0
    else:
        frm, (t0, dur, to, kind, arc, z) = active
        u = (t - t0) / dur
        ee = EASES[kind](u)
        a = _ref_pose_hover(name, frm, t, s, cache)
        b = _ref_pose_hover(name, to, t, s, cache)
        p = {}
        dx, dy = b['cx'] - a['cx'], b['cy'] - a['cy']
        dist = math.hypot(dx, dy)
        ec = clamp(ee)
        p['cx'] = lerp(a['cx'], b['cx'], ee)
        p['cy'] = lerp(a['cy'], b['cy'], ee) - arc * 0.11 * dist * math.sin(math.pi * ec)
        p['w'] = math.exp(lerp(math.log(a['w']), math.log(b['w']), ee))
        er = ease_in_out_cubic(clamp(u * 1.25)) if kind != 'min' else ease_out_cubic(clamp(u * 1.4))
        p['rot'] = lerp(a['rot'], b['rot'], er)
        p['op'] = lerp(a.get('op', 1), b.get('op', 1), ec)
        p['b'] = lerp(a.get('b', 1), b.get('b', 1), ec)
        p['z'] = z
        p['moving'] = math.sin(math.pi * clamp(u * 1.2))
        if 'hover' in a or 'hover' in b:
            p['hover'] = lerp(a.get('hover', 0), b.get('hover', 0), ec)
    p['name'] = name
    cache[name] = p
    return p


def all_poses(t):
    cache = {}
    return [entity_pose(n, t, cache) for n in ENTITY_ORDER]

# ----------------------------------------------------------------------------
# Cursor choreography
# ----------------------------------------------------------------------------

def _card_center(name, t):
    p = entity_pose(name, t)
    return (p['cx'] + 6, p['cy'] + 4)


def _pill(name, t, key):
    p = entity_pose(name, t)
    q = project(p['cx'], p['cy'], p['w'], p['rot'])
    return pill_layout(q)[key]


MIN_BTN = (STAGE['cx'] + WIN_W / 2 - 115, STAGE['cy'] - WIN_H / 2 + 22)


def _build_cursor():
    b = _card_center('B', 6.0)
    c = _card_center('C1', 7.5)
    plus = _pill('D', 15.55, 'plus')
    split = _pill('C1', 17.85, 'split')
    bm = _card_center('B', 13.6)
    hx = handle_x(1.0)
    wp = [
        (4.9, (1560, 1140)), (5.85, b), (6.95, (b[0] + 8, b[1] + 5)), (7.25, c), (8.05, (c[0] + 5, c[1] + 3)),
        (8.36, b), (8.6, b), (10.1, (700, 560)), (11.0, (1180, 330)), (11.72, MIN_BTN), (12.0, MIN_BTN),
        (12.6, (MIN_BTN[0] - 60, MIN_BTN[1] + 70)), (13.38, bm), (13.9, bm), (14.6, (560, 600)),
        (15.22, plus), (15.6, plus), (16.4, (plus[0] + 90, plus[1] + 60)), (17.42, split), (17.9, split),
        (18.7, (split[0] + 120, split[1] + 90)), (19.45, (430, 590)), (20.22, (hx, STRIP_CY)),
        (20.45, (hx, STRIP_CY)),
    ]
    return wp


CURSOR_WP = _build_cursor()


def cursor_state(t):
    """Returns (x, y, opacity, kind) where kind in {'arrow','resize'}."""
    op = ease_out_cubic(seg(t, 4.9, 5.3)) * (1 - ease_in_out_cubic(seg(t, 24.05, 24.45)))
    kind = 'resize' if 20.25 <= t <= 23.78 else 'arrow'
    if T['drag_start'] <= t <= T['drag_end'] + 0.0:
        s = strip_scale(t)
        wob = 3.0 * math.sin(t * 7.3) * seg(t, 20.5, 20.8)
        return handle_x(s), STRIP_CY + wob, op, kind
    if t > T['drag_end']:
        s = strip_scale(t)
        x0, y0 = handle_x(s), STRIP_CY
        u = ease_in_out_cubic(seg(t, 23.75, 24.45))
        return x0 + 220 * u, y0 + 110 * u, op, kind
    wp = CURSOR_WP
    if t <= wp[0][0]:
        return wp[0][1][0], wp[0][1][1], op, kind
    for i in range(len(wp) - 1):
        t0, p0 = wp[i]
        t1, p1 = wp[i + 1]
        if t0 <= t <= t1:
            u = ease_in_out_cubic((t - t0) / (t1 - t0))
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            d = math.hypot(dx, dy)
            off = 0.07 * d * math.sin(math.pi * u)
            nx, ny = (-dy / d, dx / d) if d > 1e-6 else (0, 0)
            return p0[0] + dx * u + nx * off, p0[1] + dy * u + ny * off, op, kind
    return wp[-1][1][0], wp[-1][1][1], op, kind


# ----------------------------------------------------------------------------
# Captions
# ----------------------------------------------------------------------------
CAPTIONS = [
    (4.6, 8.46, '01  ·  无边框悬浮调度栏', '3D 透视倾斜 · 按应用叠放分组', '全透明逐像素 Alpha 悬浮，卡片间隙鼠标直接穿透到桌面'),
    (8.72, 11.6, '02  ·  双向交错飞行', '点击卡片，新旧窗口空中交错换位', '卡片沿弧线放大回正飞上舞台，旧窗口同时缩小倾斜飞回调度栏'),
    (11.86, 14.3, '03  ·  一键最小化', '点击 —，窗口 3D 飞入调度栏首位', '拦截最小化事件，原有卡片平滑下移让位'),
    (14.56, 17.3, '04  ·  合并页面', 'Shift + 点击 / +，多应用同台协作', '将另一个应用组加入当前舞台，并排同屏工作'),
    (17.56, 19.66, '05  ·  拆分页面', 'Alt + 点击 / 拆分按钮，叠放组一键拆开', '同应用多窗口与多应用组合，均可还原为独立卡片'),
    (19.92, 24.3, '06  ·  自由调整大小', '拖动手柄，实时无级缩放', '110 – 280 px 连续可调 · 百分比 HUD · 松手自动记忆'),
]

KEYCAPS = [(15.12, 15.95, 'Shift'), (17.32, 18.2, 'Alt')]
