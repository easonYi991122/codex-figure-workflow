"""交付：同一轮里组件和整图两边都在、而且一样，作者才看得到改动。
组件由 place 原样装进整图的 <g id="组件"><g data-comp>…</g></g>，核对时逐字比对组件文件，不猜“像不像”。"""
import base64, copy, functools, re, shutil, struct, tempfile, time
import xml.etree.ElementTree as ET
from pathlib import Path
from . import core
from .core import FigError, comp_round, current_round, dirs, is_main, main_file, need_json, now, read_json, rounds, sha256, show, write_json

SVG, HREF = "http://www.w3.org/2000/svg", "{http://www.w3.org/1999/xlink}href"
DRAWN = ("path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "image", "use")
SHAPE = ("d", "points", "x", "y", "width", "height", "cx", "cy", "r", "rx", "ry", "x1", "y1", "x2", "y2")
FRAME = ("viewBox", "width", "height", "x", "y", "id", "class", "version", "baseProfile", "preserveAspectRatio")  # 组件根元素上不带进整图的
RESET = {"fill": "#000", "stroke": "none", "stroke-width": "1", "stroke-linecap": "butt", "stroke-linejoin": "miter", "stroke-miterlimit": "4", "stroke-dasharray": "none", "stroke-dashoffset": "0", "stroke-opacity": "1",
         "fill-opacity": "1", "fill-rule": "nonzero", "marker-start": "none", "marker-mid": "none", "marker-end": "none", "paint-order": "normal",
         "font-size": "16", "font-weight": "normal", "font-style": "normal", "text-anchor": "start", "letter-spacing": "normal", "word-spacing": "normal"}  # 整图外层写了这些，组件会跟着变样，装的时候按默认值写死
FADE = {"opacity": "1", "filter": "none", "mask": "none", "clip-path": "none", "display": "inline", "visibility": "visible"}


# ---------- 读和装 ----------
def parse(p):
    try: return ET.fromstring(Path(p).read_text(encoding="utf-8-sig"))
    except (ET.ParseError, ValueError): raise FigError(f"{show(p)} 不是合法的 SVG")


def tag(e): return str(e.tag).rsplit("}", 1)[-1]
def pairs(s): return {k.strip(): v.strip() for k, _, v in (x.partition(":") for x in (s or "").split(";")) if v}
def looks(e): return {**e.attrib, **pairs(e.get("style"))}
def words(e): return "".join("".join(e.itertext()).split())
def drawn(e): return any(tag(x) in DRAWN for x in e.iter())
def canon(e): return ET.canonicalize(ET.tostring(e, encoding="unicode"), strip_text=True)


def group(root, cid): return next((e for e in root.iter() if e.get("id") == cid and tag(e) == "g"), None)
def core_of(g): return next((e for e in g if e.get("data-comp") is not None), None)


def above(root, g):
    """从根到 g 的一串元素。"""
    up = {c: p for p in root.iter() for c in p}; out = [g]
    while out[-1] in up: out.append(up[out[-1]])
    return out[::-1]


def load(comp, fits=True):
    """组件文件的 (画幅, 内容)。位图也包成同样的形式。fits=False：只看不装，不管 <style>。"""
    if comp.suffix != ".svg":
        b = comp.read_bytes()
        if b[:8] != b"\x89PNG\r\n\x1a\n" or len(b) < 24: raise FigError(f"{show(comp)} 不是 PNG")
        w, h = struct.unpack(">II", b[16:24]); e = ET.Element(f"{{{SVG}}}svg"); ET.SubElement(e, f"{{{SVG}}}image", {"width": str(w), "height": str(h), HREF: "data:image/png;base64," + base64.b64encode(b).decode()}); return (0., 0., float(w), float(h)), e
    e = parse(comp)
    try: x, y, w, h = map(float, (e.get("viewBox") or "").replace(",", " ").split()); assert w > 0 and h > 0
    except (ValueError, AssertionError): raise FigError(f"{show(comp)} 没有正确的 viewBox")
    if fits and any(tag(q) == "style" for q in e.iter()):  # 只有 *{…}（matplotlib 导出的就是这样）可以写到最外层，别的装进整图会影响其他件
        css = rules(e); d = {k: v for _, one in css for k, v in one.items()}
        if not css or any(sel != ["*"] for sel, _ in css) or any(q.get(k) for q in e.iter() for k in d): raise FigError(f"{show(comp)} 里有 <style>，放进整图会影响别的件。把颜色和线条改写成属性")
        for q in list(e.iter()):
            for k in [k for k in q if tag(k) == "style"]: q.remove(k)
        for k, v in d.items(): e.set(k, v)
    return (x, y, w, h), e


def size(view): return " ".join(f"{x:g}" for x in view)


def body(cid, comp, around):
    """组件放进整图后该是什么样：原样，只给内部 id 加前缀，并挡住外层的颜色和线条。"""
    _, src = load(comp); keys = {k for x in around for k in x}; g = ET.Element(f"{{{SVG}}}g", {k: v for k, v in src.attrib.items() if k not in FRAME})
    for k, v in RESET.items():
        if k in keys and k not in looks(g): g.set(k, v)
    g.extend(copy.deepcopy(e) for e in src if tag(e) not in ("title", "metadata")); new = {e.get("id"): f"{cid}__{e.get('id')}" for e in g.iter() if e.get("id")}
    for e in g.iter():
        e.attrib.pop("class", None)
        if e.get("id") == cid: e.attrib.pop("data-gap", None); e.attrib.pop("data-gap-ok", None)  # 组件文件自己也包了一层同名的组
        for k, v in e.attrib.items():
            if k == "id": e.set(k, new[v])
            elif k == "data-gap-ok": e.set(k, " ".join(new.get(x, x) for x in v.split()))
            elif k in ("href", HREF) and v[:1] == "#": e.set(k, "#" + new.get(v[1:], v[1:]))
            elif "url(" in v: e.set(k, re.sub(r"url\(\s*(['\"]?)#([^'\")]+)\1\s*\)", lambda m: f"url(#{new.get(m[2].strip(), m[2].strip())})", v))
    return g


def rules(root):
    """<style> 里的规则：[([选择器的各段], {属性: 值})]。"""
    css = re.sub(r"/\*.*?\*/", "", "".join(e.text or "" for e in root.iter() if tag(e) == "style"), flags=re.S)
    return [(re.split(r"\s*[>+~\s]\s*", x.strip()), pairs(b)) for a, b in re.findall(r"([^{};]+)\{([^{}]*)\}", css) for x in a.split(",") if x.strip() and x.strip()[0] != "@" and not re.fullmatch(r"from|to|[\d.]+%", x.strip())]


def hits(e, part):
    """选择器的一段能不能选中 e。拿不准的（伪类、属性）当作能。"""
    t = re.match(r"[\w-]*", part)[0]; return t in ("", tag(e)) and set(re.findall(r"\.([\w-]+)", part)) <= set((e.get("class") or "").split()) and all(x == e.get("id") for x in re.findall(r"#([\w-]+)", part))


def outer(root, chain):
    """组件外面每一层的样子，<style> 里命中的也算。"""
    css = rules(root); return [{**e.attrib, **{k: v for sel, d in css if hits(e, sel[-1]) for k, v in d.items()}, **pairs(e.get("style"))} for e in chain]


def loose_css(root, chain):
    """整图 <style> 里会直接选中组件内部的规则。组件里没有类名，id 都带前缀，所以只有 text、path 这类写法会。只写字体的放行。"""
    plain = lambda x: not re.search(r"[.#]", x)
    return [sel for sel, d in rules(root) if set(d) - {"font-family"} and plain(sel[-1]) and sel[-1] != "svg" and all(plain(x) or any(hits(e, x) for e in chain) for x in sel[:-1])]


def state(root, cid, comp):
    """整图里的 g#cid 和组件文件一样吗：ok；none 没有这一组；box 占位；raw 没用 place 装，核对不了；old 不是这个文件；extra 组里另画了东西；faded、css 样子被外层改了。"""
    g = group(root, cid)
    if g is None: return "none"
    w = core_of(g)
    if w is None: return "box" if g.get("data-box") else "raw"
    chain = above(root, g); around = outer(root, chain); view = load(comp)[0]
    if w.get("data-view") != size(view) or g.get("data-box") and w.get("transform") != boxed(g.get("data-box"), view) or len(w) != 1 or canon(w[0]) != canon(body(cid, comp, around)): return "old"
    if any(e is not w and drawn(e) for e in g): return "extra"
    if any(x.get(k, v) != v for x in [*around[1:], looks(w)] for k, v in FADE.items()): return "faded"
    return "css" if loose_css(root, chain) else "ok"


def boxed(box, view):
    """把画幅 view 等比放进 box 的中间。写得不对返回 None。"""
    try: x, y, W, H = map(float, re.sub(r"mm|px|,", " ", box).split())
    except ValueError: return None
    k = min(W / view[2], H / view[3]); return f"translate({x + (W - k * view[2]) / 2 - k * view[0]:.4f} {y + (H - k * view[3]) / 2 - k * view[1]:.4f}) scale({k:.6f})" if k > 0 else None


def stamp(p): s = Path(p).stat(); return s.st_mtime_ns, s.st_size
@functools.lru_cache(8)
def _root(p, at): return parse(p)
@functools.lru_cache(1024)
def _state(f, a, cid, c, b): return state(_root(f, a), cid, Path(c))
def fits(f, cid, comp): return _state(str(f), stamp(f), cid, str(comp), stamp(comp))
def same(f, cid, comp): return fits(f, cid, comp) == "ok"


# ---------- 这一轮齐不齐 ----------
def figures(d, r):
    """第 r 轮给作者看的整图：装配稿；没有就是构图草稿，作者选过就只算选中的那版。"""
    lay = d / f"r{r}/layout/layout.svg"
    if lay.is_file(): return [lay]
    L = [x / "layout.svg" for x in dirs(d / f"r{r}/draft") if (x / "layout.svg").is_file()]
    picked = next((c.get("files", {}) for c in reversed(core.load_state(d).get("confirmations", [])) if c.get("kind") == "content"), {})
    return [f for f in L if f.relative_to(d).as_posix() in picked] or L


def comps_in(base):
    """base/components 里的组件：{id: [各画法的主文件]}。"""
    return {c.name: [f for x in ([y for y in dirs(c) if main_file(y)] or [c]) if (f := main_file(x))] for c in dirs(base / "components")}


def comps(d, r): return comps_in(d / f"r{r}")


def comp_round_before(d, r): return next((q for q in reversed(rounds(d)) if q < r and comps(d, q)), None)


def choices(d):
    """作者历次选的画法，新的在前：[(时间, 组件, 画法, 哪一轮)]。审阅页提交的答案、会话里的确认和 place --words 记的一起算；按画法的名字认，改了内容还是那一种。
    最后一项：是不是会话里说的。说的时候这一轮要是还没交付，这一轮新出的画法作者就还没见过。"""
    out = []
    for r in rounds(d):
        a = read_json(d / "answers" / f"r{r}.json")
        if isinstance(a, dict) and a.get("at") and a.get("submitted"): out += [(core.when(a["at"]), x.get("id"), x["cand"], r, False) for x in a.get("items", []) if isinstance(x, dict) and x.get("cand")]
    for c in core.load_state(d).get("confirmations", []):
        if c.get("kind") == "components": out += [(core.when(c["at"]), p[2], p[3], int(p[0][1:]), False) for f in c.get("files", {}) if is_main(f) and len(p := f.split("/")) == 5]
    out += [(core.when(c["at"]), c["comp"], c["cand"], c["round"], True) for c in core.load_state(d).get("choices", [])]
    return sorted(out, key=lambda x: x[0], reverse=True)


def wanted(d, r):
    """每件该放哪个文件：{id: ([可以放的], 还在等作者选？)}。作者选过就沿用，直到又出了新画法。"""
    out = {}; said = choices(d); done = [n for n in rounds(d) if (read_json(d / f"r{n}/deliver.json") or {}).get("files")]
    skipped = {n for n in rounds(d) if done and n > done[0] and n not in done}  # 整轮没交付过，作者没见过
    for c, fs in comps(d, r).items():
        names = {f.parent.name: f for f in fs}
        if len(fs) < 2: out[c] = fs, False; continue
        at, _, k, q, told = next((x for x in said if x[1] == c and x[2] in names), (None, c, None, 0, False))
        if not k: out[c] = fs, True; continue
        shown = (read_json(d / f"r{q}/deliver.json") or {}).get("shown")  # 这一轮每种画法第一次交付给作者的时间
        seen = {f.parent.name for n in rounds(d) if n < q and n not in skipped or n == q and shown is None and not told for f in comps(d, n).get(c, [])} | {k2 for k2, t in (shown or {}).get(c, {}).items() if core.when(t) <= at}
        out[c] = (fs, True) if set(names) - seen - {k} else ([names[k]], False)
    return out


def dropped(d):
    out = {}
    for r in rounds(d):
        x = read_json(d / f"r{r}/deliver.json"); out = {c: w for c, w in out.items() if c not in comps(d, r)}
        if isinstance(x, dict): out |= x.get("dropped") or {}
    return out


SAY = {"none": "整图里没有 <g id=\"组件 id\">：{c}。让 layout 加上，并写 data-box=\"x y 宽 高\" 说明放在哪里", "extra": "整图的 {c} 组里除了组件还另画了图形。挪到这一组外面，或画进组件文件",
       "faded": "整图给 {c} 的外层加了透明度、滤镜、裁剪或隐藏，样子和组件文件不一样。去掉，或改到组件文件里", "css": "整图的 <style> 里有 text、path 这类直接写标签名的规则，会改掉组件的样子。换成 .类名，或写成属性"}


def mismatched(d, r):
    """整图和组件哪里不一样：[(原因, 组件, 该放的画法, 草稿名)]。几版构图还在比较时，占位不算。"""
    figs = figures(d, r); out = []
    for f in figs:
        for c, (fs, _) in wanted(d, r).items():
            if not fs: continue
            got = [fits(f, c, x) for x in fs]
            if "ok" in got or len(figs) > 1 and got[0] in ("none", "box"): continue
            why = next((g for g in got if g != "old"), "old"); names = [x.parent.name for x in comps(d, r)[c]]; other = [x for x in comps(d, r)[c] if x not in fs and same(f, c, x)]
            out.append(("pick" if other else why, c, "" if len(names) < 2 else f.parent.name if f.parent.name in names and len(fs) > 1 else fs[0].parent.name, f.parent.name))
    return out


def problems(d):
    """当前一轮缺什么；空列表 = 组件和整图两边都在而且一样。"""
    r = current_round(d); fig = d.name
    if not r: return ["还没有任何一轮（r1/）"]
    figs, now_, out = figures(d, r), comps(d, r), []; old = comp_round_before(d, r)
    if not figs: out.append(f"第 {r} 轮没有整图。用 python tools/fig.py round 开新一轮会自动带过来")
    lay = d / f"r{r}/layout/layout.svg"
    if lay.is_file() and any((x / "layout.svg").is_file() and (x / "layout.svg").stat().st_mtime > lay.stat().st_mtime for x in dirs(d / f"r{r}/draft")): out.append(f"第 {r} 轮在装配稿之后又改了构图草稿，作者只看得到装配稿。要请作者重选构图，用 python tools/fig.py round {fig} --draft 另开一轮")
    if old and not now_: out.append(f"第 {r} 轮没有组件，审阅页的“组件”还停在第 {old} 轮。没改的件也要原样带过来")
    elif old and (gone := [c for c in comps(d, old) if c not in now_ and c not in dropped(d)]): out.append(f"第 {r} 轮少了这些组件：{'、'.join(gone)}。没改的原样带过来；作者说了不要的，用 deliver --drop 写明")
    if empty := [c for c, fs in now_.items() if not fs]: out.append(f"这些组件目录里没有 component.svg 或 image.png：{'、'.join(empty)}")
    for c, fs in now_.items():
        for f in fs: load(f)  # 坏文件、<style>、没有 viewBox，直接报出是哪一个
    by = {}
    for why, c, cand, where in mismatched(d, r) if figs else (): by.setdefault(("box" if why == "raw" else why, where if len(figs) > 1 else ""), []).append((c, cand))
    for (why, where), L in by.items():
        names, at = "、".join(c for c, _ in L), f"（方案 {where}）" if where else ""; run = f"python tools/fig.py place {fig} {' '.join(c + (f'={k}' if k else '') for c, k in L)}{f' --in {where}' if where else ''}"
        if why == "old": out.append(f"第 {r} 轮整图{at}里的 {names} 不是现在的组件文件，只更新了一边。运行 {run}")
        elif why == "box": out.append(f"第 {r} 轮整图{at}里的 {names} 还没用 place 装进去，没法核对两边是不是一样。运行 {run}")
        elif why == "pick": out.append(f"作者选的画法是 {'、'.join(f'{c} {k}' for c, k in L)}，整图{at}里放的是别的。运行 {run}。作者后来改了主意，就运行 python tools/fig.py place {fig} 组件=画法 --words \"作者原话\"")
        else: out.append(at + SAY[why].format(c=names))
    return out


def files_now(d, r=None):
    r = r or current_round(d); return {f.relative_to(d / f"r{r}").as_posix(): sha256(f) for f in [*figures(d, r), *(x for fs in comps(d, r).values() for x in fs)]}


def snapshot(d, r):
    """把这一轮的整图和组件另存一份，审阅页只给作者看这一份：画到一半的不露出来，两边总是一起换。返回目录名。"""
    top = d / f"r{r}"; out = top / "deliver"; out.mkdir(exist_ok=True); tmp = Path(tempfile.mkdtemp(dir=out, prefix=".tmp_")); src = {*figures(d, r)}
    for c in dirs(top / "components"):
        for x in (c, *dirs(c)): src |= {f for f in (main_file(x) or x / "preview.png", x / "notes.json") if f.is_file()}
    n = max((int(x.name[6:]) for x in out.glob("shown_*") if x.name[6:].isdigit()), default=0) + 1
    try:
        (tmp / "x").mkdir()
        for f in src: (to := tmp / "x" / f.relative_to(top)).parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(f, to)
        core.replace(tmp / "x", out / f"shown_{n}")
    finally: shutil.rmtree(tmp, ignore_errors=True)
    return f"shown_{n}"


def published(d):
    """作者现在看到的是哪一次交付：(轮次, 快照目录)。以前没存快照的，就是那一轮的目录。还没交付过返回 None。"""
    for r in reversed(rounds(d)):
        x = read_json(d / f"r{r}/deliver.json")
        if not isinstance(x, dict) or not x.get("files"): continue
        return r, kept_shot(d, r) or d / f"r{r}"


def kept_shot(d, r):
    """第 r 轮最近一次交付的快照目录，没有就是 None。"""
    s = str((read_json(d / f"r{r}/deliver.json") or {}).get("snapshot") or ""); return p if re.fullmatch(r"shown_\d+", s) and (p := d / f"r{r}/deliver" / s).is_dir() else None


def notes_now(d, r=None):
    """组件名字和说明的指纹。只改了这些也要重新交付，审阅页才会换。"""
    top = d / f"r{r or current_round(d)}"; return core.hashlib.sha256("".join(f"{p.relative_to(top).as_posix()} {sha256(p)}\n" for c in dirs(top / "components") for x in (c, *dirs(c)) if (p := x / "notes.json").is_file()).encode()).hexdigest()[:16]


def ignored(d):
    """作者说过要改或重画，图却一点没动的组件：[(组件, 哪一轮说的, 怎么说的)]。下一轮画到一半时才提交的也算。"""
    out, r = [], current_round(d)
    for c, fs in comps(d, r).items():
        for q in reversed(rounds(d)):
            a = read_json(d / "answers" / f"r{q}.json"); x = next((x for x in a.get("items", []) if isinstance(x, dict) and x.get("id") == c and (x.get("cand") or x.get("verdict"))), None) if isinstance(a, dict) and a.get("submitted") else None
            if not x: continue
            was = set((x.get("sha") or {}).values()) or {sha256(f) for f in comps(d, q).get(c, [])}
            if q < r and x.get("verdict") in ("要改", "重画") and fs and all(sha256(f) in was for f in fs): out.append((c, q, x["verdict"] + (f"（{x['note']}）" if x.get("note") else "")))
            break  # 只看最近一次表态
    return out


def record(d, what="", changed=(), **more):
    """写交付记录，存快照。同一轮交付几次，说明和改过的组件累计。"""
    r = current_round(d); p = d / f"r{r}/deliver.json"; old = read_json(p); old = old if isinstance(old, dict) else {}
    at = now(); shown = {c: {f.parent.name: old.get("shown", {}).get(c, {}).get(f.parent.name, at) for f in fs} for c, fs in comps(d, r).items() if len(fs) > 1}
    data = {"round": r, "at": at, "shown": shown, "files": files_now(d), "notes": notes_now(d), "what": what, "changed": sorted(changed), "round_what": [*old.get("round_what", []), what], "round_changed": sorted({*old.get("round_changed", []), *changed}), "dropped": old.get("dropped", {}), **more}
    data["snapshot"] = snapshot(d, r); write_json(p, data)
    for x in (d / f"r{r}/deliver").glob("shown_*"):  # 留最近五份，没刷新的页面还在用
        if x.name[6:].isdigit() and int(x.name[6:]) <= int(data["snapshot"][6:]) - 5: shutil.rmtree(x, ignore_errors=True)
    return data


def same_as(d, r, files):
    """现在的图就是交付的那一份。交付了几版构图、作者选定一版后，没选的只要还在、没动过，也算没改。"""
    now_ = files_now(d, r); left = {f: h for f, h in files.items() if f not in now_}
    return now_.items() <= files.items() and all(f.startswith("draft/") and (p := d / f"r{r}" / f).is_file() and sha256(p) == h for f, h in left.items())


def undelivered(d, since=None, comp=None):
    """当前这一轮（since 之后）交付过没有；空串 = 交付过，而且之后没再改。"""
    r = current_round(d); rec = read_json(d / f"r{r}/deliver.json"); do = f"先运行 python tools/fig.py deliver {d.name} --what \"改了什么\"，再运行 python tools/fig.py reply"
    if not isinstance(rec, dict) or not rec.get("files"): return f"第 {r} 轮还没交付。{do}"
    if not same_as(d, r, rec["files"]) or rec.get("notes") not in (None, notes_now(d)): return f"第 {r} 轮交付之后图又改了。{do}"
    if since and core.when(rec["at"]) < core.when(since): return f"第 {r} 轮是在这条意见之前交付的。{do}"
    if comp and wanted(d, r).get(comp, ((), False))[1]: return f"{comp} 有几种画法还在等作者选。选好并放进整图，再交付"
    return ""


def behind(d):
    """审阅页顶上给作者的提醒。看的是快照时，正在改的不会露出来，只说一声。"""
    if not (why := off(d)): return ""
    try: r, seen = current_round(d), published(d); late = seen and (r != seen[0] or kept_shot(d, r)) and undelivered(d)
    except Exception: return why
    return f"{f'第 {r} 轮' if r != seen[0] else '这一轮'}还在改，画好后整图和组件会一起换上。现在两边都是{f'第 {seen[0]} 轮' if r != seen[0] else '上次交付'}的样子。ChatGPT 说改好了这里却没换，就回对话里让它交付。" if late else why


def off(d):
    """两边哪里还对不上。它出错不能连累整页。"""
    ask = "请回对话里让 ChatGPT 补齐再看。"
    try:
        r, cr = current_round(d), comp_round(d); fr = next((q for q in reversed(rounds(d)) if figures(d, q)), None)
        if not r: return ""
        done = max((x.stat().st_mtime for x in d.glob("final_*") if x.is_dir()), default=0)
        if done and all(f.stat().st_mtime <= done for f in [*figures(d, r), *(x for fs in comps(d, r).values() for x in fs)]): return ""  # 已定稿，之后没再动
        if cr and fr and fr != cr: return f"整图是第 {fr} 轮的，组件还是第 {cr} 轮的，两边不是同一版。{ask}"
        why = mismatched(d, fr) if fr else []
        if bad := sorted({c for k, c, _, _ in why if k not in ("raw", "box", "pick")}): return f"第 {fr} 轮里，整图和组件页的 {'、'.join(bad)} 不是同一版，只更新了一边。{ask}"
        if why and all(k == "pick" for k, *_ in why): return f"你选的 {'、'.join(sorted({f'{c} {x}' for _, c, x, _ in why}))} 还没换进整图。回对话里说一声，ChatGPT 会换上。"
        if why: return f"第 {fr} 轮的整图还没装上最新的组件，或者没法核对是不是同一版：{'、'.join(sorted({c for _, c, _, _ in why}))}。{ask}"
        return f"第 {r} 轮还没改完，ChatGPT 没有交付，现在看到的可能不是最后的样子。" if undelivered(d) else ""
    except Exception as e: return f"有文件暂时读不出来，可能还在写：{e if isinstance(e, FigError) else type(e).__name__}。过一会儿还这样，就{ask[1:]}"


def last_change(d):
    """最近一轮改了什么，写在审阅页顶上。"""
    for r in reversed(rounds(d)):
        x = read_json(d / f"r{r}/deliver.json")
        if isinstance(x, dict) and isinstance(x.get("round_what"), list) and x["round_what"]: return f"第 {r} 轮改了：{'；'.join(map(str, x['round_what']))}" + (f"（改过的组件：{'、'.join(map(str, x['round_changed']))}）" if x.get("round_changed") else "")
    return ""


def hidden(d, r):
    """作者在审阅页看不到的图：这一轮里位置不对的，和图目录下另建的目录里新出的。"""
    pic = lambda p: p.suffix.lower() in (".svg", ".png", ".jpg", ".jpeg", ".webp"); out = []; rd = d / f"r{r}"; before = [x["at"] for q in rounds(d) if q < r and isinstance(x := read_json(d / f"r{q}/deliver.json"), dict) and x.get("at")]
    for p in sorted(q for q in rd.rglob("*") if pic(q)):
        s = p.relative_to(rd).as_posix(); top = s.split("/")[0]
        if top in ("check", "tasks", "deliver") or re.search(r"(^|/)(_work|qa|\.[^/]*)/", s) or re.fullmatch(r"(layout|draft/[^_./][^/]*)/(layout\.svg|render\.png|preview\.png)|components/[^_./][^/]*/([^_./][^/]*/)?(component\.svg|image\.png|preview\.png|render\.png)", s): continue
        out.append(p)
    for x in d.iterdir():
        if x.is_dir() and x.name not in ("input", "refs", "science", "answers", "_work") and x.name[0] != "." and not re.fullmatch(r"r\d+|final_.*", x.name): out += [p for p in sorted(x.rglob("*")) if pic(p) and (not before or p.stat().st_mtime > core.when(before[-1]).timestamp())]
    return [p.relative_to(d).as_posix() for p in out]


# ---------- 新一轮 ----------
@core.one_at_a_time
def new_round(fig, draft=False):
    """把最近的整图和全部组件原样带进新一轮，之后只改要改的。draft：重新出构图，只带组件。"""
    d = core.writable(fig); r = current_round(d); new = d / f"r{r + 1}"
    fr = next((q for q in reversed(rounds(d)) if figures(d, q)), None); cr = next((q for q in reversed(rounds(d)) if comps(d, q)), None)
    if not fr: raise FigError("还没有整图，先在 r1/draft/ 里出构图草稿")
    tmp = Path(tempfile.mkdtemp(dir=d, prefix=".tmp_")); skip = lambda _, names: [n for n in names if n[0] in "_." or n == "qa"]; (tmp / "x").mkdir()
    try:
        for f in () if draft else figures(d, fr): shutil.copytree(f.parent, tmp / "x" / f.parent.relative_to(d / f"r{fr}"), ignore=skip)
        if cr:
            for c in comps(d, cr): shutil.copytree(d / f"r{cr}/components/{c}", tmp / "x/components" / c, ignore=skip)
        core.replace(tmp / "x", new)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    return new, None if draft else fr, cr


# ---------- 把组件装进整图 ----------
def place(fig, ids=(), into=None, said=None):
    """用本轮的组件文件替换整图里同名的一组，位置和大小不动。返回 (改过的整图, 换了哪些, 留下的标签, 随占位一起换掉的文字)。"""
    d = core.writable(fig); r = current_round(d); all_ = comps(d, r); figs = figures(d, r) if r else []
    if not figs: raise FigError(f"第 {r} 轮没有整图")
    if into: figs = [f for f in figs if f.parent.name == into]
    if len(figs) != 1: raise FigError(f"本轮有几版构图，用 --in 写明放进哪一版：{'、'.join(f.parent.name for f in figures(d, r))}")
    pick = dict(i.split("=", 1) for i in ids if "=" in i); ids = [i.split("=")[0] for i in ids]; todo = {}
    if said is not None and (not said.strip() or not pick): raise FigError('--words 要和 组件=画法 一起用，填作者选这种画法的原话')
    if no := [i for i in ids if i not in all_]: raise FigError(f"第 {r} 轮没有组件 {'、'.join(no)}")
    for c in ids or all_:
        fs = [x for x in all_[c] if x.parent.name == pick[c]] if c in pick else wanted(d, r)[c][0]
        if c in pick and not fs: raise FigError(f"{c} 没有画法 {pick[c]}")
        if not fs or any(same(figs[0], c, x) for x in fs): continue
        if len(fs) > 1: raise FigError(f"{c} 有几种画法，作者还没选。写明先放哪一种，例如 {c}={fs[0].parent.name}")
        todo[c] = fs[0]
    old = drawings(d, todo)
    with core.lock(d / ".lock"):
        kept, gone = fill(figs[0], todo, old) if todo else ([], [])
        if said: st = core.load_state(d); st.setdefault("choices", []).extend({"at": now(), "round": r, "comp": c, "cand": k, "words": said} for c, k in pick.items()); write_json(d / "state.json", st)
    return figs[0], list(todo), kept, sorted(set(gone))


def fill(f, todo, old):
    """把 {组件: 文件} 装进整图文件 f；有一件装不进就整个不动。"""
    b, kept, gone = dress(f, todo, old); core.write_atomic(f, b); return kept, gone


def drawings(d, ids): return {c: [x for q in rounds(d) for x in comps(d, q).get(c, []) if x.suffix == ".svg"] for c in ids}
def home(f): return f.parents[1] if f.parent.name == "layout" else f.parents[2]  # 整图所在的那一轮（或快照）


def holds(f):
    """整图 f 里，有几种画法的组件各放的是哪一种：{组件: 画法}。认不出的不列。"""
    return {c: k for c, fs in comps_in(home(f)).items() if len(fs) > 1 and (k := next((x.parent.name for x in fs if same(f, c, x)), None))}


def tried(d, f, picks):
    """换上 {组件: 画法} 以后的整图，只给人看，不改文件。"""
    all_ = comps_in(home(f)); has = holds(f); todo = {}
    for c, k in picks.items():
        if c not in has or not (x := next((x for x in all_[c] if x.parent.name == k), None)): raise FigError(f"整图里的 {c} 换不了画法 {k}")
        if has[c] != k: todo[c] = x
    return dress(f, todo, drawings(d, todo))[0] if todo else f.read_bytes()


def dress(f, todo, old):
    """fill 的内容，不写文件：(新的整图, 留下的标签, 换掉的文字)。"""
    for k, v in re.findall(r"\sxmlns:([\w.-]+)\s*=\s*[\"']([^\"']+)", f.read_text(encoding="utf-8-sig")):
        if not re.fullmatch(r"ns\d+", k): ET.register_namespace(k, v)
    ET.register_namespace("", SVG); ET.register_namespace("xlink", HREF[1:].split("}")[0]); root = parse(f); kept, gone = [], []
    for c, src in todo.items(): a, b = swap(root, c, src, old.get(c, ())); kept += a; gone += b
    for c, src in todo.items():
        if (s := state(root, c, src)) != "ok": raise FigError(SAY.get(s, "{c} 装进去以后仍和组件文件不一样").format(c=c) + "。整图没有改动")
    ids = [e.get("id") for e in root.iter() if e.get("id")]
    if twice := sorted({i for i in ids if ids.count(i) > 1}): raise FigError(f"整图里有重复的 id：{'、'.join(twice[:6])}。先改掉，整图没有改动")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), kept, gone


