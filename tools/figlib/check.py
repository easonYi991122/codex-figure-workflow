"""一张 SVG（viewBox 单位 mm）的自动检查：真实浏览器里量文字和像素间距。
版面用 data-gap 标在组或元素上：
  item  组件或文字：两两之间、到画布边至少 --min mm
  frame 面板、分区、盒子：里面的 item 离它的边至少 --min mm。标在组上时，组里第一个形状是框本身，其余要各自标记，否则报“未标记”
  link  箭头、引线、括号：离文字至少 --min 的一半；可以碰组件，碰到什么列在 links_touch（重叠 mm2）里，用眼看
  bg    背景、装饰：不量
同一个 item 里的部件之间不量。“空元素”＝标了但太淡或看不见。
data-gap-ok="id1 id2"（写在任一方）＝两者故意挨着或重叠，只列出、不算问题；对画布边写 canvas。
SVG 要自带全部内容：图片内嵌成 data:，不引用外部文件。"""
import glob, hashlib, io, json, math, os, re, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import binary_fill_holes, distance_transform_edt as edt
from .core import EXAMPLES, FIGURES, MIN_MM, FigError, limits, lock, replace, safe_out, sha256, show, write_atomic, write_json
from .render import render

Image.MAX_IMAGE_PIXELS = 80_000_000  # 和 render_page.js 的上限一致
PPMM = 14
LABELS = {"fonts": "缺字体", "missing_glyphs": "字体里没有的字", "below_min_pt": "字太小", "text_overlaps": "文字重叠", "out_of_canvas": "文字出界",
          "duplicate_ids": "重复 id", "render_problems": "渲染异常", "unsupported": "不能用的内容（脚本、foreignObject、外部文件）",
          "to_fix": "间距不足", "unmarked": "没标 data-gap", "empty": "空元素"}


# ---------- 字体 ----------
def font_files():
    if sys.platform == "win32": ds = [os.path.expandvars(r"%WINDIR%\Fonts"), os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Fonts")]
    elif sys.platform == "darwin": ds = ["/System/Library/Fonts", "/Library/Fonts", os.path.expanduser("~/Library/Fonts")]
    else: ds = ["/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts"), os.path.expanduser("~/.local/share/fonts")]
    return [f for d in ds for f in glob.glob(d + "/**/*", recursive=True) if f.lower().endswith((".ttf", ".ttc", ".otf"))]


def font_faces():
    """家族名（小写）-> [((粗, 斜), 字体)]"""
    from fontTools.ttLib import TTCollection, TTFont
    fam = {}
    for f in font_files():
        try:
            for t in TTCollection(f, lazy=True).fonts if f.lower().endswith("ttc") else [TTFont(f, lazy=True)]:
                n, o = t["name"], t["OS/2"]; st = (int(bool(o.fsSelection & 32)), int(bool(o.fsSelection & 1)))
                for q in {(n.getDebugName(1) or "").lower(), (n.getDebugName(16) or "").lower()} - {""}: fam.setdefault(q, []).append((st, t))
        except Exception: pass  # 坏字体文件跳过
    return fam


def missing_glyphs(T):
    fam, out, memo = font_faces(), [], {}
    for t in T:
        for key, s in t.pop("chars").items():
            f, b, i = key.rsplit("|", 2); L = fam.get(f.lower())
            if not L: continue  # 没装的家族在“缺字体”里报
            if key not in memo: memo[key] = set().union(*(set(x.getBestCmap() or {}) for x in [x for st, x in L if st == (int(b), int(i))] or [x for _, x in L]))
            bad = sorted({c for c in s if ord(c) > 32 and not c.isspace() and ord(c) not in memo[key]})
            if bad: out.append(f"{t['text']}（{f}）：" + " ".join(f"{c} U+{ord(c):04X}" for c in bad))
    return out


