"""Render the one-page Mac guide. Build dependencies: reportlab and pymupdf."""

from __future__ import annotations

import argparse
import io
import re
from pathlib import Path

import fitz
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

REPO = Path(__file__).resolve().parents[1]
INK, MUTED, TEAL = "#192E43", "#41576C", "#026E69"
FONT = "GuideCJK"


def lines(text, width, size):
    # Keep commands and filenames unbroken for copying into chat.
    row = ""
    for word in re.findall(r"[A-Za-z0-9_.$/+-]+|.", text):
        if (
            pdfmetrics.stringWidth(row + word, FONT, size) > width
            and word not in "。，、」）？！："
        ):
            yield row.rstrip()
            row = ""
        row += word if row else word.lstrip()
    if row:
        yield row.rstrip()


def build(output: Path):
    source = (REPO / "docs/receipt-agent/Quick-Start.md").read_text(encoding="utf-8")
    version = (REPO / "skills/receipt-agent/VERSION").read_text().strip()
    if f"receipt-agent-v{version}.zip" not in source:
        raise ValueError("Update the installer filename in Quick-Start.md")
    output.mkdir(parents=True, exist_ok=True)
    dest = output / "Quick-Start.pdf"
    pdfmetrics.registerFont(TTFont(FONT, io.BytesIO(fitz.Font("china-s").buffer)))
    width, height = A4
    c = Canvas(str(dest), pagesize=A4, invariant=True, pageCompression=1)
    c.setAuthor("Receipt Agent")
    c.setTitle(f"Receipt Agent {version} | Mac 使用指南")
    left, body, right = 43, 78, width - 43

    def label(x, y, text, size, color=INK, font=FONT, bold=False):
        obj = c.beginText(x, height - y)
        obj.setFont(font, size)
        obj.setFillColor(HexColor(color))
        if bold:
            c.setStrokeColor(HexColor(color))
            c.setLineWidth(0.38)
            obj.setTextRenderMode(2)
        obj.textOut(text)
        obj.setTextRenderMode(0)
        c.drawText(obj)

    def rule(y):
        c.setStrokeColor(HexColor("#CAD9DB"))
        c.setLineWidth(0.6)
        c.line(left, height - y, right, height - y)

    def para(x, y, text, size=11.2, leading=18.5, color=INK, end=right):
        for line in lines(text, end - x, size):
            label(x, y, line, size, color)
            y += leading
        return y

    label(left, 44, "RECEIPT AGENT", 11, TEAL, "Helvetica-Bold")
    tag = f"MAC    /    v{version}"
    label(right - pdfmetrics.stringWidth(tag, "Helvetica", 10), 44, tag, 10, MUTED, "Helvetica")
    rule(57)
    groups = source.strip().split("\n\n")
    label(left, 97, groups[0][2:], 25, bold=True)
    y = para(left, 122, groups[1], 11, color=MUTED) + 7
    step = 0
    for block in groups[2:-1]:
        if block.startswith("## "):
            step += 1
            y += 20
            label(left, y, f"{step:02}", 13, TEAL, "Helvetica-Bold")
            label(body, y, block[3:], 14, bold=True)
            y += 23
        elif block.startswith("```"):
            msgs = block.splitlines()[1:-1]
            size, leading = 10.7, 18.5
            rows = [line for msg in msgs for line in lines(msg, right - body - 24, size)]
            c.setFillColor(HexColor("#E9F5F1"))
            c.roundRect(
                body - 1,
                height - y - len(rows) * leading - 5,
                right - body + 1,
                len(rows) * leading + 16,
                6,
                stroke=0,
                fill=1,
            )
            for row in rows:
                label(body + 10, y + 6, row, size, TEAL)
                y += leading
            y += 25
        else:
            y = para(body, y, block) + 7
    if y > height - 68:
        raise ValueError(f"Shorten the guide, content reaches {y} pt")
    rule(height - 61)
    para(left, height - 42, groups[-1], 9, 13, MUTED)
    c.showPage()
    c.save()
    with fitz.open(dest) as doc:
        text = doc[0].get_text()
        if len(doc) != 1 or "scripts/bootstrap.py" not in text or "台账" not in text:
            raise ValueError("Check the rendered guide")
    print(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
