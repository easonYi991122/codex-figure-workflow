"""用本机 Edge / Chrome 渲染 SVG。只有沙箱外的助手开浏览器；命令把任务写进 .helper/queue 等它画，自己从不开：
在 Windows 沙箱里开，浏览器会崩并弹错误框，或留下关不掉的一整组，而沙箱的种类会变，靠识别挡不全。
同一用户的所有助手加起来同时最多开 MAX_OPEN 个，多的排队。
一次渲染的结果是一个目录：result.json（文字、单元）、render.png、mask_<i>.bin（每个 data-gap 单元一张按位打包的遮罩）。"""
import contextlib, errno, hashlib, json, math, os, re, secrets, shutil, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .core import HELPER, START, FigError, read_json, replace, write_json

PAGE = Path(__file__).with_name("render_page.js")
CSP = "default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; base-uri 'none'; form-action 'none'"
MAX_OPEN = 2  # 一个浏览器约 12 个进程、600 MB
MAX_MEMORY = 3 << 30  # 一个浏览器（整组进程）最多用这么多内存，超了由系统结束它
MAX_SVG = 40_000_000
MAX_QUEUE = 20
VERSION = hashlib.sha256(b"".join(Path(__file__).with_name(n).read_bytes().replace(b"\r\n", b"\n") for n in ("core.py", "deliver.py", "refs.py", "render.py", "render_page.js", "serve.py"))).hexdigest()[:12]  # 认出还在跑旧代码的助手
STOP = threading.Event()  # 助手要退出：正在画的也停
JOB = re.compile(r"(part_)?\d+_[0-9a-f]{8}")


class BrowserFailed(Exception): pass