# ---------- 文字和渲染 ----------
def render_problems(im, T, vb):
    """整图几乎单色；文字框里只有一种颜色（看不见或被盖住）；文字框几乎被字色填满（黑块）。"""
    a = np.asarray(im.convert("RGB")).astype("i2"); out = []; k = im.width / vb[2]
    same = lambda p, c: float((np.abs(p - np.asarray(c, "i2")).max(-1) <= 12).mean())
    small = a[::4, ::4].reshape(-1, 3)
    if same(small, np.median(small, 0)) > .998 and same(a, np.median(small, 0)) > .998: out.append("整图几乎只有一种颜色")
    for t in T:
        x0, y0, x1, y1 = (int(round(v * k)) for v in (t["x"] - vb[0], t["y"] - vb[1], t["x"] + t["w"] - vb[0], t["y"] + t["h"] - vb[1]))
        p = a[max(y0, 0):max(y1, 0), max(x0, 0):max(x1, 0)].reshape(-1, 3)
        if len(p) < 16: continue
        if same(p, np.median(p, 0)) > (.998 if t["approx"] else .99): out.append(f"文字看不见或是一整块颜色：{t['text']}"); continue
        rgb = re.match(r"rgb\((\d+), ?(\d+), ?(\d+)\)", t["fill"] or "")
        if rgb and same(p, [int(v) for v in rgb.groups()]) > .7: out.append(f"文字成了色块：{t['text']}")
    return out


def measure(q, im, min_pt, near_mm=.4):
    T, vb = q["texts"], q["vb"]; glyphs = missing_glyphs(T); over, near, out = [], [], []
    for n, t in enumerate(T):
        if len(over) + len(near) > 500: break  # 已经够说明问题，再列只占内存
        for c in ("x", "y", "w", "h", "pt"): t[c] = round(t[c], 3)
        if t["x"] < vb[0] or t["y"] < vb[1] or t["x"] + t["w"] > vb[0] + vb[2] or t["y"] + t["h"] > vb[1] + vb[3]: out.append(t["text"])
        for u in T[:n]:
            dx = max(t["x"], u["x"]) - min(t["x"] + t["w"], u["x"] + u["w"]); dy = max(t["y"], u["y"]) - min(t["y"] + t["h"], u["y"] + u["h"])
            if u["id"] == t["id"]:  # 同一段文字的两行：行距小时外框本来就会搭一点，叠掉一半才算
                if not t["approx"] and -dx > .5 * min(t["w"], u["w"]) and -dy > .5 * min(t["h"], u["h"]): over.append({"a": u["text"], "b": t["text"], "approx": False, "dx": round(-dx, 2), "dy": round(-dy, 2)})
                continue
            r = {"a": u["text"], "b": t["text"], "approx": t["approx"] or u["approx"]}
            if dx < 0 and dy < 0: over.append({**r, "dx": round(-dx, 2), "dy": round(-dy, 2)})
            elif max(dx, dy) < near_mm: near.append({**r, "gap_mm": round(max(dx, dy), 2)})
    problems = {"fonts": sorted({t["font"] for t in T if not t["font_ok"]}), "missing_glyphs": glyphs,
                "below_min_pt": [f"{t['text']} {t['pt']:.1f} pt" for t in T if t["pt"] < min_pt - .01], "text_overlaps": [r for r in over if not r["approx"]],
                "out_of_canvas": out, "duplicate_ids": q["dup"], "render_problems": render_problems(im, T, vb), "unsupported": q["unsupported"]}
    return {"ok": not any(problems.values()), "canvas_mm": vb[2:], "min_pt": min_pt, "fonts_used": sorted({t["font"] for t in T}),
            "min_font_pt": min((t["pt"] for t in T), default=None), **problems, "check_by_eye": [r for r in over if r["approx"]], "text_gaps_below": near, "texts": T}