def swap(root, c, src, old):
    g = group(root, c); need = f"给整图的 <g id=\"{c}\"> 写上 data-box=\"x y 宽 高\"（这一组里的坐标，组件会等比放进框里，原来的内容整个换掉），再运行 place"
    if g is None: raise FigError(SAY["none"].format(c=c))
    view, _ = load(src); view_s = size(view); w, kept, gone = core_of(g), [], []; box = g.get("data-box")
    if w is None:
        pics = [e for e in g.iter() if tag(e) == "image"]; title = [e for e in g if tag(e) == "title"]
        if box: rest = []; gone = sorted({words(e) for e in g.iter() if tag(e) == "text" and words(e)} - {words(e) for e in load(src)[1].iter() if tag(e) == "text"})
        elif not drawn(g): rest = [e for e in g if e not in title]
        elif src.suffix != ".svg" and len(pics) == 1 and not [e for e in g.iter() if e.get("transform") and e is not g and pics[0] in e.iter()]: box = " ".join(pics[0].get(k) or "0" for k in ("x", "y", "width", "height")); rest = [k for e in g if (k := labels(e, set())) is not None]
        else:
            seen = [parse(x) for x in {*old, src} if x.suffix == ".svg"]; have = set(shapes(g)); from_ = [x for x in seen if have <= set(shapes(x))]
            if not from_: raise FigError(f"整图的 {c} 是占位图，或者在整图里另外改过样子、缩放过。{need}")
            if all((x.get("viewBox") or "").replace(",", " ").split() != view_s.split() and [float(v) for v in (x.get("viewBox") or "0").replace(",", " ").split()] != list(view) for x in from_): raise FigError(f"{c} 的画幅和整图里原来放的不一样，不知道该放多大。{need}")
            said = {words(e) for x in seen for e in x.iter() if tag(e) == "text"}; rest = [k for e in g if e not in title and (k := labels(e, said)) is not None]
        for e in list(g): g.remove(e)
        g.extend(title); w = ET.SubElement(g, f"{{{SVG}}}g"); g.extend(rest); kept = [words(e) for e in rest if words(e)]
    elif w.get("data-view") != view_s and not box: raise FigError(f"{c} 的画幅从 {w.get('data-view')} 变成 {view_s}，不知道该放多大。{need}")
    if box:
        if not (t := boxed(box, view)): raise FigError(f"整图里 {c} 的 data-box 要写成 \"x y 宽 高\" 四个数")
        w.set("transform", t)
    w.set("data-comp", src.parent.name if src.parent.name != c else "-"); w.set("data-view", view_s); new = body(c, src, outer(root, above(root, g)))
    for e in list(w): w.remove(e)
    w.append(new); return kept, gone


