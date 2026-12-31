"""SVG 里的每个图形转成 PowerPoint 原生形状：能单独选中、改色、拖动、编辑顶点；文字是文本框。
带 id 的 <g> 变成同名的组合，在“选择窗格”里认得出是哪个组件。
PowerPoint 没有的画法（蒙版、图案填充、复杂裁剪、文字沿曲线……）只把那一个元素变成小图片，写进 pictures；能改但看着会略有不同的写进 rough，没能放进去的写进 missing。认不出的写法一律当作转不了，不猜。
常数是在 PowerPoint 16 里实测的：放射渐变是正圆，圆心由 fillToRect（按图形算）定，100% 落在 tileRect 的角上；线性渐变按 CSS 的办法算长度；软边半径 r 的一半亮度在往里 0.87r 处。"""
import base64, io, math, re
import xml.etree.ElementTree as ET
from html import escape
from .core import FigError
from .deliver import HREF, hits, pairs, tag

EMU = 36000  # 一毫米
ONE = (1., 0., 0., 1., 0., 0.)
KEEP = ("fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-miterlimit", "stroke-dasharray", "stroke-opacity", "fill-opacity", "fill-rule", "color", "visibility",
        "marker-start", "marker-mid", "marker-end", "paint-order", "font-size", "font-family", "font-weight", "font-style", "text-anchor", "letter-spacing", "dominant-baseline", "writing-mode",
        "text-decoration", "word-spacing", "text-transform", "font-variant", "white-space", "stroke-dashoffset")  # 会传给里层的
ALONE = ("opacity", "display", "clip-path", "mask", "filter", "mix-blend-mode", "transform", "transform-origin", "transform-box", "stop-color", "stop-opacity", "baseline-shift", "vector-effect", "overflow")  # 只管自己的
BOX = {"x", "y", "width", "height", "cx", "cy", "r", "rx", "ry", "d"}  # 写在 CSS 里的位置和大小，不认
START = {"fill": "#000", "stroke": "none", "stroke-width": "1", "font-size": "16", "font-family": "Arial", "text-anchor": "start"}
SIZES = {"xx-small": 9, "x-small": 10, "small": 40 / 3, "medium": 16, "large": 18, "x-large": 24, "xx-large": 32}
QUIET = ("script", "animate", "animateTransform", "animateMotion", "set", "view")  # 本来就不画东西
SKIP = ("defs", "clipPath", "mask", "linearGradient", "radialGradient", "filter", "pattern", "symbol", "marker", "style", "title", "desc", "metadata")
GENERIC = {"sans-serif": "Arial", "serif": "Times New Roman", "monospace": "Consolas", "system-ui": "Arial"}
NUM = r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?"


class Cannot(Exception): """这个元素转不成形状。"""


# ---------- 矩阵和路径 ----------
def mul(m, n): a, b, c, d, e, f = m; A, B, C, D, E, F = n; return (a * A + c * B, b * A + d * B, a * C + c * D, b * C + d * D, a * E + c * F + e, b * E + d * F + f)
def at(m, x, y): return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]
def area(m): return m[0] * m[3] - m[1] * m[2]
def e(v): return int(round(v * EMU))


def inv(m):
    k = area(m)
    if abs(k) < 1e-12: raise Cannot("变换压成了一条线")
    a, b, c, d, x, y = m; return d / k, -b / k, -c / k, a / k, (c * y - d * x) / k, (b * x - a * y) / k


def matrix(s):
    m = ONE
    if re.search(r"[\d.](?!px|deg|e[-+]?\d)[a-z%]", s or ""): raise Cannot(f"变换“{s}”")
    for k, v in re.findall(r"(\w+)\s*\(([^)]*)\)", s or ""):
        v = [float(x) for x in re.findall(NUM, v)]; r = math.radians(v[0]) if v else 0
        if k == "matrix": t = tuple(v)
        elif k == "translate": t = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0)
        elif k == "scale": t = (v[0], 0, 0, v[-1], 0, 0)
        elif k == "rotate":
            t = (math.cos(r), math.sin(r), -math.sin(r), math.cos(r), 0, 0)
            if len(v) == 3: t = mul(mul((1, 0, 0, 1, v[1], v[2]), t), (1, 0, 0, 1, -v[1], -v[2]))
        elif k == "skewX": t = (1, 0, math.tan(r), 1, 0, 0)
        elif k == "skewY": t = (1, math.tan(r), 0, 1, 0, 0)
        else: raise Cannot(f"变换 {k}")
        m = mul(m, t)
    return m


def num(v, whole=None, em=None):
    """whole：百分之百是多少；em：一个字高。没给就是这里不该出现，不当成 0。"""
    m = re.fullmatch(rf"\s*({NUM})\s*(px|pt|pc|mm|cm|in|em|%)?\s*", str(v)); k = m and {None: 1, "px": 1, "pt": 4 / 3, "pc": 16, "mm": 96 / 25.4, "cm": 960 / 25.4, "in": 96, "em": em, "%": None if whole is None else whole / 100}[m[2]]
    if k is None: raise Cannot(f"长度“{v}”")
    return float(m[1]) * k


def css_font(v, em):
    """font: 斜体 粗细 字号/行高 字体 → 拆开。"""
    m = re.fullmatch(rf"\s*((?:[\w-]+\s+)*?)({NUM}(?:px|pt|pc|mm|cm|in|em|rem|%)|{'|'.join(sorted(SIZES, key=len, reverse=True))}|smaller|larger)(?:\s*/\s*\S+)?\s+(.+)", v, re.S); d = {"font-style": "normal", "font-weight": "400", "font-variant": "normal"}
    if not m: raise Cannot(f"字体“{v}”")
    for w in m[1].split():
        if w in ("italic", "oblique"): d["font-style"] = w
        elif w in ("bold", "bolder", "lighter") or w.isdigit(): d["font-weight"] = w
        elif w != "normal": raise Cannot(f"字体“{v}”")
    return {**d, "font-size": m[2], "font-family": m[3]}


def arc(x1, y1, rx, ry, phi, large, sweep, x2, y2):
    """圆弧 → 三次曲线（SVG 规范 F.6）。"""
    if (x1, y1) == (x2, y2): return []
    if not rx or not ry: return [("L", x2, y2)]
    p = math.radians(phi); c, s = math.cos(p), math.sin(p); rx, ry = abs(rx), abs(ry); dx, dy = (x1 - x2) / 2, (y1 - y2) / 2; X, Y = c * dx + s * dy, c * dy - s * dx
    q = math.sqrt(max(1, X * X / rx / rx + Y * Y / ry / ry)); rx *= q; ry *= q; k = rx * rx * Y * Y + ry * ry * X * X
    n = math.sqrt(max(0, (rx * rx * ry * ry - k) / k)) * (-1 if large == sweep else 1); U, V = n * rx * Y / ry, -n * ry * X / rx; cx, cy = c * U - s * V + (x1 + x2) / 2, s * U + c * V + (y1 + y2) / 2
    a = math.atan2((Y - V) / ry, (X - U) / rx); d = math.atan2((-Y - V) / ry, (-X - U) / rx) - a; d += 2 * math.pi * ((sweep and d < 0) - (not sweep and d > 0))
    n = max(1, math.ceil(abs(d) / (math.pi / 2) - 1e-9)); h = d / n; w = 4 / 3 * math.tan(h / 4); on = lambda u, v: (c * rx * u - s * ry * v + cx, s * rx * u + c * ry * v + cy); out = []
    for i in range(n):
        u, v = a + i * h, a + (i + 1) * h
        out.append(("C", *on(math.cos(u) - w * math.sin(u), math.sin(u) + w * math.cos(u)), *on(math.cos(v) + w * math.sin(v), math.sin(v) - w * math.cos(v)), *((x2, y2) if i == n - 1 else on(math.cos(v), math.sin(v)))))
    return out