# ---------- 间距 ----------
def meet(p, u, pad=0):
    """两个外框（p 先放宽 pad）的公共部分；没有就是 None。"""
    y0, x0, y1, x1 = max(p[0] - pad, u[0]), max(p[1] - pad, u[1]), min(p[2] + pad, u[2]), min(p[3] + pad, u[3])
    return (y0, x0, y1, x1) if y0 <= y1 and x0 <= x1 else None


def cut(u, b): y, x = u["box"][:2]; return u["m"][b[0] - y:b[2] - y + 1, b[1] - x:b[3] - x + 1]


def gaps(q, out, min_mm, png):
    """item 和 link 只留外框里的一小块，距离用到时才算、算完就放：图大、单元多也不占多少内存。"""
    vb, (W, H), U, empty = q["vb"], q["gap"], [u for u in q["units"] if u["kind"] != "bg"], []; full = sum(u["kind"] == "frame" for u in U) * W * H; budget = 1e9
    if full > budget: raise FigError(f"框太多，画布又大，量不了间距：{full / W / H:.0f} 个框。只给真正的面板标 frame")
    for i, u in enumerate(q["units"]):
        if u["kind"] == "bg": continue
        m = np.unpackbits(np.frombuffer((out / f"mask_{i}.bin").read_bytes(), "u1"), count=W * H).reshape(H, W).astype(bool); y, x = np.nonzero(m.any(1))[0], np.nonzero(m.any(0))[0]
        if not len(y): empty.append(u["id"]); u["m"] = None; continue
        u["box"] = b = int(y[0]), int(x[0]), int(y[-1]), int(x[-1]); full += (b[2] - b[0] + 1) * (b[3] - b[1] + 1) * (u["kind"] != "frame")
        if full > budget: raise FigError("标了 data-gap 的单元又多又大，量不了间距。背景和铺满画布的装饰标成 bg")
        u["m"] = binary_fill_holes(m) if u["kind"] == "frame" else m[b[0]:b[2] + 1, b[1]:b[3] + 1].copy()  # 只有轮廓的框先填实
    U = [u for u in U if u["m"] is not None]; items, frames, links = ([u for u in U if u["kind"] == k] for k in ("item", "frame", "link"))
    mm = lambda d: round(max(0., (float(d) - 1) / PPMM), 2); short = lambda g, need: g < need - .02  # 一个像素是 0.07 mm，差一点点不算
    pad = math.ceil(min_mm * PPMM) + 3
    # 后画的框盖住先画的
    top = np.zeros((H, W), bool)
    for f in reversed(frames): m = f["m"]; f["m"] = m & ~top; top |= m
    del top
    res, n = [], 0; okd = lambda p, r: r["id"] in p["ok"] or p["id"] in r["ok"]; touch = {l["id"]: {} for l in links}

    def add(kind, a, b, gap, pos, ok):
        res.append({"type": kind, "a": a, "b": b, "gap_mm": gap, "at_mm": [round(pos[1] / PPMM + vb[0], 1), round(pos[0] / PPMM + vb[1], 1)], "allowed": ok})
    for i, p in enumerate(items):
        y0, x0, y1, x1 = p["box"]; dist = None

        def near(u):
            """u 到 p 的最近距离（像素）和位置；比 pad 远就是 None。"""
            nonlocal dist
            b = meet(p["box"], u["box"], pad)
            if not b: return None
            y, x = np.nonzero(cut(u, b))
            if not len(y): return None
            if dist is None: dist = edt(np.pad(~p["m"], pad, constant_values=True)).astype("f4")
            d = dist[y + b[0] - y0 + pad, x + b[1] - x0 + pad]; k = int(d.argmin()); return d[k], (int(y[k]) + b[0], int(x[k]) + b[1])
        for r in items[i + 1:]:
            n += 1; c = near(r)
            if c and short(mm(c[0]), min_mm): add("overlap" if c[0] == 0 else "gap", p["id"], r["id"], mm(c[0]), c[1], okd(p, r))
        e = min(y0, x0, H - 1 - y1, W - 1 - x1) / PPMM; n += 1
        if short(e, min_mm): add("canvas_edge", p["id"], "canvas", round(float(e), 2), ((y0 + y1) / 2, (x0 + x1) / 2), "canvas" in p["ok"])
        for l in links:
            if p["text"]:
                n += 1; c = near(l)
                if c and short(mm(c[0]), min_mm / 2): add("link_over_text" if c[0] == 0 else "link_near_text", l["id"], p["id"], mm(c[0]), c[1], okd(p, l))
            b = meet(p["box"], l["box"]); s = int((cut(p, b) & cut(l, b)).sum()) if b else 0
            if s: touch[l["id"]][p["id"]] = round(s / PPMM ** 2, 2)
    for f in frames:
        inner = edt(np.pad(f["m"], 1))[1:-1, 1:-1].astype("f4")
        for p in items:
            y0, x0, y1, x1 = p["box"]; box = np.s_[y0:y1 + 1, x0:x1 + 1]; inside = f["m"][box][p["m"]]; c = inside.mean()
            if c < .005: continue
            n += 1; at = lambda k: (int((w := np.argwhere(p["m"])[k])[0]) + y0, int(w[1]) + x0)
            if c < .995: add("crosses_edge", p["id"], f["id"], 0, at(int(np.argmin(inside))), okd(p, f)); continue
            d = inner[box][p["m"]]; k = int(d.argmin())
            if short(mm(d[k]), min_mm): add("frame_edge", p["id"], f["id"], mm(d[k]), at(k), okd(p, f))
    res.sort(key=lambda r: (r["allowed"], r["gap_mm"])); bad = [r for r in res if not r["allowed"]]
    im = Image.open(png).convert("RGB").resize((W, H), Image.LANCZOS); dr = ImageDraw.Draw(im); ft = label_font(24)
    for k, r in enumerate(bad, 1):
        x, y = (r["at_mm"][0] - vb[0]) * PPMM, (r["at_mm"][1] - vb[1]) * PPMM; dr.ellipse((x - 9, y - 9, x + 9, y + 9), outline="red", width=3); dr.text((x + 13, y - 16), str(k), fill="red", font=ft)
    im.save(out / "gaps.png")
    return {"ok": not bad and not q["unmarked"] and not empty and bool(items), "min_mm": min_mm, "checked": {"items": len(items), "frames": len(frames), "links": len(links), "comparisons": n},
            "to_fix": bad, "allowed": [r for r in res if r["allowed"]], "unmarked": q["unmarked"], "empty": empty, "links_touch": touch}


