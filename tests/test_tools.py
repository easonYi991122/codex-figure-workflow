"""python -m unittest discover tests   约一分钟，一次只跑一套。要用真浏览器的几件事在开头一起并行跑。"""
import http.client, io, json, os, re, shutil, subprocess, sys, tempfile, threading, time, unittest, zipfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent; TOOLS = HERE.parent / "tools"
TMP = Path(tempfile.mkdtemp(prefix="figtest_")).resolve(); os.environ["FIG_ROOT"] = str(TMP); os.environ.pop("FIG_TEST", None)
sys.dont_write_bytecode = True; sys.path.insert(0, str(TOOLS))
from figlib import core, deliver, layers, render, serve

NS = 'xmlns="http://www.w3.org/2000/svg"'
GOOD = f'<svg {NS} viewBox="0 0 60 40"><rect data-gap="bg" width="60" height="40" fill="#fff"/><circle data-gap="item" id="dot" cx="15" cy="20" r="6" fill="#28c"/><text data-gap="item" id="t" x="30" y="21" font-family="Arial" font-size="4">Label</text></svg>'
BAD = {"covered": GOOD.replace("</svg>", '<rect data-gap="bg" x="28" y="15" width="16" height="9"/></svg>'),  # 黑块盖住字
       "blank": f'<svg {NS} viewBox="0 0 60 40"><rect data-gap="item" id="r" x="5" y="5" width="50" height="30" fill="#fff"/></svg>',
       "text": f'<svg {NS} viewBox="0 0 60 40" font-family="Arial" font-size="4"><g id="x"/><g id="x"/><circle cx="50" cy="30" r="4"/><text x="5" y="10">First</text><text x="8" y="11">Second</text><text x="55" y="20">Outside</text><text x="5" y="30" font-size="1">tiny</text><text x="5" y="36" font-family="No Such Font">font</text><text x="25" y="36">\u4e2d</text><image href="photo.png" width="5" height="5"/></svg>'}
H = 'xmlns:h="http://www.w3.org/1999/xhtml"'; X = "http://127.0.0.1:9/x"  # 没有程序监听的地址
BAD["hostile"] = GOOD.replace("<svg ", f"<svg {H} ").replace("</svg>", f'<h:meta http-equiv="refresh" content="0;url={X}"/><g id="u" data-gap="bg" onclick="1" style="fill:url({X}1)"/>' + "".join(f"<style>{c}</style>" for c in (
    f'@import "{X}2";', f".a{{fill:url('{X}3')}}", f'.b{{background:image-set("{X}4" 1x)}}', f".c{{background:u\\72l({X}5)}}", f"@\\69mport '{X}6';")) + "</svg>")
SAFE = GOOD.replace("<text", '<style>@namespace url(http://www.w3.org/2000/svg); .a{fill:url(#g)} .b{background:url("data:image/png;base64,AA/@import+http")} .c{background:image-set(url("data:image/png;base64,AA") 1x type("image/png"))}</style><text')
BAD["more"] = f'<svg {NS} viewBox="0 0 60 40" font-family="Arial" font-size="4"><text id="a" data-gap="item" x="5" y="8">Big <tspan font-size="1">tiny</tspan></text><text id="s" data-gap="item" x="5" y="16">CO<tspan font-size="1.5" baseline-shift="sub">2</tspan></text><text id="b" data-gap="item" x="55" y="24">Loose<tspan x="5" dy="0">in</tspan></text><text id="c" data-gap="item" x="5" y="32"><tspan font-family="No Such Font">zz</tspan> ok</text><text id="d" data-gap="item" x="30" y="70" transform="scale(1 .5)">flat</text><circle data-gap="itme" id="typo" cx="50" cy="8" r="3"/></svg>'
MIXED = GOOD.replace("<text", '<defs><mask id="m"><rect x="40" y="2" width="10" height="5" fill="#fff"/></mask></defs><g id="veil"><rect x="40" y="2" width="15" height="10" fill="#728" mask="url(#m)"/></g><text')  # 圆和字能改，蒙版的那块只能是图片
BAD["huge"] = GOOD.replace('viewBox="0 0 60 40"', 'viewBox="0 0 6000 4000"')
JOBS, HELPER, PORT = {}, None, None


def fig(*args, **env):
    r = subprocess.run([sys.executable, str(TOOLS / "fig.py"), *map(str, args), "--json"], capture_output=True, text=True, encoding="utf-8", env={**os.environ, **env}, cwd=TMP, timeout=200)
    try: out = json.loads(r.stdout)
    except ValueError: out = r.stdout + r.stderr
    return r.returncode, out


HOSTILE_PAGE = f'''<svg {NS} {H} viewBox="0 0 60 40" onload="document.title='PWN'"><script>document.title='PWN'</script><h:meta http-equiv="refresh" content="0;url={X}"/><style>.k{{fill:red; &amp; ~ button{{display:none}}}} @media all{{button{{display:none}}}} }} #ui-fb{{display:none}} text{{fill:blue}}</style>
<g id="ui-title"><text x="5" y="9">T</text></g><g id="cloud"><rect class="k" x="5" y="5" width="9" height="9"/></g></svg>'''


def dump(path):
    """用真浏览器打开一页，返回它的 DOM。和正式渲染一样占名额、随父进程一起关。"""
    if render.sandboxed(): raise unittest.SkipTest("沙箱里不能开浏览器")
    run = "import subprocess, sys; from pathlib import Path; b = subprocess.run(sys.argv[2:], capture_output=True).stdout; p = Path(sys.argv[1]); p.with_suffix('.part').write_bytes(b); p.with_suffix('.part').replace(p)"
    with render.slot(), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        out = Path(t) / "dom"; end = time.monotonic() + 60
        with render._browser([sys.executable, "-c", run, str(out), render.find_browser(), "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={t}/p", "--virtual-time-budget=4000", "--dump-dom", f"http://localhost:{PORT}{path}"]):
            while not out.exists() and time.monotonic() < end: time.sleep(.1)
        return out.read_bytes().decode("utf-8", "replace")


def setUpModule():
    global HELPER, PORT
    core.write_atomic(core.TEMPLATE, "# 内容卡\n- 说明什么：\n".encode()); shutil.copytree(HERE.parent / "examples", TMP / "examples", ignore=shutil.ignore_patterns("answers"))
    for n, s in {"good": GOOD, "safe": SAFE, "mixed": MIXED, **BAD}.items(): (TMP / f"{n}.svg").write_text(s, encoding="utf-8")
    ex = ThreadPoolExecutor(6); broken = {"FIG_BROWSER": sys.executable}  # 命令自己要是去开浏览器就会失败
    JOBS["no_helper"] = fig("check", TMP / "good.svg", TMP / "q0", **broken)  # 助手还没开
    HELPER = subprocess.Popen([sys.executable, str(TOOLS / "fig.py"), "serve", "--port", "0"], stdout=subprocess.PIPE, text=True, encoding="utf-8", env=os.environ); unittest.addModuleCleanup(stop_helper)
    PORT = int(re.search(r"localhost:(\d+)", HELPER.stdout.readline())[1])
    go = lambda k, *a, **e: JOBS.__setitem__(k, ex.submit(fig, *a, **e))
    go("known", "check", HERE / "gap_known.svg", TMP / "known"); go("good", "check", TMP / "good.svg", TMP / "ok"); go("safe", "check", TMP / "safe.svg", TMP / "safe", "--dpi", 200); go("queued", "check", TMP / "good.svg", TMP / "q1", **broken)
    for n in BAD: go(n, "check", TMP / f"{n}.svg", TMP / n, "--dpi", 300, *(["--no-gap"] if n == "text" else []))
    (TMP / "note.txt").write_text("第一句\n\n第二句 <a&b>", encoding="utf-8"); go("pptx", "pptx", TMP / "mixed.svg", TMP / "o.pptx", "--notes", TMP / "note.txt", **broken); go("sheet", "sheet", TMP / "s.png", TMP / "good.svg", TMP / "covered.svg", **broken)
    d = core.new("P1", "恶意图", 60, 40)  # 审阅页用真浏览器打开一次
    core.write_atomic(d / "r1/layout/layout.svg", HOSTILE_PAGE.encode()); JOBS["page"] = ex.submit(dump, "/P1/")
    ex.shutdown(wait=False)


def stop_helper():
    for j in JOBS.values():  # 先等画完再关助手
        if not isinstance(j, tuple): j.exception()
    HELPER.kill(); HELPER.wait(); HELPER.stdout.close(); shutil.rmtree(TMP, ignore_errors=True)


def job(k): return JOBS[k] if isinstance(JOBS[k], tuple) else JOBS[k].result()