def path(d):
    """路径 → 只剩 M L C Z 的绝对坐标。"""
    out, x, y, sx, sy, pc, pq = [], 0., 0., 0., 0., None, None; need = dict(M=2, L=2, H=1, V=1, C=6, S=4, Q=4, T=2, A=7, Z=0)
    for cmd, s in re.findall(r"([MmLlHhVvCcSsQqTtAaZz])([^MmLlHhVvCcSsQqTtAaZz]*)", d or ""):
        U = cmd.upper(); rel = cmd != U; n = need[U]
        if n == 0: out.append(("Z",)); x, y, pc, pq = sx, sy, None, None; continue
        if U != "M" and out and out[-1][0] == "Z": out.append(("M", x, y))  # 闭合以后接着画：PowerPoint 要重新落笔
        v = [float(t) for g in re.findall(rf"({NUM})[\s,]*({NUM})[\s,]*({NUM})[\s,]*([01])[\s,]*([01])[\s,]*({NUM})[\s,]*({NUM})", s) for t in g] if U == "A" else [float(t) for t in re.findall(NUM, s)]
        if not v or len(v) % n: raise Cannot(f"路径“{cmd}{s[:20]}”")
        for i in range(0, len(v), n):
            a = v[i:i + n]; c = "L" if U == "M" and i else U; nc = nq = None
            if rel and c in "MLCSQT": a = [q + (y if j % 2 else x) for j, q in enumerate(a)]
            if c == "H": a = [a[0] + rel * x, y]; c = "L"
            elif c == "V": a = [x, a[0] + rel * y]; c = "L"
            if c == "A":
                p = (a[5] + rel * x, a[6] + rel * y); out += arc(x, y, *a[:5], *p); x, y = p
            elif c in "QT":
                q = a[:2] if c == "Q" else [2 * x - pq[0], 2 * y - pq[1]] if pq else [x, y]; p = a[-2:]
                out.append(("C", x + 2 / 3 * (q[0] - x), y + 2 / 3 * (q[1] - y), p[0] + 2 / 3 * (q[0] - p[0]), p[1] + 2 / 3 * (q[1] - p[1]), *p)); nq = q; x, y = p
            elif c in "CS":
                if c == "S": a = [*((2 * x - pc[0], 2 * y - pc[1]) if pc else (x, y)), *a]
                out.append(("C", *a)); nc = a[2:4]; x, y = a[4:]
            else:
                out.append((c, *a)); x, y = a
                if c == "M": sx, sy = a
            pc, pq = nc, nq
    return out


def outline(el, t, view):
    """view：视口的宽和高，百分比照它算。"""
    whole = {"x": view[0], "y": view[1], "r": math.hypot(*view) / math.sqrt(2)}; axis = {"width": "x", "height": "y", "rx": "x", "ry": "y", "r": "r"}; far = lambda k, v: num(v, whole[axis.get(k) or k.strip("c12")]); g = lambda k, d=0: far(k, el.get(k, d))
    if t == "path": return path(el.get("d"))
    if t in ("polyline", "polygon"):
        v = [float(x) for x in re.findall(NUM, el.get("points", ""))]; p = list(zip(v[::2], v[1::2]))
        return [("L" if i else "M", *q) for i, q in enumerate(p)] + [("Z",)] * (t == "polygon" and bool(p))
    if t == "line": return [("M", g("x1"), g("y1")), ("L", g("x2"), g("y2"))]
    if t == "rect":
        x, y, w, h = g("x"), g("y"), g("width"), g("height"); rx, ry = el.get("rx") or el.get("ry") or 0, el.get("ry") or el.get("rx") or 0; rx, ry = ("ry" if el.get("rx") is None else "rx", rx), ("rx" if el.get("ry") is None else "ry", ry); rx, ry = min(far(*rx), w / 2), min(far(*ry), h / 2)
        if w <= 0 or h <= 0: return []
        if rx <= 0 or ry <= 0: return [("M", x, y), ("L", x + w, y), ("L", x + w, y + h), ("L", x, y + h), ("Z",)]
        return path(f"M{x + rx} {y}H{x + w - rx}A{rx} {ry} 0 0 1 {x + w} {y + ry}V{y + h - ry}A{rx} {ry} 0 0 1 {x + w - rx} {y + h}H{x + rx}A{rx} {ry} 0 0 1 {x} {y + h - ry}V{y + ry}A{rx} {ry} 0 0 1 {x + rx} {y}Z")
    x, y = g("cx"), g("cy"); rx, ry = (g("r"), g("r")) if t == "circle" else (g("rx", el.get("ry", 0)), g("ry", el.get("rx", 0)))
    return [("M", x - rx, y), *arc(x - rx, y, rx, ry, 0, 0, 1, x + rx, y), *arc(x + rx, y, rx, ry, 0, 0, 1, x - rx, y), ("Z",)] if rx > 0 and ry > 0 else []


def moved(P, m): return [(c[0], *(v for i in range(1, len(c), 2) for v in at(m, c[i], c[i + 1]))) for c in P]


def bounds(P):
    """曲线按极值算，不按控制点。"""
    xs, ys, cur = [], [], (0, 0)
    for c in P:
        if c[0] == "Z": continue
        if c[0] == "C":
            for k, o in ((0, xs), (1, ys)):
                p = [cur[k], c[1 + k], c[3 + k], c[5 + k]]; a, b, d = p[3] - 3 * p[2] + 3 * p[1] - p[0], 2 * (p[2] - 2 * p[1] + p[0]), p[1] - p[0]; q = b * b - 4 * a * d
                for t in ([-d / b] if abs(a) < 1e-9 and b else [(-b + s * math.sqrt(q)) / 2 / a for s in (1, -1)] if abs(a) >= 1e-9 and q >= 0 else []):
                    if 0 < t < 1: o.append((1 - t) ** 3 * p[0] + 3 * t * (1 - t) ** 2 * p[1] + 3 * t * t * (1 - t) * p[2] + t ** 3 * p[3])
        cur = c[-2:]; xs.append(cur[0]); ys.append(cur[1])
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def mixed(B):
    """这些外框里有没有互相重叠的。"""
    on = []
    for b in sorted(B):
        on = [a for a in on if a[2] - b[0] > .05]
        if any(min(a[3], b[3]) - max(a[1], b[1]) > .05 and min(a[2], b[2]) - b[0] > .05 for a in on): return True
        on.append(b)
    return False


def flat(P):
    """曲线折成短线：[(点, 闭合)]，裁剪用。"""
    out = []
    for c in P:
        if c[0] == "M": out.append([[c[1:]], False])
        elif c[0] == "Z": out[-1][1] = True; out.append([[out[-1][0][0]], False])
        elif c[0] == "L": out[-1][0].append(c[1:])
        else:
            x, y = out[-1][0][-1]; n = max(4, min(48, int(math.hypot(c[5] - x, c[6] - y) * 4)))
            for i in range(1, n + 1): t = i / n; k = ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3); out[-1][0].append(tuple(k[0] * p + k[1] * c[1 + j] + k[2] * c[3 + j] + k[3] * c[5 + j] for j, p in enumerate((x, y))))
    return [(p, z) for p, z in out if len(p) > 1]


def side(a, b, p): return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def convex(p):
    """去掉重复点，按正方向排好；不是凸多边形返回 None。"""
    p = [q for i, q in enumerate(p) if math.dist(q, p[i - 1]) > 1e-6]; n = len(p)
    if n < 3: return None
    k = [side(p[i], p[(i + 1) % n], p[(i + 2) % n]) for i in range(n)]; turn = sum(math.remainder(math.atan2(p[(i + 2) % n][1] - p[(i + 1) % n][1], p[(i + 2) % n][0] - p[(i + 1) % n][0]) - math.atan2(p[(i + 1) % n][1] - p[i][1], p[(i + 1) % n][0] - p[i][0]), 2 * math.pi) for i in range(n))
    if min(k) < -1e-6 and max(k) > 1e-6 or abs(abs(turn) - 2 * math.pi) > .01: return None
    return p if sum(k) > 0 else p[::-1]


def cut_fill(p, hull):
    for i, b in enumerate(hull):
        a = hull[i - 1]; out = []
        for j, q in enumerate(p):
            o = p[j - 1]; u, v = side(a, b, o), side(a, b, q)
            if (u < 0) != (v < 0): t = u / (u - v); out.append((o[0] + t * (q[0] - o[0]), o[1] + t * (q[1] - o[1])))
            if v >= 0: out.append(q)
        p = out
        if not p: break
    return p


