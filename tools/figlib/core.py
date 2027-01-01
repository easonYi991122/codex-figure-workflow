"""目录、状态、意见、确认、闸门、定稿。只用标准库。"""
import contextlib, datetime, functools, hashlib, json, math, os, re, shutil, sys, tempfile, time
from pathlib import Path

ROOT = Path(os.environ.get("FIG_ROOT") or Path(__file__).resolve().parents[2]).resolve()  # FIG_ROOT 只给测试用
FIGURES, EXAMPLES, HELPER = ROOT / "figures", ROOT / "examples", ROOT / ".helper"
TEMPLATE = ROOT / "workflow" / "templates" / "content_card.md"
KINDS = {"content": "内容卡和构图", "components": "组件", "final": "定稿"}
MIN_MM, MIN_PT = .8, 7
START = {"win32": "双击项目里的“启动助手.cmd”", "darwin": "双击项目里的“start_helper.command”"}.get(sys.platform, "在终端里运行 python3 tools/fig.py serve")


class FigError(Exception):
    def __init__(self, msg, code=2):
        super().__init__(msg)
        self.code = code


class Conflict(ValueError): pass  # 别处刚改过，页面上的是旧的


# ---------- 小工具 ----------
def now(): return datetime.datetime.now().astimezone().isoformat(timespec="seconds")
def when(t): return datetime.datetime.fromisoformat(t)
def sha256(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def replace(src, dst):
    for i in range(20):  # Windows 上目标正被读取时会短暂失败
        try: return os.replace(src, dst)
        except PermissionError:
            if i == 19: raise
            time.sleep(.05)


def write_atomic(p, data):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".tmp_")
    try:
        with os.fdopen(fd, "wb") as f: f.write(data)
        replace(tmp, p)
    except BaseException:
        if os.path.exists(tmp): os.remove(tmp)
        raise


