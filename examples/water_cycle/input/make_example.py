"""重新生成这张虚构示例图的全部文件：python examples/water_cycle/input/make_example.py
图、意见和确认都是编的，只用来看审阅页和目录长什么样。"""
import re, shutil, sys
from pathlib import Path
HERE = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(HERE.parents[1] / "tools")); sys.dont_write_bytecode = True
from figlib import core, deliver
from figlib.check import check


# ---------- 画图：每个组件一个带 id 的 <g> ----------
def cloud(x,y,k,flat=False):
    f='#c9d6e2' if flat else 'url(#gc)'
    c=[(-13,2,6.5),(-6,-3,8.5),(4,-5,10),(13,0,7.5)]
    s=''.join(f'<circle cx="{a}" cy="{b}" r="{r}"/>' for a,b,r in c)
    hi='' if flat else '<g fill="#fff" opacity=".55"><ellipse cx="-7" cy="-7" rx="4.6" ry="2.4"/><ellipse cx="4" cy="-10.6" rx="5.6" ry="2.6"/></g>'
    return f'<g transform="translate({x} {y}) scale({k})"><g fill="{f}">{s}<rect x="-19.5" y="0" width="40" height="8.5" rx="4.25"/></g>{hi}</g>'
def drop(x,y,k=1): return f'<path transform="translate({x} {y}) scale({k})" d="M0-2.2C1 -.6 1.5 .1 1.5 .9A1.5 1.5 0 0 1-1.5 .9C-1.5 .1-1-.6 0-2.2Z"/>'
def tree(x,y,k): return f'<g transform="translate({x} {y}) scale({k})"><rect x="-.5" y="-2" width="1" height="2.4" fill="#7a5a3c"/><path d="M0-10L3.2-1.6H-3.2Z" fill="#4f8a5b"/><path d="M0-10L3.2-1.6H.4Z" fill="#3c7049"/></g>'
def arrow(d,c,m): return f'<path d="{d}" fill="none" stroke="{c}" stroke-width="1.1" stroke-linecap="round" marker-end="url(#{m})"/>'
def t(x,y,s,a='middle',c='#1f2d33'): return f'<text class="label" x="{x}" y="{y}" text-anchor="{a}" fill="{c}">{s}</text>'
def fig(v,flat=False):
    new=v==2
    cx,cy,ck=(56,19.5,1.12) if new else (72,17,.78)
    rx,ry=(56,37) if new else (47,34)
    rain=''.join(drop(rx+dx,ry+dy,.95) for dx,dy in [(-14,0),(-5,2),(4,0),(13,2),(-9.5,8),(-.5,9),(8.5,8)])
    s0,s1=('#8fd0e6','#4fa3c7') if new else ('#2f6f96','#164a6c')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 180 104" font-family="Arial,sans-serif" font-size="3.6">