def cut_line(p, hull):
    out = []
    for o, q in zip(p, p[1:]):
        lo, hi = 0., 1.
        for i, b in enumerate(hull):
            a = hull[i - 1]; u, v = side(a, b, o), side(a, b, q)
            if u < 0 and v < 0: lo = 2; break
            if u < 0: lo = max(lo, u / (u - v))
            elif v < 0: hi = min(hi, u / (u - v))
        if lo >= hi: continue
        s, z = (tuple(o[k] + t * (q[k] - o[k]) for k in (0, 1)) for t in (lo, hi))
        if out and math.dist(out[-1][-1], s) < 1e-9: out[-1].append(z)
        else: out.append([s, z])
    return out


# ---------- 重叠的路径 ----------
def spans(parts, y, odd):
    """水平线 y 上涂了颜色的几段。odd：按奇偶算，否则按绕圈数算。"""
    hit = []
    for p in parts:
        a = p[-1]
        for b in p:
            if (a[1] <= y) != (b[1] <= y): hit.append((a[0] + (y - a[1]) / (b[1] - a[1]) * (b[0] - a[0]), 1 if b[1] > a[1] else -1))
            a = b
    hit.sort(); n, out = 0, []
    for (x, k), (z, _) in zip(hit, hit[1:]):
        n += k
        if (n % 2 if odd else n) and z > x: out.append((x, z))
    return out


def differ(groups, parts, tiny=.03):
    """逐组按奇偶涂（PowerPoint 的办法）和整个按绕圈数涂（SVG 的办法），样子是不是不同。"""
    ys = sorted({q[1] for p in parts for q in p}); rows = [(a + b) / 2 for a, b in zip(ys, ys[1:]) if b - a > 1e-3]; step = max(1, len(rows) // 120)
    for y in rows[::step]:
        ev = sorted([(x, i, d) for i, S in enumerate(([z for g in groups for z in spans(g, y, True)], spans(parts, y, False))) for a, b in S for x, d in ((a, 1), (b, -1))]); n = [0, 0]
        for (x, i, d), (z, *_) in zip(ev, ev[1:]):
            n[i] += d
            if (n[0] > 0) != (n[1] > 0) and z - x > tiny: return True
    return False


def loops(p):
    """一条自己交叉的闭合折线 → 几个不自交的圈，绕圈数加起来不变。"""
    n = len(p); E = [(p[i], p[(i + 1) % n]) for i in range(n)]; cuts = [[] for _ in E]
    if n > 700: raise Cannot("路径自己交叉，点又太多")
    for i, (a, b) in enumerate(E):
        for j in range(i + 2, n - (i == 0)):
            c, d = E[j]
            if max(a[0], b[0]) < min(c[0], d[0]) or max(c[0], d[0]) < min(a[0], b[0]) or max(a[1], b[1]) < min(c[1], d[1]) or max(c[1], d[1]) < min(a[1], b[1]): continue
            u, v, s, t = side(c, d, a), side(c, d, b), side(a, b, c), side(a, b, d)
            if (u > 0) == (v > 0) or (s > 0) == (t > 0): continue
            k = u / (u - v); q = (a[0] + k * (b[0] - a[0]), a[1] + k * (b[1] - a[1])); cuts[i].append((k, q)); cuts[j].append((s / (s - t), q))
    out, stack = [], []
    for (a, _), c in zip(E, cuts):
        for q in [a, *(q for _, q in sorted(c))]:
            if q in stack: k = stack.index(q); out.append(stack[k:]); del stack[k:]
            stack.append(q)
    return [q for q in [*out, stack] if len(q) > 2]


def layers(P):
    """SVG 默认把重叠处也涂满，PowerPoint 会挖空。涂出来一样 → None；不一样 → 拆成几层叠着涂。"""
    subs = []
    for c in P:
        if c[0] == "M": subs.append([])
        subs[-1].append(c)
    subs = [(q, f[0][0]) for q in subs if (f := flat(q)) and len(f[0][0]) > 2]; parts = [p for _, p in subs]
    if len(parts) == 1 and convex(parts[0]) or not differ([parts], parts): return None
    one = [x for q, p in subs for x in ([(q, p)] if not differ([[p]], [p]) else [([("M", *z[0]), *(("L", *k) for k in z[1:]), ("Z",)], z) for z in loops(p)])]
    size = lambda p: sum(p[i - 1][0] * q[1] - q[0] * p[i - 1][1] for i, q in enumerate(p)) / 2; way = max((size(p) for _, p in one), key=abs) > 0; box = lambda p: (min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p))
    out = [[x] for x in one if (size(x[1]) > 0) == way]
    for x in one:
        if (size(x[1]) > 0) == way: continue
        b = box(x[1]); home = next((g for g in out if (a := box(g[0][1]))[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3]), None)  # 反方向的圈是洞，跟着外圈走
        if home is None: out.append([x])
        else: home.append(x)
    if differ([[p for _, p in g] for g in out], parts): raise Cannot("重叠的路径")
    return [[c for q, _ in g for c in (q if q[-1][0] == "Z" else [*q, ("Z",)])] for g in out]


# ---------- 颜色 ----------
def color(s):
    """→ (RRGGBB, 不透明度)"""
    from PIL import ImageColor
    s = s.strip(); m = re.fullmatch(rf"rgba?\(\s*({NUM}%?)[\s,]+({NUM}%?)[\s,]+({NUM}%?)(?:\s*[,/]\s*({NUM}%?))?\s*\)", s); v = lambda t, top: float(t[:-1]) / 100 * top if t.endswith("%") else float(t)
    if s == "transparent": return "000000", 0.
    if m: return "%02X%02X%02X" % tuple(min(255, max(0, round(v(m[i], 255)))) for i in (1, 2, 3)), v(m[4], 1) if m[4] else 1.
    try: q = ImageColor.getrgb(s)
    except ValueError: raise Cannot(f"颜色“{s}”")
    return "%02X%02X%02X" % q[:3], q[3] / 255 if len(q) > 3 else 1.


def clr(c, a): return f'<a:srgbClr val="{c}">' + (f'<a:alpha val="{round(a * 1e5)}"/>' if a < .9995 else "") + "</a:srgbClr>"
def solid(c, a): return f"<a:solidFill>{clr(c, a)}</a:solidFill>"


def look(stops, t):
    if t <= stops[0][0]: return stops[0][1:]
    for (p, c, a), (q, d, b) in zip(stops, stops[1:]):
        if t <= q: k = (t - p) / (q - p) if q > p else 1; return "%02X%02X%02X" % tuple(round(int(c[i:i + 2], 16) * (1 - k) + int(d[i:i + 2], 16) * k) for i in (0, 2, 4)), a + (b - a) * k
    return stops[-1][1:]


def ramp(stops, t0, t1):
    """把渐变 t0..t1 这一段摊到 0–100%。"""
    mid = [((t - t0) / (t1 - t0), c, a) for t, c, a in stops if t0 < t < t1]
    mid = mid or [(.5, *look(stops, (t0 + t1) / 2))]  # 只有两色时 PowerPoint 换一种算法，中段偏亮，补一个中间色就一样了
    return "".join(f'<a:gs pos="{round(p * 1e5)}">{clr(c, a)}</a:gs>' for p, c, a in [(0, *look(stops, t0)), *mid, (1, *look(stops, t1))])


