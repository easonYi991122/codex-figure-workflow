"""一页 PPTX：页面 = 图的毫米尺寸，图形和文字都是 PowerPoint 原生的，能逐个改（转换在 shapes.py）。只用 zipfile；不写作者等文档属性。"""
import io, math, re, tempfile, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from html import escape
from .core import FigError, safe_out, write_atomic
from .shapes import Shapes

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS = f'xmlns:a="{A}" xmlns:r="{R}" xmlns:p="{P}"'
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
TREE = '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
CMAP = 'bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"'


def rels(*items):
    return HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(
        f'<Relationship Id="rId{i}" Type="{R}/{t}" Target="{target}"/>' for i, (t, target) in enumerate(items, 1)) + "</Relationships>"


def theme():
    col = dict(dk1="000000", lt1="FFFFFF", dk2="44546A", lt2="E7E6E6", accent1="4472C4", accent2="ED7D31", accent3="A5A5A5", accent4="FFC000", accent5="5B9BD5", accent6="70AD47", hlink="0563C1", folHlink="954F72")
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'; font = '<a:latin typeface="Arial"/><a:ea typeface=""/><a:cs typeface=""/>'
    return (HEAD + f'<a:theme xmlns:a="{A}" name="Figure"><a:themeElements><a:clrScheme name="Figure">' + "".join(f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>' for k, v in col.items())
            + f'</a:clrScheme><a:fontScheme name="Figure"><a:majorFont>{font}</a:majorFont><a:minorFont>{font}</a:minorFont></a:fontScheme><a:fmtScheme name="Figure"><a:fillStyleLst>{fill * 3}</a:fillStyleLst><a:lnStyleLst>'
            + "".join(f'<a:ln w="{w}">{fill}</a:ln>' for w in (6350, 12700, 19050)) + "</a:lnStyleLst><a:effectStyleLst>" + "<a:effectStyle><a:effectLst/></a:effectStyle>" * 3
            + f"</a:effectStyleLst><a:bgFillStyleLst>{fill * 3}</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>")


def add_notes(files, text, ct):
    """演讲者备注：要有备注页、备注母版和它的主题。"""
    box = lambda i, kind, xf, body="": f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="{kind}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="{kind}"{" idx=%s1%s" % (chr(34), chr(34)) if kind == "body" else ""}/></p:nvPr></p:nvSpPr><p:spPr>{xf}</p:spPr>{body}</p:sp>'
    at = lambda x, y, w, h: f'<a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
    text = re.sub(r"[^\t\n\r\x20-\uD7FF\uE000-\uFFFD\U00010000-\U0010FFFF]", "", text)  # 从 PDF 里复制来的控制字符，留着 PowerPoint 会打不开
    para = lambda t: f'<a:p><a:r><a:rPr lang="zh-CN" altLang="en-US"/><a:t>{escape(t, False)}</a:t></a:r></a:p>' if t.strip() else "<a:p/>"; page = lambda a, b: f"<p:cSld><p:spTree>{TREE}{a}{b}</p:spTree></p:cSld>"; txt = lambda x: f"<p:txBody><a:bodyPr/><a:lstStyle/>{x}</p:txBody>"
    files["ppt/notesMasters/notesMaster1.xml"] = HEAD + f'<p:notesMaster {NS}>{page(box(2, "sldImg", at(685800, 1143000, 5486400, 3086100)), box(3, "body", at(685800, 4400550, 5486400, 3600450), txt("<a:p/>")))}<p:clrMap {CMAP}/></p:notesMaster>'
    files["ppt/notesSlides/notesSlide1.xml"] = HEAD + f'<p:notes {NS}>{page(box(2, "sldImg", ""), box(3, "body", "", txt("".join(map(para, text.strip().splitlines())))))}<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>'
    files["ppt/theme/theme2.xml"] = theme(); files["ppt/notesMasters/_rels/notesMaster1.xml.rels"] = rels(("theme", "../theme/theme2.xml")); files["ppt/notesSlides/_rels/notesSlide1.xml.rels"] = rels(("notesMaster", "../notesMasters/notesMaster1.xml"), ("slide", "../slides/slide1.xml"))
    link = lambda f, i, kind, to: files.__setitem__(f, files[f].replace("</Relationships>", f'<Relationship Id="{i}" Type="{R}/{kind}" Target="{to}"/></Relationships>'))
    link("ppt/_rels/presentation.xml.rels", "rId9", "notesMaster", "notesMasters/notesMaster1.xml"); link("ppt/slides/_rels/slide1.xml.rels", "rId9", "notesSlide", "../notesSlides/notesSlide1.xml")
    files["ppt/presentation.xml"] = files["ppt/presentation.xml"].replace("</p:sldMasterIdLst>", '</p:sldMasterIdLst><p:notesMasterIdLst><p:notesMasterId r:id="rId9"/></p:notesMasterIdLst>')
    files["[Content_Types].xml"] = files["[Content_Types].xml"].replace("</Types>", "".join(f'<Override PartName="/ppt/{k}" ContentType="{ct}{v}+xml"/>' for k, v in (("notesMasters/notesMaster1.xml", "presentationml.notesMaster"), ("notesSlides/notesSlide1.xml", "presentationml.notesSlide"), ("theme/theme2.xml", "theme"))) + "</Types>")


def shoot(svg, most=8e7):
    """单独画一个元素，背景透明。"""
    from .render import render
    w, h = (float(x) for x in ET.fromstring(svg).get("viewBox").replace(",", " ").split()[2:4]); dpi = min(600, int(math.sqrt(most / w / h) * 25.4) - 1)
    with tempfile.TemporaryDirectory() as t: render({"svg": svg, "dpi": dpi, "ppmm": 1, "gap": False, "clear": True}, t); return (Path(t) / "render.png").read_bytes()


def told(r):
    """给作者的话：多少能改，哪些只能是图片。"""
    a = f"{r['shapes']} 个图形和 {r['texts']} 处文字都是 PowerPoint 原生的，可以逐个改；组件是同名的组合。"
    if r["pictures"]: a += "\n只能放成图片、不能改的：" + "；".join(f"{p['id']}（{p['why']}）" for p in r["pictures"])
    if r["missing"]: a += "\n没能放进 PPT 的（单独画出来是空白，请对照原图看看是不是少了东西）：" + "；".join(f"{p['id']}（{p['why']}）" for p in r["missing"])
    return a + "".join("\n和原图略有不同：" + x for x in r["rough"])


def write_pptx(svg, out, notes=None):
    """返回 {size_mm, shapes, texts, pictures: 只能放成图片的, missing: 没能放进去的, rough: 画得不完全一样的}。notes：演讲者备注的文字。"""
    try: root = ET.fromstring(Path(svg).read_text(encoding="utf-8-sig"))
    except ET.ParseError as x: raise FigError(f"SVG 不是合法 XML，转不了 PPT：{x}")
    try: w, h = (float(x) for x in root.get("viewBox").replace(",", " ").split()[2:4])
    except (AttributeError, ValueError): raise FigError("SVG 根元素要有 viewBox（单位 mm）")
    W, H = round(w * 36000), round(h * 36000)
    if not all(914400 <= x <= 51206400 for x in (W, H)): raise FigError(f"PowerPoint 页面边长只能是 25.4–1422 mm，这张是 {w:g} × {h:g} mm")
    q = Shapes(root, shoot); media = [(f"img{i}", f"media/image{i}.{x}", b) for i, (b, x) in enumerate(q.media, 1)]
    ct = "application/vnd.openxmlformats-officedocument."; over = {"ppt/presentation.xml": "presentationml.presentation.main", "ppt/slideMasters/slideMaster1.xml": "presentationml.slideMaster",
         "ppt/slideLayouts/slideLayout1.xml": "presentationml.slideLayout", "ppt/slides/slide1.xml": "presentationml.slide", "ppt/theme/theme1.xml": "theme"}
    files = {
        "[Content_Types].xml": HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/><Default Extension="jpeg" ContentType="image/jpeg"/>'
            + "".join(f'<Override PartName="/{k}" ContentType="{ct}{v}+xml"/>' for k, v in over.items()) + "</Types>",
        "_rels/.rels": rels(("officeDocument", "ppt/presentation.xml")),
        "ppt/presentation.xml": HEAD + f'<p:presentation {NS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst><p:sldSz cx="{W}" cy="{H}"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
        "ppt/_rels/presentation.xml.rels": rels(("slideMaster", "slideMasters/slideMaster1.xml"), ("slide", "slides/slide1.xml"), ("theme", "theme/theme1.xml")),
        "ppt/slideMasters/slideMaster1.xml": HEAD + f'<p:sldMaster {NS}><p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg><p:spTree>{TREE}</p:spTree></p:cSld><p:clrMap {CMAP}/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>',
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": rels(("slideLayout", "../slideLayouts/slideLayout1.xml"), ("theme", "../theme/theme1.xml")),
        "ppt/slideLayouts/slideLayout1.xml": HEAD + f'<p:sldLayout {NS} type="blank" preserve="1"><p:cSld name="Blank"><p:spTree>{TREE}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>',
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": rels(("slideMaster", "../slideMasters/slideMaster1.xml")),
        "ppt/slides/slide1.xml": HEAD + f'<p:sld {NS}><p:cSld><p:spTree>{TREE}{q.xml}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>',
        "ppt/slides/_rels/slide1.xml.rels": rels(("slideLayout", "../slideLayouts/slideLayout1.xml")).replace("</Relationships>", "".join(f'<Relationship Id="{i}" Type="{R}/image" Target="../{t}"/>' for i, t, _ in media) + "</Relationships>"),
        "ppt/theme/theme1.xml": theme(), **{f"ppt/{t}": b for _, t, b in media}}
    if notes: add_notes(files, notes, ct)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items(): z.writestr(k, v)
    write_atomic(safe_out(out, svg, kinds=(".pptx",)), b.getvalue())
    return {"size_mm": [w, h], "shapes": q.count, "texts": q.texts, "pictures": q.pictures, "missing": q.missing, "rough": sorted(q.rough)}
