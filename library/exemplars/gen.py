#!/usr/bin/env python3
"""通用范例：同一套三维几何和同一批模拟数据，三种画法。内容全部虚构。
python library/exemplars/gen.py [输出目录]    只需要 numpy。1 单位 = 1 mm。
学它的做法（先定尺寸、共用投影、按朝向给明暗、由测量点得到曲线），不必照抄它的颜色和造型。"""
import sys, math
from pathlib import Path
import numpy as np

C30 = math.sqrt(3) / 2
FONT = 'font-family="Arial,Helvetica,sans-serif"'
STYLES = {  # 画法只改这里，几何和数据不动
    "soft":  dict(name="柔和立体", grad=.30, edge=.75, spec=1.0, line=0, shadow=.34, refl=.22),
    "matte": dict(name="哑光",     grad=.12, edge=.0,  spec=.25, line=0, shadow=.46, refl=0),
    "flat":  dict(name="平面线稿", grad=.0,  edge=.0,  spec=0,   line=.22, shadow=0, refl=0)}
COL = dict(rock="#8b8f98", clay="#b98a62", soil="#6f5546", turf="#8fb06a", leaf="#5f9a58", stem="#7a9a4c", pebble="#a9a39a", wood="#a8744a", sand="#dcb878", glass="#bcd3dc", ink="#2b2f36", pt="#5a7d9a", fit="#a8506a")

rgb = lambda h: np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], float)
hexc = lambda v: "#%02x%02x%02x" % tuple(int(round(x)) for x in np.clip(v, 0, 255))
def tone(c, k):  # k>0 变亮，k<0 变暗；暗部偏冷一点，不直接掺黑
    v = rgb(c); return hexc(v + (255 - v) * k) if k > 0 else hexc(v * (1 + k) + rgb("#1c2f4a") * (-k) * .35)


class Art:
    def __init__(s, w, h, style, pid): s.w, s.h, s.S, s.pid, s.defs, s.out, s.n = w, h, STYLES[style], pid, [], [], 0
    def add(s, x): s.out.append(x)
    def grad(s, a, b, stops, op=None):
        s.n += 1; i = f"{s.pid}-g{s.n}"
        s.defs.append(f'<linearGradient id="{i}" gradientUnits="userSpaceOnUse" x1="{a[0]:.3f}" y1="{a[1]:.3f}" x2="{b[0]:.3f}" y2="{b[1]:.3f}">' + "".join(f'<stop offset="{o}" stop-color="{c}" stop-opacity="{q}"/>' for o, c, q in stops) + "</linearGradient>"); return f"url(#{i})"
    def ball(s, c, k=0.):
        s.n += 1; i = f"{s.pid}-g{s.n}"; z = s.S["spec"]
        st = [(0, tone(c, .05 + .07 * z + k)), (.6, tone(c, k)), (1, tone(c, -.13 + k))]
        s.defs.append(f'<radialGradient id="{i}" cx=".5" cy=".5" r=".56" fx=".34" fy=".28">' + "".join(f'<stop offset="{o}" stop-color="{x}"/>' for o, x in st) + "</radialGradient>"); return f"url(#{i})"
    def blur(s, r):
        i = f"{s.pid}-b{str(r).replace('.', '_')}"; d = f'<filter id="{i}" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="{r}"/></filter>'
        if d not in s.defs: s.defs.append(d)
        return f"url(#{i})"
    def poly(s, p, fill, op=1, line=None, extra=""):
        lw = s.S["line"]; st = f' stroke="{line}" stroke-width="{lw}" stroke-linejoin="round"' if lw and line else ""
        s.add(f'<path d="M' + "L".join(f"{x:.3f} {y:.3f}" for x, y in p) + f'Z" fill="{fill}" fill-opacity="{op}"{st} {extra}/>')
    def seg(s, a, b, c, w, op=1): s.add(f'<path d="M{a[0]:.3f} {a[1]:.3f}L{b[0]:.3f} {b[1]:.3f}" stroke="{c}" stroke-width="{w}" stroke-opacity="{op}" stroke-linecap="round" fill="none"/>')
    def text(s, x, y, t, pt=7.5, anchor="middle", w=400, st="normal"): s.add(f'<text x="{x:.2f}" y="{y:.2f}" {FONT} font-size="{pt * .352778:.3f}" font-weight="{w}" font-style="{st}" text-anchor="{anchor}" fill="{COL["ink"]}">{t}</text>')
    def svg(s): return f'<svg xmlns="http://www.w3.org/2000/svg" width="{s.w}mm" height="{s.h}mm" viewBox="0 0 {s.w} {s.h}"><defs>{"".join(s.defs)}</defs><g id="{s.pid}">' + "\n".join(s.out) + "</g></svg>\n"