def find_browser():
    if os.environ.get("FIG_BROWSER"): return os.environ["FIG_BROWSER"]
    if sys.platform == "win32":
        bases = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        c = [f"{b}/{p}" for p in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe") for b in bases if b]
    elif sys.platform == "darwin":
        c = [f"{b}/Applications/{n}.app/Contents/MacOS/{n}" for n in ("Google Chrome", "Microsoft Edge", "Chromium") for b in ("", os.path.expanduser("~"))]
    else:
        c = [shutil.which(n) for n in ("google-chrome", "google-chrome-stable", "microsoft-edge", "microsoft-edge-stable", "chromium", "chromium-browser")]
    return next((os.path.normpath(p) for p in c if p and os.path.isfile(p)), None)


@contextlib.contextmanager
def _windows_browser(cmd):
    """创建进程时就加入独立 Job。只有本进程持有句柄，被强杀也会关掉整组。"""
    import ctypes as c
    from ctypes.wintypes import DWORD, HANDLE

    class StartupInfoEx(c.Structure):
        _fields_ = [("cb", DWORD), ("strings", c.c_wchar_p * 3), ("flags_and_sizes", DWORD * 8),
                    ("show", c.c_ushort), ("reserved", c.c_ushort), ("reserved_ptr", c.c_void_p),
                    ("stdio", HANDLE * 3), ("attributes", c.c_void_p)]

    class ProcessInfo(c.Structure):
        _fields_ = [("process", HANDLE), ("thread", HANDLE), ("pid", DWORD), ("tid", DWORD)]

    def check(ok):
        if not ok: raise c.WinError(c.get_last_error())

    k = c.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = HANDLE
    job = HANDLE(k.CreateJobObjectW(None, None))
    check(job)
    try:
        # JOBOBJECT_EXTENDED_LIMIT_INFORMATION（64/32 位），前两个字段是 64 位时间。
        x64 = c.sizeof(HANDLE) == 8; limits = (DWORD * (36 if x64 else 28))()
        limits[4] = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if x64: limits[4] |= 0x200; limits[30] = MAX_MEMORY & 0xFFFFFFFF; limits[31] = MAX_MEMORY >> 32  # JOB_OBJECT_LIMIT_JOB_MEMORY
        check(k.SetInformationJobObject(job, 9, limits, c.sizeof(limits)))
        size = c.c_size_t()
        k.InitializeProcThreadAttributeList(None, 1, 0, c.byref(size))
        attrs = c.create_string_buffer(size.value)
        check(k.InitializeProcThreadAttributeList(attrs, 1, 0, c.byref(size)))
        try:
            # PROC_THREAD_ATTRIBUTE_JOB_LIST，保留外层 Job；无法嵌套就不启动。
            check(k.UpdateProcThreadAttribute(attrs, 0, 0x2000D, c.byref(job), c.c_size_t(c.sizeof(job)), None, None))
            si = StartupInfoEx(cb=c.sizeof(StartupInfoEx), attributes=c.addressof(attrs))
            pi = ProcessInfo()
            line = c.create_unicode_buffer(subprocess.list2cmdline(cmd))
            k.SetErrorMode(k.GetErrorMode() | 0x8003)  # 尽量少弹系统报错框。在 Codex 沙箱里实测不管用，防弹窗靠的是沙箱里不开浏览器
            check(k.CreateProcessW(None, line, None, None, False, subprocess.CREATE_NO_WINDOW | 0x80000,
                                   None, None, c.byref(si), c.byref(pi)))
            k.CloseHandle(HANDLE(pi.thread))
            k.CloseHandle(HANDLE(pi.process))
        finally: k.DeleteProcThreadAttributeList(attrs)

        def alive():
            info = (DWORD * 12)()  # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION.ActiveProcesses
            check(k.QueryInformationJobObject(job, 1, info, c.sizeof(info), None))
            return bool(info[10])  # 启动进程退出后，同组可能还有接手的进程
        yield alive
    finally: k.CloseHandle(job)


@contextlib.contextmanager
def _browser(cmd):
    if sys.platform == "win32":
        with _windows_browser(cmd) as alive: yield alive
        return
    # 独立进程组。父进程退出时管道自动关闭，由组长清理整组。
    guard = """
import os, select, signal, subprocess, sys
p = subprocess.Popen(sys.argv[1:], stdin=subprocess.DEVNULL)
try:
    while p.poll() is None and not select.select([0], [], [], .2)[0]: pass
finally:
    os.killpg(0, signal.SIGKILL)
"""
    with subprocess.Popen([sys.executable, "-I", "-S", "-c", guard, *cmd], start_new_session=True,
                          stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as p:
        yield lambda: p.poll() is None


def _rmtree(d):
    for _ in range(20):  # 浏览器刚退出时文件还会被占用一小会儿
        shutil.rmtree(d, ignore_errors=True)
        if not os.path.exists(d): return
        time.sleep(.15)


def sandboxed():
    """在 Windows 的沙箱里？第二道保险，防有人在沙箱里启动助手：codex 命令行用受限令牌，浏览器必崩并弹“应用程序错误”；
    ChatGPT 桌面应用用 AppContainer，浏览器会换一个进程继续跑，我们关不掉，每画一次就留下一整组。"""
    if sys.platform != "win32": return False
    try:
        import ctypes
        from ctypes import wintypes
        k, a, t = ctypes.WinDLL("kernel32"), ctypes.WinDLL("advapi32"), wintypes.HANDLE()
        k.GetCurrentProcess.restype = wintypes.HANDLE; k.CloseHandle.argtypes = [wintypes.HANDLE]
        a.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]; a.IsTokenRestricted.argtypes = [wintypes.HANDLE]
        a.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        if not a.OpenProcessToken(k.GetCurrentProcess(), 8, ctypes.byref(t)): return True
        try:
            box, n = wintypes.DWORD(), wintypes.DWORD()  # 29 = TokenIsAppContainer
            if not a.GetTokenInformation(t, 29, ctypes.byref(box), 4, ctypes.byref(n)): return True
            return bool(box.value or a.IsTokenRestricted(t))
        finally: k.CloseHandle(t)
    except (OSError, AttributeError): return True


def slot_dir():
    """Windows 上位置固定，不看 TEMP：有的程序会把 TEMP 换成自己的目录，那样名额就分成几份，总数管不住。"""
    if sys.platform != "win32": return Path(tempfile.gettempdir()) / f"figbrowser_slots_{os.getuid()}"
    base = os.environ.get("LOCALAPPDATA"); return (Path(base) / "Temp" if base else Path(tempfile.gettempdir())) / "figbrowser_slots"


@contextlib.contextmanager
def slot(wait=150):
    """锁随文件关闭或进程退出释放。共享 /tmp 时避免不同用户互相挡住。"""
    d = slot_dir(); d.mkdir(parents=True, exist_ok=True)
    end = time.monotonic() + wait
    while True:
        for i in range(MAX_OPEN):
            with open(d / str(i), "a+b") as f:
                try:
                    if sys.platform == "win32": import msvcrt; f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    else: import fcntl; fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError as e:
                    if e.errno in (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK): continue
                    raise
                yield
                return
        left = end - time.monotonic()
        if STOP.is_set(): raise FigError("助手正在退出，这张没画。", 3)
        if left <= 0: raise FigError(f"同时在画的图太多，等了 {wait:g} 秒还没轮到，请稍后重跑。", 3)
        time.sleep(min(.2, left))


def render_direct(job, out, timeout=150):
    """job = {svg, dpi, ppmm, gap}。浏览器打不开抛 BrowserFailed；SVG 本身有问题抛 FigError。"""
    if sandboxed(): raise BrowserFailed("沙箱里不能开浏览器")
    exe = find_browser()
    if not exe: raise BrowserFailed("没找到 Edge 或 Chrome")
    end = time.monotonic() + timeout
    try:
        with slot(timeout):
            if time.monotonic() >= end: raise FigError("等待绘图名额超时，请稍后重跑。", 3)
            _render_direct(exe, job, out, end)
    except OSError as e: raise FigError(f"无法访问绘图文件或名额锁：{e}", 3)


def _render_direct(exe, job, out, end):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    base = "/" + secrets.token_urlsafe(12) + "/"; seen, done, res = threading.Event(), threading.Event(), {}

    class H(BaseHTTPRequestHandler):
        timeout = 60

        def reply(s, code, body=b"", kind="text/plain"):
            s.send_response(code); s.send_header("Content-Type", kind + "; charset=utf-8"); s.send_header("Content-Length", str(len(body)))
            s.send_header("Content-Security-Policy", CSP); s.end_headers(); s.wfile.write(body)

        def do_GET(s):
            f = s.path[len(base):] if s.path.startswith(base) else None
            if f == "": seen.set(); s.reply(200, b'<!doctype html><meta charset="utf-8"><body style="margin:0"><script src="page.js"></script>', "text/html")
            elif f == "page.js": s.reply(200, PAGE.read_bytes(), "text/javascript")
            elif f == "job.json": s.reply(200, json.dumps(job).encode(), "application/json")
            else: s.reply(404)

        def do_POST(s):
            f = s.path[len(base):] if s.path.startswith(base) else None
            n = s.headers.get("Content-Length") or ""
            if not f or not n.isdigit() or int(n) > 400_000_000: return s.reply(404)
            body = s.rfile.read(int(n))
            if f == "render.png" or f and f.startswith("mask_") and f[5:].isdigit(): (out / (f if f == "render.png" else f + ".bin")).write_bytes(body)
            elif f in ("result", "error"): res[f] = body
            else: return s.reply(404)
            s.reply(200)
            if f in ("result", "error"): done.set()

        def log_message(s, *a): pass

    srv = None; up = False; prof = tempfile.mkdtemp(prefix="browser_", dir=work_dir())
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start(); up = True
        cmd = [exe, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-sync",
               "--disable-background-networking", "--disable-component-update", "--hide-scrollbars", "--mute-audio", f"--user-data-dir={prof}",
               f"http://127.0.0.1:{srv.server_port}{base}"]
        with _browser(cmd) as alive:
            t0 = time.monotonic()
            while not done.wait(.1):
                if not alive() and not done.wait(1): raise BrowserFailed("浏览器一开就退出")
                if not seen.is_set() and time.monotonic() - t0 > 25: raise BrowserFailed("浏览器 25 秒没有打开页面")
                if STOP.is_set(): raise FigError("助手正在退出，这张没画完。", 3)
                if time.monotonic() >= end: raise FigError("等待名额和绘图的总时间已用完。", 3)
    except OSError as e: raise BrowserFailed(f"浏览器启动失败：{e}")
    finally:
        if up: srv.shutdown()  # 没跑起来就调用会一直等
        if srv: srv.server_close()
        _rmtree(prof)
    if "error" in res: raise FigError(res["error"].decode("utf-8", "replace"))
    (out / "result.json").write_bytes(res["result"])


def heartbeat():
    """助手在运行就返回它的心跳，否则 None。"""
    for _ in range(6):  # 正好碰上助手在改写这个文件，会短暂读不到
        if (h := read_json(HELPER / "heartbeat.json")) is not None: break
        time.sleep(.1)
    return h if isinstance(h, dict) and abs(time.time() - h.get("time", 0)) < 10 else None


def render(job, out, timeout=180):
    """把任务交给助手，等它画完。"""
    hb = heartbeat()
    if not hb: raise FigError("助手没在运行，画不了。请先启动助手：" + START + "，再重跑这条命令。", 3)
    if hb.get("v") != VERSION: raise FigError("开着的助手是旧版。请关掉它的窗口，再" + START + "。", 3)
    if len(job["svg"].encode("utf-8")) > MAX_SVG: raise FigError(f"SVG 超过 {MAX_SVG // 10**6} MB，先压缩内嵌的位图")
    if len(job_files("queue")) >= MAX_QUEUE: raise FigError(f"已经有 {MAX_QUEUE} 张在排队。先等它们画完，不要重跑。", 3)
    jid = f"{int(time.time())}_{secrets.token_hex(4)}"; q, d = HELPER / "queue" / f"{jid}.json", HELPER / "done" / jid
    end = time.monotonic() + timeout
    write_json(q, dict(job, _deadline=end))
    try:
        while not d.is_dir():
            if time.monotonic() >= end: raise FigError(f"助手 {timeout:g} 秒没有画完，这一张已经取消。先看看助手窗口里有没有报错，不要马上重跑。", 3)
            if not heartbeat(): raise FigError("等待时助手停了，请重新启动助手再跑。", 3)
            time.sleep(.15)
        err = read_json(d / "error.json")
        if err: raise FigError(err["error"], err.get("code", 2))
        shutil.copytree(d, out, dirs_exist_ok=True)
    finally:
        q.unlink(missing_ok=True); shutil.rmtree(d, ignore_errors=True)


def is_link(p):
    """符号链接，或 Windows 的目录联接。"""
    try: s = os.lstat(p)
    except OSError: return False
    return os.path.islink(p) or bool(getattr(s, "st_file_attributes", 0) & 0x400)


def inside(p):
    """助手写和删之前都要过这里：p 真的在 .helper 里，一路上没有联接。沙箱里的程序能改 .helper，不能让它借助手碰到外面。"""
    p = Path(p); chain = [p, *p.parents]; chain = chain[:chain.index(HELPER) + 1] if HELPER in chain else []
    if not chain or any(is_link(q) for q in chain) or p.resolve() != p: raise FigError(f".helper 里的 {p.name} 是联接或指到了外面，助手没有动它")
    return p


def job_files(sub):
    """.helper/<sub> 里名字合规的任务。"""
    try: d = inside(HELPER / sub); return [inside(f) for f in sorted(d.iterdir()) if JOB.fullmatch(f.name.removesuffix(".json" if sub == "queue" else "")) and (sub != "queue" or f.suffix == ".json") and not is_link(f)]
    except (OSError, FigError): return []


def run_job(path):
    """助手这边：取一件，在系统临时目录里画完，再整个放进 .helper/done。"""
    if not JOB.fullmatch(path.stem) or path.suffix != ".json": raise FigError("任务名不对")
    jid = path.stem; p = inside(path)
    if p.stat().st_size > 2 * MAX_SVG: p.unlink(); raise FigError("任务太大")
    job = read_json(p); p.unlink()  # 谁删掉谁画，两个助手也不会重画
    with tempfile.TemporaryDirectory(prefix="job_", dir=work_dir()) as t:
        t = Path(t)
        try:
            if not isinstance(job, dict) or not isinstance(job.get("svg"), str): raise FigError("队列文件读不懂")
            if not all(isinstance(v := job.get(k), (int, float)) and math.isfinite(v) and 0 < v <= top for k, top in (("dpi", 1200), ("ppmm", 20))): raise FigError("--dpi 要在 1 到 1200 之间")
            # 同机进程共用单调时钟。扣掉排队时间，给关浏览器、复制结果留 5 秒。
            left = job.pop("_deadline", float("inf")) - time.monotonic() - 5
            if left <= 0: raise FigError("助手排队超时，请稍后重跑。", 3)
            render_direct(job, t, min(150, left)); ok = True
        except Exception as e:
            ok = False; write_json(t / "error.json", {"error": f"助手画图失败：{e}" if isinstance(e, BrowserFailed) else str(e), "code": getattr(e, "code", 2)})
        inside(HELPER / "done").mkdir(exist_ok=True); part, out = inside(HELPER / "done" / f"part_{jid}"), inside(HELPER / "done" / jid)
        try: shutil.copytree(t, part); replace(part, out)
        except OSError: shutil.rmtree(part, ignore_errors=True); raise
    return ok


def work_dir():
    """临时文件都放在系统临时目录里自己专用的一格。"""
    d = Path(tempfile.gettempdir()) / "codex-figure-workflow"; d.mkdir(exist_ok=True)
    if is_link(d): raise FigError(f"{d} 是联接，不能用")
    return d


def sweep():
    """助手启动时清掉自己以前留下的临时文件（电脑断电之类）：只看专用的那一格，只清一天以前的。"""
    for p in work_dir().iterdir():
        try:
            if not is_link(p) and time.time() - p.stat().st_mtime > 86400: shutil.rmtree(p, ignore_errors=True)
        except OSError: continue
