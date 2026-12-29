"""参考库和经验：找来的、用户给的参考图，作者怎么选的，以及从意见里学到什么。只用标准库。
library/index.json 随仓库发布，只读；library/local/ 只留在本机（不进 git）。
助手只写 picks.json 和 inbox/，命令行写其余的。"""
import functools, hashlib, re
from pathlib import Path
from . import core
from .core import FigError, now, read_json, write_atomic, write_json

LIB = core.ROOT / "library"; LOCAL = LIB / "local"
KINDS = {"style": "风格", "structure": "结构", "data": "数据", "layout": "版式"}
PICKS = {"like": "值得学", "part": "只学一部分", "no": "不要"}
MAGIC = {".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff"}
MAX_IMAGE = 15_000_000


def guard(p):
    """沙箱里的程序能改 library/，助手在沙箱外写之前要确认没被指到项目外面。"""
    p = Path(p)
    if not p.parent.resolve().is_relative_to(LIB.resolve()) or not LIB.resolve().is_relative_to(core.ROOT) or p.is_symlink(): raise FigError("library 指到了项目外面，没有保存")
    return p


def bad(p): return FigError(f"{core.show(p)} 读不出来或格式不对。为免丢掉原来的内容，先修好或移走它，再重试")


def locked(fn):
    """改 library/local/ 里的记录要先占锁。先确认没被指到外面，再建目录。"""
    @functools.wraps(fn)
    def go(*a, **k):
        guard(LOCAL); LOCAL.mkdir(parents=True, exist_ok=True)
        with core.lock(guard(LOCAL / ".lock")): return fn(*a, **k)
    return go


def rows(p, need=("id", "title", "kind")):
    if not p.exists(): return []
    d = read_json(p)
    if not isinstance(d, list) or not all(isinstance(x, dict) and all(isinstance(x.get(k), (int if k == "n" else str)) for k in need) for x in d): raise bad(p)
    return d


def picks():
    p = LOCAL / "picks.json"
    if not p.exists(): return {}
    d = read_json(p)
    if not isinstance(d, dict) or not all(isinstance(x, dict) and x.get("pick") in (None, *PICKS) and isinstance(x.get("words", ""), str) for x in d.values()): raise bad(p)
    return d
def bundled(): return [{**r, "by": "bundled"} for r in rows(LIB / "index.json")]
def inbox():
    d = LOCAL / "inbox"; used = {r.get("sha256") for r in rows(LOCAL / "refs.json")}
    return [p for p in sorted(d.iterdir()) if p.is_file() and p.suffix.lower() in MAGIC and core.sha256(p) not in used] if d.is_dir() else []


def ref_list(fig=None, kind=None):
    P = picks(); out = rows(LOCAL / "refs.json") + bundled()
    out = [{**r, "pick": P.get(r["id"], {}).get("pick"), "words": P.get(r["id"], {}).get("words", "")} for r in out]
    return [r for r in out if (not kind or r.get("kind") == kind) and (not fig or not r.get("figures") or fig in r["figures"])]


def image_kind(b): return next((k for k, m in MAGIC.items() if b.startswith(m)), None)


@locked
def ref_add(title, kind, by, file=None, url="", cite="", licence="", take="", skip="", figures=()):
    if not title.strip(): raise FigError("--title 是空的")
    if url and not re.match(r"https?://", url): raise FigError("--url 要以 http:// 或 https:// 开头")
    if not file and not url: raise FigError("--file 和 --url 至少给一个")
    if by == "search" and not (url and take.strip()): raise FigError("自己找来的参考要有 --url（出处）和 --take（学什么）")
    L = rows(LOCAL / "refs.json"); sha = rel = None
    if file:
        f = Path(file)
        if not f.is_file(): raise FigError(f"找不到文件：{file}")
        b = f.read_bytes(); ext = image_kind(b)
        if not ext: raise FigError("只收 PNG 和 JPG 图片。别的格式先截图或导出")
        sha = hashlib.sha256(b).hexdigest(); same = next((r for r in L if r.get("sha256") == sha), None)
        if same: raise FigError(f"这张图已经在库里：{same['id']} {same['title']}")
        rel = f"local/files/{sha[:12]}{ext}"; write_atomic(guard(LIB / rel), b)
    n = max((int(m[1]) for r in L if (m := re.fullmatch(r"R(\d+)", r["id"]))), default=0) + 1
    r = {"id": f"R{n}", "title": title, "kind": kind, "by": by, "file": rel, "sha256": sha, "url": url, "cite": cite, "licence": licence, "take": take, "skip": skip, "figures": list(figures), "at": now()}
    write_json(guard(LOCAL / "refs.json"), L + [r]); return r


