"""助手：在沙箱外运行。供审阅页读数据、收作者的选择，并替沙箱里的命令开浏览器。只监听 127.0.0.1。"""
import base64, hashlib, http.client, json, os, re, shutil, threading, time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit
from . import core, deliver, refs, render
from .core import Conflict, EXAMPLES, HELPER, ROOT, FigError, all_figures, dirs, figdir, load_state, main_file, now, read_json, rounds, status, write_json
from .render import heartbeat, inside, job_files, run_job

PAGE = Path(__file__).resolve().parents[1] / "review" / "index.html"
TYPES = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
MAX_BODY = 1_000_000
SANDBOX = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; sandbox"  # 单独打开图文件时
APP = "figure-workflow-helper"
ME = hashlib.sha256(str(ROOT).encode()).hexdigest()[:16]  # 认出是不是同一个项目的助手，不外露路径


# ---------- 数据 ----------
def seen(d):
    """给作者看的各轮目录：{轮次: 目录}。交付过就只到那一轮，而且看快照；没交付的改动不露出来。"""
    p = deliver.published(d); return {r: deliver.kept_shot(d, r) or d / f"r{r}" for r in rounds(d) if not p or r <= p[0]} if p else {r: d / f"r{r}" for r in rounds(d)}


def versions(d):
    at = seen(d); R = list(at); lay = {r: at[r] / "layout/layout.svg" for r in R}
    got = [(f"r{r}", f"第 {r} 版", lay[r]) for r in R if lay[r].is_file()]; top = max((r for r in R if lay[r].is_file()), default=0)
    r = next((r for r in reversed(R) if r > top and any((x / "layout.svg").is_file() for x in dirs(at[r] / "draft"))), None)
    if not r: return got
    drafts = [(f"r{r}{x.name}", f"第 {r} 轮方案 {x.name}" if top else f"方案 {x.name}", x / "layout.svg") for x in dirs(at[r] / "draft") if (x / "layout.svg").is_file()]
    # 作者选定构图以后只给看选定的，免得钉子落到没选的那版上
    picked = next((c.get("files", {}) for c in reversed(load_state(d).get("confirmations", [])) if c.get("kind") == "content"), {})
    return got + ([v for v in drafts if f"r{r}/draft/{v[2].parent.name}/layout.svg" in picked] or drafts)


def shot(d):
    """作者正在看的是哪一次交付，提交答案时要带回来核对。"""
    p = deliver.published(d); return p[1].relative_to(d).as_posix() if p else ""


def comp_seen(d):
    """作者看到的组件是哪一轮的：(轮次, 目录)。"""
    return next(((r, x) for r, x in reversed(seen(d).items()) if (x / "components").is_dir()), (None, None))


def components(d):
    out = []; pic = lambda x: main_file(x) or (x / "preview.png" if (x / "preview.png").is_file() else None)
    for c, cands in core.components(d, comp_seen(d)[1]):
        cands = [a for a in cands if pic(a[1])]
        note = lambda x: n if isinstance(n := read_json(x / "notes.json"), dict) else {}
        if cands: out.append({"id": c.name, "name": note(c).get("name") or c.name, "ask": note(c).get("ask") or "",
                              "cands": [{"id": i, "name": (note(x).get("name") if x != c else "") or "", "file": pic(x)} for i, x in cands]})
    return out


def told(d, r, answers):
    """作者在会话里选定、比审阅页上记的还新的画法：{组件: 画法}。组件页照着标出来。"""
    a = answers if isinstance(answers, dict) else {}; at = core.when(a["at"]) if a.get("at") else None; mine = {x.get("id") for x in a.get("items", []) if isinstance(x, dict) and x.get("cand")}; said = deliver.choices(d); out = {}
    for c, (fs, wait) in deliver.wanted(d, r).items():
        if wait or len(deliver.comps(d, r)[c]) < 2: continue
        t = next(t for t, i, k, *_ in said if (i, k) == (c, fs[0].parent.name))
        if c not in mine or at is None or t > at: out[c] = fs[0].parent.name
    return out