# ---------- 立体：全部顶点经同一个投影函数 ----------
def proj(x0, y0, k): return lambda x, y, z: (x0 + k * (x + z * C30 * .62), y0 - k * (y + z * .5 * .62))

def box(a, P, x, y, z, c, op=1., inside=False):
    """x、y、z 都是（起，止）。顶面最亮，正面居中，侧面最暗。"""
    (x0, x1), (y0, y1), (z0, z1) = x, y, z; S = a.S; g = S["grad"]
    top = [P(x0, y1, z0), P(x1, y1, z0), P(x1, y1, z1), P(x0, y1, z1)]; front = [P(x0, y0, z0), P(x1, y0, z0), P(x1, y1, z0), P(x0, y1, z0)]; side = [P(x1, y0, z0), P(x1, y0, z1), P(x1, y1, z1), P(x1, y1, z0)]
    ln = tone(c, -.45)
    f = lambda p, q, k: a.grad(p, q, [(0, tone(c, k + g * .7), op), (.38, tone(c, k), op), (.62, tone(c, k + g * .35), op), (1, tone(c, k - g * .5), op)])
    a.poly(side, f(side[0], side[2], -.30), 1, ln); a.poly(front, f(front[3], front[0], -.02), 1, ln); a.poly(top, f(top[0], top[2], .34), 1, ln)
    if S["edge"]: a.seg(top[0], top[1], "#ffffff", .16, S["edge"]); a.seg(top[1], top[2], "#ffffff", .11, S["edge"] * .7)

def contact(a, P, x, z, y, d=1.4):
    if a.S["shadow"]: a.poly([P(x[0] + d * .3, y, z[0] - d * .5), P(x[1] + d, y, z[0] - d * .5), P(x[1] + d, y, z[1]), P(x[0] + d * .3, y, z[1])], "#1c2f4a", a.S["shadow"], None, f'filter="{a.blur(.5)}"')

def tube(a, pts, r, c, fade=0.):
    """沿中心线扫圆截面：一层层变窄、朝光偏移，亮带自然跟着弯。"""
    p = np.array(pts, float); bg = rgb("#f3f8f9"); mix = lambda h: hexc(rgb(h) * (1 - fade) + bg * fade)
    d = "M" + "L".join(f"{x:.3f} {y:.3f}" for x, y in p); n = 9 if a.S["grad"] else 1; hi = .18 + .5 * a.S["spec"]
    if a.S["line"]: a.add(f'<path d="{d}" fill="none" stroke="{tone(c, -.45)}" stroke-width="{2 * r + a.S["line"] * 2:.3f}" stroke-linecap="round" stroke-linejoin="round"/>')
    for i in range(n):
        t = i / max(n - 1, 1); w = 2 * r * math.sqrt(max(1 - t ** 1.25 * .985, .0)); k = -.34 + (hi + .34) * t ** 1.35 if n > 1 else 0
        a.add(f'<path d="{d}" transform="translate({-r * .42 * t:.3f} {-r * .30 * t:.3f})" fill="none" stroke="{mix(tone(c, k))}" stroke-width="{max(w, r * .22):.3f}" stroke-linecap="round" stroke-linejoin="round"/>')