def write_json(p, obj): write_atomic(p, (json.dumps(obj, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


def read_json(p, default=None):
    """读不到或坏了都返回 default。"""
    try: return json.loads(Path(p).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError): return default


@contextlib.contextmanager
def lock(p, wait=15):
    """读、改、写回之前先占锁：几个命令和网页同时记东西，不会互相盖掉。进程退出时系统自动放开。"""
    t0 = time.monotonic()
    with open(p, "a+b") as f:
        while True:
            try:
                if sys.platform == "win32": import msvcrt; f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else: import fcntl; fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() - t0 > wait: raise FigError("记录正被别的程序写着，稍后再试")
                time.sleep(.02)
        try: yield
        finally:
            if sys.platform == "win32": f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def one_at_a_time(fn):
    """改一张图记录的函数，第一个参数是图号。"""
    @functools.wraps(fn)
    def go(fig, *a, **k):
        with lock(writable(fig) / ".lock"): return fn(fig, *a, **k)
    return go


def svg_root(text):
    """根标签 <svg …> 在 text 里的 (起, 止)，跳过声明、注释和 DOCTYPE；不是 SVG 就是 None。"""
    i = 0
    while True:
        i += len(text[i:]) - len(text[i:].lstrip("\ufeff \t\r\n"))
        if text.startswith("<!--", i): j = text.find("-->", i + 4) + 3
        elif text.startswith("<?", i): j = text.find("?>", i + 2) + 2
        elif text.startswith("<!DOCTYPE", i):
            j = text.find(">", i) + 1; k = text.find("[", i)
            if 0 <= k < j: e = text.find("]", k); j = text.find(">", e) + 1 if e > 0 else 0
        else:
            m = re.compile(r"<(?:[\w.-]+:)?svg(?=[\s/>])[^>\"']*(?:(?:\"[^\"]*\"|'[^']*')[^>\"']*)*>").match(text, i)
            return m and m.span()
        if j <= i: return None
        i = j


def safe_out(p, *sources, kinds=()):
    """命令的输出不许盖掉原稿、定稿、记录或正在读的文件。"""
    if kinds and Path(p).suffix.lower() not in kinds: raise FigError(f"输出文件名要以 {' 或 '.join(kinds)} 结尾")
    q = Path(p).resolve(); rel = q.relative_to(FIGURES).parts if q.is_relative_to(FIGURES) else ()
    if len(rel) > 1 and (rel[1] == "input" or rel[1].startswith("final_")): raise FigError(f"{rel[1]}/ 只读，换一个输出位置")
    if q.exists() and any(Path(s).exists() and os.path.samefile(q, s) for s in sources): raise FigError("输出会盖掉正在读的文件，换一个名字")
    return Path(p)


def need_json(p):
    d = read_json(p)
    if d is None: raise FigError(f"{Path(p).name} 读不出来或不是合法 JSON：{show(p)}")
    return d


def load_state(d):
    st = need_json(d / "state.json")
    if not isinstance(st, dict) or not isinstance(st.get("confirmations", []), list): raise FigError(f"state.json 内容不对：{show(d)}/state.json")
    return st


def show(p):
    p = Path(p).resolve()
    return p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else p.name


# ---------- 图目录 ----------
def valid_id(fig): return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", fig)) and fig.lower() not in ("api", "library")  # 这两个是网址里的保留字


def figdir(fig):
    if valid_id(fig):
        for base in (FIGURES, EXAMPLES):
            if (base / fig / "state.json").is_file(): return base / fig
    raise FigError(f"没有这张图：{fig}")


def writable(fig):
    d = figdir(fig)
    if d.parent == EXAMPLES: raise FigError("示例图是只读的。要练习就运行 python tools/fig.py demo，它会复制一份到 figures/")
    return d


def all_figures():
    return [(d, base is EXAMPLES) for base in (FIGURES, EXAMPLES) if base.is_dir()
            for d in sorted(base.iterdir()) if valid_id(d.name) and (d / "state.json").is_file()]


def rounds(d): return sorted(int(p.name[1:]) for p in d.iterdir() if p.is_dir() and re.fullmatch(r"r[1-9]\d*", p.name))
def current_round(d): return (rounds(d) or [0])[-1]
def layout_path(d): return d / f"r{current_round(d)}" / "layout" / "layout.svg"
def dirs(p): return sorted(x for x in p.iterdir() if x.is_dir() and x.name[0] not in "_.") if p.is_dir() else []  # _work 之类是临时文件
def comp_round(d): return next((r for r in reversed(rounds(d)) if (d / f"r{r}" / "components").is_dir()), None)


# ---------- 组件 ----------
MAIN = ("component.svg", "image.png")
def main_file(x): return next((x / n for n in MAIN if (x / n).is_file()), None)
def is_main(rel): return bool(re.fullmatch(r"r[1-9]\d*/components/[^_./][^/]*/([^_./][^/]*/)?(component\.svg|image\.png)", rel))


def components(d, base=None):
    """最近有 components/ 的一轮：[(组件目录, [(候选名, 候选目录)])]。有子目录候选就用子目录，否则组件目录自己是唯一一版。"""
    return [(c, [(x.name, x) for x in dirs(c) if main_file(x) or (x / "preview.png").is_file()] or [("A", c)]) for c in dirs((base or d / f"r{comp_round(d)}") / "components")]


def new(fig, title, w, h, min_mm=MIN_MM, min_pt=MIN_PT):
    if not valid_id(fig): raise FigError("图号只能用字母、数字、- 和 _，例如 F01；api 和 library 是保留字")
    if not all(math.isfinite(x) and x > 0 for x in (w, h, min_mm, min_pt)): raise FigError("宽、高、最小间距、最小字号都要大于 0")
    if min_mm > 20: raise FigError("最小间距的单位是 mm，不能超过 20")
    d = FIGURES / fig
    if d.exists() or (EXAMPLES / fig).exists(): raise FigError(f"{fig} 已经存在，没有改动")
    for s in ("input", "refs"): (d / s).mkdir(parents=True)
    (d / "content_card.md").write_bytes(TEMPLATE.read_bytes() if TEMPLATE.is_file() else b"")
    write_json(d / "feedback.json", [])
    write_json(d / "state.json", {"figure": fig, "title": title, "width_mm": w, "height_mm": h, "min_mm": min_mm, "min_pt": min_pt, "confirmations": []})
    return d


@one_at_a_time
def resize(fig, w, h, words):
    """作者改了成品尺寸：记下原话和旧值。字号和间距的下限不能在这里改。"""
    if not words.strip(): raise FigError("--words 是空的：要填作者的原话")
    if not all(math.isfinite(x) and x > 0 for x in (w, h)): raise FigError("宽和高要大于 0")
    d = writable(fig); st = load_state(d)
    st.setdefault("size_changes", []).append({"at": now(), "words": words, "from": [st.get("width_mm"), st.get("height_mm")], "to": [w, h]})
    st.update(width_mm=w, height_mm=h); write_json(d / "state.json", st)
    return st


def limits(d):
    """这张图的最小间距和最小字号。"""
    st = load_state(d)
    return st.get("min_mm", MIN_MM), st.get("min_pt", MIN_PT)


def demo():
    d = FIGURES / "demo_water_cycle"
    if d.exists(): return d
    FIGURES.mkdir(exist_ok=True); tmp = Path(tempfile.mkdtemp(dir=FIGURES, prefix=".tmp_"))
    try:
        shutil.copytree(EXAMPLES / "water_cycle", tmp / "x", ignore=shutil.ignore_patterns("answers", ".lock", "make_example.py"))
        write_json(tmp / "x" / "state.json", {**load_state(tmp / "x"), "figure": d.name, "title": "水循环（练习用）"}); replace(tmp / "x", d)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    return d


# ---------- 意见 ----------
@one_at_a_time
def feedback_add(fig, text, comp=None, fx=None, fy=None, mm=None, rnd=None):
    if not text.strip(): raise FigError("意见原话是空的")
    d = writable(fig); fb = need_json(d / "feedback.json")
    r = {"n": max((f["n"] for f in fb), default=0) + 1, "round": rnd or current_round(d) or 1, "comp": comp, "fx": fx, "fy": fy,
         "mm": mm, "text": text, "status": "open", "reply": "", "at": now()}
    write_json(d / "feedback.json", fb + [r])
    return r


@one_at_a_time
def feedback_set(fig, n, status, reply=None):
    """只改状态和回复，原话不动。"""
    d = writable(fig); fb = need_json(d / "feedback.json")
    r = next((f for f in fb if f["n"] == n), None)
    if not r: raise FigError(f"没有第 {n} 条意见")
    if status == "done" and current_round(d):
        from .deliver import undelivered
        if why := undelivered(d, r.get("at"), r.get("comp")): raise FigError(f"第 {n} 条先不能记成已改：{why}")
    if status != "open" and not (reply or r.get("reply") or "").strip(): raise FigError("要用 --reply 写明怎么改的，或为什么不改")
    r["status"] = status
    if reply is not None: r["reply"] = reply
    write_json(d / "feedback.json", fb)
    return r


# ---------- 确认 ----------
def lacking(d, kind, files):
    """这类确认该包含、但 files（相对图目录）里没有的东西；齐了返回空串。"""
    if kind == "content":
        if "content_card.md" not in files: return "content_card.md"
        return "" if any(re.fullmatch(r"r[1-9]\d*/draft/[^_./][^/]*/layout\.svg", f) for f in files) else "至少一个构图草稿 r<n>/draft/<A>/layout.svg"
    if kind == "components": return "" if any(map(is_main, files)) else "至少一个组件的 component.svg 或 image.png"
    f = layout_path(d).relative_to(d).as_posix()
    return "" if f in files else f


@one_at_a_time
def confirm(fig, kind, words, files, by="author"):
    if not words.strip(): raise FigError("--words 是空的：要填作者的原话")
    d = writable(fig).resolve(); got = {}; fb = read_json(d / "feedback.json", [])
    if kind == "final" and (op := [str(f["n"]) for f in fb if f["status"] == "open"]): raise FigError(f"第 {'、'.join(op)} 条意见还没处理，先改好，或按作者的决定标成不改，再记定稿")
    for f in files:
        p = next((q.resolve() for q in (d / f, Path(f), ROOT / f) if q.exists()), None)
        if not p: raise FigError(f"找不到文件：{f}")
        if not p.is_relative_to(d): raise FigError(f"只能确认这张图目录里的文件：{f}")
        for q in sorted(x for x in p.rglob("*") if x.is_file()) if p.is_dir() else [p]:
            if q.name[0] != "." and q not in (d / "state.json", d / "feedback.json"): got[q.relative_to(d).as_posix()] = sha256(q)  # 这两个会一直变
    if not got: raise FigError("--files 里没有文件")
    if lacking(d, kind, got): raise FigError(f"{KINDS[kind]}确认要包含{lacking(d, kind, got)}")
    if kind == "content":
        text = lambda p: p.read_text(encoding="utf-8-sig", errors="replace").split() if p.is_file() else []
        if text(d / "content_card.md") in ([], text(TEMPLATE)): raise FigError("内容卡还是空模板，先写好再请作者确认")
    from .deliver import undelivered
    if why := undelivered(d): raise FigError(f"作者看到的可能不是这一版，先不能记确认：{why}")
    if kind == "components": one_choice(d, got)
    if kind == "final" and (why := unlike(d)): raise FigError("整图和组件还不一致，先不能定稿：" + "；".join(why))
    if kind == "final": got |= {f: sha256(d / f) for f in ("content_card.md", "science/verdict.json") if (d / f).is_file()}  # 内容或科学要求再变，定稿确认也作废
    st = load_state(d); c = {"kind": kind, "by": by, "at": now(), "words": words, "files": got, "feedback": settled(fb)}
    st.setdefault("confirmations", []).append(c); write_json(d / "state.json", st)
    return c


def unlike(d):
    from .deliver import problems
    try: return problems(d)
    except FigError as e: return [str(e)]


def page_says(d):
    """作者在审阅页给最新一轮每件选了什么：{组件: 答案}。"""
    a = read_json(d / "answers" / f"r{comp_round(d)}.json")
    return {x["id"]: x for x in a.get("items", []) if isinstance(x, dict) and "id" in x} if isinstance(a, dict) else {}


def against(x, cand):
    """这个答案不同意用画法 cand？没答的不算。"""
    return bool(x) and (x.get("verdict") in ("要改", "重画") or x.get("cand") not in (None, cand))


def one_choice(d, got):
    """每件只能确认一种画法，而且不能和作者在审阅页选的相反。"""
    from .deliver import ignored
    cr = comp_round(d); said = page_says(d); seen = {}; late = {c: (q, v) for c, q, v in ignored(d)}
    for f in filter(is_main, got):
        p = f.split("/"); c, cand = p[2], p[3] if len(p) == 5 else "A"
        if seen.setdefault((p[0], c), cand) != cand: raise FigError(f"{c} 有几种画法，--files 只写作者选的那一种")
        x = said.get(c)
        if late.get(c) and p[0] == f"r{cr}": raise FigError(f"作者在第 {late[c][0]} 轮的审阅页说 {c} {late[c][1]}，图还没有动过，不能确认。改好再交付；作者改了主意，就请作者在审阅页给它重新选一次")
        if p[0] == f"r{cr}" and against(x, cand): raise FigError(f"作者在审阅页给 {c} 选的是“{x.get('verdict') or '没选'}”、画法 {x.get('cand') or '没选'}，和这次确认不一致。请作者在审阅页改选后再记")


def settled(fb):
    """全部意见和处理结果的指纹。"""
    return hashlib.sha256(json.dumps([[f["n"], f["text"], f["status"]] for f in fb], ensure_ascii=False).encode()).hexdigest()[:16]


def refused(d, c, h, at):
    """作者在哪一轮的审阅页否决过这个文件（组件 c，哈希 h），而且是在确认之后。复制到下一轮也算。"""
    for r in rounds(d):
        a = read_json(d / "answers" / f"r{r}.json"); x = next((x for x in a.get("items", []) if isinstance(x, dict) and x.get("id") == c), None) if isinstance(a, dict) else None
        if not x or datetime.datetime.fromisoformat(a["at"]) < datetime.datetime.fromisoformat(at): continue
        k = d / f"r{r}" / "components" / c
        if any(main_file(p) and sha256(main_file(p)) == h and against(x, i) for i, p in [(p.name, p) for p in dirs(k)] + [("A", k)]): return True
    return False


def agreed(d):
    """作者确认过的组件文件：{(组件, 哈希)}。确认之后没动过的，不用再查前后关系。"""
    return {(f.split("/")[2], h) for c in load_state(d).get("confirmations", []) if c["kind"] == "components" and (c.get("by") == "author" or os.environ.get("FIG_TEST") == "1") for f, h in c["files"].items() if is_main(f)}


def confirm_missing(d, kind):
    everyone = [c for c in load_state(d).get("confirmations", []) if c["kind"] == kind]
    cs = [c for c in everyone if c.get("by") == "author" or os.environ.get("FIG_TEST") == "1"]
    if everyone and not cs: return [f"{KINDS[kind]}只有测试确认，不是作者确认（做流程测试时设环境变量 FIG_TEST=1）"]
    if kind == "components":  # 各次确认累计：主文件没变就不用重新确认
        if not components(d): return [f"r{comp_round(d) or '<n>'}/components/ 里还没有组件"]
        seen = {(f.split("/")[2], h): c["at"] for c in cs for f, h in c["files"].items() if is_main(f)}  # 连组件名一起认，别的件的确认不顶用
        left = [c.name for c, cands in components(d) if not any(main_file(x) and (c.name, sha256(main_file(x))) in seen for _, x in cands)]
        no = [c.name for c, cands in components(d) if c.name not in left and all(refused(d, *k, seen[k]) for _, x in cands if main_file(x) and (k := (c.name, sha256(main_file(x)))) in seen)]
        return ([f"r{comp_round(d)} 里这些组件作者没确认，或确认后改过：{'、'.join(left)}"] if left else []) + ([f"确认之后作者又在审阅页改了主意：{'、'.join(no)}。先按新的意思改，或请作者在审阅页改回来"] if no else [])
    if not cs: return [f"缺作者对{KINDS[kind]}的确认（confirm {d.name} {kind}）"]
    c = cs[-1]; must = lacking(d, kind, c["files"])
    if kind == "final" and "feedback" in c and c["feedback"] != settled(read_json(d / "feedback.json", [])): return ["定稿确认之后意见有增加或改判，处理完要请作者重新确认"]
    if must: return [f"{KINDS[kind]}确认的不是当前这一版（缺 {must}），要重新确认"]
    bad = [f for f, h in c["files"].items() if not (d / f).is_file() or sha256(d / f) != h]
    return [f"{KINDS[kind]}确认之后文件变了，要重新确认：{'、'.join(bad)}"] if bad else []


# ---------- 闸门 ----------
def canvas_wrong(d, svg):
    """画布要和立项时的毫米尺寸一致，否则量出来的字号和间距都不算数。高度可以更小。"""
    st = need_json(d / "state.json"); text = svg.read_text(encoding="utf-8-sig", errors="replace"); root = text[slice(*svg_root(text) or (0, 0))]; m = re.search(r"\sviewBox\s*=\s*[\"']([^\"']+)", root)
    try: _, _, w, h = map(float, m[1].replace(",", " ").split())
    except (TypeError, ValueError): return [f"{show(svg)} 没有正确的 viewBox"]
    W, H = st.get("width_mm"), st.get("height_mm"); unit = {"mm": 1, "cm": 10, "in": 25.4, "pt": 25.4 / 72, "pc": 25.4 / 6, "px": 25.4 / 96, "": 25.4 / 96}
    for k, want in (("width", w), ("height", h)):
        v = re.search(rf"\s{k}\s*=\s*[\"']\s*([\d.]+)\s*([a-z]*)\s*[\"']", root)
        if v and v[2] in unit and abs(float(v[1]) * unit[v[2]] - want) > .1: return [f"{show(svg)} 的 {k} 写的是 {v[1]}{v[2]}，和 viewBox 的 {want:g} mm 对不上，插进稿子会缩放。删掉它或写成 {want:g}mm"]
    return [] if W is None or H is None or (abs(w - W) <= .1 and 0 < h <= H + .1) else [f"画布是 {w:g} × {h:g} mm，这张图定的是宽 {W:g}、高不超过 {H:g} mm"]


def gate(fig, step):
    """返回还缺什么；空列表 = 可以开始这一步。"""
    if step == 0: return []  # 一次性准备，那时图可能还没建
    if not 1 <= step <= 10: raise FigError("步号是 0 到 10")
    d = figdir(fig); r = current_round(d); rd = d / f"r{r}"; svg = layout_path(d); sha = sha256(svg) if svg.is_file() else None; miss = []

    def verdict(p, want, hashed):
        v = read_json(p); name = p.relative_to(d).as_posix()
        if not isinstance(v, dict): return miss.append(f"缺 {name}")
        if str(v.get("verdict", "")).lower() != want.lower(): return miss.append(f"{name} 的结论是 {v.get('verdict')}，要 {want}")
        level = lambda i: re.sub(r"\W+", "_", str(i.get("level", "")).strip().lower()) if isinstance(i, dict) else ""
        if v.get("must_fix") or any(level(i) == "must_fix" for i in v.get("issues") or []): return miss.append(f"{name} 里还有必须改的（must_fix）")
        if hashed and (not sha or v.get("svg_sha256") != sha): miss.append(f"{name} 查的不是现在的 layout.svg，要重查")

    if step in (3, 6, 9, 10) and r:  # 请作者看之前，两边都要更新好
        from .deliver import comps, undelivered
        if step == 6 and not comps(d, r): miss.append(f"第 {r} 轮还没有组件")
        if why := undelivered(d): miss.append(why)
    if step >= 2: verdict(d / "science" / "verdict.json", "GO", False)
    if step >= 4:
        from .deliver import figures
        miss += confirm_missing(d, "content"); two = [f.parent.name for f in figures(d, r)] if r else []
        if len(two) > 1 and not miss: miss.append(f"第 {r} 轮有几版整图等作者选：{'、'.join(two)}。选定后重新记 content 确认")
    if step in (5, 6) and r and confirm_missing(d, "components"):
        from .layers import unchecked
        try: bad = unchecked(d, r, agreed(d))
        except FigError as e: bad = []; miss.append(f"前后关系的检查记录读不出来：{e}")
        if bad: miss.append("这些组件的前后关系还没过，派新的 layers-check 查（见 steps.md 第 4 步），画错的先改：" + "；".join(bad))
    if step >= 7: miss += confirm_missing(d, "components")
    if step >= 8:
        if not sha: miss.append(f"缺 {svg.relative_to(d).as_posix()}" if r else "还没有任何一轮（r1/）")
        need = limits(d)
        if sha: miss += unlike(d)
        if sha: miss += canvas_wrong(d, svg)
        for n, key, low, word in (("measure.json", "min_pt", need[1], "最小字号"), ("gaps.json", "min_mm", need[0], "最小间距")) if sha else ():
            q = read_json(rd / "layout" / "qa" / n); name = f"r{r}/layout/qa/{n}"
            if not isinstance(q, dict): miss.append(f"缺 {name}（先跑 check）")
            elif q.get("svg_sha256") != sha: miss.append(f"{name} 量的不是现在的 layout.svg，要重跑 check")
            elif q.get("no_gap"): miss.append(f"{name} 是 --no-gap 的结果，要连间距一起重跑 check")
            elif not (isinstance(q.get(key), (int, float)) and q[key] >= low): miss.append(f"{name} 用的{word}是 {q.get(key)}，这张图要 {low}，要重跑 check")
            elif q.get("ok") is not True: miss.append(f"{name} 不合格")
    if step >= 9 and sha:
        verdict(rd / "check" / "figure" / "verdict.json", "pass", True)
        p = rd / "check" / "science" / "verdict.json"; verdict(p, "GO", True); v = read_json(p); need = d / "science" / "verdict.json"
        if isinstance(v, dict) and need.is_file() and v.get("science_sha256") != sha256(need): miss.append(f"{p.relative_to(d).as_posix()} 不是按现在的 science/verdict.json 查的，要重查")
    if step >= 10:
        if sha:
            miss += confirm_missing(d, "final"); png = rd / "layout/qa/render.png"; q = read_json(rd / "layout/qa/measure.json"); q = q if isinstance(q, dict) else {}
            if not png.is_file() or q.get("png_sha256") != sha256(png): miss.append(f"缺 {show(png)}，或它不是最近一次 check 出的，要重跑 check")
            elif not (isinstance(q.get("dpi"), (int, float)) and q["dpi"] >= 300): miss.append(f"{show(png)} 只有 {q.get('dpi')} dpi，定稿至少 300，要重跑 check")
        fb = read_json(d / "feedback.json")
        if fb is None: miss.append("feedback.json 读不出来")
        op = [str(f["n"]) for f in fb or [] if f["status"] == "open"]
        if op: miss.append(f"还有 {len(op)} 条意见没处理：第 {'、'.join(op)} 条")
    return miss


def status(fig):
    d = figdir(fig); step = max(s for s in range(1, 11) if not gate(fig, s))
    st = load_state(d); fb = read_json(d / "feedback.json", [])
    return {"figure": fig, "title": st.get("title", ""), "round": current_round(d), "step": step, "missing": gate(fig, step + 1) if step < 10 else [],
            "open_feedback": sum(f["status"] == "open" for f in fb), "final": sorted(p.name for p in d.glob("final_*") if p.is_dir())}


NOTES = "讲稿备注.md"  # 放在 figures/<图号>/ 下，定稿的 PPT 自动带上


def read_notes(p):
    try: return Path(p).read_text(encoding="utf-8-sig").strip() or None
    except (OSError, UnicodeDecodeError): raise FigError(f"读不到 {p}：文件不存在、正被别的程序占用，或不是 UTF-8 编码")


@one_at_a_time
def freeze(fig):
    from .pptx import write_pptx
    d = writable(fig); svg = layout_path(d); qa = svg.parent / "qa"
    if not qa.is_dir(): raise FigError(f"还不能定稿：缺 {show(qa)}/", 1)
    with lock(qa / ".lock"): return _freeze(fig, d, svg, write_pptx)  # 过闸门到复制完，不让 check 换文件


def _freeze(fig, d, svg, write_pptx):
    miss = gate(fig, 10)
    if miss: raise FigError("还不能定稿：\n" + "\n".join("- " + m for m in miss), 1)
    base = f"final_{datetime.date.today():%Y%m%d}"; out, n = d / base, 1
    while out.exists(): n += 1; out = d / f"{base}_{n}"  # 同一天再定稿就加序号，不覆盖
    png = svg.parent / "qa" / "render.png"; notes = read_notes(d / NOTES) if (d / NOTES).is_file() else None
    tmp = Path(tempfile.mkdtemp(dir=d, prefix=".tmp_final_"))
    try:
        for f in (svg, png, d / "content_card.md", d / "state.json"): shutil.copyfile(f, tmp / f.name)
        q = need_json(png.parent / "measure.json")  # 复制的这一刻有没有别的命令正在换文件
        if (sha256(tmp / svg.name), sha256(tmp / png.name)) != (q.get("svg_sha256"), q.get("png_sha256")): raise FigError("定稿时文件正在变，等别的命令跑完再试")
        if (d / NOTES).is_file(): shutil.copyfile(d / NOTES, tmp / NOTES)
        ppt = {**write_pptx(tmp / svg.name, tmp / f"{fig}.pptx", notes), "notes": bool(notes)}
        st = load_state(d)
        write_json(tmp / "manifest.json", {"figure": fig, "title": st.get("title", ""), "round": current_round(d), "at": now(),
                   "pptx": ppt, "files": {p.name: sha256(p) for p in sorted(tmp.iterdir())}, "test": any(c.get("by") != "author" for c in st["confirmations"])})
        replace(tmp, out)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True); raise
    return out
