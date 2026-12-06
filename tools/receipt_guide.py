"""Render the two-page Chinese guide. Share the copyable prompt with the web guide."""
import argparse
from html import escape
from pathlib import Path
import re

import fitz
from weasyprint import HTML

ROOT = Path(__file__).resolve().parents[1]
URL = "https://github.com/yuugyou/ec-skills"
CSS = """
@page{size:A4;margin:0}
*{box-sizing:border-box}
body{margin:0;color:#173549;font:11pt/1.52 Arial,'Noto Sans CJK SC','PingFang SC',sans-serif}
article{position:relative;width:210mm;height:297mm;padding:36pt 40pt;break-after:page}
article:last-child{break-after:auto}
header,footer,.row,.heading,.brand{display:flex;align-items:center}
header,footer{justify-content:space-between}
header{border-bottom:1.4pt solid #14485a;padding-bottom:11pt}
.brand{min-width:185pt;white-space:nowrap;color:#00746c;font:bold 11pt Arial;letter-spacing:1.25pt;gap:8pt}
.meta,footer{color:#466270;font-size:9.3pt}
footer{position:absolute;bottom:27pt;left:40pt;right:40pt;border-top:.7pt solid #bbcece;padding-top:9pt}
footer strong{color:#00746c;font:bold 10pt Arial}
h1{font-size:24pt;line-height:1.32;margin:17pt 0 4pt;letter-spacing:.25pt}
.lead{color:#3c5a69;font-size:11.4pt;margin-bottom:19pt}
h2{font-size:13.4pt;margin:0;line-height:1.45}
.heading{gap:8pt;margin-bottom:9pt}
.icon{display:block;flex:none}
small,.note{display:block;color:#466270;font-size:9.7pt;line-height:1.55}
.note{margin-top:6pt}
.step{position:relative;margin-left:13pt;padding:0 0 17pt 25pt;border-left:1.1pt solid #b0cccb}
.step:last-child{border-color:transparent;padding-bottom:0}
.num{position:absolute;left:-13.5pt;top:-1.5pt;width:26pt;height:26pt;border-radius:50%;background:#086c67;color:white;text-align:center;font:bold 12pt/26pt Arial}
.step h2{margin-bottom:9pt}
.tip{font-weight:normal;font-size:10pt;color:#476675;margin-left:8pt}
.row{align-items:stretch;gap:10pt}
.row.steps{gap:0}
.box{flex:1;min-width:0;display:flex;justify-content:center;align-items:center;flex-direction:column;border:.85pt solid #b4c9cc;border-radius:6pt;text-align:center;padding:8pt 7pt;line-height:1.5}
.box b{font-size:11.45pt}
.box small{margin-top:2pt}
.box em{color:#006963;font-size:10.4pt;font-weight:bold;font-style:normal;margin-top:3pt}
.light{background:#eef7f5;border-color:#acd2c7}
.warm{background:#fff6e8;border-color:#e2bf82}
.gray{background:#f4f6f8;border-color:#c5d0d6}
.dark{background:#163e52;border-color:#163e52;color:white}
.dark small{color:#eff9fc}
.right{align-self:center;flex:none}
.wire{width:100%;display:block}
pre{font:10.5pt/1.85 Arial,'Noto Sans CJK SC','PingFang SC',sans-serif;color:#143e40;white-space:pre-wrap;background:#e9f6f2;border-left:3pt solid #00766d;padding:9pt 11pt;margin:0}
a{color:#006963;text-decoration:underline}
.init{display:flex;align-items:center;background:#163e52;color:white;border-radius:5pt;padding:8pt 12pt;justify-content:space-between;font-size:10.6pt}
.init b{font-size:12pt}
.banner{margin-top:10pt;padding:7pt 10pt;background:#f0f5f7;color:#294d60;font-size:10.3pt}
.p2 .lead{margin-bottom:10pt}
.p2 .heading{margin:10pt 0 7pt}
.p2 .box{padding:7pt 6pt}
.center{text-align:center}
.result{gap:9pt}
.cmd{font-weight:bold;color:#fff;font-size:15pt}
.shortcuts{display:grid;grid-template-columns:1fr 1fr;column-gap:16pt;row-gap:4pt;font-size:10.4pt}
.shortcuts div{border-bottom:.6pt solid #d3dfe0;padding:4pt 0}
.shortcuts span{display:inline-block;width:63pt;color:#486675}
.pair{margin-top:8pt;font-size:9.7pt;color:#435e6e}
"""

ICONS = {
    "ticket": "M4 2H20V22L16 19L12 22L8 19L4 22Z M8 7H16 M8 11H16 M8 15H12",
    "phone": "M7 2H17Q19 2 19 4V20Q19 22 17 22H7Q5 22 5 20V4Q5 2 7 2Z M10 5H14 M11 19H13",
    "mac": "M4 4H20V16H4Z M2 19H22 M10 16V17H14V16",
    "chat": "M3 3H21V17H11L5 21V17H3Z M7 8H17 M7 12H14",
}