def bez(*q, n=26): t = np.linspace(0, 1, n)[:, None]; q = np.array(q, float); return (1 - t) ** 3 * q[0] + 3 * (1 - t) ** 2 * t * q[1] + 3 * (1 - t) * t ** 2 * q[2] + t ** 3 * q[3]

def leaf(a, x, y, L, ang, bend=.25, fade=0.):
    """一片叶：中脉是一条弯线，两半朝向不同所以明暗不同，尖端收窄。"""
    t = np.linspace(0, 1, 24); d = np.array([math.cos(ang), -math.sin(ang)]); n = np.array([d[1], -d[0]]); mid = np.array([x, y]) + np.outer(t, d) * L + np.outer(t * t, (0, 1)) * L * bend
    w = np.sin(math.pi * t ** .75) * L * .21; c = COL["leaf"]; mix = lambda h: hexc(rgb(h) * (1 - fade) + rgb("#f4f7f2") * fade); up = 1 if n[1] < 0 else -1; g = .5 + a.S["grad"]
    if a.S["line"]: a.poly(np.vstack([mid + n * w[:, None], (mid - n * w[:, None])[::-1]]), mix(c), 1, mix(tone(c, -.45)))
    for s, k in ((up, .34 * g), (-up, -.30 * g)): a.poly(np.vstack([mid, (mid + s * n * w[:, None])[::-1]]), mix(tone(c, k)))
    a.add(f'<path d="M' + "L".join(f"{u:.3f} {v:.3f}" for u, v in mid[:-2]) + f'" fill="none" stroke="{mix(tone(c, .5))}" stroke-width="{L * .022:.3f}" stroke-linecap="round"/>')

def plant(a, x, y, h, seed, fade=0.):
    g = np.random.default_rng(seed); top = x + g.uniform(-.08, .08) * h; q = bez((x, y), (x + .06 * h, y - .35 * h), (top - .05 * h, y - .7 * h), (top, y - h)); tube(a, q, h * .022, COL["stem"], fade)
    for i, f in enumerate((.30, .46, .62, .77, .90)):
        u = q[int(f * (len(q) - 1))]; s = 1 if i % 2 else -1; ang = math.radians(g.uniform(22, 40) + 14 * f); leaf(a, u[0], u[1], h * (.46 - .22 * f), ang if s > 0 else math.pi - ang, .22, fade)
    leaf(a, q[-1][0], q[-1][1], h * .22, math.radians(80), 0, fade)

def pebble(a, x, y, r, seed):
    """不规则石子：低频起伏的轮廓，受光面偏左上。"""
    g = np.random.default_rng(seed); t = np.linspace(0, 2 * math.pi, 40, endpoint=False); R = r * (1 + sum(g.uniform(-.09, .09) * np.cos(k * t + g.uniform(0, 6)) for k in (2, 3, 4))); p = np.c_[x + R * 1.25 * np.cos(t), y + R * .8 * np.sin(t)]; c = COL["pebble"]
    a.poly(p, a.ball(c, g.uniform(-.1, .12)) if a.S["grad"] else c, 1, tone(c, -.45))