def shapes(e, up=()):
    """e 里面每个图形的位置和形状，不看颜色。只用来认出整图里原来放的就是这个组件。"""
    norm = lambda v: " ".join(f"{float(x):.2f}" if x[-1].isdigit() else x for x in re.findall(r"-?\d*\.?\d+(?:[eE][-+]?\d+)?|[A-Za-z]+", v or ""))
    for k in e:
        t = (*up, norm(k.get("transform"))) if k.get("transform") else up
        if tag(k) in DRAWN: yield (tag(k), t, *(norm(k.get(a)) for a in SHAPE))
        yield from shapes(k, t)


def labels(e, said):
    """只留组件文件里没有的文字。"""
    if tag(e) == "text": return e if words(e) and words(e) not in said else None
    if tag(e) != "g": return None
    for k in list(e):
        if labels(k, said) is None: e.remove(k)
    return e if len(e) else None


# ---------- 交付 ----------
def drop(d, items):
    r = current_round(d); gone = {c.strip(): w.strip() for c, _, w in (x.partition("=") for x in items)}
    if not r: raise FigError("还没有任何一轮（r1/）")
    if not all(gone.values()): raise FigError('--drop 要写成 组件id="作者原话"')
    if no := [c for c in gone if not any(c in comps(d, q) for q in rounds(d))]: raise FigError(f"从来没有这些组件：{'、'.join(no)}")
    if no := [c for c in gone if c in comps(d, r)]: raise FigError(f"第 {r} 轮的 components/ 里还有 {'、'.join(no)}，先移走")
    if no := [c for c in gone if any(group(parse(f), c) is not None for f in figures(d, r))]: raise FigError(f"整图里还有 {'、'.join(no)}，先去掉")
    p = d / f"r{r}/deliver.json"; old = read_json(p) or {}; write_json(p, {**old, "dropped": {**old.get("dropped", {}), **gone}})


