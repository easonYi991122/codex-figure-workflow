"""一页 PPTX：页面 = 图的毫米尺寸，放一张 SVG 图片，带 PNG 后备。只用 zipfile；不写作者等文档属性。"""
import io, re, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from .core import FigError, safe_out, svg_root, write_atomic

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


def write_pptx(svg, png, out):
    s = Path(svg).read_text(encoding="utf-8-sig"); at = svg_root(s) or (0, 0); tag = s[slice(*at)]; vb = re.search(r'\sviewBox\s*=\s*["\']([^"\']+)', tag)
    if not vb: raise FigError("SVG 根元素要有 viewBox（单位 mm）")
    w, h = (float(x) for x in vb[1].replace(",", " ").split()[2:4]); W, H = round(w * 36000), round(h * 36000)
    if not all(914400 <= x <= 51206400 for x in (W, H)): raise FigError(f"PowerPoint 页面边长只能是 25.4–1422 mm，这张是 {w:g} × {h:g} mm")
    root = re.sub(r'\s(width|height)\s*=\s*("[^"]*"|\'[^\']*\')', "", tag); s = s[:at[0]] + re.sub(r"^<[\w.:-]+", lambda m: f'{m[0]} width="{w:g}mm" height="{h:g}mm"', root) + s[at[1]:]
    try: ET.fromstring(s)
    except ET.ParseError as e: raise FigError(f"SVG 不是合法 XML，转不了 PPT：{e}")
    xf = f'<a:xfrm><a:off x="0" y="0"/><a:ext cx="{W}" cy="{H}"/></a:xfrm>'
    pic = ('<p:pic><p:nvPicPr><p:cNvPr id="2" name="Figure"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="rId2"><a:extLst>'
           '<a:ext uri="{96DAC541-7B7A-43D3-8B79-37D633B846F1}"><asvg:svgBlip xmlns:asvg="http://schemas.microsoft.com/office/drawing/2016/SVG/main" r:embed="rId3"/></a:ext>'
           f'</a:extLst></a:blip><a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr>{xf}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')
    ct = "application/vnd.openxmlformats-officedocument."; over = {"ppt/presentation.xml": "presentationml.presentation.main", "ppt/slideMasters/slideMaster1.xml": "presentationml.slideMaster",
         "ppt/slideLayouts/slideLayout1.xml": "presentationml.slideLayout", "ppt/slides/slide1.xml": "presentationml.slide", "ppt/theme/theme1.xml": "theme"}
    files = {
        "[Content_Types].xml": HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/><Default Extension="svg" ContentType="image/svg+xml"/>'
            + "".join(f'<Override PartName="/{k}" ContentType="{ct}{v}+xml"/>' for k, v in over.items()) + "</Types>",
        "_rels/.rels": rels(("officeDocument", "ppt/presentation.xml")),
        "ppt/presentation.xml": HEAD + f'<p:presentation {NS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst><p:sldSz cx="{W}" cy="{H}"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
        "ppt/_rels/presentation.xml.rels": rels(("slideMaster", "slideMasters/slideMaster1.xml"), ("slide", "slides/slide1.xml"), ("theme", "theme/theme1.xml")),
        "ppt/slideMasters/slideMaster1.xml": HEAD + f'<p:sldMaster {NS}><p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg><p:spTree>{TREE}</p:spTree></p:cSld><p:clrMap {CMAP}/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>',
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": rels(("slideLayout", "../slideLayouts/slideLayout1.xml"), ("theme", "../theme/theme1.xml")),
        "ppt/slideLayouts/slideLayout1.xml": HEAD + f'<p:sldLayout {NS} type="blank" preserve="1"><p:cSld name="Blank"><p:spTree>{TREE}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>',
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": rels(("slideMaster", "../slideMasters/slideMaster1.xml")),
        "ppt/slides/slide1.xml": HEAD + f'<p:sld {NS}><p:cSld><p:spTree>{TREE}{pic}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>',
        "ppt/slides/_rels/slide1.xml.rels": rels(("slideLayout", "../slideLayouts/slideLayout1.xml"), ("image", "../media/image1.png"), ("image", "../media/image2.svg")),
        "ppt/theme/theme1.xml": theme(), "ppt/media/image1.png": Path(png).read_bytes(), "ppt/media/image2.svg": s}
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items(): z.writestr(k, v)
    write_atomic(safe_out(out, svg, png, kinds=(".pptx",)), b.getvalue())
    return w, h