def garden(style):
    """一块切开的花圃：地层、露出来的石子和根、前后两排植物。"""
    a = Art(75, 40, style, "garden"); P = proj(5, 38, 1.); W, D = 48, 24; y = 0
    for c, t in (("rock", 3.2), ("clay", 5.6), ("soil", 5), ("turf", .9)): box(a, P, (0, W), (y, y + t), (0, D), COL[c]); y += t
    g = np.random.default_rng(4)
    for i in range(17): u = P(1.8 + i * 2.8 + g.uniform(-.5, .5), 4.7 + g.uniform(0, 3), 0); pebble(a, u[0], u[1], g.uniform(.45, 1.0), i)
    front = ((8, 13.5), (21, 16), (39, 12))
    for i, (xx, h) in enumerate(front):  # 根露在切面上
        u = P(xx, y - 1, 0)
        for k in range(5): e = (u[0] + (k - 2) * g.uniform(1.0, 1.7), u[1] + g.uniform(2.6, 5.2)); tube(a, bez(u, (u[0] + (k - 2) * .3, u[1] + 1.4), (e[0] - (k - 2) * .1, e[1] - 1.6), e, n=14), .13, "#d9c3a0")
    for z, fade, rows in ((17, .42, ((13, 11), (30, 12.5), (43, 10))), (3.4, 0, front)):
        for i, (xx, h) in enumerate(rows):
            b = P(xx, y, z)
            if a.S["shadow"]: a.add(f'<ellipse cx="{b[0] + 2:.2f}" cy="{b[1] + .1:.2f}" rx="3.4" ry=".7" fill="#1c2f1a" fill-opacity="{a.S["shadow"] * (1 - fade)}" filter="{a.blur(.5)}"/>')
            plant(a, b[0], b[1], h, 11 + i + int(z), fade)
    return a

def hourglass(style):
    """两只沙漏：同样多的沙，漏了不同的时间。玻璃有厚度，沙面有坡度，木座共用一套明暗。"""
    a = Art(48, 42, style, "hourglass"); S = a.S; gl, sd, wd = COL["glass"], COL["sand"], COL["wood"]; H, yc = 13.5, 20.5
    u = np.linspace(0, 1, 60); R = .55 + 6.2 * np.sin(np.minimum(u * 1.28, 1) * math.pi / 2) ** 1.7 * (1 - .10 * np.clip((u - .8) / .2, 0, 1) ** 2); rad = lambda q: np.interp(q, u, R)
    vol = np.concatenate([[0], np.cumsum((R[1:] ** 2 + R[:-1] ** 2) / 2)]); vol /= vol[-1]
    ln = tone(gl, -.45); tilt = .20
    hz = lambda cx, r, c, k=1.: a.grad((cx - r, 0), (cx + r, 0), [(0, tone(c, -.22 * k), 1), (.28, tone(c, .30 * k), 1), (.62, tone(c, 0), 1), (1, tone(c, -.34 * k), 1)]) if S["grad"] else c
    def disc(cx, y, r, t, c):
        st = f'stroke="{tone(c, -.45)}" stroke-width="{S["line"]}"' if S["line"] else ""
        a.add(f'<path d="M{cx - r} {y}V{y + t}A{r} {r * tilt} 0 0 0 {cx + r} {y + t}V{y}Z" fill="{hz(cx, r, c, .5 + S["grad"] * 1.6)}" {st}/><ellipse cx="{cx}" cy="{y}" rx="{r}" ry="{r * tilt}" fill="{a.grad((cx - r, y - 1), (cx + r, y + 1), [(0, tone(c, .42), 1), (1, tone(c, .18), 1)]) if S["grad"] else tone(c, .25)}" {st}/>')
        if S["edge"]: a.add(f'<path d="M{cx - r + .2} {y + .15}A{r} {r * tilt} 0 0 0 {cx + r - .2} {y + .15}" fill="none" stroke="#fff" stroke-opacity="{S["edge"] * .7}" stroke-width=".16"/>')
    for cx, left in ((12, .62), (36, .18)):  # left：还留在上面的沙占一半容积的比例
        if S["shadow"]: a.add(f'<ellipse cx="{cx + 1.8}" cy="{yc + H + 4.0}" rx="9.6" ry="1.5" fill="#1c2f4a" fill-opacity="{S["shadow"] * .8}" filter="{a.blur(.7)}"/>')
        disc(cx, yc + H + .6, 9, 2, wd); tube(a, [(cx - .2, yc - H - .2), (cx - .2, yc + H - .6)], .5, tone(wd, .15), .45)
        side = lambda f, q: np.vstack([np.c_[cx - rad(q), yc + f * q * H], np.c_[cx + rad(q), yc + f * q * H][::-1]]); full = np.vstack([np.c_[cx - R[::-1], yc - u[::-1] * H], np.c_[cx - R, yc + u * H], np.c_[cx + R[::-1], yc + u[::-1] * H], np.c_[cx + R, yc - u * H]])
        a.poly(full, a.grad((cx - 6.8, 0), (cx + 6.8, 0), [(0, tone(gl, -.10), .8), (.16, tone(gl, .7), .5), (.55, tone(gl, .85), .3), (1, tone(gl, -.12), .8)]) if S["grad"] else tone(gl, .7), 1, ln)
        qt = float(np.interp(left, vol, u)); q = np.linspace(0, qt, 30); a.poly(side(-1, q), hz(cx, rad(qt), sd)); r = rad(qt) - .15; y = yc - qt * H
        a.add(f'<ellipse cx="{cx}" cy="{y:.3f}" rx="{r:.3f}" ry="{r * tilt:.3f}" fill="{tone(sd, .28)}"/><ellipse cx="{cx}" cy="{y + r * .05:.3f}" rx="{r * .5:.3f}" ry="{r * tilt * .5:.3f}" fill="{tone(sd, -.12)}" fill-opacity=".6"/>')
        qb = float(np.interp(left * .97, vol, u)); q = np.linspace(qb, 1, 30); base = side(1, q); r = rad(qb) - .1; y = yc + qb * H; pk = min(r * .42, qb * H - 1.2); k = np.linspace(-1, 1, 41)  # 下面的沙 = 总量减去上面剩的，堆成锥
        a.poly(np.vstack([np.c_[cx + k * r, y - pk * (1 - np.abs(k)) ** .92], np.c_[cx + rad(q), yc + q * H], np.c_[cx - rad(q), yc + q * H][::-1]]), hz(cx, 6.6, sd))
        a.seg((cx, yc - .3), (cx, y - pk + .1), tone(sd, -.12), .28)
        if S["edge"]: q = np.linspace(.42, .86, 16); [a.add(f'<path d="{curve(cx - rad(q) + 1.1, yc + f * q * H)}" fill="none" stroke="#fff" stroke-opacity=".8" stroke-width=".55" stroke-linecap="round"/>') for f in (-1, 1)]
        for dx in (-7.4, 7.4): tube(a, [(cx + dx, yc - H - .2), (cx + dx, yc + H + .9)], .62, wd)
        disc(cx, yc - H - 2.4, 9, 2, wd)
    return a


