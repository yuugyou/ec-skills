"""Build a two-page, selectable A4 guide from the companion Chinese Markdown."""

import argparse
import html
from pathlib import Path
import re

import fitz
from weasyprint import HTML

ROOT = Path(__file__).resolve().parents[1]
ESC = html.escape

CSS = """
@page{size:A4;margin:0}
*{box-sizing:border-box}
body{margin:0;color:#162f40;font-family:Arial,'Noto Sans CJK SC','PingFang SC',sans-serif;
 font-size:11pt;line-height:1.63;-webkit-print-color-adjust:exact}
article{position:relative;width:210mm;height:297mm;padding:15mm 16mm 14mm;break-after:page}
article:last-child{break-after:auto}
header,footer{display:flex;align-items:center;justify-content:space-between}
header{border-bottom:1.2pt solid #174c55;padding-bottom:10pt}
.brand{white-space:nowrap;min-width:193pt;display:flex;align-items:center;gap:9pt;letter-spacing:1.2pt;font:bold 11pt Arial;color:#006c65}
.meta{font-size:9.5pt;color:#425d6a}
h1{margin:20pt 0 7pt;font-size:25pt;line-height:1.32;letter-spacing:.1pt}
h2{margin:15pt 0 6pt;font-size:14pt;line-height:1.45}
p{margin:0 0 7pt}
.lead{color:#334e5d;font-size:11.6pt;line-height:1.62}
.step{position:relative;padding-left:32pt}
.num{position:absolute;top:1pt;left:0;color:#00756a;font:bold 15pt/1.25 Arial}
.step p:last-child{margin-bottom:0}
pre{font:10.45pt/1.88 Arial,'Noto Sans CJK SC','PingFang SC',sans-serif;
 background:#e9f6f2;border-left:3pt solid #008072;color:#103f3d;
 margin:10pt 0;padding:10pt 12pt;white-space:pre-wrap}
.step:nth-of-type(2) p:last-child{font-size:10pt;color:#425d6a}
footer{position:absolute;left:16mm;right:16mm;bottom:12mm;border-top:.6pt solid #b1c6c8;
 padding-top:8pt;gap:17pt;color:#48626e;font-size:8.6pt;line-height:1.6}
footer b{white-space:nowrap;color:#006c65;font: bold 10pt Arial}
.flow{margin:13pt 0 11pt;text-align:center}
.inputs,.outcomes{display:grid;gap:12pt}
.inputs{grid-template-columns:1fr 1fr}
.outcomes{grid-template-columns:repeat(3,1fr)}
.node{border: .85pt solid #a5c4c3;border-radius:5pt;padding:7pt 7pt 8pt;line-height:1.55}
.node strong,.node span{display:block}
.node strong{font-size:11pt}
.node span{font-size:9.7pt}
.path{color:#01635b;font-weight:600;margin-top:2pt}
.hub{width:61%;margin:auto;background:#173e50;color:white;border:0}
.hub strong{font-size:12pt}
.node.ok{background:#ecf7f3;border-color:#9dcbbd}
.node.ask{background:#fff6e7;border-color:#deb777}
.node.skip{background:#f2f5f7;border-color:#becbd0}
.outcomes .node span:last-child{margin-top:3pt;font-size:9.7pt;line-height:1.52}
.outcomes .node span:first-of-type{font-weight:600}
.wire{display:block;width:100%;height:22pt}
article:last-child h2{margin-top:12pt} article:last-child h1{margin-top:15pt} .note{font-size:10.25pt;color:#304f5b;line-height:1.57}
table{width:100%;border-collapse:collapse;margin:6pt 0 11pt;font-size:10.45pt}
td,th{border-bottom:.55pt solid #cbd7d9;text-align:left;padding:3.7pt 9pt}
th{color:#035f59;background:#edf5f4;font-size:10pt}
td:first-child{width:34%;color:#48606d}
td:last-child{font-weight:500}
"""
ICON = """<svg width="24" height="27" viewBox="0 0 24 27" fill="none" stroke="#00776c"
stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round">
<path d="M3 2H21V24L18 22L15 24L12 22L9 24L6 22L3 24Z"/>
<path d="M7 7H17M7 11H13M7 16L10 19L16 13"/></svg>"""


def rows(block):
    return [
        [ESC(v.strip()) for v in line.strip("|").split("|")]
        for line in block.splitlines()
        if not line.startswith("|---")
    ]


