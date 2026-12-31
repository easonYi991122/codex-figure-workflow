#!/usr/bin/env python3
"""配图工具。用法：python tools/fig.py <命令>，每个命令都有 --help；加 --json 输出给机器读。"""
import argparse, importlib, json, os, sys, tempfile
from pathlib import Path

if sys.version_info < (3, 10): sys.exit("需要 Python 3.10 或更新，现在是 " + sys.version.split()[0])
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from figlib import core
from figlib.core import FigError


def brief(v):
    if isinstance(v, str): return v
    if "type" in v: return f"{v['a']} — {v['b']} {v['gap_mm']} mm，在 ({v['at_mm'][0]}, {v['at_mm'][1]})"
    return f"{v['a']} × {v['b']}"


def cmd_doctor(a):
    rows = []; add = lambda name, ok, note="", need=True: rows.append({"item": name, "ok": bool(ok), "required": need, "note": note})
    add("Python", True, sys.version.split()[0])
    for mod, pkg in (("numpy", "numpy"), ("scipy", "scipy"), ("PIL", "Pillow"), ("fontTools", "fonttools")):
        try: add(pkg, True, getattr(importlib.import_module(mod), "__version__", ""))
        except ImportError: add(pkg, False, "pip install -r requirements.txt")
    from figlib.render import find_browser, heartbeat, render
    exe = find_browser()
    hb = heartbeat(); ok, why = False, "没在运行，" + core.START
    if hb:  # 这条命令自己不开浏览器，请助手真画一张小的
        with tempfile.TemporaryDirectory() as t:
            try: render({"svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><circle cx="4" cy="4" r="3"/></svg>', "dpi": 96, "ppmm": 1, "gap": False}, t, 60); ok, why = True, f"能画图，http://localhost:{hb['port']}/"
            except FigError as e: why = str(e)
    add("浏览器", ok or exe and os.path.isfile(exe), exe or ("这里看不到，助手能用就行" if ok else "装 Edge 或 Chrome，或用 FIG_BROWSER 指定路径")); add("助手", ok, why)
    try:
        from figlib.check import font_faces
        fam = font_faces()
        for f in ("Gill Sans MT", "Arial"): add("字体 " + f, f.lower() in fam, "" if f.lower() in fam else "没装，图里不要用它", False)
    except ImportError: pass
    try:
        core.FIGURES.mkdir(exist_ok=True); tempfile.TemporaryFile(dir=core.FIGURES).close(); add("figures/ 可写", True)
    except OSError as e: add("figures/ 可写", False, str(e))
    ok = all(r["ok"] for r in rows if r["required"])
    return {"ok": ok, "items": rows}, "\n".join(f"{'ok' if r['ok'] else '缺' if r['required'] else '无'}\t{r['item']}\t{r['note']}" for r in rows), 0 if ok else 1


def cmd_serve(a):
    from figlib.serve import serve
    return None, None, serve(a.port)


def cmd_new(a):
    d = core.new(a.figure, a.title, a.width, a.height, a.min_mm, a.min_pt)
    return {"ok": True, "dir": core.show(d)}, f"建好了：{core.show(d)}/", 0


def cmd_size(a):
    core.resize(a.figure, a.width, a.height, a.words)
    return {"ok": True}, f"{a.figure} 改成宽 {a.width:g}、高不超过 {a.height:g} mm", 0


def cmd_check(a):
    from figlib.check import LABELS, check
    r = check(a.svg, a.out, a.min, a.min_pt, a.dpi, not a.no_gap); lines = []
    for k, v in r["problems"].items(): lines.append(f"- {LABELS[k]} {len(v)} 处：" + "；".join(map(brief, v[:6])) + ("；……" if len(v) > 6 else ""))
    seen = f"按最小间距 {r['min_mm']:g} mm、最小字号 {r['min_pt']:g} pt 查。文字 {r['texts']} 处" + (f"，间距比较 {r['compared']} 次" if r["compared"] is not None else "，没量间距")
    return r, "\n".join([("合格。" if r["ok"] else "有问题：") + seen, *lines, f"结果在 {r['out']}/"]), 0 if r["ok"] else 1


def cmd_sheet(a):
    from figlib.check import sheet
    w, h = sheet(a.out, a.items)
    return {"ok": True, "out": a.out, "size": [w, h]}, f"拼好了：{a.out}（{w}×{h}，{len(a.items)} 张）", 0


def cmd_zoom(a):
    from figlib.layers import zoom
    w, h = zoom(a.svg, a.out, a.at or ())
    return {"ok": True, "out": a.out, "size": [w, h]}, f"{'放大了 ' + str(len(a.at)) + ' 处' if a.at else '出了带坐标格的整件图'}：{a.out}（{w}×{h}）", 0


def cmd_pptx(a):
    from figlib.pptx import told, write_pptx
    core.safe_out(a.out, a.svg, *([a.notes] if a.notes else []), kinds=(".pptx",))
    try: notes = Path(a.notes).read_text(encoding="utf-8-sig") if a.notes else None
    except (OSError, UnicodeDecodeError): raise FigError(f"读不到 {a.notes}")
    r = write_pptx(a.svg, a.out, notes)
    return {"ok": True, "out": a.out, **r}, f"写好了：{a.out}\n{told(r)}", 0


def cmd_feedback(a):
    line = lambda f: f"{f['n']}. [{ {'open': '待改', 'done': '已改', 'wont': '不改'}[f['status']] }] {f['text']}" + (f"（{f['comp']}）" if f.get("comp") else "") + (f"\n   回复：{f['reply']}" if f.get("reply") else "")
    if a.what == "list":
        fb = core.need_json(core.figdir(a.figure) / "feedback.json")
        return fb, "\n".join(map(line, fb)) or "还没有意见", 0
    if a.what == "add":
        if (a.fx is None) != (a.fy is None): raise FigError("--fx 和 --fy 要一起给")
        r = core.feedback_add(a.figure, a.text, a.comp, a.fx, a.fy, a.mm, a.round)
    else:
        from figlib.deliver import LAST
        r = core.feedback_set(a.figure, a.n, a.status, a.reply); return r, line(r) + "\n" + LAST.format(fig=a.figure), 0
    return r, line(r), 0


def cmd_ref(a):
    from figlib import refs
    def line(r):
        what = [refs.KINDS.get(r.get("kind"), "没分类"), {"user": "用户给的", "search": "自己找的", "bundled": "自带"}.get(r["by"], r["by"])] + ([refs.PICKS[r["pick"]]] if r.get("pick") else [])
        more = [f"文件 library/{r['file']}" if r.get("file") else "只有网址", r.get("url", ""), f"学：{r['take']}" if r.get("take") else "", f"不学：{r['skip']}" if r.get("skip") else "", f"作者说：{r['words']}" if r.get("words") else ""]
        return f"{r['id']}  {r['title']}（{'，'.join(what)}）" + "".join("\n    " + m for m in more if m)
    if a.what == "add": r = refs.ref_add(a.title, a.kind, a.by, a.file, a.url, a.cite, a.licence, a.take, a.skip, a.figure or ()); return r, "收进参考库：" + line(r), 0
    if a.what == "rate": r = refs.ref_rate(a.id, a.pick, a.words); return r, f"记下了：{a.id} {refs.PICKS[a.pick]}", 0
    L, new = refs.ref_list(a.figure, a.kind), [core.show(p) for p in refs.inbox()]
    return {"refs": L, "inbox": new}, "\n".join([*map(line, L), *(f"还没登记：{p}（用户在网页上放进来的，看过后用 ref add --by user 登记）" for p in new)]) or "参考库是空的", 0


def cmd_lesson(a):
    from figlib import refs
    line = lambda x: f"{x['n']}. [{ {'proposed': '待作者定', 'kept': '采用', 'dropped': '不用'}[x['status']] }] {x['text']}（{'全项目' if x['scope'] == 'project' else x['scope']}；来自 {x['source']}）" + (f"\n   作者说：{x['words']}" if x["words"] else "")
    if a.what == "add": r = refs.lesson_add(a.text, a.source, a.scope)
    elif a.what == "list": L = refs.lessons(a.figure, a.active); return L, "\n".join(map(line, L)) or "还没有经验", 0
    else: r = refs.lesson_decide(a.n, {"keep": "kept", "drop": "dropped"}[a.what], a.words, getattr(a, "text", None))
    return r, line(r), 0


def cmd_confirm(a):
    c = core.confirm(a.figure, a.kind, a.words, a.files, a.by)
    return c, f"记下了{'测试' if a.by == 'test' else '作者'}对{core.KINDS[a.kind]}的确认：“{a.words}”，{len(c['files'])} 个文件", 0


def cmd_gate(a):
    if a.step == 0: return {"ok": True, "step": 0, "missing": []}, "第 0 步不用过闸门", 0
    m = core.gate(a.figure, a.step)
    from figlib.deliver import LAST
    return {"ok": not m, "step": a.step, "missing": m}, f"可以开始第 {a.step} 步" + (f"，请作者看图。{LAST.format(fig=a.figure)}" if a.step in (3, 6, 9) else "") if not m else f"还不能开始第 {a.step} 步：\n" + "\n".join("- " + x for x in m), 1 if m else 0


def cmd_round(a):
    from figlib.deliver import new_round
    new, fr, cr = new_round(a.figure, a.draft)
    return {"ok": True, "dir": core.show(new)}, f"开了新一轮：{core.show(new)}/，" + "、".join([*([f"带来第 {fr} 轮的整图"] if fr else []), *([f"第 {cr} 轮的全部组件"] if cr else ["还没有组件"])]) + ("。让 layout 在它的 draft/ 里出 2–3 案" if a.draft else "。只改要改的，改完运行 place 和 deliver"), 0


def cmd_place(a):
    from figlib.deliver import place
    f, done, kept, gone = place(a.figure, a.ids, a.into, a.words)
    return {"ok": True, "file": core.show(f), "placed": done, "kept": kept, "replaced_text": gone}, (f"放进整图了：{'、'.join(done)}（{core.show(f)}）" if done else "整图里已经是这些组件，没有改动") + (f"\n留在原处的标签：{'、'.join(kept)}。不要的自己删" if kept else "") + (f"\n随占位一起换掉的文字：{'、'.join(gone)}。要保留的标签画到这一组外面" if gone else ""), 0


def cmd_deliver(a):
    from figlib.deliver import LAST, deliver
    r = deliver(a.figure, a.what, a.drop or (), a.same); seen = "\n\n（不用写进回复）作者在审阅页看不到这些图。要给作者看的，放进 components/ 或整图：" + "、".join(r["hidden"][:5]) + (f" 等 {len(r['hidden'])} 张" if len(r["hidden"]) > 5 else "") if r["hidden"] else ""
    if not r["ok"]: return r, "还没改完，先别告诉作者改好了：\n" + "\n".join("- " + m for m in r["missing"]) + seen, 1
    return r, f"第 {r['round']} 轮两边一致，可以给作者看。最后一条回复要带上这一段：\n\n{r['reply']}\n\n（不用写进回复）{LAST.format(fig=a.figure)}{seen}", 0


def cmd_reply(a):
    from figlib.deliver import reply
    t = reply(a.figure)
    return {"ok": True, "reply": t}, f"现在就写最后一条回复，后面不再运行别的命令。开头原样放下面这段，再写你要说的话。不写 ![]() 贴图，App 里显示不出来。\n\n{t}", 0


def cmd_freeze(a):
    from figlib.pptx import told
    d = core.freeze(a.figure); out = core.show(d); r = core.read_json(d / "manifest.json")["pptx"]
    return {"ok": True, "dir": out, "pptx": r}, f"定稿了：{out}/\nPPT 里 {told(r)}", 0


def cmd_demo(a):
    from figlib.render import heartbeat
    d = core.demo(); hb = heartbeat(); url = f"http://localhost:{hb['port'] if hb else 8792}/{d.name}/"
    return {"ok": True, "dir": core.show(d), "url": url, "helper": bool(hb)}, f"练习用的图：{core.show(d)}/\n打开 {url}" + ("" if hb else f"\n助手没在运行，先{core.START}"), 0


def cmd_status(a):
    s = core.status(a.figure); lines = [f"{s['figure']} {s['title']}，第 {s['round']} 轮，可以做到第 {s['step']} 步", f"没处理的意见：{s['open_feedback']} 条"]
    if s["missing"]: lines += [f"进第 {s['step'] + 1} 步还缺："] + ["- " + m for m in s["missing"]]
    if s["final"]: lines.append("已定稿：" + "、".join(s["final"]))
    return s, "\n".join(lines), 0


def parser():
    ap = argparse.ArgumentParser(prog="fig.py", description=__doc__); sub = ap.add_subparsers(dest="cmd", required=True, metavar="命令")

    def cmd(name, fn, text, *args, to=sub):
        p = to.add_parser(name, help=text, description=text); p.set_defaults(fn=fn)
        for names, kw in args: p.add_argument(*names.split(), **kw)
    fig = ("figure", dict(help="图号，如 F01")); num = dict(type=float); pair = lambda s: [float(x) for x in s.split(",", 1)] if "," in s else float("x")
    cmd("doctor", cmd_doctor, "查环境")
    cmd("serve", cmd_serve, "启动助手（在沙箱外）", ("--port", dict(type=int, help="不写就从 8792 起找一个空的")))
    cmd("new", cmd_new, "新建一张图", fig, ("--title", dict(required=True)), ("--width", dict(type=float, required=True, help="mm")), ("--height", dict(type=float, required=True, help="mm")), ("--min-mm", dict(type=float, default=core.MIN_MM, help="最小间距 mm")), ("--min-pt", dict(type=float, default=core.MIN_PT, help="最小字号 pt")))
    cmd("size", cmd_size, "按作者的话改成品尺寸", fig, ("--width", dict(type=float, required=True, help="mm")), ("--height", dict(type=float, required=True, help="高度上限 mm")), ("--words", dict(required=True, help="作者原话")))
    cmd("check", cmd_check, "渲染并量文字和间距", ("svg", {}), ("out", dict(help="输出目录")), ("--min", dict(type=float, help="最小间距 mm，默认用这张图的")), ("--min-pt", dict(type=float, help="最小字号，默认用这张图的")), ("--dpi", dict(type=float, default=600)), ("--no-gap", dict(action="store_true", help="只量文字，不量间距")))
    cmd("sheet", cmd_sheet, "带编号的拼图", ("out", {}), ("items", dict(nargs="+", help="svg 或 png")))
    box = lambda s: [float(x) for x in s.split(",")] if s.count(",") == 3 else float("x")
    cmd("zoom", cmd_zoom, "放大几处看谁在前谁在后；不写 --at 就出带坐标格的整件图", ("svg", {}), ("out", dict(help="输出 png")), ("--at", dict(type=box, action="append", metavar="左,上,宽,高", help="左上角的位置和框的宽、高（不是右下角），单位照坐标格，可以写多次；左边是负数写成 --at=-1,2,3,4")))
    cmd("pptx", cmd_pptx, "转成一页 PPTX，图形和文字都能在 PowerPoint 里改", ("svg", {}), ("out", {}), ("--notes", dict(help="放进演讲者备注的文字文件")))
    fb = sub.add_parser("feedback", help="作者意见").add_subparsers(dest="what", required=True, metavar="add|set|list")
    cmd("add", cmd_feedback, "记一条作者原话", fig, ("--text", dict(required=True)), ("--comp", dict(help="组件 id")), ("--fx", num), ("--fy", num), ("--mm", dict(type=pair, help="X,Y")), ("--round", dict(type=int)), to=fb)
    cmd("set", cmd_feedback, "改一条意见的状态和回复", fig, ("n", dict(type=int)), ("--status", dict(required=True, choices=("open", "done", "wont"))), ("--reply", {}), to=fb)
    cmd("list", cmd_feedback, "列出意见", fig, to=fb)
    rf = sub.add_parser("ref", help="参考库").add_subparsers(dest="what", required=True, metavar="add|rate|list"); kinds = ("style", "structure", "data", "layout"); opt = lambda t: dict(default="", help=t)
    cmd("add", cmd_ref, "收一张参考", ("--title", dict(required=True)), ("--kind", dict(required=True, choices=kinds, help="风格、结构、数据、版式")), ("--by", dict(required=True, choices=("user", "search"), help="用户给的，还是自己找的")), ("--file", dict(help="PNG 或 JPG")), ("--url", opt("出处网址")), ("--cite", opt("作者、年份、图号")), ("--licence", opt("许可")), ("--take", opt("学什么")), ("--skip", opt("不学什么")), ("--figure", dict(action="append", help="只给哪张图用，可重复；不写就是全项目")), to=rf)
    cmd("rate", cmd_ref, "记下作者的取舍", ("id", {}), ("pick", dict(choices=("like", "part", "no"))), ("--words", dict(help="作者原话；不写就保留以前的话")), to=rf)
    cmd("list", cmd_ref, "列出参考", ("--figure", {}), ("--kind", dict(choices=kinds)), to=rf)
    ls = sub.add_parser("lesson", help="从意见里学到的").add_subparsers(dest="what", required=True, metavar="add|keep|drop|list")
    cmd("add", cmd_lesson, "记一条待作者定的经验", ("--text", dict(required=True)), ("--source", dict(required=True, help="来自哪条意见或哪张参考")), ("--scope", dict(default="project", help="project 或图号")), to=ls)
    cmd("keep", cmd_lesson, "作者同意采用", ("n", dict(type=int)), ("--words", dict(required=True, help="作者原话")), ("--text", dict(help="作者改过的写法")), to=ls)
    cmd("drop", cmd_lesson, "作者不要", ("n", dict(type=int)), ("--words", dict(required=True, help="作者原话")), to=ls)
    cmd("list", cmd_lesson, "列出经验", ("--figure", {}), ("--active", dict(action="store_true", help="只列作者同意的")), to=ls)
    cmd("confirm", cmd_confirm, "记下作者的确认", fig, ("kind", dict(choices=tuple(core.KINDS))), ("--words", dict(required=True, help="作者原话")), ("--files", dict(nargs="+", required=True)), ("--by", dict(choices=("author", "test"), default="author")))
    cmd("gate", cmd_gate, "能不能开始这一步", fig, ("step", dict(type=int)))
    cmd("round", cmd_round, "开新一轮：把整图和全部组件原样带过来", fig, ("--draft", dict(action="store_true", help="重新出构图：只带组件，不带整图")))
    cmd("place", cmd_place, "把改过的组件放回整图原来的位置", fig, ("ids", dict(nargs="*", help="组件 id，有几种画法就写 cloud=B；不写就是全部对不上的")), ("--in", dict(dest="into", help="本轮有几版构图时，放进哪一版")), ("--words", dict(help="作者在会话里选了或改选这种画法的原话，和 cloud=B 一起用")))
    cmd("deliver", cmd_deliver, "交付：核对组件和整图一致，出图，给出要告诉作者的内容", fig, ("--what", dict(required=True, help="这一轮改了什么")), ("--drop", dict(action="append", help='作者不要的组件：组件id="作者原话"，可重复')), ("--same", dict(help="图没有改动时写明原因")))
    cmd("reply", cmd_reply, "最后一条命令：给出最后一条回复要带的话和大图链接", fig)
    cmd("freeze", cmd_freeze, "定稿", fig)
    cmd("demo", cmd_demo, "复制一份示例图来练习")
    cmd("status", cmd_status, "到哪一步、缺什么", fig)
    return ap


def main():
    for s in (sys.stdout, sys.stderr): s.reconfigure(encoding="utf-8", errors="replace")
    argv = sys.argv[1:]; js = "--json" in argv; a = parser().parse_args([x for x in argv if x != "--json"])
    try: data, text, code = a.fn(a)
    except FigError as e: data, text, code = {"ok": False, "error": str(e)}, str(e), e.code
    except ImportError as e: text = f"缺 Python 包 {e.name}，先运行 pip install -r requirements.txt"; data, code = {"ok": False, "error": text}, 2
    if data is not None or text: print(json.dumps(data, ensure_ascii=False, indent=1) if js else text, file=sys.stderr if code > 1 and not js else sys.stdout)
    return code


if __name__ == "__main__": sys.exit(main())