# ---------- 数据图：先有测量点，再有线 ----------
def kde(v, x, bw): return np.exp(-.5 * ((x[:, None] - v) / bw) ** 2).sum(1) / (len(v) * bw * math.sqrt(2 * math.pi))
def curve(x, y): return "M" + "L".join(f"{p:.3f} {q:.3f}" for p, q in zip(x, y))

def growth(style):
    """树龄和树高：每个点是一棵树，越大的树差别越大；线由这些点拟合得到，不是先画线再撒点。"""
    a = Art(70, 42, style, "growth"); g = np.random.default_rng(12); age = np.sort(g.gamma(2.4, 9, 64)); age = age[age < 60]; h = 24 * (1 - np.exp(-age / 21)); h = np.maximum(h + g.normal(0, .5 + .10 * h), .3)
    best = min(((((h - A * (1 - np.exp(-age / T))) ** 2).sum(), A, T) for A in np.linspace(15, 35, 81) for T in np.linspace(8, 45, 75))); X, Y = (lambda v: 11 + v * .93), (lambda v: 33 - v * .98); t = np.linspace(0, 60, 200)
    a.add(f'<path d="{curve(X(t), Y(best[1] * (1 - np.exp(-t / best[2]))))}" fill="none" stroke="{COL["fit"]}" stroke-width=".42"/>')
    for u, v in zip(age, h): a.add(f'<circle cx="{X(u):.3f}" cy="{Y(v):.3f}" r=".62" fill="{COL["pt"]}" fill-opacity=".55" stroke="{COL["pt"]}" stroke-width=".16"/>')
    a.seg((11, 33), (67, 33), COL["ink"], .21); a.seg((11, 33), (11, 4), COL["ink"], .21)
    for v in (0, 20, 40, 60): a.seg((X(v), 33), (X(v), 33.8), COL["ink"], .21); a.text(X(v), 36.7, str(v), 7)
    for v in (0, 10, 20): a.seg((10.2, Y(v)), (11, Y(v)), COL["ink"], .21); a.text(9.6, Y(v) + .9, str(v), 7, "end")
    a.text(39, 40.6, "Age (years)"); a.add(f'<g transform="translate(3.4 18.5) rotate(-90)">'); a.text(0, 0, "Height (m)"); a.add("</g>"); return a