class Shapes:
    def __init__(s, root, shoot=None):
        """shoot(svg 文本) → 只有那个元素的透明 PNG。"""
        vb = [float(x) for x in root.get("viewBox").replace(",", " ").split()]; s.root, s.shoot, s.view = root, shoot, vb; s.n = 1; s.media, s.pictures, s.count, s.texts, s.rough, s.missing, s.boxes = [], [], 0, 0, set(), [], []
        s.ids = {x.get("id"): x for x in root.iter() if x.get("id")}; css = re.sub(r"/\*.*?\*/", "", "".join(x.text or "" for x in root.iter() if tag(x) == "style"), flags=re.S); s.css = []
        for k, (sel, b) in enumerate((x.strip(), b) for a, b in re.findall(r"([^{};]+)\{([^{}]*)\}", css) for x in a.split(",")):
            if sel and sel[0] != "@": s.css.append(((len(re.findall("#", sel)), len(re.findall(r"[.\[:]", sel)), len(re.findall(r"(?:^|[\s>+~])[a-z]", sel)), k), re.split(r"\s*[>+~\s]\s*", sel), pairs(b)))
        s.css.sort(key=lambda r: r[0]); s.rem, s.context = 16., {}
        try: s.rem = num(s.style(root, START, [root])["font-size"])
        except Cannot as x: raise FigError(f"最外层的 <svg>：转不了{x}")
        s.xml = "".join(x for x, _ in s.inner(root, s.style(root, START, [root]), (1, 0, 0, 1, -vb[0], -vb[1]), None, 1., 0., [root]))
        if s.count > 5000: s.rough.add(f"图形有 {s.count} 个，PowerPoint 打开和编辑会慢")

    def id(s):
        s.n += 1
        if s.n > 300000: raise FigError("图形超过 30 万个，转不了 PPT")
        return s.n

    def style(s, el, st, chain):
        """自己的样子。先属性，再 <style>，最后 style=""。"""
        own = {k: v for k, v in el.attrib.items() if k[0] != "{"}; em = num(st["font-size"])
        def put(d):
            for k, v in d.items():
                if k in ("rotate", "scale", "translate") or k in BOX and tag(el) not in ("svg", "text", "tspan"): raise Cannot(f"写在 CSS 里的 {k}")
                own.update(css_font(v, em) if k == "font" else {{"text-decoration-line": "text-decoration"}.get(k, k): v})
        for _, sel, d in s.css:
            if not re.search(r"[\[:]", "".join(sel)) and hits(el, sel[-1]):
                up = iter(chain[-2::-1])
                if all(any(hits(p, x) for p in up) for x in sel[-2::-1]): put({k: v.replace("!important", "").strip() for k, v in d.items()})
        put({k: v.replace("!important", "").strip() for k, v in pairs(el.get("style")).items()}); out = {k: own[k] if own.get(k, "inherit") != "inherit" else st.get(k) for k in KEEP}
        for k in ALONE: out[k] = own.get(k)
        if (z := out["font-size"]) != st.get("font-size"): out["font-size"] = str(SIZES.get(z) or em * {"smaller": 1 / 1.2, "larger": 1.2}.get(z, 0) or (float(z[:-3]) * s.rem if re.fullmatch(NUM + "rem", z) else num(z, em, em)))
        return {k: v for k, v in out.items() if v is not None}

    def ref(s, v):
        m = re.fullmatch(r"url\(\s*['\"]?#([^'\")]+)['\"]?\s*\)(.*)", (v or "").strip()); return s.ids.get(m[1].strip()) if m else None

    # ---------- 走一遍 ----------
    def inner(s, el, st, m, clip, op, soft, chain): return [r for c in el if isinstance(c.tag, str) and (c.tag[0] != "{" or c.tag.startswith("{http://www.w3.org/2000/svg}")) for r in s.walk(c, st, m, clip, op, soft, [*chain, c])]

    def walk(s, el, st, m, clip, op, soft, chain):
        """→ [(XML, 外框)]"""
        t = tag(el)
        if t in SKIP or t in QUIET: return []
        keep = (s.n, len(s.media), len(s.pictures), s.count, s.texts, set(s.rough), len(s.missing), len(s.boxes))
        try:
            st = s.style(el, st, chain)
            if st.get("display") == "none" or t not in ("g", "a", "use", "text", "switch") and st.get("visibility") in ("hidden", "collapse"): return []
            m = mul(m, s.turn(st)); a = min(1, max(0, num(st.get("opacity", 1), 1))); op *= a
            if op < .002: return []
            out = s.draw(el, t, st, m, clip, op, soft, chain)
            if a < .998 and mixed(s.boxes[keep[-1]:]): s.rough.add("半透明的组件或带边线的图形，重叠的地方会互相透出来：" + s.called(chain))
            return out
        except (Cannot, ValueError, ZeroDivisionError) as x:
            s.n, k, p, s.count, s.texts, s.rough, i, j = keep; del s.media[k:], s.pictures[p:], s.missing[i:], s.boxes[j:]
            return s.picture(el, chain, str(x))

    def called(s, chain): return next((x.get("id") for x in chain[::-1] if x.get("id")), tag(chain[-1]))

    def draw(s, el, t, st, m, clip, op, soft, chain):
        for k in ("mask", "mix-blend-mode"):
            if st.get(k, "none") not in ("none", "normal"): raise Cannot({"mask": "蒙版", "mix-blend-mode": "混合模式"}[k])
        if st.get("filter", "none") != "none":
            f = s.ref(st["filter"]); f = [] if f is None else list(f)
            if len(f) != 1 or tag(f[0]) != "feGaussianBlur" or not re.fullmatch(rf"\s*{NUM}\s*", f[0].get("stdDeviation", "")): raise Cannot("滤镜")
            soft = max(soft, float(f[0].get("stdDeviation")) * math.sqrt(abs(area(m))))
        if st.get("clip-path", "none") != "none": clip = s.clip(st["clip-path"], el, m, clip)
        if t in ("g", "a", "svg", "switch"):
            if t == "svg": raise Cannot("嵌套的 svg")
            if t == "switch":
                if any(c.get("systemLanguage") for c in el): raise Cannot("按语言切换的内容")
                c = [c for c in el if isinstance(c.tag, str) and tag(c) not in SKIP + QUIET and not c.get("requiredExtensions")]; c = next((c for c in c if tag(c) != "foreignObject"), c[0] if c else None); return [] if c is None else s.walk(c, st, m, clip, op, soft, [*chain, c])
            kids = s.inner(el, st, m, clip, op, soft, chain)
            return s.group(el.get("id"), kids) if len(kids) > 1 and (el.get("id") or el.get("data-comp") is not None) else [(s.name(x, el.get("id")) if len(kids) == 1 and el.get("id") else x, b) for x, b in kids]
        if t == "use":
            r = s.ids.get((el.get("href") or el.get(HREF) or "")[1:])
            if r is None or tag(r) == "symbol" or r in chain: raise Cannot("引用 symbol")
            return s.walk(r, st, mul(m, (1, 0, 0, 1, num(el.get("x", 0), s.view[2]), num(el.get("y", 0), s.view[3]))), clip, op, soft, [*chain, r])
        if soft and t in ("text", "image"): raise Cannot("模糊的文字或位图")
        if t == "text" and st.get("visibility") in ("hidden", "collapse") and not len(el): return []
        if t == "text": return s.text(el, st, m, clip, op, chain)
        if t == "image": return s.image(el, m, clip, op)
        if t in ("path", "rect", "circle", "ellipse", "line", "polyline", "polygon"): return s.shape(el, t, st, m, clip, op, soft)
        raise Cannot(f"<{t}>")

    def turn(s, st):
        m = matrix(st.get("transform")); o = st.get("transform-origin")
        if not st.get("transform") or not o: return m
        if st.get("transform-box", "view-box") != "view-box" or "%" in o + "%" * bool(re.search("[a-z]{3}", o)) and (s.view[0] or s.view[1]): raise Cannot("变换的基点")
        w = o.split() + ["50%"] * (len(o.split()) == 1); w = w[1::-1] if w[0] in ("top", "bottom") or w[1] in ("left", "right") else w
        x, y = (num({"left": 0, "top": 0, "center": "50%", "right": "100%", "bottom": "100%"}.get(v, v), s.view[2 + i]) for i, v in enumerate(w[:2])); return mul(mul((1, 0, 0, 1, x, y), m), (1, 0, 0, 1, -x, -y))

    def name(s, xml, i): return re.sub(r'(<p:cNvPr id="\d+" name=")[^"]*', lambda q: q[1] + escape(i), xml, count=1)

    def group(s, name, kids):
        if not kids: return []
        b = [f(k[1][i] for k in kids) for i, f in enumerate((min, min, max, max))]; pos = f'x="{e(b[0])}" y="{e(b[1])}"'; ext = f'cx="{max(1, e(b[2]) - e(b[0]))}" cy="{max(1, e(b[3]) - e(b[1]))}"'
        return [(f'<p:grpSp><p:nvGrpSpPr><p:cNvPr id="{s.id()}" name="{escape(name or "组")}"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off {pos}/><a:ext {ext}/><a:chOff {pos}/><a:chExt {ext}/></a:xfrm></p:grpSpPr>{"".join(k[0] for k in kids)}</p:grpSp>', tuple(b))]

    def clip(s, v, el, m, old):
        """裁剪区：几块互不重叠的凸多边形。"""
        c = s.ref(v)
        if c is None: raise Cannot("裁剪")
        if c.get("clipPathUnits") == "objectBoundingBox" or c.get("clip-path"): raise Cannot("裁剪")
        m = mul(m, matrix(c.get("transform"))); hulls = []
        if any(k in pairs(x.get("style")) for x in c.iter() for k in ("transform", "transform-origin", "clip-path", "display")) or any(x.get(k) for x in c for k in ("transform-origin", "clip-path", "display")): raise Cannot("裁剪")
        for x in c:
            if tag(x) in ("title", "desc"): continue
            if tag(x) not in ("path", "rect", "circle", "ellipse", "polygon"): raise Cannot("裁剪")
            for p, _ in flat(moved(outline(x, tag(x), s.view[2:]), mul(m, matrix(x.get("transform"))))):
                h = convex(p)
                if not h: raise Cannot("裁剪区不是凸的")
                hulls.append(h)
        size = lambda p: abs(sum(p[i - 1][0] * q[1] - q[0] * p[i - 1][1] for i, q in enumerate(p))) / 2
        if any(size(cut_fill(p, q)) > 1e-3 for i, p in enumerate(hulls) for q in hulls[:i]): raise Cannot("裁剪区互相重叠")
        return hulls if old is None else [h for p in hulls for q in old if (h := convex(cut_fill(p, q)))]

    # ---------- 图形 ----------
    def paint(s, v, st, a, m, own, box):
        """填充或线条的颜色。own：图形在自己坐标里的外框；box：页面上的外框。"""
        v = (v or "none").strip()
        if v.startswith("context-"): v = s.context.get(v[8:], "none")  # 箭头跟着线的颜色走
        if v == "currentColor": v = st.get("color", "#000")
        if v in ("none", "transparent") or a < .002: return None
        if not v.startswith("url("): c, k = color(v); return solid(c, a * k) if a * k >= .002 else None
        g = s.ref(v)
        if g is None:
            rest = v.partition(")")[2].strip(); return s.paint(rest, st, a, m, own, box) if rest else None
        if tag(g) not in ("linearGradient", "radialGradient"): raise Cannot("图案填充")
        line = [g]
        while (up := s.ids.get((line[-1].get("href") or line[-1].get(HREF) or "")[1:])) is not None and up not in line: line.append(up)
        get = lambda k, d: next((x.get(k) for x in line if x.get(k) is not None), d); stops, last = [], 0.
        for x in next((x for x in line if any(tag(q) == "stop" for q in x)), g):
            if tag(x) != "stop": continue
            q = s.style(x, {"font-size": "16"}, [x]); c, k = color(q.get("stop-color", "#000") if q.get("stop-color") != "currentColor" else st.get("color", "#000")); last = max(last, min(1, num(x.get("offset", 0), 1))); stops.append((last, c, k * num(q.get("stop-opacity", 1), 1) * a))
        if not stops: return None
        if len({x[1:] for x in stops}) == 1: return solid(*stops[0][1:]) if stops[0][2] >= .002 else None
        unit = get("gradientUnits", "objectBoundingBox") == "objectBoundingBox"
        if unit:
            if own[2] - own[0] < 1e-9 or own[3] - own[1] < 1e-9: return solid(*stops[-1][1:])  # 规范：外框是一条线就不画；取最后一色，免得丢线
            m = mul(m, (own[2] - own[0], 0, 0, own[3] - own[1], own[0], own[1]))
        G = mul(m, matrix(get("gradientTransform", ""))); size = lambda k, d, i: num(get(k, d), 1 if unit else s.view[i] if i < 4 else math.hypot(s.view[2], s.view[3]) / math.sqrt(2))
        if get("spreadMethod", "pad") != "pad": raise Cannot("重复的渐变")
        x0, y0, x1, y1 = box; W, H = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6); cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if tag(g) == "linearGradient":
            p = size("x1", "0%", 2), size("y1", "0%", 3); vx, vy = size("x2", "100%", 2) - p[0], size("y2", "0%", 3) - p[1]; k = vx * vx + vy * vy
            if k < 1e-18: return solid(*stops[-1][1:])
            I = inv(G); gx, gy = (I[0] * vx + I[1] * vy) / k, (I[2] * vx + I[3] * vy) / k; q = at(I, cx, cy); mid = ((q[0] - p[0]) * vx + (q[1] - p[1]) * vy) / k; half = (abs(gx) * W + abs(gy) * H) / 2
            return f'<a:gradFill rotWithShape="1"><a:gsLst>{ramp(stops, mid - half, mid + half)}</a:gsLst><a:lin ang="{round(math.degrees(math.atan2(gy, gx)) * 60000) % 21600000}" scaled="0"/></a:gradFill>'
        c = at(G, size("cx", "50%", 2), size("cy", "50%", 3)); r = size("r", "50%", 4) * math.sqrt(abs(area(G))); u, v2 = math.hypot(G[0], G[1]), math.hypot(G[2], G[3])
        if r < 1e-9: return solid(*stops[-1][1:])
        if max(u, v2) > 1.2 * min(u, v2) or abs(G[0] * G[2] + G[1] * G[3]) > .2 * u * v2: s.rough.add("椭圆形的放射渐变按正圆画，深浅过渡会略有不同")
        if min(W, H) < .02:  # 横平竖直的线：放射渐变落在线上就是一维的，按距离换成线性渐变
            n = 24; return '<a:gradFill rotWithShape="1"><a:gsLst>' + "".join(f'<a:gs pos="{round(i / n * 1e5)}">{clr(*look(stops, math.dist(c, (x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n)) / r))}</a:gs>' for i in range(n + 1)) + f'</a:gsLst><a:lin ang="{0 if W > H else 5400000}" scaled="0"/></a:gradFill>'
        if max(abs(c[0] - cx) / W, abs(c[1] - cy) / H) > 5000: raise Cannot("圆心离得太远的渐变")
        A, B = max(c[0] - x0, x1 - c[0], 1e-3), max(c[1] - y0, y1 - c[1], 1e-3); pc = lambda z: round(z * 1e5)
        return (f'<a:gradFill rotWithShape="1"><a:gsLst>{ramp(stops, 0, math.hypot(A, B) / r)}</a:gsLst><a:path path="circle"><a:fillToRect l="{pc((c[0] - x0) / W)}" t="{pc((c[1] - y0) / H)}" r="{pc((x1 - c[0]) / W)}" b="{pc((y1 - c[1]) / H)}"/></a:path>'
                f'<a:tileRect l="{pc((c[0] - A - x0) / W)}" t="{pc((c[1] - B - y0) / H)}" r="{pc((x1 - c[0] - A) / W)}" b="{pc((y1 - c[1] - B) / H)}"/></a:gradFill>')

    def shape(s, el, t, st, m, clip, op, soft):
        own = outline(el, t, s.view[2:]); P = moved(own, m); box = bounds(P)
        if not box: return []
        if max(map(abs, box)) > 50000: raise Cannot("远远超出页面")
        ob = bounds(own); k = math.sqrt(abs(area(m))); sw = num(st.get("stroke-width", 1), math.hypot(*s.view[2:]) / math.sqrt(2), num(st["font-size"])) * k; alpha = lambda n: op * min(1, max(0, num(st.get(n, 1), 1)))
        has = lambda n: (st.get(n) or "none") not in ("none", "transparent"); cut = None
        if clip is not None and not any(all(side(h[i - 1], b, q) > -1e-6 for i, b in enumerate(h) for c in P for q in zip(c[1::2], c[2::2])) for h in clip): cut = clip
        if has("stroke") and sw > 0:
            u, v = math.hypot(m[0], m[1]), math.hypot(m[2], m[3])
            if st.get("vector-effect", "none") != "none": raise Cannot("不随图缩放的线条")
            if max(u, v) > 1.1 * min(u, v) or abs(m[0] * m[2] + m[1] * m[3]) > .1 * u * v: s.rough.add("被拉伸或倾斜的线条，粗细按平均值画")
        name = el.get("id") or {"path": "形状", "rect": "矩形", "circle": "圆", "ellipse": "椭圆", "line": "线", "polyline": "折线", "polygon": "多边形"}[t]
        if cut is None: out = s.sp(name, P, s.preset(el, t, m), st, m, ob, sw, alpha("fill-opacity") if has("fill") and t != "line" else 0, alpha("stroke-opacity") if has("stroke") and sw > 0 else 0, soft)
        else:
            out = []; parts = flat(P)
            if has("fill") and t != "line": out += s.sp(name, [c for h in cut for p, _ in parts if len(q := cut_fill(p, h)) > 2 for c in [("M", *q[0]), *(("L", *z) for z in q[1:]), ("Z",)]], "", st, m, ob, sw, alpha("fill-opacity"), 0, soft)
            if has("stroke") and sw > 0: out += s.sp(name, [c for h in cut for p, z in parts for q in cut_line([*p, p[0]] if z else p, h) for c in [("M", *q[0]), *(("L", *y) for y in q[1:])]], "", st, m, ob, sw, 0, alpha("stroke-opacity"), soft)
        heads = s.markers(P, st, sw, k, clip, op) if t in ("path", "line", "polyline", "polygon") else []
        return s.group(name, out + heads) if heads and out else out + heads

    def preset(s, el, t, m):
        """横平竖直的矩形、圆角矩形、圆用 PowerPoint 自带的形状，改起来更顺手。"""
        if t not in ("rect", "circle", "ellipse") or abs(m[1]) + abs(m[2]) > 1e-9: return ""
        if t != "rect": return '<a:prstGeom prst="ellipse"><a:avLst/></a:prstGeom>'
        g = lambda k, i: num(el.get(k, 0), s.view[i]); w, h = g("width", 2) * abs(m[0]), g("height", 3) * abs(m[3]); rx, ry = (g("rx", 2) if el.get("rx") else g("ry", 3)) * abs(m[0]), (g("ry", 3) if el.get("ry") else g("rx", 2)) * abs(m[3])
        if min(rx, ry) <= 0: return '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        rx, ry = min(rx, w / 2), min(ry, h / 2)
        return f'<a:prstGeom prst="roundRect"><a:avLst><a:gd name="adj" fmla="val {round(rx / min(w, h) * 1e5)}"/></a:avLst></a:prstGeom>' if abs(rx - ry) < .02 * rx else ""

    def sp(s, name, P, preset, st, m, own, sw, fa, sa, soft):
        box = bounds(P)
        if not box: return []
        if soft and min(box[2] - box[0], box[3] - box[1]) + (sw if sa else 0) < 2 * soft: s.rough.add("比模糊范围还小的图形会偏淡")
        if soft and fa: P = moved(P, mul((1, 0, 0, 1, (box[0] + box[2]) / 2, (box[1] + box[3]) / 2), mul((1 + 6.4 * soft / max(box[2] - box[0], 1e-3), 0, 0, 1 + 6.4 * soft / max(box[3] - box[1], 1e-3), 0, 0), (1, 0, 0, 1, -(box[0] + box[2]) / 2, -(box[1] + box[3]) / 2)))); box = bounds(P)
        fill = s.paint(st.get("fill"), st, fa, m, own, box); line = s.paint(st.get("stroke"), st, sa, m, own, box)
        if not fill and not line: return []
        x0, y0 = e(box[0]), e(box[1]); W, H = max(1, e(box[2]) - x0), max(1, e(box[3]) - y0); ln = "<a:ln><a:noFill/></a:ln>"; w = sw if line else 0
        if soft: w += 6.4 * soft if line else 0  # 先向外放大，软边再往里收，边的位置不变
        if line:
            cap = {"round": "rnd", "square": "sq"}.get(st.get("stroke-linecap"), "flat"); join = {"round": "<a:round/>", "bevel": "<a:bevel/>"}.get("round" if soft else st.get("stroke-linejoin"), f'<a:miter lim="{round(num(st.get("stroke-miterlimit", 4)) * 1e5)}"/>'); dash = ""
            d = [num(v, math.hypot(*s.view[2:]) / math.sqrt(2)) * math.sqrt(abs(area(m))) for v in re.split(r"[\s,]+", (st.get("stroke-dasharray") or "none").strip()) if v and v != "none"]
            if d and sum(d) > 0 and w: d = d * (1 + len(d) % 2); dash = "<a:custDash>" + "".join(f'<a:ds d="{min(2 * 10 ** 9, max(1, round(a / w * 1e5)))}" sp="{min(2 * 10 ** 9, max(1, round(b / w * 1e5)))}"/>' for a, b in zip(d[::2], d[1::2])) + "</a:custDash>"
            if dash and num(st.get("stroke-dashoffset", 0), 0): s.rough.add("虚线从哪一段开始")
            ln = f'<a:ln w="{min(20116800, max(1, e(w)))}" cap="{cap}">{line}{dash}{join}</a:ln>'
        if not preset:
            pt = lambda x, y: f'<a:pt x="{e(x) - x0}" y="{e(y) - y0}"/>'; draw = lambda P, how="": f'<a:path w="{W}" h="{H}"{how}>' + "".join("<a:close/>" if c[0] == "Z" else f"<a:{k}>{''.join(pt(c[i], c[i + 1]) for i in range(1, len(c), 2))}</a:{k}>" for c in P for k in [{"M": "moveTo", "L": "lnTo", "C": "cubicBezTo"}.get(c[0])]) + "</a:path>"
            many = layers(P) if fill and st.get("fill-rule", "nonzero") != "evenodd" else None
            if many and len(many) > 1 and "<a:alpha" in fill: raise Cannot("半透明的重叠路径")
            preset = f'<a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/><a:rect l="0" t="0" r="r" b="b"/><a:pathLst>' + ("".join(draw(q, ' stroke="0"') for q in many) + (draw(P, ' fill="none"') if line else "") if many else draw(P, "" if fill else ' fill="none"')) + "</a:pathLst></a:custGeom>"
        s.count += 1; s.boxes += [tuple(box)] * (2 if fill and w > .3 else 1); effect = f'<a:effectLst><a:softEdge rad="{e(3.7 * soft)}"/></a:effectLst>' if soft else ""
        return [(f'<p:sp><p:nvSpPr><p:cNvPr id="{s.id()}" name="{escape(name)}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{x0}" y="{y0}"/><a:ext cx="{W}" cy="{H}"/></a:xfrm>{preset}{fill or "<a:noFill/>"}{ln}{effect}</p:spPr></p:sp>', box)]

    def markers(s, P, st, sw, k0, clip, op):
        """箭头：照 <marker> 画成普通形状。"""
        want = {k: s.ref(st.get(f"marker-{k}")) for k in ("start", "mid", "end")}
        if not any(x is not None for x in want.values()): return []
        V, cur, first = [], None, None  # [点, 来的方向, 去的方向]
        for c in P:
            if c[0] == "M" and V and c[1:] == cur: first = cur; continue
            if c[0] == "M": cur = first = c[1:]; V.append([cur, None, None]); continue
            pts = [cur, first] if c[0] == "Z" else [cur, *zip(c[1::2], c[2::2])]; way = lambda a: next(((q[0] - a[0][0], q[1] - a[0][1]) for q in a[1:] if math.dist(q, a[0]) > 1e-6), None); go, come = way(pts), way(pts[::-1])
            if go is None: continue
            V[-1][2] = V[-1][2] or go; cur = pts[-1]; V.append([cur, (-come[0], -come[1]), None])
        out = []
        for i, (p, a, b) in enumerate(V):
            k = "start" if i == 0 else "end" if i == len(V) - 1 else "mid"; g = want[k]
            if g is None: continue
            u = [(math.cos(q), math.sin(q)) for d in (a, b) if d for q in [math.atan2(d[1], d[0])]]; turn = math.atan2(sum(q[1] for q in u), sum(q[0] for q in u)) if u else 0; o = g.get("orient", "0")
            if o == "auto-start-reverse" and k == "start": turn += math.pi
            elif not o.startswith("auto"): turn = math.radians(num(o.removesuffix("deg")))
            size = sw if g.get("markerUnits", "strokeWidth") == "strokeWidth" else k0; vb = [float(x) for x in (g.get("viewBox") or "").replace(",", " ").split()]; mw, mh = num(g.get("markerWidth", 3)), num(g.get("markerHeight", 3)); z = min(mw / vb[2], mh / vb[3]) if len(vb) == 4 else 1
            if g.get("preserveAspectRatio", "xMidYMid") not in ("xMidYMid", "xMidYMid meet"): raise Cannot("拉伸的箭头")
            m = mul(mul((1, 0, 0, 1, *p), (math.cos(turn), math.sin(turn), -math.sin(turn), math.cos(turn), 0, 0)), mul((size * z, 0, 0, size * z, 0, 0), (1, 0, 0, 1, -num(g.get("refX", 0)), -num(g.get("refY", 0)))))
            base = s.style(g, START, [g]); view, near = s.view, clip
            if base.get("overflow", "hidden") not in ("visible", "auto"):  # 超出箭头框的部分不画
                a, b = (vb[0] + vb[2] / 2 - mw / z / 2, vb[1] + vb[3] / 2 - mh / z / 2) if len(vb) == 4 else (0, 0); h = convex([at(m, x, y) for x, y in ((a, b), (a + mw / z, b), (a + mw / z, b + mh / z), (a, b + mh / z))]); near = [h] if clip is None else [q for c in clip if (q := convex(cut_fill(h, c)))]
            old, s.context, s.view = s.context, {n: st.get(n, "none") for n in ("fill", "stroke")}, vb or [0, 0, mw, mh]
            try: out += s.inner(g, base, m, near, op, 0., [g])
            finally: s.view, s.context = view, old
        return out

    # ---------- 图片 ----------
    def pic(s, png, ext, box, name, a=1.):
        s.media.append((png, ext)); s.boxes.append(tuple(box)); x0, y0, x1, y1 = box; fade = f'<a:alphaModFix amt="{round(a * 1e5)}"/>' if a < .9995 else ""
        return [(f'<p:pic><p:nvPicPr><p:cNvPr id="{s.id()}" name="{escape(name)}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="img{len(s.media)}">{fade}</a:blip><a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr><a:xfrm><a:off x="{e(x0)}" y="{e(y0)}"/>'
                 f'<a:ext cx="{max(1, e(x1 - x0))}" cy="{max(1, e(y1 - y0))}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>', tuple(box))]

    def image(s, el, m, clip, op):
        d = re.fullmatch(r"data:image/(png|jpe?g);base64,(.*)", (el.get("href") or el.get(HREF) or "").strip(), re.S)
        if not d: raise Cannot("没有嵌进来的位图")
        if clip is not None or abs(m[1]) + abs(m[2]) > 1e-9 or m[0] <= 0 or m[3] <= 0: raise Cannot("位图被裁剪或旋转")
        from PIL import Image
        try: b = base64.b64decode(d[2]); iw, ih = Image.open(io.BytesIO(b)).size
        except (OSError, ValueError, SyntaxError): raise FigError(f"位图“{el.get('id') or '没有名字'}”打不开，换一张再导出")
        x, y, w, h = (num(el.get(k, v), s.view[i]) for k, v, i in (("x", 0, 2), ("y", 0, 3), ("width", iw, 2), ("height", ih, 3))); fit = el.get("preserveAspectRatio", "xMidYMid").split()
        if fit[-1] == "slice": raise Cannot("位图被裁剪")
        if fit[0] != "none":
            k = min(w / iw, h / ih); f = {"Min": 0, "Mid": .5, "Max": 1}; x += (w - iw * k) * f[fit[0][1:4]]; y += (h - ih * k) * f[fit[0][5:8]]; w, h = iw * k, ih * k
        s.pictures.append({"id": el.get("id") or "image", "why": "本来就是位图"}); return s.pic(b, "png" if d[1] == "png" else "jpeg", (*at(m, x, y), *at(m, x + w, y + h)), el.get("id") or "位图", op)

    def picture(s, el, chain, why):
        """转不了的元素单独画成透明小图，放回原位。"""
        if chain[0] is not s.root or any(b not in list(a) for a, b in zip(chain, chain[1:])): raise Cannot(why)  # 在 <use>、箭头里面：退到引用它的那个元素
        name = s.called(chain); s.pictures.append({"id": name, "why": why})
        if s.shoot is None: raise FigError(f"{name} 里有 PowerPoint 没有的画法（{why}）")
        from PIL import Image
        one = el
        for a in chain[-2::-1]: q = ET.Element(a.tag, a.attrib); q.append(one); one = q
        inside = set(el.iter()); more = [x for x in s.root.iter() if tag(x) in SKIP and x not in inside]; have = {y for x in more for y in x.iter()} | inside; todo = [el]
        while todo:  # 引用的东西可能就画在图里，不在 <defs>
            for x in todo.pop().iter():
                for i in re.findall(r"url\(\s*['\"]?#([^'\")]+)", " ".join(x.attrib.values())) + [(x.get("href") or x.get(HREF) or "#")[1:]]:
                    if (y := s.ids.get(i)) is not None and y not in have: have.update(y.iter()); more.append(y); todo.append(y)
        box = ET.SubElement(one, el.tag[:el.tag.find("}") + 1] + "defs"); box.extend(more)
        im = Image.open(io.BytesIO(s.shoot(ET.tostring(one, encoding="unicode")))).convert("RGBA"); b = im.getchannel("A").getbbox()
        if not b: s.missing.append(s.pictures.pop()); return []  # 链接的位图、网页文字会这样；也可能本来就看不见
        k = s.view[2] / im.width; f = io.BytesIO(); im.crop(b).save(f, "PNG", optimize=True); return s.pic(f.getvalue(), "png", [v * k for v in b], f"{name}（图片）")

    # ---------- 文字 ----------
    def text(s, el, st, m, clip, op, chain):
        if any(x.get(k) for x in el.iter() for k in ("textLength", "rotate")) or any(tag(x) not in ("text", "tspan", "title", "a") for x in el.iter()): raise Cannot("沿曲线、逐字转向或限定长度的文字")
        if st.get("writing-mode", "horizontal-tb") not in ("horizontal-tb", "lr-tb", "lr"): raise Cannot("竖排文字")
        if area(m) <= 0: raise Cannot("镜像的文字")
        u, v = math.hypot(m[0], m[1]), math.hypot(m[2], m[3])
        if max(u, v) > 1.03 * min(u, v) or abs(m[0] * m[2] + m[1] * m[3]) > .03 * u * v: raise Cannot("拉伸或倾斜的文字")
        one = lambda c, k, z: None if c.get(k) is None else num(re.split(r"[\s,]+", c.get(k).strip())[0], s.view[2 + (k[-1] == "y")], num(z["font-size"]))
        if any(len(re.split(r"[\s,]+", (x.get(k) or "0").strip())) > 1 for x in el.iter() for k in ("x", "y", "dx", "dy")): raise Cannot("逐字定位的文字")
        keep = el.get("{http://www.w3.org/XML/1998/namespace}space") == "preserve" or st.get("white-space", "normal").startswith(("pre", "break-spaces")); lines = [{"x": (one(el, "x", st) or 0.) + (one(el, "dx", st) or 0.), "y": (one(el, "y", st) or 0.) + (one(el, "dy", st) or 0.), "st": st, "runs": []}]; low = [0.]
        def add(t, q, up):
            if t: lines[-1]["runs"].append([t if keep else re.sub(r"[ \t\r\n]+", " ", t), q, up - low[0]])  # 升了多少：dy 往下，baseline-shift 往上
        def push(d):
            """dx：前一个字后面多空一点；前面没有字就整行挪。"""
            R = lines[-1]["runs"]
            if not d: return
            if not "".join(r[0] for r in R).strip(" "): lines[-1]["x"] += d; return
            t, q, up = R.pop(); gap = 0 if q.get("letter-spacing", "normal") == "normal" else num(q["letter-spacing"], None, num(q["font-size"])); R += [[t[:-1], q, up]] * (len(t) > 1) + [[t[-1], {**q, "letter-spacing": str(gap + d)}, up]]
        def run(x, q, up, ch):
            add(x.text, q, up)
            for c in x:
                if not isinstance(c.tag, str) or tag(c) == "title": add(c.tail, q, up); continue
                r = s.style(c, q, [*ch, c]); cx, cy, dx, dy = one(c, "x", r), one(c, "y", r), one(c, "dx", r) or 0, one(c, "dy", r) or 0; u = up
                if r.get("display") == "none": add(c.tail, q, up); continue
                if cx is not None or cy is not None:
                    if cx is None: raise Cannot("只给了 y 的文字")
                    lines.append({"x": cx + dx, "y": (cy if cy is not None else lines[-1]["y"] + low[0]) + dy, "st": r, "runs": []}); low[0] = u = 0.
                else: low[0] += dy; push(dx)
                b = r.get("baseline-shift", "baseline"); u += {"baseline": 0, "sub": -.5, "super": .5}[b] * tall(family(r)) * num(r["font-size"]) if b in ("baseline", "sub", "super") else num(b, num(q["font-size"]), num(q["font-size"]))  # Chrome 按它自己字体行高的一半升降
                run(c, r, u, [*ch, c]); add(c.tail, q, up)
        run(el, st, 0., chain); out = []
        for L in lines:
            R = L["runs"]
            if not keep and R:
                for p, q in zip(R, R[1:]):
                    if p[0].endswith(" ") or not p[0]: q[0] = q[0].lstrip(" ")
                R[0][0] = R[0][0].lstrip(" "); R[-1][0] = R[-1][0].rstrip(" ")
            R = [r for r in R if r[0]]
            if "".join(r[0] for r in R).strip(): out += s.line(L, R, m, op, clip)
        return s.group(el.get("id") or "文字", out) if len(out) > 1 else out

    def line(s, L, R, m, op, clip):
        k = math.sqrt(area(m)); big = max(R, key=lambda r: (num(r[1]["font-size"]), abs(r[2]) < 1e-9)); base = big[2]; size = num(big[1]["font-size"]); runs, w = [], 0.
        for t, q, up in R:
            if q.get("visibility") in ("hidden", "collapse"): raise Cannot("藏了一部分的文字")
            for n, ok in (("word-spacing", ("normal", "0", "0px")), ("text-transform", ("none",)), ("font-variant", ("normal",))):
                if q.get(n, ok[0]) not in ok: raise Cannot(f"文字的 {n}")
            deco = (q.get("text-decoration") or "none").split(); deco = ' u="sng"' * ("underline" in deco) + ' strike="sngStrike"' * ("line-through" in deco)
            z = num(q["font-size"]); f = family(q); shift = (up - base) / z / 1.5; bold = q.get("font-weight", "400") in ("bold", "bolder") or q.get("font-weight", "").isdigit() and int(q["font-weight"]) >= 600
            gap = 0 if q.get("letter-spacing", "normal") == "normal" else num(q["letter-spacing"], None, z); w += width(t, f, bold) * z + gap * len(t); small = abs(shift) > .02
            a = op * min(1, max(0, num(q.get("fill-opacity", 1), 1))); v = q.get("fill", "#000"); fill = s.paint(v, q, a, ONE, (0, 0, 1, 1), (0, 0, 1, 1)) or "<a:noFill/>"
            if (q.get("stroke") or "none") != "none" and num(q.get("stroke-width", 1), 1, 1) > 0: s.rough.add("文字的描边没有带过去")
            runs.append(f'<a:r><a:rPr lang="zh-CN" altLang="en-US" sz="{max(100, round(z * k * 7200 / 25.4 * (1.5 if small else 1)))}" b="{int(bold)}" i="{int(q.get("font-style") in ("italic", "oblique"))}"' + (f' spc="{round(gap * k * 7200 / 25.4)}"' if gap else "") + (f' baseline="{round(shift * 1e5)}"' if small else "")  # 有升降的字 PowerPoint 会自己缩到三分之二，升降按没缩的字号算
                        + deco + f' dirty="0">{fill}<a:latin typeface="{escape(f)}"/><a:ea typeface="{escape(f)}"/><a:cs typeface="{escape(f)}"/></a:rPr><a:t>{escape(t, False)}</a:t></a:r>')
        f0 = (big[1].get("font-family") or "").lower(); top = 1.012 if re.search("simsun|simhei|宋体|黑体", f0) and "雅黑" not in f0 else .965; b = L["st"].get("dominant-baseline", "auto"); y = L["y"] - base + size * {"middle": .26, "central": .35, "hanging": .8, "text-before-edge": .9}.get(b, 0)
        an = L["st"].get("text-anchor", "start"); w += .02 * size; h = 1.32 * size; x = L["x"] - w * {"middle": .5, "end": 1}.get(an, 0); y -= top * size; c = at(m, x + w / 2, y + h / 2); q = [at(m, *p) for p in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))]; box = min(p[0] for p in q), min(p[1] for p in q), max(p[0] for p in q), max(p[1] for p in q)
        if clip is not None and not any(all(side(g[i - 1], z, p) > -1e-6 for i, z in enumerate(g) for p in q) for g in clip): raise Cannot("文字被裁掉一部分")
        if max(map(abs, box)) > 50000: raise Cannot("远远超出页面")
        w, h = w * k, h * k; turn = round(math.degrees(math.atan2(m[1], m[0])) * 60000) % 21600000; s.texts += 1; s.boxes.append(box); t = "".join(r[0] for r in R).strip()
        return [(f'<p:sp><p:nvSpPr><p:cNvPr id="{s.id()}" name="{escape("文字 " + t[:16])}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm' + (f' rot="{turn}"' if turn else "") + f'><a:off x="{e(c[0] - w / 2)}" y="{e(c[1] - h / 2)}"/><a:ext cx="{max(1, e(w))}" cy="{e(h)}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
                 f'<p:txBody><a:bodyPr wrap="none" lIns="0" tIns="0" rIns="0" bIns="0" anchor="t"><a:noAutofit/></a:bodyPr><a:lstStyle/><a:p><a:pPr algn="{dict(middle="ctr", end="r").get(an, "l")}"/>{"".join(runs)}</a:p></p:txBody></p:sp>', box)]