@locked
def ref_rate(i, pick, words=None):
    """作者对一张参考的取舍。words 是原话；没说就保留以前的话，不替作者补。"""
    if i not in {r["id"] for r in ref_list()}: raise FigError(f"没有这张参考：{i}")
    P = picks(); P[i] = {"pick": pick, "words": P.get(i, {}).get("words", "") if words is None else words, "at": now()}; write_json(guard(LOCAL / "picks.json"), P); return {"id": i, **P[i]}


@locked
def save_picks(a):
    """审阅页提交的取舍。"""
    known = {r["id"] for r in ref_list()}; items = a.get("items") if isinstance(a, dict) else None
    if not isinstance(items, list): raise ValueError("格式不对")
    for x in items:
        if not isinstance(x, dict) or not isinstance(x.get("id"), str) or x["id"] not in known or x.get("pick") not in (None, *PICKS) or not isinstance(x.get("words", ""), str): raise ValueError("参考或选项不认识")
        if not isinstance(x.get("was"), dict): raise core.Conflict("这个页面是旧的，先刷新")
    P = picks()
    for x in items:
        old = P.get(x["id"], {}); was = x["was"]
        if (was.get("pick"), was.get("words") or "") != (old.get("pick"), old.get("words") or ""): raise core.Conflict("另一个页面刚改过这一张，这里的是旧的。先把没存上的话复制出来，再刷新")
        if x.get("pick") or x.get("words"): P[x["id"]] = {"pick": x.get("pick"), "words": x.get("words", ""), "at": now()}
        else: P.pop(x["id"], None)
    write_json(guard(LOCAL / "picks.json"), P)


def upload(name, b):
    ext = image_kind(b)
    if not ext: raise ValueError("只收 PNG 和 JPG 图片")
    stem = re.sub(r"[^\w-]+", "_", Path(name).stem)[:40].strip("_") or "image"; p = LOCAL / "inbox" / f"{stem}_{hashlib.sha256(b).hexdigest()[:8]}{ext}"
    guard(LOCAL / "inbox"); write_atomic(guard(p), b); return p.name


# ---------- 经验 ----------
def lessons(fig=None, active=False):
    return [x for x in rows(LOCAL / "lessons.json", ("n", "text", "source", "scope", "status", "words")) if (not active or x["status"] == "kept") and (not fig or x["scope"] in ("project", fig))]


@locked
def lesson_add(text, source, scope="project"):
    """主控归纳出来的，先是“待定”，作者说了才算。"""
    if not text.strip() or not source.strip(): raise FigError("--text（学到什么）和 --source（来自哪条意见或哪张参考）都要写")
    if scope != "project": core.figdir(scope)
    L = lessons(); r = {"n": max((x["n"] for x in L), default=0) + 1, "text": text, "source": source, "scope": scope, "status": "proposed", "words": "", "at": now()}
    write_json(guard(LOCAL / "lessons.json"), L + [r]); return r


@locked
def lesson_decide(n, status, words, text=None):
    if not words.strip(): raise FigError("--words 是空的：要填作者的原话")
    L = lessons(); r = next((x for x in L if x["n"] == n), None)
    if not r: raise FigError(f"没有第 {n} 条经验")
    if text is not None and text.strip() and text != r["text"]: r.setdefault("before", []).append(r["text"]); r["text"] = text
    r.update(status=status, words=words, decided=now()); write_json(guard(LOCAL / "lessons.json"), L); return r