def tide(style):
    """潮位：预报是两个周期叠加的光滑线，实测每半小时一个点，第二天有一段缓慢增水，两者的差看得出来。"""
    a = Art(70, 42, style, "tide"); g = np.random.default_rng(7); f = lambda t: 1.1 * np.cos(2 * math.pi * (t - 3) / 12.42) + .38 * np.cos(2 * math.pi * (t - 5) / 24); t = np.arange(0, 60, .5); w = np.zeros(len(t))
    for i in range(1, len(t)): w[i] = .8 * w[i - 1] + g.normal(0, .035)
    v = f(t) + .42 * np.exp(-((t - 34) / 7) ** 2) + w; X, Y = (lambda q: 11 + q * .93), (lambda q: 19.5 - q * 6.6); d = np.linspace(0, 60, 500)
    for q in (24, 48): a.add(f'<path d="M{X(q):.2f} 5V33" stroke="{COL["ink"]}" stroke-opacity=".3" stroke-width=".18" stroke-dasharray=".8 .7"/>')
    a.add(f'<path d="{curve(X(d), Y(f(d)))}" fill="none" stroke="{COL["fit"]}" stroke-width=".42"/>')
    for q, z in zip(t, v): a.add(f'<circle cx="{X(q):.3f}" cy="{Y(z):.3f}" r=".36" fill="{COL["pt"]}"/>')
    a.seg((11, 33), (67, 33), COL["ink"], .21); a.seg((11, 33), (11, 5), COL["ink"], .21)
    for q in (0, 24, 48): a.seg((X(q), 33), (X(q), 33.8), COL["ink"], .21); a.text(X(q), 36.7, str(q), 7)
    for q in (-1, 0, 1): a.seg((10.2, Y(q)), (11, Y(q)), COL["ink"], .21); a.text(9.6, Y(q) + .9, str(q).replace("-", "−"), 7, "end")
    a.seg((41.5, 2.4), (45, 2.4), COL["fit"], .42); a.text(46, 3.3, "Predicted", 7, "start"); [a.add(f'<circle cx="{26 + i}" cy="2.4" r=".36" fill="{COL["pt"]}"/>') for i in range(3)]; a.text(29.3, 3.3, "Measured", 7, "start")
    a.text(39, 40.6, "Time (h)"); a.add('<g transform="translate(3.4 19.5) rotate(-90)">'); a.text(0, 0, "Level (m)"); a.add("</g>"); return a


ITEMS = dict(garden=garden, hourglass=hourglass, growth=growth, tide=tide)
if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent
    for s in STYLES:
        for n, f in ITEMS.items():
            if n in ("growth", "tide") and s != "soft": continue  # 数据图三种画法差别很小，只出一份
            (out / f"{n}_{s}.svg").write_text(f(s).svg(), encoding="utf-8", newline="\n")