def review(d, example):
    st, cr = load_state(d), comp_seen(d)[0]; stat = []; shown = max(seen(d), default=0); fb = read_json(d / "feedback.json", [])

    def ref(p): s = p.stat(); stat.append((s.st_mtime_ns, s.st_size)); return p.relative_to(d).as_posix()
    def held(p):
        try: return deliver.holds(p)
        except (FigError, OSError): return {}
    try: card = (d / "content_card.md").read_text(encoding="utf-8-sig")
    except OSError: card = ""
    data = {"id": d.name, "figure": st.get("title") or d.name, "example": example, "size": f"{st.get('width_mm', '?'):g} × {st.get('height_mm', '?'):g} mm" if "width_mm" in st else "", "round": shown, "shot": shot(d), "comp_round": cr,
            "versions": [{"id": i, "label": l, "file": ref(p), "holds": held(p) if deliver.home(p) == comp_seen(d)[1] else {}} for i, l, p in versions(d)], "behind": deliver.behind(d), "last": deliver.last_change(d), "feedback": [f for f in fb if isinstance(f, dict)] if isinstance(fb, list) else [],
            "components": [{**c, "cands": [{**a, "file": ref(a["file"])} for a in c["cands"]]} for c in components(d)], "card": card}
    data["stamp"] = hashlib.sha256(json.dumps([{**data, "behind": ""}, stat], ensure_ascii=False).encode()).hexdigest()[:16]  # 不含作者自己的答案
    data["answers"] = read_json(d / "answers" / f"r{cr}.json") if cr else None
    data["told"] = told(d, cr, data["answers"]) if cr else {}
    return data


def figure_list():
    out = []
    for d, ex in all_figures():
        try: v = versions(d); s = status(d.name)
        except Exception as e:  # 一张图的文件坏了，不连累别的图
            out.append({"id": d.name, "title": d.name, "example": ex, "error": str(e) if isinstance(e, FigError) else "这张图的文件读不出来"}); continue
        out.append({"id": d.name, "title": s["title"], "example": ex, "round": max(seen(d), default=0), "step": s["step"], "open": s["open_feedback"], "final": bool(s["final"]), "thumb": v[-1][2].relative_to(d).as_posix() if v else None})
    return out


def save_answers(d, a):
    cr = comp_seen(d)[0]
    if not isinstance(a, dict) or type(a.get("round")) is not int or not isinstance(a.get("items"), list): raise ValueError("格式不对")
    if a["round"] != cr: raise ValueError("已经有新一轮，请刷新页面")
    if a.get("shot", shot(d)) != shot(d): raise ValueError("图又更新过了，请刷新页面，看过新的再选")
    known, items = {c["id"]: c for c in components(d)}, []
    for x in a["items"]:
        c = known.get(x.get("id")) if isinstance(x, dict) and isinstance(x.get("id"), str) else None
        if not c or x.get("cand") not in [None, *(k["id"] for k in c["cands"])] or x.get("verdict") not in (None, "通过", "要改", "重画") or not isinstance(x.get("note", ""), str): raise ValueError("组件或答案不认识")
        items.append({"id": c["id"], "name": c["name"], "cand": x.get("cand"), "verdict": x.get("verdict"), "note": x.get("note", ""), "sha": {k["id"]: core.sha256(k["file"]) for k in c["cands"]}})
    p = d / "answers" / f"r{cr}.json"
    if not p.parent.resolve().is_relative_to(ROOT): raise ValueError("answers 指到了项目外面，没有保存")
    with core.lock(d / ".lock"):
        rev = (read_json(p) or {}).get("rev", 0)
        if a.get("rev", 0) != rev: raise Conflict("另一个页面刚改过这一轮，这里的是旧的。先把没存上的话复制出来，再刷新")
        write_json(p, {"round": cr, "rev": rev + 1, "submitted": a.get("submitted") is True, "at": now(), "items": items})
    return rev + 1


def safe_file(d, rel):
    """图目录里的 svg/png/jpg，别的一律 None。"""
    if not rel or any(c in rel for c in "\\:\0") or ".." in rel.split("/") or rel.startswith("/"): return None
    p = (d / rel).resolve()
    return p if p.is_relative_to(d.resolve()) and p.is_relative_to(ROOT) and p.suffix.lower() in TYPES and p.is_file() else None


def library():
    """参考库页面的数据。用户刚放进来、还没登记的图也列出来。"""
    keep = ("id", "title", "kind", "by", "file", "url", "cite", "licence", "take", "skip", "pick", "words")
    return {"refs": [{k: r.get(k) for k in keep} for r in refs.ref_list()], "inbox": [f"local/inbox/{p.name}" for p in refs.inbox()]}