def deliver(fig, what, drops=(), same_ok=None):
    from .check import render_png, sheet
    from .render import heartbeat
    d = core.writable(fig); r = current_round(d); same_ok = (same_ok or "").strip()
    if not what.strip(): raise FigError("--what 是空的：写清这一轮改了什么")
    if drops: drop(d, drops)
    no = lambda *m: {"ok": False, "round": r, "missing": list(m), "hidden": hidden(d, r) if r else []}
    if miss := problems(d): return no(*miss)
    rec = [x for q in rounds(d) if isinstance(x := read_json(d / f"r{q}/deliver.json"), dict) and x.get("files")]; before = max((q for q in rounds(d) if q < r), default=0); last = rec[-1]["files"] if rec else files_now(d, before) if before else {}
    files = files_now(d); by = lambda fs, comp: {(k.split("/")[1], v) for k, v in fs.items() if k.startswith("components/")} if comp else {v for k, v in fs.items() if not k.startswith("components/")}
    new = sorted({k for k, _ in by(files, True) - by(last, True)}); moved = by(files, False) != by(last, False)
    open_ = [str(f["n"]) for f in need_json(d / "feedback.json") if f["status"] == "open"]
    if rec and not new and not moved and not same_ok and rec[-1].get("notes") in (None, notes_now(d)): return no("整图和组件都和上次交付的一模一样" + (f"，可是还有第 {'、'.join(open_)} 条意见没处理" if open_ else "") + "。改动要落进这一轮；确实不用改图的，加 --same 写明原因")
    out = d / f"r{r}/deliver"; out.mkdir(exist_ok=True); figs = figures(d, r); pics = {}; wait = {c: [f.parent.name for f in fs] for c, (fs, w) in wanted(d, r).items() if w}
    tag = f"r{r}_{time.strftime('%H%M%S')}"  # 网址里的中文名会变成乱码，同名的图重画后 App 可能还显示旧的：用英文名，每次交付都换
    def pic(label, *part):
        name = "_".join([*part[:1], tag, *(re.sub(r"[^A-Za-z0-9-]", "", x) or str(len(pics) + 1) for x in part[1:])])
        if any(p.stem.lower() == name.lower() for p in pics.values()): name += f"_{len(pics) + 1}"  # “风格1”“画法1”去掉中文后重名
        p = pics[label] = out / f"{name}.png"; return p
    kinds = list(dict.fromkeys(k for ks in wait.values() for k in ks)) if len(figs) == 1 else []
    now_in = holds(figs[0]) if kinds else {}; kinds.sort(key=lambda k: k not in now_in.values()); more, kinds = kinds[6:], sorted(kinds[:6]); show_k = {k: {c: k for c, ks in wait.items() if k in ks} for k in kinds}  # 最多出六张，正装着的一定有
    if show_k:  # 还在选画法：每一种都装进整图出一张，不能只让作者看其中一种
        try: looks_ = {k: tried(d, figs[0], x) for k, x in show_k.items()}
        except FigError as e: return no(f"几种画法要都能装进整图，作者才好比：{e}")
        with tempfile.TemporaryDirectory(dir=out, prefix=".tmp_") as t:
            for k, b in looks_.items(): q = Path(t) / "layout.svg"; q.write_bytes(b); render_png(q, pic(f"整图_画法{k}", "figure", k), 200)
    else:
        for f in figs: render_png(f, pic(f"整图_{f.parent.name}", "figure", f.parent.name) if len(figs) > 1 else pic("整图", "figure"), 200)
    used = {(c, k) for f in figs for c, k in holds(f).items()}; picked = lambda c, x: c in wait or not any(c == u for u, _ in used) or (c, x.parent.name) in used  # 选定了就只列用上的那种
    if show_ := [x for c in new for x in comps(d, r)[c] if picked(c, x)][:40]: sheet(pic("改过的组件", "changed"), show_)
    if files != files_now(d): raise FigError("出图的时候文件又变了，等别的子代理停下再交付")
    hb = heartbeat()
    inside = {c: next((k for k, f in zip(ks, comps(d, r)[c]) if same(figs[0], c, f)), "占位") for c, ks in wait.items()}
    data = record(d, what.strip(), new, figure_changed=moved, same=same_ok if not new and not moved else "")
    res = {"ok": True, **data, "pictures": [p.resolve().as_posix() for p in pics.values()], "url": f"http://localhost:{hb['port'] if hb else 8792}/{fig}/", "hidden": hidden(d, r), "components": sorted(comps(d, r)),
            "choices": [f"{c} 有 {'、'.join(ks)} 几种画法等你选，" + (f"审阅页的整图可以切换着看，先放的是 {inside[c]}" if len(figs) == 1 else "几版整图各放了一种") for c, ks in wait.items()] + ([f"画法 {'、'.join(more)} 没单独出图，在审阅页的整图上切换着看"] if more else []) + [f"你在第 {q} 轮说 {c} {v}，这次还没有动它" for c, q, v in ignored(d)]}
    ch = [*(["整图"] if res["figure_changed"] else []), *res["changed"]]
    res["reply"] = "\n".join([f"**第 {r} 轮：{res['what']}**", *(f"[打开{n}]({res['url']}file/r{r}/deliver/{p.name})" for n, p in pics.items()), f"改过的：{'、'.join(ch)}" if ch else f"这次没有改图：{res['same']}", *res["choices"],
                              f"审阅页的整图：{res['url']}#fig", f"审阅页的组件：{res['url']}#comp" if res["components"] else "组件：还没开始画"])
    core.write_atomic(out / REPLY, res["reply"].encode()); return res