<defs><radialGradient id="gs" cx=".38" cy=".35" r=".75"><stop offset="0" stop-color="#ffe9a3"/><stop offset=".6" stop-color="#f8c24a"/><stop offset="1" stop-color="#e79a26"/></radialGradient>
<linearGradient id="gc" gradientUnits="userSpaceOnUse" x1="0" y1="-15" x2="0" y2="9"><stop offset="0" stop-color="#f7fafc"/><stop offset=".55" stop-color="#d5e0ea"/><stop offset="1" stop-color="#a3b7c8"/></linearGradient>
<linearGradient id="gw" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{s0}"/><stop offset="1" stop-color="{s1}"/></linearGradient>
<linearGradient id="gt" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="{'#a9deee' if new else '#4b8db3'}"/><stop offset="1" stop-color="{'#d3f0f6' if new else '#76aecb'}"/></linearGradient>
<linearGradient id="gl" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#b9d3a0"/><stop offset="1" stop-color="#93b97e"/></linearGradient>
<linearGradient id="gm" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#b8bfc6"/><stop offset="1" stop-color="#8f9aa0"/></linearGradient>
<linearGradient id="gd" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#858f98"/><stop offset="1" stop-color="#5f6c72"/></linearGradient>
<marker id="mo" viewBox="0 0 6 6" refX="3.4" refY="3" markerWidth="4.2" markerHeight="4.2" orient="auto"><path d="M0 0L6 3L0 6L1.4 3Z" fill="#d9722e"/></marker>
<marker id="mb" viewBox="0 0 6 6" refX="3.4" refY="3" markerWidth="4.2" markerHeight="4.2" orient="auto"><path d="M0 0L6 3L0 6L1.4 3Z" fill="#23627f"/></marker></defs>
<rect data-gap="bg" width="180" height="104" fill="#fff"/>
<g id="ground" data-gap="bg"><path d="M10 70H112V96H10Z" fill="#c79f72"/><path d="M10 70H112V74H10Z" fill="#8fae72"/><path d="M10 87Q36 84 60 87T112 87V96H10Z" fill="#a37c55"/><path d="M10 70L24 56H124L112 70Z" fill="url(#gl)"/>{tree(27,67,.85)}{tree(34,69,1)}{tree(97 if not new else 107,64 if not new else 61,.8)}{tree(104 if not new else 113,67 if not new else 59.5,.95 if not new else .7)}</g>
<g id="groundwater" data-gap="item"><path d="M10 79Q30 76.5 52 79T112 79V84.5Q90 87 66 84.5T10 84.5Z" fill="#7dbbd6" opacity=".92"/>{arrow('M34 81.7H58','#23627f','mb')}{t(66,82.9,'Groundwater','start','#143f54')}</g>
<g id="mountain" data-gap="item" data-gap-ok="river"><path d="M26 62L48 30L60 47L68 38L88 62Z" fill="url(#gm)"/><path d="M48 30L60 47L68 38L88 62H54Z" fill="url(#gd)" opacity=".62"/><path d="M48 30L41.8 39L45.4 37.8L48.2 41L51.4 38.4L54.4 39Z" fill="#eaf2f7"/><path d="M68 38L64.6 41.8L67.6 43.6L69.4 42.2L72 42.8Z" fill="#eaf2f7"/></g>
<g id="sea" data-gap="item" data-gap-ok="river groundwater"><path d="M112 70H160V96H112Z" fill="url(#gw)"/><path d="M112 70L124 56H172L160 70Z" fill="url(#gt)"/><path d="M160 70L172 56V82L160 96Z" fill="{'#3b8fb4' if new else '#0f3d5a'}"/><g fill="none" stroke="#fff" stroke-width=".6" opacity=".75" stroke-linecap="round"><path d="M127 61.500q2-1 4 0t4 0"/><path d="M145 65q2-1 4 0t4 0"/><path d="M150 59.500q2-1 4 0t4 0"/></g>{t(136,85,'Sea','middle','#0f3b50' if new else '#fff')}</g>
<g id="river" data-gap="item"><path d="M66 57C60 60 78 61 76 64.500S98 65 118 63L115 66.500C96 69 70 69 70 65S52 60 63 57Z" fill="#7cc3dc"/>{arrow('M84 66.200Q96 66.800 107 65.400','#23627f','mb')}{t(92 if not new else 97,61.5,'Runoff')}</g>
<g id="sun" data-gap="item"><circle cx="154" cy="17" r="12.500" fill="#fbd77a" opacity=".28"/><circle cx="154" cy="17" r="9" fill="url(#gs)"/></g>
<g id="rain" data-gap="item" data-gap-ok="mountain cloud" fill="#3f8fbd">{rain}</g><g id="rain_label" data-gap="item">{t(rx-21,ry+6,'Precipitation','end') if new else t(rx-21,ry+4,'Precipitation','end')}</g>
<g id="cloud" data-gap="item">{cloud(cx,cy,ck,flat)}{t(cx+27*ck,cy-3,'Condensation','start')}</g>
<g id="evaporation"><g id="evaporation_arrows" data-gap="link">{arrow('M130 53C126 46 134 42 129 34','#d9722e','mo')}{arrow('M139 53C135 46 143 42 138 34','#d9722e','mo')}{arrow('M148 53C144 46 152 42 147 34','#d9722e','mo')}</g><g id="evaporation_label" data-gap="item">{t(153,46,'Evaporation','start')}</g></g>
</svg>'''


# ---------- 组件：从图里取一个 <g>，去掉文字，单独成一份 SVG ----------
def component(svg, i, box):
    defs = re.search(r"<defs>.*?</defs>", svg, re.S)[0]; a = svg.index(f'<g id="{i}"'); depth, p = 0, a
    for m in re.finditer(r"<g\b|</g>", svg[a:]):
        depth += 1 if m[0] == "<g" else -1
        if not depth: p = a + m.end(); break
    g = re.sub(r"<text.*?</text>", "", svg[a:p]); g = re.sub(r"<g [^>]*></g>", "", g); x, y, w, h = box
    used = [m[0] for m in re.finditer(r"<(radialGradient|linearGradient|marker) id=\"(\w+)\".*?</\1>", defs, re.S) if f"#{m[2]})" in g]; defs = "<defs>" + "\n".join(used) + "</defs>" if used else ""
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x} {y} {w} {h}" width="{w}mm" height="{h}mm">\n{defs}\n{g}\n</svg>\n'


COMPS = {"cloud": ("云", "立体感够不够？两种画法选一个。", (32, 2, 48, 30)), "mountain": ("山", "明暗面和雪顶是否清楚？", (24, 28, 66, 36)),
         "sea": ("海", "新的蓝色合适吗？", (110, 54, 64, 44)), "sun": ("太阳", "光晕要不要保留？", (140, 3, 28, 28)),
         "evaporation": ("蒸发箭头", "粗细和弯曲程度可以吗？", (124, 29, 28, 26)), "groundwater": ("地下水", "能看出水在往海的方向流吗？", (8, 75, 106, 13))}
CARD = """# 水循环：太阳驱动水在海、空气和陆地之间来回走

- 这张图说明什么（一句话）：海水蒸发成云，降成雨，再经河流和地下回到海里。
- 读者第一眼该看到：**右边三条蒸发箭头**和左上的云。
- 成品尺寸：180 × 104 mm
- 正文依据（段落）：虚构示例，没有正文。

| 面板 | 画什么 | 标签（逐字） | 箭头或关系 | 依据 |
|---|---|---|---|---|
| A | 海和太阳 | Sea、Evaporation | 海面向上三条弯箭头 | 常识 |
| A | 云、雨、山 | Condensation、Precipitation | 雨从云底落到山上 | 常识 |
| A | 河流 | Runoff | 沿地面流向海 | 常识 |
| A | 地下水 | Groundwater | 在地下流向海 | 常识 |

## 科学上容易画错的地方
- 雨要从云底落下，不能悬空。
- 地下水的箭头指向海，不能指向山。

## 只能画成示意的内容
山、云和海的大小不成比例。

## 从图里移走的内容（哪些进图注）
- [x] 太阳是能量来源：进图注
- [ ] 植物蒸腾：不画

## 请作者定的问题
1. 太阳的光晕要不要保留？
"""
FEEDBACK = [(1, "cloud", .6, .1, "云太小，再大一点，盖住山顶。", "done", "放大到 1.4 倍，移到山的正上方。"), (1, "rain", .5, .06, "雨要从云底下落下来，现在是悬空的。", "done", "雨滴移到云的正下方。"),
            (1, "sea", .72, .62, "海的颜色太深，压过了别的部分。", "done", "换成浅一档的蓝，明暗关系不变。"), (1, "river", .8, -.12, "Runoff 和山、树挤在一起。", "done", "字右移，两棵树移到右后方。"),
            (2, "rain", .93, .42, "雨滴落在山前面，有几滴看不清。", "open", "准备给雨滴加细白边，下一版改。"), (1, "sun", .5, .5, "太阳再大一倍？", "wont", "再大会挤到 Evaporation，也会抢过蒸发箭头。请你定。")]


def said(kind, words, files): return {"kind": kind, "by": "author", "at": core.now(), "words": "（虚构示例）" + words, "files": {f: core.sha256(HERE / f) for f in files}}


def main():
    for n in ("r1", "r2", "science", "answers"): shutil.rmtree(HERE / n, ignore_errors=True)
    w = lambda p, s: core.write_atomic(HERE / p, s.encode("utf-8"))
    v2, flat = fig(2), fig(2, True); w("r1/draft/A/layout.svg", fig(1)); w("r1/layout/layout.svg", fig(1)); w("r2/layout/layout.svg", v2); w("content_card.md", CARD)
    for i, (name, ask, box) in COMPS.items():
        d = f"r2/components/{i}"; core.write_json(HERE / d / "notes.json", {"name": name, "ask": ask})
        if i != "cloud": w(f"{d}/component.svg", component(v2, i, box)); continue
        for k, s, n in (("A", v2, "柔和立体"), ("B", flat, "平涂")): w(f"{d}/{k}/component.svg", component(s, i, box)); core.write_json(HERE / d / k / "notes.json", {"name": n})
    new = {i: HERE / "r2/components" / i / ("A/component.svg" if i == "cloud" else "component.svg") for i in COMPS}; deliver.fill(HERE / "r2/layout/layout.svg", new, {})
    deliver.record(HERE, "云放大 1.4 倍并移到山的正上方，雨改成从云底落下，海换成浅一档的蓝", ["cloud", "sea"], figure_changed=True, same="")
    core.write_json(HERE / "state.json", {"figure": "water_cycle", "title": "水循环示例图", "width_mm": 180, "height_mm": 104, "min_mm": .8, "min_pt": 7, "confirmations": [
        said("content", "内容和构图可以，就按这个画。", ["content_card.md", "r1/draft/A/layout.svg"]), said("components", "组件都可以，云用 A。", ["r2/components/cloud/A/component.svg"] + [f"r2/components/{i}/component.svg" for i in COMPS if i != "cloud"])]})
    core.write_json(HERE / "feedback.json", [{"n": n, "round": r, "comp": c, "fx": x, "fy": y, "mm": None, "text": t, "status": s, "reply": a, "at": core.now()} for n, (r, c, x, y, t, s, a) in enumerate(FEEDBACK, 1)])
    core.write_json(HERE / "science/verdict.json", {"verdict": "GO", "claims": [], "must_draw": ["雨从云底落下", "地下水流向海"], "must_not": []})
    r = check(HERE / "r2/layout/layout.svg", HERE / "r2/layout/qa"); sha = core.sha256(HERE / "r2/layout/layout.svg"); print(r)
    core.write_json(HERE / "r2/check/figure/verdict.json", {"verdict": "pass", "svg_sha256": sha, "issues": []})
    core.write_json(HERE / "r2/check/science/verdict.json", {"verdict": "GO", "svg_sha256": sha, "science_sha256": core.sha256(HERE / "science/verdict.json"), "must_fix": []})
    print(core.status("water_cycle"))


if __name__ == "__main__": main()