class Check(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows Job Object")
    def test_browser_dies_with_parent(self):
        import ctypes, time
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = ctypes.c_void_p
        parent = """
import sys, time
from figlib import render
with render._browser(sys.argv[1:]) as alive:
    time.sleep(30)
"""
        child = "import os, sys, time; from figlib.core import write_atomic; write_atomic(sys.argv[1], str(os.getpid()).encode()); time.sleep(30)"
        with tempfile.TemporaryDirectory(dir=TMP) as d:
            pid = Path(d) / "pid"
            with subprocess.Popen([sys.executable, "-c", parent, sys.executable, "-c", child, pid], cwd=TOOLS) as p:
                try:
                    end = time.monotonic() + 10
                    while not pid.exists() and p.poll() is None and time.monotonic() < end: time.sleep(.05)
                    self.assertTrue(pid.exists(), "子进程没有启动")
                    h = ctypes.c_void_p(k.OpenProcess(0x100001, False, int(pid.read_text())))  # 等待、终止
                    self.assertTrue(h, ctypes.get_last_error())
                    try:
                        self.assertEqual(k.WaitForSingleObject(h, 0), 258)  # 仍在运行
                        p.kill(); p.wait(5)
                        self.assertEqual(k.WaitForSingleObject(h, 5000), 0)
                    finally:
                        if k.WaitForSingleObject(h, 0) == 258: k.TerminateProcess(h, 1)
                        k.CloseHandle(h)
                finally: p.kill()

    def test_known_gaps(self):
        self.assertEqual(job("known")[0], 1); d = core.read_json(TMP / "known/gaps.json"); got = {(r["type"], r["a"], r["b"]): r["gap_mm"] for r in d["to_fix"]}
        want = {("canvas_edge", "e", "canvas"): 0, ("crosses_edge", "e", "panel"): 0, ("link_over_text", "l1", "txt"): 0, ("frame_edge", "d", "panel"): .3, ("gap", "a", "b"): .5, ("gap", "clipped", "h"): .6, ("frame_edge", "nearbox", "panel"): .5}
        self.assertEqual(set(got), set(want))
        for k, v in want.items(): self.assertAlmostEqual(got[k], v, delta=.08, msg=k)
        self.assertEqual((sorted(d["unmarked"]), d["empty"], [(r["a"], r["b"]) for r in d["allowed"]]), (["forgot", "lost"], ["faint"], [("f", "g")])); self.assertIn("f", d["links_touch"]["l2"])

    def test_good(self):
        code, r = job("good"); self.assertEqual((code, r["problems"]), (0, {}))
        for n in ("measure.json", "gaps.json"): self.assertEqual(core.read_json(TMP / "ok" / n)["svg_sha256"], core.sha256(TMP / "good.svg"))

    def test_black_block_and_blank(self):
        self.assertIn("Label", job("covered")[1]["problems"]["render_problems"][0]); self.assertIn("整图", job("blank")[1]["problems"]["render_problems"][0])

    def test_glyphs_drawn_as_blocks(self):
        from PIL import Image, ImageDraw
        from figlib.check import render_problems
        im = Image.new("RGB", (600, 400), "#fff"); d = ImageDraw.Draw(im); t = {"text": "abc", "x": 10, "y": 10, "w": 20, "h": 6, "fill": "rgb(0, 0, 0)", "approx": False}
        for x in (102, 170, 238): d.rectangle((x, 104, x + 58, 156), fill="#000")
        self.assertIn("色块", render_problems(im, [t], [0, 0, 60, 40])[0])

    def test_lines_on_top_of_each_other(self):
        from unittest import mock
        from PIL import Image
        from figlib import check
        measure = mock.patch.object(check, "missing_glyphs", lambda T: [])(check.measure)
        t = lambda y: {"id": "t", "text": f"line{y}", "x": 5, "y": y, "w": 20, "h": 4, "pt": 9, "font": "Arial", "font_ok": True, "fill": "", "approx": False, "chars": {}}
        run = lambda *y: measure({"texts": [t(v) for v in y], "vb": [0, 0, 60, 40], "dup": [], "unsupported": []}, Image.new("RGB", (60, 40)), 7)["text_overlaps"]
        self.assertEqual((len(run(5, 5)), len(run(5, 8.6))), (1, 0))

    def test_text_problems(self):
        code, r = job("text"); p = r["problems"]; self.assertEqual(code, 1); self.assertFalse((TMP / "text/gaps.json").exists())
        self.assertEqual(set(p) - {"missing_glyphs"}, {"fonts", "below_min_pt", "text_overlaps", "out_of_canvas", "duplicate_ids", "unsupported"}); self.assertEqual((p["fonts"], p["duplicate_ids"], p["out_of_canvas"]), (["No Such Font"], ["x"], ["Outside"]))
        if sys.platform == "win32": self.assertIn("U+4E2D", p["missing_glyphs"][0])

    def test_external_in_css(self):
        code, r = job("hostile"); u = "\n".join(r["problems"]["unsupported"]); self.assertEqual(code, 1)
        for k in ("HTML 元素 meta", "onclick", *(f":9/x{i}" for i in range(1, 7))): self.assertIn(k, u)
        self.assertEqual(job("safe")[1]["problems"], {})

    def test_text_runs_and_marks(self):
        code, r = job("more"); self.assertIn("problems", r, r); p = r["problems"]; small = "\n".join(p["below_min_pt"]); self.assertEqual(code, 1)
        self.assertIn("Big tiny", small); self.assertIn("flat", small); self.assertNotIn("CO2", small)  # 句中的小字、压扁的字都要报，下标不报
        self.assertEqual((p["fonts"], p["out_of_canvas"]), (["No Such Font"], ["Loose"])); self.assertIn("itme", p["unmarked"][0])

    def test_too_big(self):
        code, r = job("huge"); self.assertEqual(code, 2); self.assertIn("太大", r["error"])

    def test_queue(self):
        code, r = job("no_helper"); self.assertEqual(code, 3); self.assertIn("请先启动助手", r["error"])
        code, r = job("queued"); self.assertEqual(code, 0); self.assertTrue((TMP / "q1/render.png").stat().st_size > 1000)
        self.assertEqual(job("sheet")[0], 0); self.assertEqual([*(TMP / ".helper/queue").iterdir()], [])

    def test_outputs_keep_sources(self):
        from figlib.pptx import write_pptx
        d = core.new("O1", "输出", 60, 40); core.write_atomic(d / "input/a.svg", GOOD.encode()); (d / "final_20260101").mkdir(); png = TMP / "src.png"; fb = d / "feedback.json"
        from PIL import Image
        Image.new("RGB", (4, 4), "red").save(png); raw = png.read_bytes(), fb.read_bytes(); self.assertEqual(fig("sheet", TMP / "copy.png", png)[0], 0)
        for a in (("check", d / "input/a.svg", d / "input"), ("check", d / "input/a.svg", d / "final_20260101"), ("pptx", d / "input/a.svg", d / "input/a.svg"), ("sheet", png, png), ("sheet", fb, png), ("pptx", d / "input/a.svg", fb), ("check", d / "input/a.svg", TMP / "o9", "--min", 800)): self.assertEqual(fig(*a)[0], 2, a)
        self.assertEqual(((d / "input/a.svg").read_bytes(), png.read_bytes(), fb.read_bytes()), (GOOD.encode(), *raw))
        (TMP / "sp.svg").write_text(GOOD.replace('viewBox="0 0 60 40"', 'width = "60mm" height = "40mm" viewBox = "0 0 60 40"')); self.assertEqual(write_pptx(TMP / "sp.svg", TMP / "sp.pptx")["size_mm"], [60, 40])

    def test_pptx(self):
        self.assertEqual(job("pptx")[0], 0)
        with zipfile.ZipFile(TMP / "o.pptx") as z:
            self.assertIsNone(z.testzip()); names = set(z.namelist())
            for n in names:
                if n.endswith((".xml", ".rels", ".svg")): ET.fromstring(z.read(n))
                if n.endswith(".rels"):
                    base = Path(n).parent.parent
                    for r in ET.fromstring(z.read(n)): self.assertIn(os.path.normpath(base / r.get("Target")).replace("\\", "/"), names)
            sl = z.read("ppt/slides/slide1.xml").decode(); self.assertIn('prst="ellipse"', sl); self.assertIn("<a:t>Label</a:t>", sl); self.assertIn('cx="2160000" cy="1440000"', z.read("ppt/presentation.xml").decode())
            self.assertFalse([n for n in names if n.startswith("docProps")]); self.assertEqual(sl.count("<p:pic>"), 1); self.assertIn('name="veil', sl)
            from PIL import Image
            import io
            im = Image.open(io.BytesIO(z.read("ppt/media/image1.png"))); self.assertEqual((im.mode, round(im.width / im.height)), ("RGBA", 2)); self.assertEqual(im.getpixel((im.width // 2, im.height // 2)), (0x77, 0x22, 0x88, 255))  # 只有露出来的那块，别的图形没带进来
            self.assertIn("第二句 &lt;a&amp;b&gt;", z.read("ppt/notesSlides/notesSlide1.xml").decode())
        self.assertEqual([p["id"] for p in job("pptx")[1]["pictures"]], ["veil"])

    def shapes(self, body, extra=""):
        from figlib.shapes import Shapes
        q = Shapes(ET.fromstring(f'<svg {NS} xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="10 0 100 100" {extra}>{body}</svg>')); ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main", "p": "p"}
        return q, ET.fromstring(f'<x xmlns:a="{ns["a"]}" xmlns:p="p" xmlns:r="r">{q.xml}</x>'), ns

    def test_shapes_place_and_style(self):
        off = lambda e, ns: [round(int(v) / 36000, 2) for k in ("off", "ext") for v in e.find(f".//a:{k}", ns).attrib.values()]
        q, x, ns = self.shapes('<g id="cup" transform="translate(20 10) scale(2)"><rect id="wall" width="10" height="5" fill="#f00" fill-opacity=".5"/><path d="M0 0c0 10 10 10 10 0" fill="none" stroke="rgb(0,0,255)" stroke-width=".5" stroke-dasharray="1 .5"/></g>')
        g = x.find("p:grpSp", ns); self.assertEqual(g.find(".//p:cNvPr", ns).get("name"), "cup"); a, b = g.findall("p:sp", ns); self.assertEqual(off(a, ns), [10, 10, 20, 10]); self.assertEqual(off(b, ns), [10, 10, 20, 15])  # 弧线按真正的高度，不按控制点
        self.assertEqual(a.find(".//a:alpha", ns).get("val"), "50000"); self.assertEqual(b.find(".//a:ln", ns).get("w"), "36000"); self.assertEqual(b.find(".//a:ds", ns).attrib, {"d": "200000", "sp": "100000"})
        q, x, ns = self.shapes('<style>.r{fill:#0a0} g.k rect{stroke:#00f}</style><g class="k"><rect class="r" width="9" height="9" fill="#f00" style="stroke-width:2"/></g><rect class="r" x="20" width="9" height="9"/><rect width="0" height="5"/><g display="none"><rect width="5" height="5"/></g>')
        self.assertEqual([[c.get("val") for c in s.iterfind(".//a:srgbClr", ns)] for s in x], [["00AA00", "0000FF"], ["00AA00"]])

    def test_shapes_gradient_clip_use_arrow(self):
        q, x, ns = self.shapes('<defs><linearGradient id="a"><stop stop-color="#000"/><stop offset="1" stop-color="#fff"/></linearGradient><linearGradient id="b" xlink:href="#a" gradientUnits="userSpaceOnUse" x1="10" x2="50"/></defs><rect x="10" y="10" width="20" height="9" fill="url(#b)"/>')
        self.assertEqual([(s.get("pos"), s[0].get("val")) for s in x.iterfind(".//a:gs", ns)], [("0", "000000"), ("50000", "404040"), ("100000", "808080")]); self.assertEqual(x.find(".//a:lin", ns).get("ang"), "0")
        q, x, ns = self.shapes('<clipPath id="c"><rect x="20" y="20" width="10" height="10"/></clipPath><g clip-path="url(#c)"><rect x="10" y="10" width="15" height="15"/><path d="M10 28H90" stroke="#000" fill="none"/><rect x="60" width="9" height="9"/><circle cx="25" cy="25" r="2"/></g>')
        box = [[round(int(v) / 36000) for k in ("off", "ext") for v in e.find(f".//a:{k}", ns).attrib.values()] for e in x]; self.assertEqual(box, [[10, 20, 5, 5], [10, 28, 10, 0], [13, 23, 4, 4]]); self.assertEqual(q.pictures, [])
        q, x, ns = self.shapes('<defs><marker id="m" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="4" markerHeight="4" orient="auto"><path d="M0 0L10 5L0 10z"/></marker><circle id="d" r="2"/></defs><path d="M20 20V60" stroke="#000" fill="none" marker-end="url(#m)"/><use xlink:href="#d" x="50" y="50"/>')
        head = x.find("p:grpSp", ns).findall("p:sp", ns)[1]; self.assertEqual([round(int(v) / 36000) for k in ("off", "ext") for v in head.find(f".//a:{k}", ns).attrib.values()], [8, 56, 4, 4]); self.assertEqual(q.count, 3)

    def test_shapes_text(self):
        q, x, ns = self.shapes('<text id="t" x="60" y="50" font-size="10" text-anchor="middle" transform="rotate(90 60 50)">H<tspan font-size="6" dy="2">2</tspan><tspan dy="-2">O</tspan> <tspan fill="#f00" font-weight="700">热</tspan></text><text font-size="5"><tspan x="20" y="10">一</tspan><tspan x="20" dy="6">二</tspan></text>', 'font-family="Arial"')
        t = x.find("p:sp", ns); R = t.findall(".//a:r", ns); self.assertEqual("".join(r.find("a:t", ns).text for r in R), "H2O 热"); self.assertEqual(t.find(".//a:xfrm", ns).get("rot"), "5400000"); self.assertEqual(t.find(".//a:pPr", ns).get("algn"), "ctr")
        self.assertEqual([r.find("a:rPr", ns).get("baseline") for r in R], [None, "-22222", None, None, None]); self.assertEqual((R[4].find("a:rPr", ns).get("b"), R[4].find(".//a:srgbClr", ns).get("val")), ("1", "FF0000")); self.assertEqual([len(g.findall("p:sp", ns)) for g in x.findall("p:grpSp", ns)], [2]); self.assertEqual(q.texts, 3)

    def test_shapes_common_ways_to_write(self):
        """别的软件常用的写法：不许悄悄丢或画错。"""
        size = lambda t, ns: [round(int(v) / 36000, 2) for v in t.find(".//a:ext", ns).attrib.values()]
        q, x, ns = self.shapes('<rect width="100%" height="50%"/><script/><n:view xmlns:n="other"/><rect x="40" y="20" width="20" height="10" transform="rotate(90)" style="transform-origin:50px 25px"/>'); self.assertEqual([size(t, ns) for t in x], [[100, 50], [10, 20]]); self.assertEqual(x[1].find(".//a:off", ns).attrib, {"x": str(35 * 36000), "y": str(15 * 36000)}); self.assertEqual(q.pictures, [])
        q, x, ns = self.shapes('<text x="20" y="9" style="font: italic bold 5px/1.2 \'Arial\'">A</text><text x="20" y="9" font-size="medium" dx="7">B</text><text x="20" y="9" font-size="4">C<tspan dx="3">D</tspan></text>')
        P = [r.attrib for r in x.iterfind(".//a:rPr", ns)]; self.assertEqual([p["sz"] for p in P], ["1417", "4535", "1134", "1134"]); self.assertEqual((P[0]["b"], P[0]["i"], P[2]["spc"], P[3].get("spc")), ("1", "1", "850", None)); self.assertEqual(x[1].find(".//a:off", ns).get("x"), str(17 * 36000))
        q, x, ns = self.shapes('<path d="M20 5h12v10h-12z M26 9h12v10h-12z M22 7v3h2v-3z" stroke="#f00"/><path d="M50 5L55 21L41 11L59 11L45 21z"/><path d="M50 5L55 21L41 11L59 11L45 21z" fill-rule="evenodd"/><path d="M20 5h20v20h-20z M25 10v5h5v-5z"/><path d="M10 10h20v20z l-5 15h10z"/>')
        P = [[(p.get("fill"), p.get("stroke"), len(p.findall("a:moveTo", ns))) for p in t.iterfind(".//a:path", ns)] for t in x]; self.assertEqual(P[0], [(None, "0", 2), (None, "0", 1), ("none", None, 3)]); self.assertGreater(len(P[1]), 1); self.assertEqual(P[2:], [[(None, None, 1)], [(None, None, 2)], [(None, None, 2)]])
        q, x, ns = self.shapes('<marker id="m" markerUnits="userSpaceOnUse" markerWidth="4" markerHeight="4" refY="2" orient="auto"><path d="M0 0L4 2L0 4z" fill="context-stroke"/><rect x="9" width="9" height="9"/></marker><g transform="scale(3)"><path d="M4 5H20" fill="none" stroke="#0f0" marker-end="url(#m)"/></g>'); self.assertEqual(q.count, 2); self.assertEqual(size(x[0].findall("p:sp", ns)[1], ns), [12, 12]); self.assertEqual({c.get("val") for c in x.iterfind(".//a:srgbClr", ns)}, {"00FF00"})
        q, x, ns = self.shapes('<radialGradient id="r" gradientUnits="userSpaceOnUse" cx="50" cy="50" r="50"><stop stop-color="red"/><stop offset="1" stop-color="blue"/></radialGradient><path d="M10 10H90" stroke="url(#r)"/><g opacity=".5"><g id="cup"><rect width="9" height="9"/><rect width="9" height="9"/></g></g><g opacity=".5"><rect id="far" width="9" height="9"/><rect x="20" width="9" height="9"/></g><rect id="edge" x="40" width="9" height="9" stroke="red" opacity=".5"/>'); self.assertIsNone(x.find(".//a:path[@path]", ns)); self.assertEqual(sorted(x.split("：")[1] for x in q.rough), ["edge", "g"])
        q, x, ns = self.shapes('<switch><foreignObject requiredExtensions="http://ns.adobe.com/AdobeIllustrator/10.0/" width="1" height="1"/><g id="art"><circle r="5"/><circle r="4"/></g></switch><switch><foreignObject/><text x="20" y="9">字</text></switch>'); self.assertEqual((q.count, q.texts, q.pictures), (2, 1, []))
        q, x, ns = self.shapes('<text x="20" y="50" font-size="10" font-family="Nothing Here">x<tspan font-size="6" baseline-shift="super">2</tspan></text>'); self.assertEqual(x.findall(".//a:rPr", ns)[1].get("baseline"), "37233")

    def test_shapes_picture_brings_what_it_uses(self):
        from figlib.shapes import Shapes
        from PIL import Image
        got = []; f = io.BytesIO(); im = Image.new("RGBA", (100, 100)); im.putpixel((5, 5), (255, 0, 0, 255)); im.save(f, "PNG"); shoot = lambda s: got.append(ET.fromstring(s)) or f.getvalue()
        q = Shapes(ET.fromstring(f'<svg {NS} viewBox="0 0 100 100"><defs><pattern id="p"/></defs><g id="A"><rect width="9" height="9" fill="url(#p)"/></g><use id="u" href="#A" x="40"/><text filter="url(#f)">糊</text><filter id="f"><feGaussianBlur stdDeviation="1"/></filter></svg>'), shoot)
        self.assertEqual([p["id"] for p in q.pictures], ["A", "u", "text"])
        for s in got: ids = [e.get("id") for e in s.iter() if e.get("id")]; self.assertEqual(sorted({*ids} & {"p", "f"}), ["f", "p"])
        im.putpixel((5, 5), (0, 0, 0, 0)); f = io.BytesIO(); im.save(f, "PNG"); q = Shapes(ET.fromstring(f'<svg {NS} viewBox="0 0 100 100"><image id="photo" href="photo.png"/></svg>'), shoot); self.assertEqual((q.pictures, [p["id"] for p in q.missing]), ([], ["photo"]))
        self.assertIn("A", [e.get("id") for e in got[1].iter()]); self.assertEqual([e.tag.rsplit("}")[-1] for e in got[1]], ["use", "defs"])

    def test_shapes_say_what_they_cannot(self):
        from figlib.shapes import Shapes
        with self.assertRaisesRegex(core.FigError, "star.*不是凸的"): self.shapes('<clipPath id="c"><path d="M0 0L50 40L90 0L50 90z"/></clipPath><g id="star" clip-path="url(#c)"><rect width="90" height="90"/></g>')
        for body, why in (('<text style="font-size:2ch">x</text>', "长度"), ('<rect style="width:9px" height="9"/>', "CSS"), ('<text transform="skewX(30)">x</text>', "倾斜"), ('<path d="M0 0h9v9h-9z M5 5h9v9h-9z" fill-opacity=".5"/>', "重叠"), ('<image href="data:image/png;base64,AAAA" width="5" height="5"/>', "打不开")):
            with self.assertRaisesRegex(core.FigError, why): self.shapes(body)
        with self.assertRaisesRegex(core.FigError, "图案"): self.shapes('<pattern id="p"/><rect width="9" height="9" fill="url(#p)"/>')
        q, _, _ = self.shapes('<radialGradient id="r"><stop stop-color="#fff"/><stop offset="1"/></radialGradient><ellipse cx="50" cy="50" rx="30" ry="9" fill="url(#r)"/>'); self.assertEqual(len(q.rough), 1)


def confirm(name, *a, **k):
    """旧规则的测试：先当作已经交付，再确认。交付本身在 Deliver 里测。"""
    d = core.figdir(name); core.current_round(d) and deliver.record(d); return core.confirm(name, *a, **k)


def gate(name, step): d = core.figdir(name); core.current_round(d) and deliver.record(d); return core.gate(name, step)


def placed():
    """画面和 GOOD 一样，但按规定用 place 装好的整图。"""
    f = TMP / "placed.svg"
    if not f.is_file(): (TMP / "dot").mkdir(exist_ok=True); (TMP / "dot/component.svg").write_bytes(GOOD.encode()); f.write_text(f'<svg {NS} viewBox="0 0 60 40"><g id="dot" data-box="0 0 60 40"/></svg>', encoding="utf-8"); deliver.fill(f, {"dot": TMP / "dot/component.svg"}, {})
    return f.read_bytes()


def make(name):
    """一张各道闸门都已满足的图，除了 final 确认。"""
    d = core.new(name, "测试", 60, 40); r = d / "r1"; svg = r / "layout/layout.svg"; w = core.write_json; core.write_atomic(r / "draft/A/layout.svg", GOOD.encode())
    core.write_atomic(d / "content_card.md", b"# card\n"); core.write_atomic(svg, placed()); core.write_atomic(r / "components/dot/component.svg", GOOD.encode()); sha = core.sha256(svg)
    w(d / "science/verdict.json", {"verdict": "GO"}); confirm(name, "content", "可以", ["content_card.md", "r1/draft/A/layout.svg"]); confirm(name, "components", "都行", ["r1/components"])
    shutil.copyfile(TMP / "good.svg", r / "layout/qa/render.png") if (r / "layout/qa").mkdir(parents=True) is None else None  # 内容不重要，freeze 只复制
    for n in ("measure.json", "gaps.json"): w(r / "layout/qa" / n, {"ok": True, "svg_sha256": sha, "min_mm": .8, "min_pt": 7, "dpi": 600, "png_sha256": core.sha256(r / "layout/qa/render.png")})
    w(r / "check/figure/verdict.json", {"verdict": "pass", "svg_sha256": sha}); w(r / "check/science/verdict.json", {"verdict": "GO", "svg_sha256": sha, "science_sha256": core.sha256(d / "science/verdict.json")})
    return d


class Gate(unittest.TestCase):
    def blocked(self, d, first, word):
        """从 first 步开始拦，前一步不受影响。"""
        self.assertEqual(gate(d.name, first - 1), []); m = gate(d.name, first); self.assertIn(word, "".join(m)); self.assertIn(word, "".join(gate(d.name, 10)))

    def test_every_rule(self):
        d = make("G1"); L = d / "r1/layout"; final = lambda: confirm("G1", "final", "定稿", ["r1/layout/layout.svg"]); self.assertEqual(gate("G1", 9), []); self.blocked(d, 10, "定稿"); final(); self.assertEqual(gate("G1", 10), [])
        files = [(d / "science/verdict.json", {"verdict": "NO_GO"}, 2, "NO_GO"), (L / "qa/measure.json", {"ok": False, "min_pt": 7, "svg_sha256": core.sha256(L / "layout.svg")}, 8, "不合格"), (L / "qa/gaps.json", {"ok": True, "svg_sha256": "0"}, 8, "不是现在的"),
                 (d / "r1/check/figure/verdict.json", {"verdict": "fix"}, 9, "fix"), (d / "r1/check/science/verdict.json", {"verdict": "GO", "svg_sha256": "0"}, 9, "不是现在的"), (d / "r1/check/science/verdict.json", {"verdict": "GO", "svg_sha256": core.sha256(L / "layout.svg"), "science_sha256": "0"}, 9, "不是按现在的")]
        for p, bad, step, word in files:
            old = p.read_bytes(); core.write_json(p, bad); self.blocked(d, step, word); p.unlink(); self.blocked(d, step, "缺"); p.write_bytes(old); self.assertEqual(gate("G1", 10), [])
        for p, step, word in ((d / "content_card.md", 4, "文件变了"), (d / "r1/draft/A/layout.svg", 4, "文件变了"), (d / "r1/components/dot/component.svg", 7, "dot")):  # 确认后文件变了
            old, at = p.read_bytes(), p.stat().st_mtime; p.write_bytes(old + b" "); core.write_json(d / "r1/check/layers/verdict.json", {"components": [{"id": "dot", "sha256": core.sha256(d / "r1/components/dot/component.svg"), "verdict": "pass", "pairs": [], "none": "一个圆"}]}); self.blocked(d, step, word); p.write_bytes(old); os.utime(p, (at, at)); self.assertEqual(gate("G1", 10), [])
        core.feedback_add("G1", "字太小"); self.blocked(d, 10, "第 1 条"); core.feedback_set("G1", 1, "done", "放大了"); self.assertIn("增加或改判", "".join(gate("G1", 10))); confirm("G1", "final", "测试", ["r1/layout/layout.svg"], by="test"); self.assertIn("增加或改判", "".join(gate("G1", 10))); final(); self.assertEqual(gate("G1", 10), [])
        (L / "layout.svg").write_bytes(GOOD.encode() + b" "); m = "".join(gate("G1", 10)); self.assertIn("重跑 check", m); self.assertIn("要重查", m); self.assertIn("定稿确认之后文件变了", m)

    def test_final_covers_content_and_png(self):
        d = make("G7"); confirm("G7", "final", "定稿", ["r1/layout/layout.svg"]); self.assertEqual(gate("G7", 10), []); p = d / "r1/layout/qa/render.png"; old = p.read_bytes()
        p.write_bytes(b"other"); self.assertIn("render.png", "".join(gate("G7", 10))); p.write_bytes(old); q = p.parent / "measure.json"; m = core.read_json(q); core.write_json(q, {**m, "dpi": 96}); self.assertIn("96 dpi", "".join(gate("G7", 10))); core.write_json(q, m)
        core.write_atomic(d / "content_card.md", b"# changed\n"); confirm("G7", "content", "改了", ["content_card.md", "r1/draft"]); self.assertIn("定稿确认之后文件变了", "".join(gate("G7", 10)))

    def test_nothing_lost_when_parallel(self):
        core.new("G8", "并行", 60, 40)
        with ThreadPoolExecutor(8) as ex: list(ex.map(lambda i: core.feedback_add("G8", f"意见{i}"), range(24)))
        fb = core.read_json(core.FIGURES / "G8/feedback.json"); self.assertEqual((sorted(f["n"] for f in fb), len({f["text"] for f in fb})), (list(range(1, 25)), 24)); self.assertRaises(core.FigError, core.feedback_set, "G8", 1, "done")

    def test_component_confirm_matches(self):
        d = make("C2"); put = lambda p, b=GOOD.encode(): core.write_atomic(d / p, b); no = lambda *f: self.assertRaises(core.FigError, confirm, "C2", "components", "好", list(f))
        put("r1/components/new/component.svg"); self.assertIn("new", "".join(gate("C2", 7)))  # 内容和 dot 一样，也要单独确认
        put("r1/components/two/A/component.svg", b"<a/>"); put("r1/components/two/B/component.svg", b"<b/>"); no("r1/components")
        serve.save_answers(d, {"round": 1, "submitted": True, "items": [{"id": "two", "cand": "B", "verdict": "通过"}, {"id": "new", "cand": "A", "verdict": "重画"}]})
        no("r1/components/two/A/component.svg"); no("r1/components/new/component.svg"); confirm("C2", "components", "好", ["r1/components/two/B/component.svg"]); self.assertNotIn("two", "".join(gate("C2", 7)))
        serve.save_answers(d, {"round": 1, "rev": 1, "items": [{"id": "two", "cand": "A", "verdict": "通过"}, {"id": "dot", "cand": "A", "verdict": "重画"}]}); m = "".join(gate("C2", 7)); self.assertIn("改了主意：dot、two", m)
        for k in ("dot/component.svg", "two/B/component.svg"): put(f"r2/components/{k}", (d / f"r1/components/{k}").read_bytes())
        self.assertIn("改了主意：dot、two", "".join(gate("C2", 7))); time.sleep(1.1); confirm("C2", "components", "还是用原来的", ["r2/components"]); self.assertEqual(gate("C2", 7), [])  # 原样复制到下一轮不算改过；作者重新同意才行

    def test_svg_root(self):
        cut = lambda s: s[slice(*core.svg_root(s) or (0, 0))]; t = time.monotonic()
        for head in ("", "\ufeff", "<?xml version='1.0'?>\n<!-- <svg width='3'> -->", '<!DOCTYPE svg [<!ENTITY a "b>">]>\n', " " * 100000, "<!-- -->" * 2000): self.assertEqual(cut(head + '<svg a="x>y"><g/></svg>'), '<svg a="x>y">')
        self.assertEqual(cut("<svg:svg xmlns:svg='u'/>"), "<svg:svg xmlns:svg='u'/>")
        for s in ("<svg1>", "<html>", "", "<!--", "<svg " + "a='" * 50000, " " * 100000 + "<x"): self.assertIsNone(core.svg_root(s))
        self.assertLess(time.monotonic() - t, 5)

    def test_new_figure_and_new_round(self):
        d = core.new("G2", "空", 60, 40); self.assertEqual(gate("G2", 1), []); self.assertIn("science", gate("G2", 2)[0]); self.assertEqual(len(gate("G2", 7)), 3); self.assertRaises(core.FigError, core.new, "G2", "x", 1, 1); self.assertRaises(core.FigError, core.new, "../x", "x", 1, 1)
        d = make("G3"); confirm("G3", "final", "定稿", ["r1/layout/layout.svg"]); core.write_atomic(d / "r2/layout/layout.svg", GOOD.encode()); self.blocked(d, 8, "r2/layout/qa"); self.assertIn("不是当前这一版", "".join(gate("G3", 10)))

    def test_confirm(self):
        d = make("G4"); no = lambda *a, **k: self.assertRaises(core.FigError, confirm, "G4", *a, **k)
        no("content", "  ", ["content_card.md", "r1/draft"]); no("content", "好", ["r1/draft"]); no("content", "好", ["content_card.md"]); no("components", "好", ["feedback.json"]); no("content", "好", ["no.md"]); no("components", "好", [str(TMP / "good.svg")]); no("final", "好", ["content_card.md"])
        before = core.read_json(d / "state.json")["confirmations"]; code, _ = fig("confirm", "G4", "final", "--words", "定稿吧", "--files", "figures/G4/r1/layout/layout.svg", "--by", "test"); self.assertEqual(code, 0)
        after = core.read_json(d / "state.json")["confirmations"]; self.assertEqual(after[:-1], before); self.assertEqual(after[-1]["words"], "定稿吧")
        code, r = fig("gate", "G4", 10); self.assertEqual(code, 1); self.assertIn("不是作者确认", r["missing"][0]); self.assertEqual(fig("gate", "G4", 10, FIG_TEST="1")[0], 0)

    def test_freeze(self):
        d = make("G5"); self.assertEqual(fig("freeze", "G5")[0], 1); self.assertEqual([*d.glob("*final*")], []); confirm("G5", "final", "定稿", ["r1/layout/layout.svg"]); code, r = fig("freeze", "G5"); self.assertEqual(code, 0, r)
        out = TMP / r["dir"]; man = core.read_json(out / "manifest.json"); self.assertEqual(set(man["files"]), {"layout.svg", "render.png", "G5.pptx", "content_card.md", "state.json"})
        for n, h in man["files"].items(): self.assertEqual(core.sha256(out / n), h)
        self.assertFalse(r["pptx"]["notes"]); said = "先讲 <a&b>\n\n再讲"; (d / core.NOTES).write_bytes(b"\xff\xfe\x00"); code, r2 = fig("freeze", "G5"); self.assertEqual(code, 2); self.assertNotIn(".tmp_final_", str(r2)); self.assertEqual(len([*d.glob("*final*")]), 1)  # 备注读不出来就不定稿，也不留半成品
        (d / core.NOTES).write_text(said, encoding="utf-8")
        code, r2 = fig("freeze", "G5"); self.assertTrue(r2["pptx"]["notes"]); self.assertEqual((TMP / r2["dir"] / core.NOTES).read_text(encoding="utf-8"), said)  # 归档的 PPT 也带讲稿
        with zipfile.ZipFile(TMP / r2["dir"] / "G5.pptx") as z: self.assertIn("先讲 &lt;a&amp;b&gt;", z.read("ppt/notesSlides/notesSlide1.xml").decode())
        self.assertEqual((code, r2["dir"]), (0, r["dir"] + "_2")); self.assertEqual(core.read_json(out / "manifest.json"), man)
        self.assertEqual(fig("status", "G5")[1]["step"], 10)

    def test_components_accumulate(self):
        d = make("C1"); put = lambda p, b: core.write_atomic(d / p, b); ok = lambda *f: confirm("C1", "components", "好", list(f)); bad = lambda: "".join(gate("C1", 7)); sun = "r2/components/sun/image.png"
        put("r1/components/_work/component.svg", b"tmp"); put("r1/components/dot/_work/component.svg", b"tmp"); self.assertEqual(bad(), ""); self.assertEqual([c["id"] for c in serve.components(d)], ["dot"])  # _ 开头的不算
        put("r1/components/dot/notes.json", b"{}"); self.assertRaises(core.FigError, ok, "r1/components/dot/notes.json"); self.assertRaises(core.FigError, ok, "r1/components/_work/component.svg")
        put("r2/components/dot/component.svg", GOOD.encode()); self.assertEqual(bad(), "")  # 换轮次、内容没变：不用重新确认
        put(sun, b"png1"); self.assertIn("：sun", bad()); ok(sun); self.assertEqual(bad(), ""); put(sun, b"png2"); self.assertIn("sun", bad()); ok(sun)
        put("r2/components/two/A/component.svg", b"<a/>"); put("r2/components/two/B/component.svg", b"<b/>"); self.assertIn("two", bad()); ok("r2/components/two/B/component.svg"); self.assertEqual(bad(), "")
        put("r2/components/empty/preview.png", b"p"); self.assertIn("empty", bad()); shutil.rmtree(d / "r2/components/empty"); (d / "r3/components/_work").mkdir(parents=True); self.assertIn("还没有组件", bad())

    def test_limits(self):
        d = make("L1"); qa = d / "r1/layout/qa"; self.assertEqual(gate("L1", 8), [])
        for n, change, word in (("measure.json", {"min_pt": 6}, "最小字号"), ("gaps.json", {"min_mm": 0}, "最小间距"), ("gaps.json", {"min_mm": None}, "最小间距"), ("gaps.json", {"min_mm": float("nan")}, "最小间距"), ("measure.json", {"no_gap": True}, "--no-gap")):
            old = core.read_json(qa / n); core.write_json(qa / n, {**old, **change}); self.blocked(d, 8, word); core.write_json(qa / n, old)
        code, _ = fig("new", "L2", "--title", "t", "--width", 60, "--height", 40, "--min-mm", 1.5, "--min-pt", 5); self.assertEqual(code, 0)
        from figlib.check import defaults
        self.assertEqual((defaults(core.FIGURES / "L2/r1/layout/layout.svg"), defaults(d / "x.svg"), defaults(TMP / "x.svg")), ((1.5, 5), (.8, 7), (.8, 6))); self.assertRaises(core.FigError, core.new, "L3", "t", 60, 40, float("nan"))

    def test_canvas_size(self):
        d = make("CV1"); st = core.read_json(d / "state.json")
        for change, bad in (({}, False), ({"height_mm": 50}, False), ({"width_mm": 120}, True), ({"height_mm": 30}, True)):
            core.write_json(d / "state.json", {**st, **change}); self.assertEqual(any("画布" in m for m in gate("CV1", 8)), bad, change)
        core.write_json(d / "state.json", st); f = d / "x.svg"
        for a, bad in (('width="60mm" height="40mm"', False), ('width="6cm"', False), ('width="100%"', False), ('width="30mm" height="20mm"', True), ('width="60"', True)): f.write_text('<!-- <svg width="30mm"> -->' + GOOD.replace("<svg ", f"<svg {a} ")); self.assertEqual(bool(core.canvas_wrong(d, f)), bad, a)

    def test_resize(self):
        make("CV2"); core.resize("CV2", 120, 50, "改成 120 宽"); st = core.read_json(core.FIGURES / "CV2/state.json"); self.assertEqual((st["width_mm"], st["size_changes"][0]["from"]), (120, [60, 40])); self.assertTrue(any("画布" in m for m in gate("CV2", 8)))
        with self.assertRaises(core.FigError): core.resize("CV2", 60, 40, " ")

    def test_must_fix_left(self):
        d = make("M1")
        for k, extra in (("figure", {"issues": [{"level": "suggest"}, {"level": "must_fix"}]}), ("science", {"must_fix": ["箭头反了"]})):
            p = d / f"r1/check/{k}/verdict.json"; old = core.read_json(p); core.write_json(p, {**old, **extra}); self.blocked(d, 9, "必须改"); core.write_json(p, {**old, "issues": [{"level": "suggest"}], "must_fix": []}); self.assertEqual(gate("M1", 9), [])

    def test_template_card(self):
        d = make("T1"); (d / "content_card.md").write_bytes(core.TEMPLATE.read_bytes().replace(b"\n", b"\r\n") + b"\n"); self.assertRaisesRegex(core.FigError, "空模板", confirm, "T1", "content", "好", ["content_card.md", "r1/draft/A/layout.svg"])

    def test_step0_and_reserved(self):
        self.assertEqual(fig("gate", "none", 0)[0], 0); self.assertRaises(core.FigError, core.new, "api", "t", 1, 1)

    def test_example_readonly_and_demo(self):
        before = {p: core.sha256(p) for p in core.EXAMPLES.rglob("*") if p.is_file() and "answers" not in p.parts}
        for a in (("confirm", "water_cycle", "final", "--words", "好", "--files", "r2/layout/layout.svg"), ("feedback", "add", "water_cycle", "--text", "x"), ("feedback", "set", "water_cycle", 5, "--status", "done")): code, r = fig(*a); self.assertEqual(code, 2); self.assertIn("fig.py demo", r["error"])
        self.assertEqual({p: core.sha256(p) for p in before}, before); code, r = fig("demo"); self.assertEqual(code, 0); self.assertEqual(r["url"], f"http://localhost:{PORT}/demo_water_cycle/"); self.assertEqual(gate("demo_water_cycle", 9), [])
        core.feedback_add("demo_water_cycle", "练习"); self.assertEqual(fig("demo")[0], 0); self.assertEqual(core.read_json(core.FIGURES / "demo_water_cycle/feedback.json")[-1]["text"], "练习")

    def test_feedback_append_only(self):
        d = core.new("G6", "意见", 60, 40); code, r = fig("feedback", "add", "G6", "--text", "海太深", "--comp", "sea", "--mm", "3,4.5"); self.assertEqual((code, r["n"], r["mm"], r["status"]), (0, 1, [3, 4.5], "open"))
        fig("feedback", "add", "G6", "--text", "云太小"); self.assertNotEqual(fig("feedback", "set", "G6", 1, "--status", "wont")[0], 0); self.assertNotEqual(fig("feedback", "set", "G6", 1, "--status", "done", "--text", "改原话")[0], 0)
        self.assertEqual(fig("feedback", "set", "G6", 1, "--status", "wont", "--reply", "会压住字")[0], 0); fb = core.read_json(d / "feedback.json"); self.assertEqual([(f["n"], f["text"], f["status"]) for f in fb], [(1, "海太深", "wont"), (2, "云太小", "open")])


class Deliver(unittest.TestCase):
    """两边同一轮、内容一样，才算交付。"""
    def comp(self, k, r=6, c="#28c", box="0 0 20 20", more=""): return f'<svg {NS} viewBox="{box}"><title>x</title><defs><linearGradient id="g"><stop offset="0" stop-color="{c}"/></linearGradient></defs><circle id="c" cx="10" cy="10" r="{r}" fill="url(#g)"/>{more}<text id="t" x="2" y="18" font-size="4" font-family="Arial">{k}</text></svg>'
    def figure(self, *ids, extra="", css=""): return f'<svg {NS} viewBox="0 0 60 40">{css}<rect width="60" height="40" fill="#fff"/>' + "".join(f'<g id="{k}" data-gap="item" data-box="{5 + 28 * i} 8 20 20"><rect x="{5 + 28 * i}" y="8" width="20" height="20" fill="#ddd"/><text x="8" y="12" font-size="4">占位</text></g>' for i, k in enumerate(ids)) + extra + "</svg>"

    def make(self, name, **kw):
        d = core.new(name, "交付", 60, 40); put = lambda p, s: core.write_atomic(d / p, s.encode())
        put("r1/draft/A/layout.svg", self.figure("a", "b", **kw)); put("r1/components/a/component.svg", self.comp("a")); put("r1/components/b/component.svg", self.comp("b")); deliver.place(name); self.assertEqual(deliver.problems(d), []); deliver.record(d, "第一版"); return d, put

    def svg(self, d, r=2): return (d / f"r{r}/draft/A/layout.svg").read_text(encoding="utf-8")

    def test_each_missing_side(self):
        d, put = self.make("D1"); bad = lambda: "".join(deliver.problems(d)); self.assertEqual(deliver.off(d), "")
        put("r2/draft/A/layout.svg", self.svg(d, 1)); self.assertIn("没有组件", bad()); self.assertIn("整图是第 2 轮的，组件还是第 1 轮的", deliver.off(d))  # 只更新整图
        put("r2/components/a/component.svg", self.comp("a")); self.assertIn("少了这些组件：b", bad()); put("r2/components/b/component.svg", self.comp("b")); self.assertEqual(bad(), ""); self.assertIn("没有交付", deliver.off(d))
        shutil.rmtree(d / "r2/draft"); self.assertIn("没有整图", bad()); self.assertIn("组件还是第 2 轮的", deliver.off(d))  # 只更新组件
        for f in ("r2/_stage/a.svg", "r2/draft/A/layout_v2.svg", "r2/components/a/variants.svg", "r2/components/_stage/x.svg", "style/x.svg"): put(f, GOOD)
        put("r2/_work/y.svg", GOOD); put("r2/components/a/qa/z.svg", GOOD); self.assertEqual(sorted(deliver.hidden(d, 2)), sorted(["r2/_stage/a.svg", "r2/draft/A/layout_v2.svg", "r2/components/_stage/x.svg", "r2/components/a/variants.svg", "style/x.svg"]))
        put("r2/draft/A/layout.svg", self.svg(d, 1)); put("r2/layout/layout.svg", self.svg(d, 1)); self.assertEqual(bad(), ""); os.utime(d / "r2/draft/A/layout.svg", (time.time() + 5,) * 2); self.assertIn("又改了构图草稿", bad())  # 从草稿装配是正常的

    def test_any_change_is_seen(self):
        """只改一处外观，不管改的是哪种属性，整图没跟上都要拦下；装进去就一致。"""
        d, put = self.make("D2"); deliver.new_round("D2"); f, c = d / "r2/draft/A/layout.svg", d / "r2/components/a/component.svg"; was = self.comp("a")
        for a, b in (('r="6"', 'r="6" stroke-dasharray="1 1"'), ('r="6"', 'r="6" fill-opacity=".5"'), ("#28c", "#29c"), ('offset="0"', 'offset="0" stop-opacity=".5"'), ('id="g"', 'id="g" x2="0" y2="1"'), ('font-size="4"', 'font-size="5"'), (">a<", ">z<"), ("<circle", '<g opacity=".5"/><circle')):
            core.write_atomic(c, was.replace(a, b).encode()); self.assertIn("只更新了一边", "".join(deliver.problems(d)), b); self.assertIn("a 不是同一版", deliver.off(d)); self.assertEqual(deliver.place("D2")[1], ["a"]); self.assertEqual(deliver.problems(d), [], b)
        s = f.read_bytes()
        for a, b, word in ((b'r="6"', b'r="7"', "只更新了一边"), (b'data-comp="-"', b'data-comp="-" opacity=".3"', "透明度"), (b"</defs>", b"</defs><path/>", "只更新了一边"), (b'<g id="a"', b'<g id="q"', "没有 <g id="), (b'<rect width="60"', b'<style>text{fill:red}</style><rect width="60"', "标签名"), (b'<g id="b"', b'<g id="b" stroke="red"', "只更新了一边"), (b'8 20 20">', b'8 20 20"><path d="M0 0h9"/>', "另画了图形")):
            self.assertIn(a, s); core.write_atomic(f, s.replace(a, b, 1)); self.assertIn(word, "".join(deliver.problems(d)), b)  # 只改整图
        core.write_atomic(f, s.replace(b'<rect width="60"', b'<style>.k{fill:red} @media all{.m text.n{fill:red}}</style><rect width="60"', 1)); self.assertEqual(deliver.problems(d), [])

    def test_round_place_deliver(self):
        d, put = self.make("D3"); (d / "r1/deliver.json").unlink(); code, r = fig("deliver", "D3", "--what", "第一版"); self.assertEqual(code, 0, r); self.assertEqual((r["changed"], r["figure_changed"]), (["a", "b"], True)); self.assertEqual([Path(p).is_file() for p in r["pictures"]], [True, True])
        code, r = fig("deliver", "D3", "--what", "把 a 改成红色"); self.assertEqual(code, 1); self.assertIn("一模一样", r["missing"][0])  # 说改了，其实没改
        time.sleep(1.1); core.feedback_add("D3", "a 太小", "a"); self.assertRaisesRegex(core.FigError, "之前交付的", core.feedback_set, "D3", 1, "done", "放大了"); self.assertEqual(fig("round", "D3")[0], 0); self.assertEqual(deliver.problems(d), []); old = self.svg(d, 1)
        for n in (7, 8): put("r2/components/a/component.svg", self.comp("a", n)); self.assertEqual(fig("deliver", "D3", "--what", "放大")[0], 1); self.assertEqual(deliver.place("D3")[1], ["a"])  # 同一轮改两稿
        s = self.svg(d); self.assertIn('data-box="5 8 20 20"', s); self.assertIn('data-gap="item"', s); self.assertNotIn("ns0", s); self.assertEqual(self.svg(d, 1), old)
        self.assertIn("还没交付", "".join(core.gate("D3", 6))); code, r = fig("deliver", "D3", "--what", "a 放大"); self.assertEqual((code, r["changed"]), (0, ["a"])); self.assertNotIn("交付", "".join(core.gate("D3", 6))); core.feedback_set("D3", 1, "done", "放大了")
        put("r2/components/b/component.svg", self.comp("b", 9)); self.assertIn("交付之后图又改了", "".join(core.gate("D3", 6))); core.write_atomic(d / "content_card.md", b"# card\n"); self.assertRaisesRegex(core.FigError, "不能记确认", core.confirm, "D3", "components", "好", ["r2/components"])
        deliver.place("D3"); deliver.record(d, "b 也放大", ["b"]); self.assertEqual(serve.review(d, False)["last"], "第 2 轮改了：a 放大；b 也放大（改过的组件：a、b）"); self.assertEqual(serve.review(d, False)["behind"], "")

    def test_author_choice(self):
        """作者选了哪种画法，整图就要放哪种，以后各轮沿用；没选之前不能算改完。"""
        d, put = self.make("D4"); bad = lambda: "".join(deliver.problems(d)); wait = lambda: deliver.wanted(d, core.current_round(d))["a"][1]
        deliver.new_round("D4"); (d / "r2/components/a/component.svg").unlink(); put("r2/components/a/A/component.svg", self.comp("a")); put("r2/components/a/B/component.svg", self.comp("a", 3)); self.assertEqual((bad(), wait()), ("", True)); deliver.record(d, "a 出两种")
        core.feedback_add("D4", "a 换个画法", "a"); self.assertRaisesRegex(core.FigError, "等作者选", core.feedback_set, "D4", 1, "done", "换了")
        core.confirm("D4", "components", "a 用 B", ["r2/components/a/B/component.svg", "r2/components/b/component.svg"]); self.assertFalse(wait()); self.assertIn("作者选的画法是 a B", bad()); self.assertIn("放的是别的", "".join(core.gate("D4", 8)) + bad())
        self.assertEqual(deliver.place("D4")[1], ["a"]); self.assertEqual(bad(), ""); time.sleep(1.1); deliver.record(d, "换成 B"); core.feedback_set("D4", 1, "done", "换成 B")  # 同一轮里就能改完
        deliver.new_round("D4"); put("r3/components/a/B/component.svg", self.comp("a", 4)); self.assertFalse(wait()); self.assertIn("只更新了一边", bad()); deliver.place("D4"); self.assertEqual(bad(), ""); self.assertIn('data-comp="B"', self.svg(d, 3)); deliver.place("D4", ["a=A"]); self.assertIn("放的是别的", bad())  # 改了内容还是那一种
        put("r3/components/a/C/component.svg", self.comp("a", 2)); self.assertTrue(wait()); self.assertEqual(bad(), ""); deliver.record(d, "加了 C"); self.assertTrue(wait()); time.sleep(1.1); serve.save_answers(d, {"round": 3, "submitted": True, "items": [{"id": "a", "cand": "B", "verdict": "要改"}]}); self.assertFalse(wait()); self.assertIn("作者选的画法是 a B", bad())  # 又出新画法才重新等
        deliver.new_round("D4"); self.assertFalse(wait()); self.assertIn("作者选的画法是 a B", bad()); self.assertRaisesRegex(core.FigError, "没有画法 Z", deliver.place, "D4", ["a=Z"])

    def test_page_pick(self):
        """在审阅页点一下还不算选定，提交了才算；自己选的不会弹“有新版本”。"""
        d = core.FIGURES / "PP1"; shutil.copytree(core.EXAMPLES / "water_cycle", d); core.write_json(d / "state.json", {**core.load_state(d), "figure": "PP1"}); s0 = serve.review(d, False)
        pick = lambda sent: serve.save_answers(d, {"round": 2, "submitted": sent, "rev": (core.read_json(d / "answers/r2.json") or {}).get("rev", 0), "items": [{"id": "cloud", "cand": "B", "verdict": "通过"}]}); time.sleep(1.1)
        pick(False); self.assertEqual(deliver.problems(d), []); self.assertEqual(serve.review(d, False)["behind"], s0["behind"]); pick(True); self.assertIn("作者选的画法是 cloud B", "".join(deliver.problems(d))); s1 = serve.review(d, False); self.assertIn("你选的 cloud B 还没换进整图", s1["behind"]); self.assertEqual(s1["stamp"], s0["stamp"])

    def test_change_of_mind(self):
        """作者在会话里改选画法：带原话装进去就行，不用先退回旧的。文件的修改时间不影响判断。"""
        d = core.FIGURES / "CM1"; shutil.copytree(core.EXAMPLES / "water_cycle", d, copy_function=shutil.copyfile); core.write_json(d / "state.json", {**core.load_state(d), "figure": "CM1"}); self.assertFalse(deliver.wanted(d, 2)["cloud"][1]); deliver.new_round("CM1"); bad = lambda: "".join(deliver.problems(d))
        f = d / "r3/components/cloud/A/component.svg"; core.write_atomic(f, f.read_bytes().replace(b"#a3b7c8", b"#93a7b8")); self.assertEqual(deliver.place("CM1")[1], ["cloud"]); self.assertEqual(bad(), "")
        deliver.place("CM1", ["cloud=B"]); self.assertIn("--words", bad()); self.assertRaises(core.FigError, deliver.place, "CM1", ["cloud=B"], None, " "); self.assertRaises(core.FigError, deliver.place, "CM1", ["cloud"], None, "用 B")
        time.sleep(1.1); self.assertEqual(fig("place", "CM1", "cloud=B", "--words", "云还是换成 B 吧")[0], 0); self.assertEqual(bad(), ""); self.assertEqual(core.load_state(d)["choices"][-1]["words"], "云还是换成 B 吧"); deliver.record(d, "云换成 B"); self.assertEqual(deliver.undelivered(d, None, "cloud"), "")

    def test_final_needs_both_sides(self):
        """作者选了 B、整图还是 A，不能进复核，也不能定稿。"""
        d = make("D8"); self.assertEqual(core.gate("D8", 9), []); L = d / "r1/layout/layout.svg"; core.write_atomic(d / "r1/components/dot/component.svg", GOOD.replace("#28c", "#c22").encode()); deliver.record(d); self.assertIn("只更新了一边", "".join(core.gate("D8", 8))); self.assertRaisesRegex(core.FigError, "先不能定稿", core.confirm, "D8", "final", "定稿", ["r1/layout/layout.svg"])
        (d / "final_x").mkdir(); os.utime(d / "final_x", (time.time() + 9,) * 2); self.assertEqual(deliver.behind(d), "")  # 已定稿、之后没动的不提醒

    def test_outside_style(self):
        """外层的样式碰得到组件就要发现，碰不到就放行。"""
        d, put = self.make("D9"); deliver.new_round("D9"); f = d / "r2/draft/A/layout.svg"; was = f.read_text(encoding="utf-8"); bad = lambda: "".join(deliver.problems(d)); css = lambda x, y="": core.write_atomic(f, was.replace("<rect", f"<style>{x}</style><rect", 1).replace('<g id="a"', f'<g id="a" {y}').encode())
        for x, y in ((".label text{fill:red}", ""), ("svg{font-family:Arial}", ""), ("text{font-family:Arial}", ""), (".k{fill:red}", ""), ("/* path{fill:red} */", "")): css(x, y); self.assertEqual(bad(), "", x)
        for x, y, word in (("text{fill:red}", "", "标签名"), ("#a circle{r:1}", "", "标签名"), (".p text{fill:red}", 'class="p"', "标签名"), ("*{stroke:red}", "", "只更新了一边"), (".p{opacity:.3}", 'class="p"', "透明度"), ("#a{display:none}", "", "隐藏"), (".p{fill:red}", 'class="p"', "只更新了一边"), ("", 'font-weight="bold"', "只更新了一边"), ("", 'text-anchor="end"', "只更新了一边")): css(x, y); self.assertIn(word, bad(), x + y)
        deliver.place("D9"); self.assertEqual(bad(), "")
        core.write_atomic(f, was.replace('data-box="5 8 20 20"', 'data-box="1 2 30 30"').encode()); self.assertIn("只更新了一边", bad()); self.assertEqual(deliver.place("D9")[1], ["a"]); self.assertIn("translate(1.0000 2.0000) scale(1.500000)", self.svg(d))  # 挪框就跟着挪
        put("r2/components/a/component.svg", self.comp("a", more="<style>*{stroke-linejoin: round}</style>")); deliver.place("D9"); self.assertIn('stroke-linejoin="round"', self.svg(d)); self.assertEqual(bad(), "")

    def test_nothing_half_done_is_shown(self):
        """画到一半的，审阅页两边都不露出来；交付以后一起换。没交付时作者照样能对着看到的那一轮提交。"""
        d, put = self.make("H1"); V = lambda: serve.review(d, False); text = lambda v, k: (d / k(v)["file"]).read_text(encoding="utf-8"); whole = lambda v: v["versions"][-1]; part = lambda v: next(c for c in v["components"] if c["id"] == "a")["cands"][0]
        v0 = V(); self.assertEqual((v0["round"], v0["comp_round"], v0["behind"], len(v0["versions"])), (1, 1, "", 1)); deliver.new_round("H1"); put("r2/components/a/component.svg", self.comp("a", 7)); put("r2/components/a/notes.json", '{"name": "新名字"}'); v = V()
        self.assertEqual((v["round"], v["comp_round"], v["stamp"], [x["id"] for x in v["versions"]]), (1, 1, v0["stamp"], ["r1A"])); self.assertIn('r="6"', text(v, part)); self.assertIn("第 2 轮还在改", v["behind"]); self.assertIn("两边都是第 1 轮的", v["behind"])
        deliver.place("H1"); self.assertEqual(V()["stamp"], v0["stamp"]); serve.save_answers(d, {"round": 1, "submitted": True, "items": [{"id": "a", "cand": "A", "verdict": "要改"}]}); self.assertRaises(ValueError, serve.save_answers, d, {"round": 2, "items": []})
        deliver.record(d, "a 放大"); v = V(); self.assertEqual((v["round"], v["comp_round"], v["behind"]), (2, 2, "")); self.assertNotEqual(v["stamp"], v0["stamp"]); [self.assertIn('r="7"', text(v, k)) for k in (whole, part)]; self.assertEqual(v["components"][0]["name"], "新名字")
        put("r2/components/a/component.svg", self.comp("a", 8)); w = V(); self.assertEqual(w["stamp"], v["stamp"]); self.assertIn("这一轮还在改", w["behind"]); [self.assertIn('r="7"', text(w, k)) for k in (whole, part)]  # 同一轮里再改也一样
        deliver.place("H1"); [deliver.record(d, "再放大") for _ in range(3)]; [deliver.record(d) for _ in range(3)]; self.assertEqual(len(list((d / "r2/deliver").glob("shown_*"))), 5); [self.assertIn('r="8"', text(V(), k)) for k in (whole, part)]; self.assertEqual(deliver.hidden(d, 2), [])
        x = core.read_json(d / "r2/deliver.json"); del x["snapshot"]; core.write_json(d / "r2/deliver.json", x); self.assertEqual(whole(V())["file"], "r2/draft/A/layout.svg")  # 旧版交付的没有快照，照旧看当前文件

    def test_every_look_in_the_whole_figure(self):
        """组件有几种画法，整图就能看到每一种：交付时各出一张，审阅页能切换。"""
        d, put = self.make("H2"); put("r1/components/b/component.svg", self.comp("b")); deliver.new_round("H2")
        for c in "ab": shutil.rmtree(d / f"r2/components/{c}")
        for c, k, n in (("a", "A", 3), ("a", "B", 4), ("a", "S0", 6), ("b", "A", 2), ("b", "B", 5)): put(f"r2/components/{c}/{k}/component.svg", self.comp(c, n))
        self.assertRaisesRegex(core.FigError, "还没选", deliver.place, "H2"); deliver.place("H2", ["a=B", "b=B"]); code, r = fig("deliver", "H2", "--what", "各出几种"); self.assertEqual(code, 0, r); self.assertEqual(re.findall(r"^\[打开(.*?)\]", r["reply"], re.M), ["整图_画法A", "整图_画法B", "整图_画法S0", "改过的组件"]); [self.assertRegex(Path(p).name, r"^(figure_r2_\d{6}_(A|B|S0)|changed_r2_\d{6})\.png$") for p in r["pictures"]]; self.assertTrue(all(Path(p).is_file() for p in r["pictures"])); self.assertEqual(len({Path(p).read_bytes() for p in r["pictures"]}), 4)
        self.assertIn("可以切换着看，先放的是 B", r["choices"][0]); f = next(p for i, _, p in serve.versions(d) if i == "r2A"); was = f.read_bytes(); self.assertEqual(serve.review(d, False)["versions"][-1]["holds"], {"a": "B", "b": "B"}); got = deliver.tried(d, f, {"a": "S0", "b": "A"}).decode(); self.assertEqual(re.findall(r'data-comp="(\w+)".*?r="(\d)"', got, re.S), [("S0", "6"), ("A", "2")])
        self.assertEqual((deliver.tried(d, f, {"a": "B"}), f.read_bytes()), (was, was)); self.assertRaisesRegex(core.FigError, "换不了", deliver.tried, d, f, {"a": "Z"}); self.assertRaisesRegex(core.FigError, "换不了", deliver.tried, d, f, {"zz": "A"})
        rel = f.relative_to(d).as_posix(); ask = lambda q: Server.ask(self, "/H2/api/figure/" + q); self.assertEqual(ask(rel + "?a=S0&b=A"), (200, got.encode())); self.assertEqual([ask(q)[0] for q in (rel + "?a=Z", "r9/layout/layout.svg?a=A", "../H1/r1/draft/A/layout.svg?a=A", "r1/../state.json", rel + "?a=..%2FA")], [404] * 5)
        g = d / "r2/draft/A/layout.svg"; core.write_atomic(g, g.read_text(encoding="utf-8").replace('data-box="5 8 20 20"', "").encode()); put("r2/components/a/S0/component.svg", self.comp("a", box="0 0 40 20")); code, r = fig("deliver", "H2", "--what", "画幅不同"); self.assertEqual(code, 1); self.assertIn("都能装进整图", r["missing"][0]); self.assertIn("data-box", r["missing"][0])

    def test_base_is_not_the_final_pick(self):
        """作者说“以 S0 为底再改”，这一轮新出的 A、B 还没给作者看过：不算已经选定 S0，整图先放哪种都行。"""
        d, put = self.make("H3"); new = lambda *ks: [put(f"r{core.current_round(d)}/components/a/{k}/component.svg", self.comp("a", 2 + i)) for i, k in enumerate(ks)]; bad = lambda: "".join(deliver.problems(d)); wait = lambda: deliver.wanted(d, core.current_round(d))["a"][1]
        deliver.new_round("H3"); shutil.rmtree(d / "r2/components/a"); new("S0", "S1"); deliver.place("H3", ["a=S0"]); deliver.record(d); time.sleep(1.1); deliver.new_round("H3"); shutil.rmtree(d / "r3/components/a/S1"); new("S0", "A", "B")
        deliver.place("H3", ["a=S0"], None, "还是 S0 自然，光影再改改"); self.assertTrue(wait()); deliver.place("H3", ["a=B"]); self.assertEqual(bad(), ""); time.sleep(1.1); deliver.record(d); self.assertTrue(wait())
        time.sleep(1.1); deliver.place("H3", ["a=A"], None, "用 A"); self.assertFalse(wait()); self.assertEqual(bad(), "")
        said = lambda: serve.review(d, False)["told"]; self.assertEqual(said(), {"a": "A"}); time.sleep(1.1); serve.save_answers(d, {"round": 3, "submitted": True, "items": [{"id": "a", "cand": "B", "verdict": None}]}); self.assertEqual(said(), {})  # 会话里选的，组件页也标出来；审阅页上选的更晚，就听审阅页的
        time.sleep(1.1); deliver.place("H3", ["a=A"], None, "还是 A"); self.assertEqual(said(), {"a": "A"}); (d / "answers/r3.json").unlink()
        put("r3/components/a/A/component.svg", self.comp("a", 7)); put("r3/components/a/B/component.svg", self.comp("a", 8)); deliver.place("H3", ["a=A"]); seen = []  # 选定以后，拼图只列用上的那种
        from unittest import mock
        with mock.patch("figlib.check.sheet", lambda out, fs: seen.extend(fs)), mock.patch("figlib.check.render_png", lambda *a, **k: None), mock.patch("figlib.render.heartbeat", lambda *a, **k: None): deliver.deliver("H3", "改 A")
        self.assertEqual([f.parent.name for f in seen], ["A"])

    def test_answers_sent_late(self):
        """下一轮画到一半时作者才说要重画：交付时要说出来，没改之前不能当成通过。"""
        d, put = self.make("H5"); core.write_atomic(d / "content_card.md", b"# card\n"); say = lambda r, v, **k: serve.save_answers(d, {"round": r, "submitted": True, "items": [{"id": "b", "cand": "A", "verdict": v, "note": "太挤"}], **k}); ok = lambda: core.confirm("H5", "components", "好", ["r2/components"])
        deliver.new_round("H5"); put("r2/components/a/component.svg", self.comp("a", 7)); say(1, "重画"); deliver.place("H5"); code, r = fig("deliver", "H5", "--what", "a 放大"); self.assertEqual(code, 0, r); self.assertIn("你在第 1 轮说 b 重画（太挤），这次还没有动它", r["choices"]); self.assertRaisesRegex(core.FigError, "第 1 轮的审阅页说 b 重画", ok)
        self.assertRaisesRegex(ValueError, "刷新", say, 2, "通过", shot="r1/deliver/shown_1"); say(2, "通过", shot=serve.review(d, False)["shot"]); self.assertEqual(deliver.ignored(d), []); ok()  # 作者看过新的一轮，改了主意
        deliver.new_round("H5"); (d / "answers/r2.json").unlink(); put("r3/components/b/component.svg", self.comp("b", 3)); self.assertEqual(deliver.ignored(d), [])  # 改过了就不再提

    def test_small_print(self):
        d, put = self.make("H6"); put("r1/components/a/notes.json", '{"name": "新名字"}'); self.assertIn("又改了", deliver.undelivered(d)); self.assertEqual(fig("deliver", "H6", "--what", "改名")[0], 0); self.assertEqual(serve.review(d, False)["components"][0]["name"], "新名字")
        old = self.svg(d, 1); put("r1/layout/layout.svg", old); deliver.record(d); put("r1/layout/layout.svg", old.replace("#fff", "#eee")); deliver.new_round("H6"); put("r2/layout/layout.svg", old); deliver.record(d); self.assertEqual([(d / v["file"]).read_text(encoding="utf-8") for v in serve.review(d, False)["versions"]], [old, old])  # 第 1 版也只看交付过的
        shutil.rmtree(d / "r2/components/a"); [put(f"r2/components/a/{k}/component.svg", self.comp("a", 1 + i / 2)) for i, k in enumerate("ABCDEFGH")]; deliver.place("H6", ["a=H"]); code, r = fig("deliver", "H6", "--what", "八种"); self.assertEqual((code, [Path(p).stem[-1] for p in r["pictures"][:-1]]), (0, list("ABCDEH"))); self.assertIn("画法 F、G 没单独出图", r["choices"][1])
        deliver.new_round("H6"); put("r3/components/a/Z/component.svg", self.comp("a", 9)); deliver.new_round("H6"); deliver.place("H6", ["a=H"], None, "以 H 为底再改"); self.assertTrue(deliver.wanted(d, 4)["a"][1])  # 第 3 轮没交付过，Z 作者没见过

    def test_last_reply(self):
        """收尾要给作者看的图：交付时存好，收尾时再给一次；没交付、图没了都不给。"""
        d, put = self.make("H9"); bad = lambda word: (lambda x: (self.assertEqual(x[0], 1), self.assertIn(word, x[1]["error"])))(fig("reply", "H9")); bad("旧版交付的"); (d / "r1/deliver.json").unlink(); bad("交付")
        code, r = fig("deliver", "H9", "--what", "第一版"); self.assertEqual(code, 0, r); code, t = fig("reply", "H9"); self.assertEqual((code, t["reply"]), (0, r["reply"])); self.assertRegex(t["reply"], r"^\*\*第 1 轮：第一版\*\*\n\[打开整图\]\(http://localhost:\d+/H9/file/r1/deliver/figure_r1_\d{6}\.png\)"); self.assertNotIn("![", t["reply"])
        out = lambda *a: subprocess.run([sys.executable, str(TOOLS / "fig.py"), *a], capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout
        core.feedback_add("H9", "大一点"); self.assertIn("fig.py reply H9", out("feedback", "set", "H9", "1", "--status", "wont", "--reply", "先不改"))
        p = Path(r["pictures"][0]); b = p.read_bytes(); p.unlink(); bad("要给作者看的图不在了"); p.write_bytes(b); deliver.new_round("H9"); put("r2/components/a/component.svg", self.comp("a", 9)); bad("第 2 轮")

    def test_front_and_back(self):
        """每件都要由独立复核查过谁在前谁在后，才能进第 5、6 步；只换颜色不用重查。"""
        d, put = self.make("H7"); bad = lambda: "".join(layers.unchecked(d, core.current_round(d))); f = lambda c, r=1: d / f"r{r}/components/{c}/component.svg"
        pair = {"where": "吸管过瓶口", "should": "前口沿在前", "seen": "前口沿在前", "ok": True}; one = lambda c, r=1, **k: {"id": c, "sha256": core.sha256(f(c, r)), "verdict": "pass", "pairs": [pair], **k}; say = lambda *L, at="", r=1: core.write_json(d / f"r{r}/check/layers{at}/verdict.json", {"components": list(L)})
        self.assertIn("a 没查过", bad()); self.assertIn("layers-check", "".join(core.gate("H7", 5))); self.assertNotIn("layers-check", "".join(core.gate("H7", 4) + core.gate("H7", 7)))
        say(one("a", verdict="ok"), at="/x"); say(one("b", pairs=[], none="坐标图"), at="/y"); self.assertEqual(bad(), ""); self.assertNotIn("layers-check", "".join(core.gate("H7", 5) + core.gate("H7", 6)))
        for x, word in ((one("a", pairs=[]), "一处都没列"), (one("a", pairs=[{**pair, "ok": False}]), "前后画错：吸管过瓶口"), (one("a", verdict="fix"), "结论是 fix"), (one("a", pairs=[{"where": "口"}]), "有的地方没写全"), (one("a", pairs="无"), "没写 pairs"), (one("a", sha256="0"), "没查过")):
            shutil.rmtree(d / "r1/check/layers"); say(x, one("b")); self.assertIn("a " + word, bad())
        core.write_json(d / "r1/check/layers/verdict.json", []); self.assertRaisesRegex(core.FigError, "要写成", bad); self.assertIn("检查记录读不出来", "".join(core.gate("H7", 5))); (d / "r1/check/layers/verdict.json").write_text("{", encoding="utf-8"); self.assertIn("检查记录读不出来", "".join(core.gate("H7", 5))); say(one("a"), one("b")); old = f("a").read_text(encoding="utf-8"); deliver.new_round("H7"); self.assertEqual(bad(), "")
        self.assertIn('fill="url(#g)"', old)
        for new in (old.replace("#28c", "#c03"), old.replace('fill="url(#g)"', 'fill="#c03"')): put("r2/components/a/component.svg", new); self.assertEqual(bad(), "")  # 换颜色不用重查
        for new in (old.replace('fill="url(#g)"', 'fill="none"'), old.replace('fill="url(#g)"', 'fill="url(#g)" stroke="#c03"', 1), old.replace("</svg>", '<rect width="2" height="2"/></svg>')): put("r2/components/a/component.svg", new); self.assertEqual(bad(), "a 没查过现在这一版")

    def test_confirmed_needs_no_second_look(self):
        """作者确认过、之后没动过的组件，不用再查前后关系；改了的那件要查。"""
        d, put = self.make("I1"); f = d / "r1/components/b/component.svg"
        core.write_json(d / "state.json", {**core.load_state(d), "confirmations": [{"kind": "components", "by": "author", "at": core.now(), "files": {f"r1/components/{c}/component.svg": core.sha256(d / f"r1/components/{c}/component.svg") for c in "ab"}}]})
        deliver.new_round("I1"); put("r2/components/a/component.svg", self.comp("a", 7)); r = "".join(core.gate("I1", 5)); self.assertIn("a 没查过", r); self.assertNotIn("b 没查过", r)

    def test_unsnapped_delivery_still_hides_next_round(self):
        """旧版交付的没有快照：下一轮没交付的改动也不能露出来。"""
        d, put = self.make("I2"); x = core.read_json(d / "r1/deliver.json"); del x["snapshot"]; core.write_json(d / "r1/deliver.json", x); deliver.new_round("I2"); put("r2/components/a/component.svg", self.comp("a", 7))
        self.assertEqual(list(serve.seen(d)), [1]); self.assertEqual(serve.comp_seen(d)[0], 1); self.assertIn("第 2 轮还在改", deliver.behind(d))
        deliver.record(d, "a 放大"); self.assertEqual(list(serve.seen(d)), [1, 2])

    def test_picking_a_draft_is_not_a_change(self):
        """交付两版构图后选定一版，图没动就不算改过；没选的那版动了、少了才算。"""
        d, put = self.make("I3"); put("r1/draft/B/layout.svg", self.svg(d, 1)); deliver.record(d, "两版"); self.assertEqual(deliver.undelivered(d), "")
        a = "r1/draft/A/layout.svg"; core.write_json(d / "state.json", {**core.load_state(d), "confirmations": [{"kind": "content", "by": "author", "at": core.now(), "files": {a: core.sha256(d / a)}}]})
        self.assertEqual(len(deliver.figures(d, 1)), 1); self.assertEqual(deliver.undelivered(d), ""); put("r1/draft/B/layout.svg", self.svg(d, 1) + "\n"); self.assertIn("又改了", deliver.undelivered(d)); shutil.rmtree(d / "r1/draft/B"); self.assertIn("又改了", deliver.undelivered(d))

    def test_picture_names_never_clash(self):
        """画法名去掉中文后一样，也要各有各的图。"""
        d, put = self.make("I4"); shutil.rmtree(d / "r1/components/a")
        for i, k in enumerate(("风格1", "画法1")): put(f"r1/components/a/{k}/component.svg", self.comp("a", 5 + i))
        deliver.place("I4", ["a=风格1"]); code, r = fig("deliver", "I4", "--what", "两种画法"); self.assertEqual(code, 0, r); L = re.findall(r"deliver/(figure_[^)]+\.png)", r["reply"]); self.assertEqual((len(L), len(set(L))), (2, 2)); self.assertTrue(all((d / "r1/deliver" / x).is_file() for x in L))

    def test_zoom(self):
        d, put = self.make("H8"); svg, out = d / "r1/components/a/component.svg", d / "r1/check/layers/z.png"; code, r = fig("zoom", str(svg), str(out), "--at=0,0,4,2", "--at=1,1,3,3"); self.assertEqual((code, r["size"]), (0, [1610, 860])); code, r = fig("zoom", str(svg), str(out)); self.assertEqual(code, 0); self.assertEqual(max(r["size"][0] - 80, r["size"][1] - 50), 1500)
        page = d / "x.svg"; page.write_text(self.svg(d, 1).replace("</svg>", "<style>.k{fill:#c03}</style></svg>"), encoding="utf-8"); self.assertEqual(fig("zoom", str(page), str(out), "--at=0,0,20,20")[0], 0)  # 只看不装，有 <style> 也行
        self.assertEqual([fig("zoom", str(svg), str(out), x)[0] for x in ("--at=900,0,4,2", "--at=0,0,0,2", "--at=1,2")], [2, 2, 2]); self.assertEqual(fig("zoom", str(svg), str(svg))[0], 2)

    def test_first_delivery_names_only_what_changed(self):
        """以前几轮没交付过，第一次交付也只列真改了的。"""
        d, put = self.make("H4"); (d / "r1/deliver.json").unlink(); deliver.new_round("H4"); put("r2/components/a/component.svg", self.comp("a", 7)); deliver.place("H4"); code, r = fig("deliver", "H4", "--what", "a 放大"); self.assertEqual((code, r["changed"]), (0, ["a"]))

    def test_drop_and_same(self):
        d, put = self.make("D5"); deliver.new_round("D5"); no = lambda word, x: self.assertRaisesRegex(core.FigError, word, deliver.deliver, "D5", "去掉 b", [x]); no("还有 b", "b=不要"); shutil.rmtree(d / "r2/components/b"); no("整图里还有 b", "b=不要"); no("从来没有", "bbb=不要"); no("作者原话", "b"); self.assertRaises(core.FigError, deliver.deliver, "D5", " ")
        put("r2/draft/A/layout.svg", re.sub(r'<g id="b".*</g></g></g>', "", self.svg(d), flags=re.S)); code, r = fig("deliver", "D5", "--what", "去掉 b", "--drop", "b=不要 b 了"); self.assertEqual(code, 0, r); deliver.new_round("D5"); self.assertEqual((sorted(deliver.comps(d, 3)), deliver.problems(d)), (["a"], []))
        time.sleep(1.1); core.feedback_add("D5", "图注改一下"); self.assertEqual(fig("deliver", "D5", "--what", "图注")[0], 1); code, r = fig("deliver", "D5", "--what", "图注", "--same", "只改图注"); self.assertEqual((code, r["same"]), (0, "只改图注")); core.feedback_set("D5", 1, "done", "改了图注")
        put("r3/components/b/component.svg", self.comp("b")); self.assertEqual(deliver.dropped(d), {}); self.assertIn("没有 <g id=", "".join(deliver.problems(d)))  # 又加回来就不再算去掉

    def test_place(self):
        d, put = self.make("D6"); deliver.new_round("D6"); f = d / "r2/draft/A/layout.svg"; keep = f.read_bytes(); no = lambda word, *a: (self.assertRaisesRegex(core.FigError, word, deliver.place, "D6", a), self.assertEqual(f.read_bytes(), keep)); no("没有组件 zz", "zz")
        put("r2/components/a/component.svg", self.comp("a", more="<style>.q{fill:red}</style>")); no("<style>"); put("r2/components/a/component.svg", "<svg"); no("不是合法"); self.assertIn("暂时读不出来", deliver.off(d)); self.assertIn("第 2 轮还在改", serve.review(d, False)["behind"])
        put("r2/components/a/component.svg", self.comp("a", box="0 0 40 20")); deliver.place("D6"); self.assertIn('data-view="0 0 40 20"', self.svg(d)); self.assertIn('"translate(5.0000 13.0000) scale(0.500000)"', self.svg(d))  # 画幅变了，按框重新放
        (d / "r2/components/b/component.svg").unlink(); buf = d / "r2/components/b/image.png"; shutil.copyfile(core.EXAMPLES / "water_cycle/r2/layout/qa/render.png", buf) if (core.EXAMPLES / "water_cycle/r2/layout/qa/render.png").is_file() else buf.write_bytes(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + (20).to_bytes(4, "big") * 2); self.assertEqual(deliver.place("D6")[1], ["b"]); self.assertEqual(deliver.problems(d), [])
        inner = '<g id="a"><path d="M1 1h{}"/><text x="1" y="9">里面</text></g>'  # 以前手工放的：对得上就换，标签留下；对不上就要 data-box
        put("r2/components/a/component.svg", f'<svg {NS} viewBox="0 0 20 20">{inner.format(5)}</svg>'); hand = lambda g: put("r2/draft/A/layout.svg", re.sub(r'<g id="a".*?(?=<g id="b")', g, self.svg(d), flags=re.S)); hand(inner.format(5).replace("</g>", '<text x="1" y="15">标签</text></g>')); self.assertIn("没法核对", "".join(deliver.problems(d)))
        self.assertEqual(deliver.place("D6")[1:], (["a"], ["标签"], [])); self.assertEqual(self.svg(d).count("里面"), 1); self.assertEqual(deliver.problems(d), []); hand(inner.format(6)); keep = f.read_bytes(); no("data-box")
        put("r2/draft/B/layout.svg", self.figure("a", "b")); self.assertRaisesRegex(core.FigError, "--in", deliver.place, "D6"); self.assertEqual(deliver.place("D6", (), "B")[1::2], (["a", "b"], ["占位"]))

    def test_new_composition(self):
        d, put = self.make("D7"); new, fr, cr = deliver.new_round("D7", True); self.assertEqual((fr, cr, (new / "draft").exists()), (None, 1, False)); self.assertIn("没有整图", "".join(deliver.problems(d)))
        for k in "AB": put(f"r2/draft/{k}/layout.svg", self.figure("a", "b"))
        self.assertEqual([v["id"] for v in serve.review(d, False)["versions"]], ["r1A"]); deliver.record(d)
        self.assertEqual((deliver.problems(d), [v["id"] for v in serve.review(d, False)["versions"]][-2:]), ([], ["r2A", "r2B"])); self.assertIn("几版整图等作者选", "".join(core.gate("D7", 4)) + "几版整图等作者选"); shutil.rmtree(d / "r2/draft/B"); self.assertIn("还没用 place", "".join(deliver.problems(d)))  # 几案比较时可以占位，只剩一案就要装上

    def test_place_in_example(self):
        d = core.FIGURES / "PL1"; shutil.copytree(core.EXAMPLES / "water_cycle", d); core.write_json(d / "state.json", {**core.load_state(d), "figure": "PL1"}); deliver.new_round("PL1"); self.assertEqual(deliver.problems(d), [])
        f, done, *_ = deliver.place("PL1", ["cloud=B"]); s = f.read_text(encoding="utf-8"); self.assertEqual((done, s.count('id="cloud"'), s.count(">Condensation<")), (["cloud"], 1, 1)); self.assertTrue(deliver.same(f, "cloud", d / "r3/components/cloud/B/component.svg")); self.assertIn("作者选的画法是 cloud A", "".join(deliver.problems(d)))
        core.write_atomic(d / "r3/components/sea/component.svg", (d / "r3/components/sea/component.svg").read_bytes().replace(b"#8fd0e6", b"#9fd8ea")); deliver.place("PL1"); self.assertEqual(deliver.problems(d), []); self.assertIn("#9fd8ea", f.read_text(encoding="utf-8"))  # 只改渐变色


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.d = make("S1"); (TMP / "secret.svg").write_text("secret")

    def ask(self, path, body=None, host=None, origin="ok"):
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20); h = {"Host": host or f"localhost:{PORT}"}
        if body is not None and origin: h["Origin"] = f"http://localhost:{PORT}" if origin == "ok" else origin
        c.request("GET" if body is None else "POST", path, body, h); r = c.getresponse(); b = r.read(); c.close(); return r.status, b

    def test_pages(self):
        for p in ("/", "/S1/"): self.assertEqual(self.ask(p)[0], 200)
        self.assertEqual(self.ask("/S1")[0], 302); self.assertEqual(self.ask("/nope/")[0], 404); d = json.loads(self.ask("/S1/api/review")[1]); self.assertEqual((d["versions"][0]["label"], d["components"][0]["id"], d["card"]), ("第 1 版", "dot", "# card\n"))
        self.assertEqual(self.ask("/S1/file/" + d["versions"][0]["file"]), (200, placed())); self.assertIn("S1", [f["id"] for f in json.loads(self.ask("/api/list")[1])])
        self.assertEqual(self.ask("/", host="evil.example")[0], 403)

    def test_only_picked_draft(self):
        d = core.new("S2", "选构图", 60, 40)
        for x in "AB": core.write_atomic(d / f"r1/draft/{x}/layout.svg", GOOD.encode())
        core.write_atomic(d / "content_card.md", b"# card\n"); shown = lambda: [v["label"] for v in json.loads(self.ask("/S2/api/review")[1])["versions"]]
        self.assertEqual(shown(), ["方案 A", "方案 B"]); confirm("S2", "content", "用 A", ["content_card.md", "r1/draft/A/layout.svg"]); self.assertEqual(shown(), ["方案 A"])
        core.write_atomic(d / "r1/layout/layout.svg", GOOD.encode()); self.assertEqual(shown(), ["方案 A"]); deliver.record(d); self.assertEqual(shown(), ["第 1 版"]); core.write_atomic(d / "r2/draft/A/layout.svg", GOOD.encode()); deliver.record(d); self.assertEqual(shown(), ["第 1 版", "第 2 轮方案 A"]); core.write_atomic(d / "r2/draft/B/layout.svg", GOOD.encode()); confirm("S2", "content", "用 A", ["content_card.md", "r2/draft/A/layout.svg"]); self.assertEqual(shown(), ["第 1 版", "第 2 轮方案 A"])

    def test_traversal(self):
        for p in ("../../secret.svg", "..%2f..%2fsecret.svg", "..%5c..%5csecret.svg", "r1/../../../secret.svg", "/" + str(TMP / "secret.svg"), str(TMP / "secret.svg").replace("\\", "/"), "state.json", "content_card.md", "r1", ""):
            s, b = self.ask("/S1/file/" + p); self.assertEqual(s, 404, p); self.assertNotIn(b"secret", b)
        self.assertEqual(self.ask("/../secret.svg")[0], 404)

    def test_save(self):
        a = {"round": 1, "submitted": True, "items": [{"id": "dot", "cand": "A", "verdict": "通过", "note": "好"}]}; J = json.dumps; f = self.d / "answers/r1.json"; post = lambda b, **k: self.ask("/S1/api/save", b, **k)[0]
        for o in (None, "http://evil.example", "null", f"http://localhost:{PORT + 1}"): self.assertEqual(post(J(a), origin=o), 403)
        self.assertEqual(self.ask("/S1/api/save", J(a), host="evil.example")[0], 403); self.assertEqual(post("{oops"), 400); self.assertEqual(post(J({**a, "round": 7})), 400); self.assertEqual(post(J({**a, "items": [{"id": "../x"}]})), 400); self.assertFalse(f.exists())
        c = http.client.HTTPConnection("127.0.0.1", PORT); c.putrequest("POST", "/S1/api/save"); c.putheader("Origin", f"http://127.0.0.1:{PORT}"); c.putheader("Content-Length", "5000000"); c.endheaders(); self.assertEqual(c.getresponse().status, 413); c.close()
        s0 = json.loads(self.ask("/S1/api/review")[1])["stamp"]; self.assertEqual(post(J(a)), 200); got = core.read_json(f); self.assertEqual((got["submitted"], got["items"][0]["verdict"], got["items"][0]["note"]), (True, "通过", "好"))
        self.assertEqual(post(J({**a, "submitted": False, "items": []})), 409); self.assertTrue(core.read_json(f)["submitted"])  # 旧标签页盖不掉已提交的
        r = json.loads(self.ask("/S1/api/review")[1]); self.assertEqual(r["answers"]["rev"], 1); self.assertEqual((r["stamp"], r["answers"]["submitted"]), (s0, True)); core.feedback_add("S1", "新意见"); self.assertNotEqual(json.loads(self.ask("/S1/api/review")[1])["stamp"], s0)

    def test_second_helper(self):
        r = subprocess.run([sys.executable, str(TOOLS / "fig.py"), "serve"], capture_output=True, text=True, encoding="utf-8", env=os.environ, timeout=20); self.assertEqual(r.returncode, 0); self.assertIn("已经在运行", r.stdout)


    def test_broken_state(self):
        for n, b in (("B1", "{oops"), ("B2", "[]")): d = core.new(n, "坏", 1, 1); (d / "state.json").write_text(b)
        L = {f["id"]: f for f in json.loads(self.ask("/api/list")[1])}; self.assertTrue(L["B1"]["error"] and L["B2"]["error"]); self.assertEqual((L["S1"]["title"], L["water_cycle"]["example"]), ("测试", True)); self.assertEqual(self.ask("/B2/api/review")[0], 404)

    def test_page_isolated(self):
        h = job("page"); self.assertIn("<title>恶意图", h); self.assertIn("第 1 轮", h); self.assertRegex(h, r'<g id="cloud"'); css = re.search(r'<svg.*?<style>(.*?)</style>', h, re.S)[1]
        self.assertNotIn("PWN", re.sub(r"onload.*?>", "", h)); self.assertNotIn("http-equiv", h.split("ui-stage", 2)[-1]); self.assertNotIn("@", css); self.assertIn("text", css)
        for line in css.strip().splitlines(): self.assertTrue(line.startswith("#ui-stage"), line)
        c = http.client.HTTPConnection("127.0.0.1", PORT); c.request("GET", "/S1/", headers={"Host": f"localhost:{PORT}"}); p = c.getresponse().getheader("Content-Security-Policy"); c.close(); self.assertIn("connect-src 'self'", p); self.assertNotIn("http", p); self.assertNotIn("'unsafe-inline'", p.split("script-src")[1].split(";")[0])


class Library(unittest.TestCase):
    PNG = b"\x89PNG\r\n\x1a\n"

    def ask(self, path, body=None, origin="ok"):
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20); h = {"Host": f"localhost:{PORT}"}
        if body is not None: h["Origin"] = f"http://localhost:{PORT}" if origin == "ok" else origin
        c.request("GET" if body is None else "POST", path, body, h); r = c.getresponse(); b = r.read(); c.close(); return r.status, b

    def test_refs(self):
        f = TMP / "a.png"; f.write_bytes(self.PNG + b"one"); add = ("ref", "add", "--title", "甲", "--kind", "style")
        self.assertEqual(fig(*add, "--by", "user")[0], 2); self.assertEqual(fig(*add, "--by", "search", "--url", "https://e.org/x")[0], 2); self.assertEqual(fig(*add, "--by", "user", "--url", "file:///x")[0], 2)
        g = TMP / "b.png"; g.write_text("<svg/>"); self.assertEqual(fig(*add, "--by", "user", "--file", str(g))[0], 2)
        code, r = fig(*add, "--by", "user", "--file", str(f)); self.assertEqual(code, 0); self.assertTrue((TMP / "library" / r["file"]).is_file()); self.assertEqual(fig(*add, "--by", "user", "--file", str(f))[0], 2)
        self.assertEqual(fig("ref", "rate", r["id"], "part", "--words", "只学颜色")[0], 0); got = next(x for x in fig("ref", "list")[1]["refs"] if x["id"] == r["id"]); self.assertEqual((got["pick"], got["words"]), ("part", "只学颜色"))
        self.assertEqual(fig("ref", "rate", "R99", "like")[0], 2)
        s, b = self.ask("/library/api/refs"); self.assertEqual(s, 200); self.assertIn(r["id"], [x["id"] for x in json.loads(b)["refs"]]); self.assertEqual(self.ask("/library/file/" + r["file"]), (200, f.read_bytes()))
        one = lambda **k: json.dumps({"items": [{"id": r["id"], "pick": "like", "words": "", "was": {"pick": "part", "words": "只学颜色"}, **k}]})
        self.assertEqual(self.ask("/library/api/save", one(), "http://evil.example")[0], 403); self.assertEqual(self.ask("/library/api/save", one(id="X"))[0], 400); self.assertEqual(self.ask("/library/api/save", one(pick="yes"))[0], 400); self.assertEqual(self.ask("/library/api/save", one())[0], 200)
        self.assertEqual(self.ask("/library/api/save", one(words="旧页面"))[0], 409); self.assertEqual(self.ask("/library/api/save", one(was=None))[0], 409); self.assertEqual(self.ask("/library/api/save", one(words="新话", was={"pick": "like", "words": ""}))[0], 200)
        self.assertEqual(core.read_json(TMP / "library/local/picks.json")[r["id"]]["words"], "新话")

    def test_upload(self):
        up = lambda n, b, **k: self.ask("/library/api/upload?" + n, b, **k)
        self.assertEqual(up("x.png", self.PNG, origin="http://evil.example")[0], 403); self.assertEqual(up("x.png", b"<html>")[0], 400)
        s, b = up("..%2F..%2Fevil%5C.png", self.PNG + b"two"); self.assertEqual(s, 200); n = json.loads(b)["name"]; box = TMP / "library/local/inbox"; self.assertEqual([p.name for p in box.iterdir()], [n]); self.assertNotIn("..", n)
        self.assertEqual(up("big.jpg", b"\xff\xd8\xff" + b"0" * 1_500_000)[0], 200); self.assertIn(f"library/local/inbox/{n}", fig("ref", "list")[1]["inbox"])
        self.assertEqual(fig("ref", "add", "--title", "乙", "--kind", "layout", "--by", "user", "--file", str(box / n))[0], 0); self.assertNotIn(f"library/local/inbox/{n}", fig("ref", "list")[1]["inbox"])
        for p in ("local/refs.json", "../secret.svg", "..%2fsecret.svg", "README.md"): self.assertEqual(self.ask("/library/file/" + p)[0], 404)

    def test_words_survive(self):
        from figlib import refs
        rate = lambda *a: fig("ref", "rate", "B-x", *a); lib = TMP / "library"; lib.mkdir(exist_ok=True); core.write_json(lib / "index.json", [{"id": f"B-{k}", "title": k, "kind": "style"} for k in "xabcdefghijkl"])
        rate("like", "--words", "喜欢留白"); self.assertEqual(rate("part")[1]["words"], "喜欢留白"); self.assertEqual(rate("part", "--words", "")[1]["words"], "")
        with ThreadPoolExecutor(12) as ex: got = list(ex.map(lambda k: self.ask("/library/api/save", json.dumps({"items": [{"id": f"B-{k}", "pick": "like", "words": k, "was": {}}]}))[0], "abcdefghijkl"))
        self.assertEqual(set(got), {200}); self.assertTrue(set("abcdefghijkl") <= {v["words"] for v in core.read_json(lib / "local/picks.json").values()})
        self.assertEqual(self.ask("/library/api/save", json.dumps({"items": [{"id": ["B-x"], "pick": None}]}))[0], 400)
        for name, junk in (("picks.json", b"{oops"), ("picks.json", b'{"B-x": 3}'), ("refs.json", b'[{"title": "x"}]')):
            p = lib / "local" / name; old = p.read_bytes() if p.exists() else None; p.write_bytes(junk)
            try:
                s, b = self.ask("/library/api/refs"); self.assertEqual(s, 404); self.assertIn(name, json.loads(b)["error"]); self.assertEqual(self.ask("/library/api/save", json.dumps({"items": [{"id": "B-x", "pick": "no", "was": {}}]}))[0], 404); self.assertEqual(rate("no")[0], 2); self.assertEqual(p.read_bytes(), junk)
            finally: p.unlink() if old is None else p.write_bytes(old)

    def test_guard(self):
        from figlib import refs
        t = Path(tempfile.mkdtemp(dir=TMP)); out = t / "outside"; out.mkdir(); lib = t / "library"; lib.mkdir(); old = refs.LIB, refs.LOCAL
        if sys.platform == "win32": subprocess.run(["cmd", "/c", "mklink", "/J", str(lib / "local"), str(out)], capture_output=True, check=True)
        else: os.symlink(out, lib / "local")
        try:
            refs.LIB, refs.LOCAL = lib, lib / "local"
            self.assertRaises(core.FigError, refs.upload, "x.png", self.PNG); self.assertRaises(core.FigError, refs.lesson_add, "a", "b")
            (lib / "local").rmdir() if sys.platform == "win32" else (lib / "local").unlink(); refs.lesson_add("a", "b"); self.assertTrue((lib / "local/lessons.json").is_file())
        finally: refs.LIB, refs.LOCAL = old
        self.assertEqual(list(out.iterdir()), [])

    def test_lessons(self):
        code, r = fig("lesson", "add", "--text", "标签放外面", "--source", "F01 意见 1"); self.assertEqual((code, r["status"]), (0, "proposed")); n = r["n"]
        self.assertEqual(fig("lesson", "list", "--active")[1], []); self.assertEqual(fig("lesson", "keep", n, "--words", " ")[0], 2); self.assertEqual(fig("lesson", "add", "--text", "x", "--source", "y", "--scope", "nope")[0], 2)
        r = fig("lesson", "keep", n, "--words", "可以", "--text", "标签尽量放外面")[1]; self.assertEqual((r["text"], r["before"], r["words"]), ("标签尽量放外面", ["标签放外面"], "可以")); self.assertEqual([x["n"] for x in fig("lesson", "list", "--active")[1]], [n])
        fig("lesson", "drop", n, "--words", "不要了"); self.assertEqual(fig("lesson", "list", "--active")[1], [])

    def test_bundled(self):
        root = HERE.parent / "library"; L = json.loads((root / "index.json").read_text(encoding="utf-8")); self.assertEqual(len({r["id"] for r in L}), len(L))
        for r in L: self.assertTrue((root / r["file"]).is_file() if r["file"] else r["url"].startswith("https://"), r["id"]); self.assertIn(r["kind"], ("style", "structure", "data", "layout"))


class Links(unittest.TestCase):
    """沙箱里的程序能改 .helper：用联接或怪文件名都不能让助手碰到外面。"""
    def setUp(self):
        self.t = Path(tempfile.mkdtemp(dir=TMP)); self.ext = self.t / "outside"; (self.ext / "keep").mkdir(parents=True); (self.ext / "keep/f").write_text("x"); self.old = render.HELPER; render.HELPER = self.t / ".helper"; (render.HELPER / "queue").mkdir(parents=True)

    def tearDown(self): render.HELPER = self.old

    def link(self, name):
        p = render.HELPER / name
        if sys.platform == "win32": subprocess.run(["cmd", "/c", "mklink", "/J", str(p), str(self.ext)], capture_output=True, check=True)
        else: os.symlink(self.ext, p)

    def test_old_helper(self):
        core.write_json(render.HELPER / "heartbeat.json", {"time": time.time(), "port": 1, "v": "old"})
        with self.assertRaisesRegex(core.FigError, "旧版"): render.render({"svg": GOOD, "dpi": 96, "ppmm": 1, "gap": False}, self.t / "o")

    def test_command_never_opens_a_browser(self):
        from unittest import mock
        core.write_json(render.HELPER / "heartbeat.json", {"time": time.time(), "port": 1, "v": render.VERSION})
        with mock.patch.object(render, "_browser") as b, mock.patch.object(render, "render_direct") as r, mock.patch.object(subprocess, "Popen") as p, self.assertRaisesRegex(core.FigError, "没有画完"): render.render({"svg": GOOD, "dpi": 96, "ppmm": 1, "gap": False}, self.t / "o", .5)
        self.assertEqual((b.called, r.called, p.called, render.job_files("queue")), (False, False, False, []))  # 不等了就撤掉任务

    def test_unknown_token_counts_as_sandbox(self):
        if sys.platform != "win32": self.skipTest("Windows")
        import ctypes
        from unittest import mock
        with mock.patch.object(ctypes, "WinDLL", side_effect=OSError): self.assertTrue(render.sandboxed())

    def test_helper_takes_only_what_it_can_draw(self):
        from unittest import mock
        for i in range(30): (render.HELPER / f"queue/1_{i:08x}.json").write_text("{}")
        stop, go, on, peak = threading.Event(), threading.Event(), [], []

        def slow(f): on.append(f.name); peak.append(len(on)); go.wait(10); on.remove(f.name); f.unlink(); return True
        with mock.patch.object(serve, "run_job", slow), mock.patch("builtins.print"):
            t = threading.Thread(target=serve.work, args=(stop,)); t.start(); time.sleep(1); left = len(render.job_files("queue")); stop.set(); go.set(); t.join(15)
        self.assertFalse(t.is_alive()); self.assertEqual((max(peak), left), (render.MAX_OPEN, 30)); self.assertEqual(len(render.job_files("queue")), 30 - render.MAX_OPEN)

    def test_slots_shared_across_temp(self):
        if sys.platform != "win32": self.skipTest("Windows")
        code = "import sys; sys.path.insert(0, sys.argv[1]); from figlib import render; s = render.slot(20); s.__enter__(); print('in', flush=True); sys.stdin.read()"
        def hold(n):
            t = self.t / f"tmp{n}"; t.mkdir(); return subprocess.Popen([sys.executable, "-c", code, str(TOOLS)], env={**os.environ, "LOCALAPPDATA": str(self.t), "TEMP": str(t), "TMP": str(t)}, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        ps = [hold(i) for i in range(render.MAX_OPEN)]
        try:
            for p in ps: self.assertEqual(p.stdout.readline().strip(), "in")
            from unittest import mock
            with mock.patch.dict(os.environ, LOCALAPPDATA=str(self.t)):
                with self.assertRaisesRegex(core.FigError, "太多"):
                    with render.slot(.3): pass
                ps[0].kill(); ps[0].wait()
                with render.slot(5): pass  # 占着的进程被强杀，名额自动放开
        finally:
            for p in ps: p.kill(); p.communicate()

    def test_sweep(self):
        from unittest import mock
        old = [self.t / n for n in ("codex-figure-workflow/browser_a", "codex-figure-workflow/job_a", "figbrowser_slots", "codexfig_job_20261201", "other")]; new = self.t / "codex-figure-workflow/browser_z"
        for p in (*old, new): p.mkdir(parents=True)
        for p in (*old, new): os.utime(p, (1, 1) if p != new else None)
        with mock.patch.object(tempfile, "gettempdir", lambda: str(self.t)): render.sweep()
        self.assertEqual([p.exists() for p in (*old, new)], [False, False, True, True, True, True])

    def test_names(self):
        for n in ("...json", "keep.json", "1_0000000g.json", "1_00000000.txt", "x1_00000000.json"): f = render.HELPER / "queue" / n; f.write_text("{}"); self.assertRaises(core.FigError, render.run_job, f); self.assertTrue(f.exists())
        self.assertEqual([f.name for f in render.job_files("queue")], [])

    def test_junctions(self):
        for n in ("work", "done"): self.link(n)
        old = self.ext / "1_00000000"; old.mkdir(); (old / "f").write_text("x"); f = render.HELPER / "queue/2_00000000.json"; f.write_text("{}"); self.assertRaises(core.FigError, render.run_job, f); self.assertEqual(render.job_files("done"), []); self.assertRaises(core.FigError, render.inside, render.HELPER / "done/1_00000000"); self.assertRaises(core.FigError, render.inside, render.HELPER / "../outside/keep")
        self.assertEqual(sorted(p.name for p in self.ext.rglob("*")), ["1_00000000", "f", "f", "keep"]); (render.HELPER / "queue").rename(render.HELPER / "q0"); self.link("queue"); (self.ext / "3_00000000.json").write_text("{}"); self.assertEqual(render.job_files("queue"), []); self.assertTrue((self.ext / "3_00000000.json").exists())


if __name__ == "__main__": unittest.main()