def icon(name, size=19):
    return (f'<svg class="icon" width="{size}pt" height="{size}pt" viewBox="0 0 24 24">'
            f'<path d="{ICONS[name]}" fill="none" stroke="#00746c" stroke-width="1.8" '
            'stroke-linecap="round" stroke-linejoin="round"/></svg>')


RIGHT = ('<svg class="right" width="28pt" height="16pt" viewBox="0 0 28 16">'
         '<path d="M5 8H22M17 3L22 8L17 13" stroke="#427478" stroke-width="1.6" fill="none"/></svg>')


def wire(shape):
    # Connect the centre of each column, including its share of the spacing.
    line, ends = {
        "first": ("M258 0V8H76V18", [76]),
        "merge": ("M126 0V9H390V0 M258 9V18", [258]),
        "three": ("M258 0V18 M83 18V9H433V18", [83, 258, 433]),
        "ready": ("M395 0V9H126V18 M390 9V18", [126,390]),
    }[shape]
    tips = "".join(f"M{x-4} 15L{x} 21L{x+4} 15Z" for x in ends)
    return (f'<svg class="wire" height="22pt" viewBox="0 0 516 22" preserveAspectRatio="none">'
            f'<path d="{line}" fill="none" stroke="#427478" stroke-width="1.25"/>'
            f'<path d="{tips}" fill="#427478"/></svg>')


def box(title, sub="", path="", style=""):
    return (f'<div class="box {style}"><b>{title}</b>'
            + (f'<small>{sub}</small>' if sub else "")
            + (f'<em>{path}</em>' if path else "") + "</div>")


def row(*items, arrows=False):
    return ('<div class="row steps">' if arrows else '<div class="row">') + (
        RIGHT if arrows else "").join(items) + "</div>"


def step(n, title, body):
    return f'<section class="step"><span class="num">{n}</span><h2>{title}</h2>{body}</section>'


def heading(symbol, title):
    return f'<div class="heading">{icon(symbol)}<h2>{title}</h2></div>'


def page(n, version, title, lead, content, foot):
    return f"""<article class="p{n}">
    <header><div class="brand">{icon('ticket',21)}RECEIPT AGENT</div>
    <span class="meta">Mac 与 iPhone 使用指南　 /　v{escape(version)}</span></header>
    <main><h1>{title}</h1><div class="lead">{lead}</div>{content}</main>
    <footer><span>{foot}</span><strong>0{n} / 02</strong></footer></article>"""


def setup(version, prompt):
    copy = escape(prompt).replace(URL, f'<a href="{URL}">{URL}</a>')
    content = step(1, '在 ChatGPT 新建项目<span class="tip">可选。建议每月开一个对话，方便回查</span>',
        row(box("打开侧栏", "选择「项目」旁的 ＋"), box("新建项目", "命名为「收据记账」"),
            box("在项目内新建对话", "例如「2026 年 12 月」"), arrows=True))
    content += step(2, "在 Mac 上准备 Google Drive",
        row(box("登录桌面版 Drive", "打开同步目录"), box("新建「记账测试」", "放入自己的 .xlsx 副本"),
            box("等同步完成", "保存并关闭 Excel"), arrows=True)
        + '<div class="note">只向「差旅交通」和「接待费（含自食玩）」追加记录。请保留原有表头和月份分区。</div>')
    content += step(3, '安装记账助手<span class="tip">复制下方整段，发到 Mac 本地 Codex</span>',
        f'<pre>{copy}</pre><div class="note">安装时请联网，按提示授权。若仓库已转为私有，可向提供者索取 ZIP 安装包。</div>')
    content += step(4, "在本地 Codex 打开「记账测试」，试记一张收据",
        '<div class="init"><b>$receipt-agent 初始化</b><span>核对台账路径和表名，确认后自动建收据目录</span></div>'
        + wire("first") + row(box("放入一张纸票照片", "存放位置见第 2 页"),
            box("说「只预览」", "核对日期、金额和分类"), box("说「记账」", "打开副本检查新增行",style="light"),arrows=True)
        + '<div class="banner"><b>切换到正式台账</b>　说「更换台账」，选择正式文件夹和 Excel。试记结果只保存在副本中，需要正式入账的票据请再放入正式目录的「未录入」。</div>')
    return page(1, version, "第一次使用，先在 Mac 上设置",
        "ChatGPT 项目用来整理对话。安装和记账请进入能访问 Mac 文件的本地 Codex。",
        content, "请勿把台账或票据上传到 GitHub。识别时 AI 会读取票据内容。")