FACES = {}


def family(q): return next((GENERIC.get(x, x) for x in (y.strip().strip("'\"") for y in (q.get("font-family") or "Arial").split(",")) if x), "Arial")


def face(name, bold):
    """本机的字体文件 → (字形表, 宽度, 每字高的单位数, 行高)；没有就是 None。"""
    key = name.lower(), int(bold)
    if key not in FACES:
        try:
            from .check import font_faces
            if None not in FACES: FACES[None] = font_faces()
            F = FACES[None].get({"微软雅黑": "microsoft yahei"}.get(key[0], key[0]), []); f = next((f for st, f in F if st == (key[1], 0)), F[0][1] if F else None); n = f and f["head"].unitsPerEm; FACES[key] = f and (f.getBestCmap(), f["hmtx"], n, (f["hhea"].ascent - f["hhea"].descent) / n)
        except Exception: FACES[key] = None
    return FACES[key]


def tall(name): f = face(name, False); return f[3] if f else 1.117


def width(t, name, bold):
    """文本框的宽度，只影响选框大小：有字体文件就照它量，没有就估。"""
    f = face(name, bold); return sum(f[1][f[0][ord(c)]][0] / f[2] if f and ord(c) in f[0] else 1 if ord(c) > 0x2e80 else .56 for c in t)