def flow(inputs, title, sub, outcomes):
    upper = "".join(
        f'<div class="node"><strong>{a}</strong><span>{b}</span><span class="path">{c}</span></div>'
        for a, b, c in rows(inputs)[1:]
    )
    lower = "".join(
        f'<div class="node {cls}"><strong>{a}</strong><span>{b}</span><span>{c}</span></div>'
        for cls, (a, b, c) in zip(("ok", "ask", "skip"), rows(outcomes)[1:], strict=True)
    )

    def wire(d, ends):
        arrows = "".join(f"M{x - 4} 21L{x} 27L{x + 4} 21Z" for x in ends)
        return (
            f'<svg class="wire" viewBox="0 0 500 28" preserveAspectRatio="none">'
            f'<path d="{d}" fill="none" stroke="#48797b" stroke-width="1.35"/>'
            f'<path d="{arrows}" fill="#48797b"/></svg>'
        )

    return (
        f'<div class="flow"><div class="inputs">{upper}</div>'
        + wire("M122 0V11H378V0 M250 11V24", [250])
        + f'<div class="node hub"><strong>{ESC(title)}</strong><span>{ESC(sub)}</span></div>'
        + wire("M250 0V24 M79 24V11H421V24", [79, 250, 421])
        + f'<div class="outcomes">{lower}</div></div>'
    )


def paragraph(s):
    return "<p>" + ESC(s) + "</p>"


def page(blocks, n, version):
    title, lead, *body, foot = blocks
    head = (
        f'<article><header><div class="brand">{ICON}RECEIPT AGENT</div>'
        f'<span class="meta">Mac 使用指南　 /　v{ESC(version)}</span></header>'
        f'<main><h1>{ESC(title[2:])}</h1><p class="lead">{ESC(lead)}</p>'
    )
    if n == 1:
        text = ""
        step = 0
        for b in body:
            if b.startswith("## "):
                if step:
                    text += "</section>"
                step += 1
                text += (
                    f'<section class="step"><span class="num">{step:02}</span><h2>{ESC(b[3:])}</h2>'
                )
            elif b.startswith("```text"):
                text += "<pre>" + ESC("\n".join(b.splitlines()[1:-1])) + "</pre>"
            else:
                text += paragraph(b)
        text += "</section>"
    else:
        heading, inputs, action, detail, outputs, note, commands, table, tip = body
        text = f"<h2>{ESC(heading[3:])}</h2>" + flow(inputs, action, detail, outputs)
        text += f'<p class="note">{ESC(note)}</p><h2>{ESC(commands[3:])}</h2><table>'
        for i, fields in enumerate(rows(table)):
            tag = "th" if not i else "td"
            text += "<tr>" + "".join(f"<{tag}>{v}</{tag}>" for v in fields) + "</tr>"
        text += f'</table><p class="note">{ESC(tip)}</p>'
    return (
        head + text + f"</main><footer><span>{ESC(foot)}</span><b>0{n} / 02</b></footer></article>"
    )


def build(output):
    source = (ROOT / "docs/receipt-agent/Quick-Start.md").read_text(encoding="utf-8")
    version = (ROOT / "skills/receipt-agent/VERSION").read_text().strip()
    if "https://github.com/yuugyou/ec-skills" not in source:
        raise ValueError("Missing HTTPS install URL in Quick-Start.md")
    pages = source.strip().split("\n\n---\n\n")
    doc = (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Receipt Agent · Mac 使用指南</title><style>'
        + CSS
        + "</style><body>"
    )
    doc += (
        "".join(page(p.split("\n\n"), i, version) for i, p in enumerate(pages, 1))
        + "</body></html>"
    )
    output.mkdir(parents=True, exist_ok=True)
    dest = output / "Quick-Start.pdf"
    HTML(string=doc).write_pdf(dest, pdf_tags=True)
    with fitz.open(dest) as pdf:
        if len(pdf) != 2 or any(
            abs(p.rect.width - 595) > 2 or abs(p.rect.height - 842) > 2 for p in pdf
        ):
            raise ValueError("Expected two A4 pages with clear footers")
        for sheet in pdf:
            blocks = sheet.get_text("blocks")
            if any(b[0] < 35 or b[2] > 562 or b[1] < 25 or b[3] > 820 for b in blocks if b[6] == 0):
                raise ValueError("Check margins and layout")
        s = "".join(p.get_text() for p in pdf).replace(" ", "").replace("\n", "")
        for t in [
            "https://github.com/yuugyou/ec-skills",
            "skills/receipt-agent",
            "scripts/bootstrap.py",
            "$receipt-agent",
            "差旅交通",
            "待确认",
        ]:
            if t not in s:
                raise ValueError("Missing selectable text: " + t)
    print(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