def page():
    """审阅页和它的 CSP：只放行页面自己那段脚本（按哈希），图里带进来的脚本一律不跑；不许连外部。"""
    b = PAGE.read_bytes().replace(b"\r\n", b"\n"); h = base64.b64encode(hashlib.sha256(re.search(rb"<script>(.*?)</script>", b, re.S)[1]).digest()).decode()
    return b, f"default-src 'none'; script-src 'sha256-{h}'; style-src 'unsafe-inline'; img-src 'self' data: blob:; font-src data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"


# ---------- HTTP ----------
class Handler(BaseHTTPRequestHandler):
    timeout = 60

    def reply(s, code, body=b"", kind="application/json; charset=utf-8", **head):
        if not isinstance(body, bytes): body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        s.send_response(code)
        for k, v in {"Content-Type": kind, "Content-Length": len(body), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", **{k.replace("_", "-"): v for k, v in head.items()}}.items(): s.send_header(k, str(v))
        s.end_headers(); s.wfile.write(body)

    def page(s): b, csp = page(); s.reply(200, b, "text/html; charset=utf-8", Content_Security_Policy=csp, Referrer_Policy="no-referrer")
    def err(s, code, msg): s.reply(code, {"error": msg})
    def hosts(s): return {f"localhost:{s.server.server_port}", f"127.0.0.1:{s.server.server_port}"}

    def route(s):
        """返回 (图目录, 图号, 剩下的路径)；图号为 None 表示根。"""
        path = unquote(urlsplit(s.path).path); fig, _, rest = path.lstrip("/").partition("/")
        if fig == "library": return refs.LIB, fig, rest
        return (None, None, path) if not fig or fig == "api" else (figdir(fig), fig, rest)

    def do_GET(s):
        if s.headers.get("Host") not in s.hosts(): return s.err(403, "地址不对")  # 防 DNS 重绑定
        try:
            d, fig, rest = s.route()
            if fig is None:
                if rest == "/": return s.page()
                if rest == "/api/ping": return s.reply(200, {"app": APP, "project": ME, "v": render.VERSION})
                if rest == "/api/list": return s.reply(200, figure_list())
            elif rest == "":
                if not urlsplit(s.path).path.endswith("/"): return s.reply(302, b"", Location=f"/{fig}/")
                return s.page()
            elif fig == "library" and rest == "api/refs": return s.reply(200, library())
            elif fig != "library" and rest == "api/review": return s.reply(200, review(d, d.parent == EXAMPLES))
            elif fig != "library" and rest.startswith("api/figure/"):  # 整图换上几种画法看看，不改文件
                f = safe_file(d, rest[11:]) if re.fullmatch(r"r\d+/(deliver/shown_\d+/)?(layout|draft/[^/]+)/layout\.svg", rest[11:]) else None  # 页面打开时看的是哪一份，就从哪一份换
                if not f: return s.err(404, "图已经更新过了，请刷新页面")
                return s.reply(200, deliver.tried(d, f, dict(parse_qsl(urlsplit(s.path).query))), TYPES[".svg"], Content_Security_Policy=SANDBOX)
            elif rest.startswith("file/") and (p := safe_file(d, rest[5:])):
                return s.reply(200, p.read_bytes(), TYPES[p.suffix.lower()], Content_Security_Policy=SANDBOX)
        except FigError as e: return s.err(404, str(e))
        except OSError: return s.err(500, "文件正在改动，稍后再试")
        except Exception as e: return s.err(500, f"有文件的内容不对，读不了（{type(e).__name__}）")
        s.err(404, "没有这个页面")

    def do_POST(s):
        n = s.headers.get("Content-Length") or ""; up = urlsplit(s.path).path == "/library/api/upload"
        if not n.isdigit() or int(n) > (refs.MAX_IMAGE if up else MAX_BODY): return s.err(413, "内容太大")
        body = s.rfile.read(int(n))  # 先读完再回话，不然对方只看到连接断了
        if s.headers.get("Host") not in s.hosts() or s.headers.get("Origin") != "http://" + s.headers["Host"]: return s.err(403, "来源不对")
        try:
            d, fig, rest = s.route()
            if fig == "library":
                if up: return s.reply(200, {"ok": True, "name": refs.upload(unquote(urlsplit(s.path).query)[:200], body)})
                if rest != "api/save": return s.err(404, "没有这个接口")
                refs.save_picks(json.loads(body)); return s.reply(200, {"ok": True})
            if rest != "api/save": return s.err(404, "没有这个接口")
            return s.reply(200, {"ok": True, "rev": save_answers(d, json.loads(body))})
        except FigError as e: return s.err(404, str(e))
        except Conflict as e: return s.err(409, str(e))
        except ValueError as e: return s.err(400, "内容不是合法 JSON" if isinstance(e, (json.JSONDecodeError, UnicodeDecodeError)) else str(e))
        except OSError: return s.err(500, "没存上：文件正被占用，稍后再试")
        except Exception as e: return s.err(500, f"没存上：有文件的内容不对（{type(e).__name__}）")

    def log_message(s, *a): pass


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"  # Windows 上这个选项会让两个程序占同一个端口
    daemon_threads = True


# ---------- 启动 ----------
def ping(port):
    """只问本机这个端口，不跟随跳转。"""
    if type(port) is not int or not 0 < port < 65536: return None
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try: c.request("GET", "/api/ping"); r = c.getresponse(); d = json.loads(r.read(1000)) if r.status == 200 else None; return d if isinstance(d, dict) else None
    except (OSError, ValueError, http.client.HTTPException): return None
    finally: c.close()


def running(port):
    """这个端口上已经有本项目的助手就说明情况，返回退出码；没有返回 None。"""
    p = ping(port) or {}
    if p.get("app") != APP or p.get("project") != ME: return None
    old = p.get("v") != render.VERSION
    print(f"旧版助手还开着（端口 {port}）。先关掉它的窗口，再启动一次。" if old else f"助手已经在运行：http://localhost:{port}/")
    return 1 if old else 0


def work(stop):
    busy, bad = {}, set()

    def run(f):
        t = time.time()
        try: ok = run_job(f)
        except Exception as e: bad.add(f.name); print(f"{time.strftime('%H:%M:%S')}  跳过一件任务：{e}", flush=True); return
        print(f"{time.strftime('%H:%M:%S')}  代画一张，{'好了' if ok else '没画成'}，{time.time() - t:.1f} 秒", flush=True)
    with ThreadPoolExecutor(render.MAX_OPEN) as ex:  # 只领画得过来的，别的留在队列里，发起的命令不等了就能撤掉
        while not stop.wait(.2):
            busy = {k: v for k, v in busy.items() if not v.done()}
            age = lambda x: time.time() - x.stat().st_mtime
            for f in job_files("queue"):
                if len(busy) >= render.MAX_OPEN: break
                try:
                    if age(f) > 300: inside(f).unlink(missing_ok=True)  # 发起的命令早就不等了
                    elif f.name not in busy and f.name not in bad: busy[f.name] = ex.submit(run, f)
                except (OSError, FigError): continue
            for x in job_files("done"):
                try:
                    if age(x) > 600: shutil.rmtree(inside(x), ignore_errors=True)
                except (OSError, FigError): pass


def beat(stop, port):
    while True:
        try: write_json(inside(HELPER / "heartbeat.json"), {"time": time.time(), "pid": os.getpid(), "port": port, "v": render.VERSION})
        except (OSError, FigError): pass
        if stop.wait(2): break


def serve(port=None):
    inside(HELPER / "queue").mkdir(parents=True, exist_ok=True); inside(HELPER / "done").mkdir(exist_ok=True)
    if (h := heartbeat()) and (code := running(h.get("port"))) is not None: return code
    srv, auto = None, port is None; port = 8792 if auto else port
    for q in [*range(port, port + 10), 0] if auto else ():  # 没指定端口：前面的被别的程序占了就往后找
        if (code := running(q)) is not None: return code
        try: srv = Server(("127.0.0.1", q), Handler); break
        except OSError: continue
    try: srv = srv or Server(("127.0.0.1", port), Handler)
    except OSError:
        p = ping(port) or {}
        if (code := running(port)) is not None: return code
        raise FigError(f"端口 {port} 被{'另一个项目的助手' if p.get('app') == APP else '别的程序'}占着，换一个：python tools/fig.py serve --port {port + 1}")
    port = srv.server_port; stop = render.STOP; stop.clear(); render.sweep()
    ts = [threading.Thread(target=beat, args=(stop, port)), threading.Thread(target=work, args=(stop,))]
    for t in ts: t.start()
    print(f"助手在运行。审阅网址：http://localhost:{port}/\n这个窗口开着就行；不用时关掉它，或按 Ctrl+C。", flush=True)
    try: srv.serve_forever()
    except KeyboardInterrupt: print("助手停了。")
    finally:
        stop.set(); srv.server_close()
        for t in ts: t.join(30)  # 正在画的会马上停，浏览器跟着关
        inside(HELPER / "heartbeat.json").unlink(missing_ok=True)
    return 0
