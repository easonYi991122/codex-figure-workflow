"""前后关系：放大看每一处遮挡，并记住哪些组件已经由独立复核查过。"""
import hashlib, math, tempfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image, ImageDraw
from . import core
from .core import FigError, read_json, rounds, safe_out, sha256, show
from .deliver import SVG, load, looks, tag, wanted

INK = {"color", "id", "stop-color", "data-gap", "style"}  # 只换颜色不影响谁挡住谁


def outline(f):
    """画了哪些形状、谁先谁后。只换颜色时不变，动了形状、顺序、透明度或有没有填色、描边就变。"""
    if f.suffix != ".svg": return sha256(f)
    f = load(f)[1]; row = lambda e: (tag(e), "".join(e.text or "").strip() if tag(e) in ("text", "tspan") else "", sorted((k, "none" if v == "none" else "有") if k in ("fill", "stroke") else (k, v) for k, v in looks(e).items() if k not in INK))
    return hashlib.sha256(repr([row(e) for e in f.iter()]).encode()).hexdigest()


def verdicts(d):
    """历次检查里每件最近的结论：[(轮次, 一条)]，新的在前。"""
    out = []
    for r in reversed(rounds(d)):
        top = d / f"r{r}/check/layers"
        for p in sorted([*top.glob("verdict.json"), *top.glob("*/verdict.json")], key=lambda p: -p.stat().st_mtime):  # 分开派的各写一个
            v = read_json(p); L = v.get("components") if isinstance(v, dict) else None
            if not isinstance(L, list) or not all(isinstance(x, dict) for x in L): raise FigError(f"{show(p)} 要写成 {{\"components\": [...]}}，见 workflow/roles/layers-check.md")
            out += [(r, x) for x in reversed(L)]
    return out


def wrong(x):
    """这条结论为什么不算查过；空 = 算。"""
    P = x.get("pairs"); good = str(x.get("verdict")).strip().lower() in ("pass", "ok"); full = lambda s: isinstance(s, str) and s.strip()
    if not isinstance(P, list) or not all(isinstance(p, dict) for p in P): return "没写 pairs"
    if not P: return "" if full(x.get("none")) and good else "一处都没列，也没在 none 里写明为什么没有前后关系"
    if any(not full(p.get(k)) for p in P for k in ("where", "should", "seen")): return "有的地方没写全 where、should、seen"
    if bad := [p["where"] for p in P if p.get("ok") is not True]: return "前后画错：" + "、".join(bad[:4])
    return "" if good else f"结论是 {x.get('verdict')}"


def unchecked(d, r, skip=()):
    """这一轮还没查过前后关系，或者查出来不对的组件：[说明]。skip 是不用查的 (组件, 哈希)。"""
    seen, out, files = verdicts(d), [], None
    for c, (fs, _) in wanted(d, r).items():
        for f in fs:
            name = c if len(fs) < 2 else f"{c}/{f.parent.name}"; sha = sha256(f); mine = [x for _, x in seen if x.get("id") == c]; x = next((x for x in mine if x.get("sha256") == sha), None)
            if not x and (c, sha) in skip: continue
            if not x and mine:  # 只换了颜色：找到当时查的那个文件，形状和顺序都一样就算数
                files = files or {sha256(g): g for q in rounds(d) for g in (d / f"r{q}/components").rglob("*") if core.is_main(g.relative_to(d).as_posix())}
                x = next((x for x in mine if (g := files.get(x.get("sha256"))) and outline(g) == outline(f)), None)
            if why := wrong(x) if x else "没查过现在这一版": out.append(f"{name} {why}")
    return out


def zoom(svg, out, at=(), px=760):
    """把 svg 的几处各放大成一格。不写 at 就出整张带坐标格的图，用来定位置。单位照 viewBox。"""
    safe_out(out, svg, kinds=(".png",)); from .check import label_font, render_png
    (x0, y0, w0, h0), _ = load(Path(svg), False); whole = not at; boxes = [tuple(b) for b in at] or [(x0, y0, w0, h0)]
    if len(boxes) > 24: raise FigError("一次最多放大 24 处")
    for x, y, w, h in boxes:
        if not (all(map(math.isfinite, (x, y, w, h))) and w > 0 and h > 0 and x < x0 + w0 and y < y0 + h0 and x + w > x0 and y + h > y0): raise FigError(f"{x:g},{y:g},{w:g},{h:g} 不在图里。图的范围是 {x0:g},{y0:g},{w0:g},{h0:g}（左、上、宽、高）")
    if Path(svg).suffix != ".svg": src = None; pic = Image.open(svg).convert("RGBA")
    else: src = ET.fromstring(Path(svg).read_bytes())
    big = 1500 if whole else px; ET.register_namespace("", SVG)
    with tempfile.TemporaryDirectory() as t:
        def one(a):
            i, (x, y, w, h) = a; k = big / max(w, h)
            if src is None: im = pic.crop(tuple(round(v) for v in (x, y, x + w, y + h))).resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
            else:
                e = ET.fromstring(ET.tostring(src)); mm = 50 / max(w, h); e.set("viewBox", f"{x} {y} {w} {h}"); e.set("width", f"{w * mm}mm"); e.set("height", f"{h * mm}mm")  # 每格都按 50 mm 画，再小的地方也清楚
                p = Path(t) / f"{i}.svg"; p.write_bytes(ET.tostring(e)); render_png(p, p.with_suffix(".png"), big / 50 * 25.4); im = Image.open(p.with_suffix(".png")).convert("RGBA").resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
            bg = Image.new("RGB", im.size, "#fff"); bg.paste(im, mask=im.getchannel("A")); return bg
        with ThreadPoolExecutor(2) as ex: ims = list(ex.map(one, enumerate(boxes)))
    ft = label_font(20); g = 30
    if whole:
        im = ims[0]; S = Image.new("RGB", (im.width + 80, im.height + 50), "#fff"); S.paste(im, (70, 40)); q = ImageDraw.Draw(S, "RGBA"); k = im.width / w0
        step = next(s * 10 ** n for n in range(-3, 6) for s in (1, 2, 5) if max(w0, h0) / (s * 10 ** n) <= 16)
        for v0, n, wide in ((x0, w0, True), (y0, h0, False)):
            for i in range(math.ceil(v0 / step), math.floor((v0 + n) / step) + 1):
                v = i * step; p = (v - v0) * k + (70 if wide else 40); q.line((p, 40, p, 40 + im.height) if wide else (70, p, 70 + im.width, p), fill=(200, 30, 30, 70)); q.text((p, 32) if wide else (62, p), f"{v:g}", fill="#b02020", font=ft, anchor="ms" if wide else "rm")
    else:
        c = min(3, len(ims)); S = Image.new("RGB", (c * (px + g) + g, math.ceil(len(ims) / c) * (px + 40 + g) + g), "#fff"); q = ImageDraw.Draw(S)
        for i, (im, b) in enumerate(zip(ims, boxes)): X, Y = g + i % c * (px + g), g + i // c * (px + 40 + g); q.text((X, Y), f"{i + 1}. 左 {b[0]:g} 上 {b[1]:g} 宽 {b[2]:g} 高 {b[3]:g}", fill="#222", font=ft); S.paste(im, (X, Y + 34)); q.rectangle((X - 1, Y + 33, X + im.width, Y + 34 + im.height), outline="#bbb")
    Path(out).parent.mkdir(parents=True, exist_ok=True); S.save(out); return S.size