REPLY = "回复.md"
LAST = "全部收尾以后，最后一条命令运行 python tools/fig.py reply {fig}，照它的输出写最后一条回复。"


def reply(fig):
    """最后一条回复要带的话和大图链接，取自最近一次交付。只给链接：App 的会话里显示不了本机的图（openai/codex#69456）。"""
    from .render import heartbeat
    d = core.figdir(fig); r = current_round(d); p = d / f"r{r}/deliver" / REPLY
    if why := undelivered(d): raise FigError(why, 1)
    text = p.read_text(encoding="utf-8") if p.is_file() else ""
    pics = [p.parent / x for x in re.findall(r"^\[打开[^\]]*\]\(\S+/deliver/([^/)\s]+\.png)\)$", text, re.M)]
    if not pics: raise FigError(f"第 {r} 轮的交付没有留下回复内容（旧版交付的）。运行 python tools/fig.py deliver {fig} --what \"补交第 {r} 轮\" --same \"没有改图，补上链接\"", 1)
    if gone := [x.name for x in pics if not x.is_file()]: raise FigError("要给作者看的图不在了，重新交付：" + "、".join(gone), 1)
    if hb := heartbeat(): text = re.sub(r"http://localhost:\d+/", f"http://localhost:{hb['port']}/", text)  # 助手可能换过端口
    return text