# ---------- 命令 ----------
def read_svg(p):
    try: b = Path(p).read_bytes()
    except OSError: raise FigError(f"读不到 {p}")
    return b.decode("utf-8-sig", "replace"), hashlib.sha256(b).hexdigest()


def defaults(svg):
    """图目录里的文件用这张图自己的阈值，别处用 0.8 mm、6 pt。"""
    p = Path(svg).resolve()
    for base in (FIGURES, EXAMPLES):
        if p.is_relative_to(base):
            d = base / p.relative_to(base).parts[0]
            if (d / "state.json").is_file(): return limits(d)
    return MIN_MM, 6


def check(svg, out, min_mm=None, min_pt=None, dpi=600, gap=True):
    text, sha = read_svg(svg); low = defaults(svg); min_mm, min_pt = low[0] if min_mm is None else min_mm, low[1] if min_pt is None else min_pt
    if not (math.isfinite(min_mm) and 0 <= min_mm <= 20): raise FigError("--min 的单位是 mm，要在 0 到 20 之间")
    out = safe_out(out); safe_out(out / "render.png"); out.mkdir(parents=True, exist_ok=True); names = ("render.png", "measure.json", "gaps.json", "gaps.png")

    def clear():
        for n in names: (out / n).unlink(missing_ok=True)
    with lock(out / ".lock"): clear()  # 不留旧结果
    with tempfile.TemporaryDirectory(dir=out, prefix=".tmp_") as t:
        t = Path(t); render({"svg": text, "dpi": dpi, "ppmm": PPMM, "gap": gap}, t); q = json.loads((t / "result.json").read_text(encoding="utf-8"))
        head = {"svg": show(svg), "svg_sha256": sha}; im = Image.open(t / "render.png"); im.load(); new = t / "new"; new.mkdir()
        im.save(new / "render.png", dpi=(dpi, dpi))
        M = {**head, "no_gap": not gap, "dpi": dpi, "png_sha256": sha256(new / "render.png"), **measure(q, im, min_pt)}; G = {**head, **gaps(q, t, min_mm, t / "render.png")} if gap else None
        write_json(new / "measure.json", M)
        if gap: os.replace(t / "gaps.png", new / "gaps.png"); write_json(new / "gaps.json", G)
        with lock(out / ".lock"):  # 一次换齐，两条命令写同一个目录也不会混
            clear()
            for f in new.iterdir(): replace(f, out / f.name)
    found = {k: v for k, v in {**{k: M.get(k) for k in LABELS}, **{k: (G or {}).get(k) for k in ("to_fix", "unmarked", "empty")}}.items() if v}
    if G and not G["checked"]["items"]: found["unmarked"] = found.get("unmarked") or ["整张图没有一个 data-gap=\"item\""]
    return {"ok": not found, "problems": found, "texts": len(M["texts"]), "min_font_pt": M["min_font_pt"], "compared": G and G["checked"]["comparisons"], "min_mm": min_mm, "min_pt": min_pt, "out": str(out)}