def daily(version):
    content = heading("phone","用 iPhone 打开 Google Drive，进入记账文件夹")
    content += row(box("纸质收据", "点「＋」扫描，或上传照片", "領収書 / 未录入 / 纸质"),
                   box("电子收据", "将商家或邮件提供的 PDF 存入 Drive", "領収書 / 未录入 / 电子"))
    content += '<div class="note">支持 HEIC、JPG、PNG 和多页 PDF。多张同拍请平铺，露出日期和金额。纸票扫描成 PDF 仍放「纸质」。</div>'
    content += heading("mac","上传后，看 Mac 的状态")
    content += row(box("关机或休眠　先存票", "可继续上传，Excel 暂不更新。<br>方便时开机或唤醒 Mac。",style="warm"),
                   box("开机、联网且未休眠　可以记账", "等 Drive 同步完成，保存并关闭 Excel。<br>如需远程记账，保持桌面端运行。",style="light"),arrows=True)
    content += wire("ready")
    content += row(box("在 Mac 上操作", "打开本地 Codex，进入记账文件夹"),
                   box("用已配对的 iPhone 远程操作", "在 ChatGPT 的 Codex 或 Remote 中选这台 Mac"))
    content += wire("merge")
    content += box('<span class="cmd">$receipt-agent 记账</span>',"任选一端发送。助手会逐笔识别、分类和查重。",style="dark")
    content += wire("three")
    content += row(box("已录入", "备份、写入并核对 Excel<br>原件按月归档",style="light"),
                   box("待确认", "助手在对话里提问<br>按编号补充，继续记账",style="warm"),
                   box("重复", "跳过已入账的记录<br>整份都重复才移入此处",style="gray"))
    content += '<div class="note">一图多票时，只要还有疑问，原件就留在「待确认」。完成后核对笔数、金额和 Drive 同步状态。</div>'
    content += heading("chat","在 Codex 里可以直接这样说")
    content += '<div class="shortcuts">' + ''.join(f'<div><span>{k}</span>{v}</div>' for k,v in [
        ("只看结果","先预览，不要写入。"),("补充信息","第 2 笔是接待费，金额 800 日元。"),
        ("接着处理","继续待确认。"),("查询帮助","怎么用？这个版本支持哪些票据？")]) + '</div>'
    content += ('<div class="pair"><b>首次配对</b>　Mac 上打开 ChatGPT「设置 → 连接 → 控制此 Mac」，用 iPhone 扫码。'
                '<a href="https://learn.chatgpt.com/docs/remote-connections">查看说明</a></div>')
    return page(2, version,"Mac 关机也能收票，开机后再记账",
        "上传只会保存票据。发出「记账」指令后，助手才会更新 Excel。",
        content,"一次只在一台 Mac 上记账。需要找回旧台账时，打开记账文件夹中的 backups。")


def build(output):
    src = (ROOT / "docs/receipt-agent/Quick-Start.md").read_text(encoding="utf-8")
    prompt, = re.findall(r"```text\n(.*?)\n```", src, re.S)
    version = (ROOT / "skills/receipt-agent/VERSION").read_text().strip()
    doc = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
           '<title>Receipt Agent · 首次设置与日常记账</title><style>' + CSS + '</style><body>'
           + setup(version,prompt) + daily(version) + '</body></html>')
    output.mkdir(parents=True, exist_ok=True)
    dest = output / "Quick-Start.pdf"
    HTML(string=doc).write_pdf(dest, pdf_tags=True)
    with fitz.open(dest) as pdf:
        if len(pdf) != 2:
            raise ValueError("Expected two pages")
        for page_obj in pdf:
            if abs(page_obj.rect.width-595)>2 or abs(page_obj.rect.height-842)>2:
                raise ValueError("Expected A4")
            for b in page_obj.get_text("blocks"):
                if b[6] == 0 and (b[0]<30 or b[2]>565 or b[1]<24 or b[3]>825):
                    raise ValueError(f"Check margins: {b[:5]}")
            lines = [line for block in page_obj.get_text("dict")["blocks"]
                     for line in block.get("lines", [])]
            footer_top = min(line["bbox"][1] for line in lines
                             if "".join(x["text"] for x in line["spans"]).endswith("/ 02"))
            if any(footer_top - 20 < line["bbox"][3] and line["bbox"][1] < footer_top - 4
                   for line in lines):
                raise ValueError("Body text is too close to footer")
        text = re.sub(r"\s+", "", "".join(p.get_text() for p in pdf))
        for term in [*prompt.splitlines(), "收据记账", "$receipt-agent初始化", "关机或休眠",
                     "$receipt-agent记账", "待确认", "差旅交通", "接待费（含自食玩）"]:
            if re.sub(r"\s+", "", term) not in text:
                raise ValueError("Missing selectable text: " + term)
    print(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