def render_png(svg, png, dpi=600):
    with tempfile.TemporaryDirectory() as t:
        render({"svg": read_svg(svg)[0], "dpi": dpi, "ppmm": 1, "gap": False}, t); Image.open(Path(t) / "render.png").save(png, dpi=(dpi, dpi))


def label_font(size):
    for n in ("msyh.ttc", "arial.ttf", "/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc", "NotoSansCJK-Regular.ttc", "DejaVuSans.ttf"):
        try: return ImageFont.truetype(n, size)
        except OSError: pass
    return ImageFont.load_default()


def sheet(out, files, cols=3, cell=520):
    safe_out(out, *files, kinds=(".png", ".jpg", ".jpeg"))
    if len(files) > 40: raise FigError("一张拼图最多 40 张")
    with tempfile.TemporaryDirectory() as t:
        def one(a):
            i, f = a; p = Path(f)
            if p.suffix.lower() == ".svg": p = Path(t) / f"{i}.png"; render_png(f, p, 300)
            try: im = Image.open(p).convert("RGBA")
            except OSError: raise FigError(f"读不到图片：{f}")
            im.thumbnail((cell, cell), Image.LANCZOS); bg = Image.new("RGB", im.size, "#fff"); bg.paste(im, mask=im.getchannel("A")); return bg
        with ThreadPoolExecutor(2) as ex: ims = list(ex.map(one, enumerate(files)))
    c = min(cols, len(ims)); g, h = 20, cell + 34; ft = label_font(16)
    S = Image.new("RGB", (c * (cell + g) + g, math.ceil(len(ims) / c) * (h + g) + g), "#fff"); d = ImageDraw.Draw(S)
    for i, (f, im) in enumerate(zip(files, ims)):
        x, y = g + i % c * (cell + g), g + i // c * (h + g); d.text((x, y), f"{i + 1}. " + "/".join(Path(f).resolve().parts[-3:])[-52:], fill="#222", font=ft)
        S.paste(im, (x + (cell - im.width) // 2, y + 30 + (cell - im.height) // 2))
    b = io.BytesIO(); S.save(b, "JPEG" if Path(out).suffix.lower() in (".jpg", ".jpeg") else "PNG"); write_atomic(out, b.getvalue())
    return S.size
