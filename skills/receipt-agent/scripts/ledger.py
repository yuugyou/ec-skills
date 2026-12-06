"""Append transactions without round-tripping a whole workbook through a writer.

Only the two named worksheet parts may change. Existing cells and row numbers
stay put. A full historical month gets a dated continuation at the end instead
of inserting rows through formulas, external references or previously logged rows.
"""

from __future__ import annotations

import datetime as dt
import os
import posixpath
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter, range_boundaries
from openpyxl.utils.datetime import to_excel

SHEETS = ("差旅交通", "接待费（含自食玩）")
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
HEADERS = {
    "number": ("序号", "序號"),
    "date": ("支払日", "支付日期"),
    "merchant": ("受取人", "商户名称"),
    "category": ("支払内容", "支付内容"),
    "foreign_amount": ("金額", "金额"),
    "currency": ("幣種", "币种", "通貨"),
    "rate": ("TTM為替レート", "TTM汇率"),
    "amount": ("日本円", "日元"),
    "evidence": ("支払証憑", "支付凭证"),
    "note": ("備考", "备注"),
}


def norm(x):
    return "".join(unicodedata.normalize("NFKC", str(x)).split()).upper()


def day(value):
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, str):
        try:
            return dt.datetime.strptime(value.strip().replace("/", "-"), "%Y-%m-%d").date()
        except ValueError:
            pass
    return None


def month_header(row):
    label = row.get("B") if norm(row.get("A")) in ("月份", "月") else row.get("A")
    m = re.fullmatch(r"(?:(\d{4})[年/-])?(0?[1-9]|1[0-2])月(?:[（(]续[）)])?", norm(label))
    return (int(m[1]) if m[1] else None, int(m[2])) if m else None


def positive(value, field):
    try:
        x = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{field} 需要数字") from None
    if (
        not x.is_finite()
        or x <= 0
        or not -14 <= x.adjusted() <= 14
        or len(x.normalize().as_tuple().digits) > 15
    ):
        raise ValueError(f"{field} 必须是 Excel 可精确记录的正数")
    return x


def label(s, field):
    if not isinstance(s, str) or not s.strip() or len(s) > 32767:
        raise ValueError(f"缺少或过长的 {field}")
    return s.strip()


def values(item):
    date = dt.date.fromisoformat(item["date"])
    total = positive(item["amount"], "amount")
    if item["kind"] not in ("paper", "digital"):
        raise ValueError("凭证类型必须是 paper 或 digital")
    paper = item["kind"] == "paper"
    data = dict(
        date=date,
        merchant=label(item["merchant"], "merchant"),
        category=label(item["category"], "category"),
        amount=total,
        evidence=f"{date.month}月份領収書" if paper else label(item.get("evidence"), "evidence"),
        note="纸质版" if paper else "电子凭证",
    )
    if any(item.get(k) not in (None, "") for k in ("foreign_amount", "currency", "rate")):
        cur = label(item.get("currency"), "currency").upper()
        if not re.fullmatch("[A-Z]{3}", cur) or cur == "JPY":
            raise ValueError("外币必须为三位非 JPY 代码")
        base = positive(item.get("foreign_amount"), "foreign_amount")
        rate = positive(item.get("rate"), "rate")
        if abs(base * rate - total) > Decimal("0.00000001"):
            raise ValueError("外币金额 × 指定汇率与日元金额不一致，请确认")
        data.update(
            foreign_amount=base,
            currency=cur,
            rate=f"1 {'CNY' if cur == 'RMB' else cur} ≈{rate:f} JPY",
        )
        data["amount"] = base * rate
    elif total != total.to_integral_value():
        raise ValueError("日元票据金额应为整数")
    return data


def xml(z, name):
    tree = ET.fromstring(z.read(name), ET.XMLParser(resolve_entities=False, no_network=True))
    if tree.getroottree().docinfo.doctype:
        raise ValueError("不支持带 DTD 的工作簿")
    return tree


def parts(z):
    names = z.namelist()
    if len(names) != len(set(names)) or any(n.startswith("_xmlsignatures/") for n in names):
        raise ValueError("不支持含重复部件或带数字签名的工作簿")
    rels = {
        e.get("Id"): posixpath.normpath(posixpath.join("xl", e.get("Target"))).lstrip("/")
        for e in xml(z, "xl/_rels/workbook.xml.rels")
        if e.get("TargetMode") != "External"
    }
    mapping = {
        s.get("name"): rels.get(s.get(RID)) for s in xml(z, "xl/workbook.xml").find(NS + "sheets")
    }
    for name in SHEETS:
        p = mapping.get(name)
        if not p or not p.startswith("xl/worksheets/") or list(mapping.values()).count(p) != 1:
            raise ValueError(f"工作簿缺少可用工作表 {name}")
    return {n: mapping[n] for n in SHEETS}


def parse_header(rows, sheet):
    aliases = {norm(a): key for key, names in HEADERS.items() for a in names}
    for n, row in rows.items():
        mapping = {aliases[norm(v)]: c for c, v in row.items() if norm(v) in aliases}
        if len(mapping) == len(HEADERS):
            return n, mapping
    raise ValueError(f"{sheet} 的 A:J 中找不到完整表头，已停止。请检查模板列名。")


class Sheet:
    def __init__(self, book, z, name, part):
        self.name, self.part = name, part
        self.epoch, self.date_styles = book.epoch, book._date_formats
        self.root = xml(z, part)
        self.data = self.root.find(NS + "sheetData")
        self.nodes = {int(r.get("r")): r for r in self.data.findall(NS + "row")}
        self.merged = [range_boundaries(r.get("ref")) for r in self.root.iter(NS + "mergeCell")]
        # A blank-looking cell inside an array/spill result or an existing hyperlink
        # is not a vacant input slot. The source formula may live in another row.
        self.reserved = [
            range_boundaries(e.get("ref"))
            for tag in ("f", "hyperlink")
            for e in self.root.iter(NS + tag)
            if e.get("ref")
        ]
        self.formulas = {
            c.get("r") for c in self.data.iter(NS + "c") if c.find(NS + "f") is not None
        }
        ws = book[name]
        ws.reset_dimensions()
        self.rows = {}
        for n, vals in enumerate(ws.iter_rows(max_col=10, values_only=True), 1):
            row = {get_column_letter(i): v for i, v in enumerate(vals, 1) if v not in (None, "")}
            if row:
                self.rows[n] = row
        self.header, self.cols = parse_header(self.rows, name)
        self.written = {}
        self.scan()

    def get(self, n, field):
        return self.rows.get(n, {}).get(self.cols[field])

    def scan(self):
        # A block's actual transaction dates take precedence over a stale label,
        # but require user confirmation before writing into a mismatched block.
        self.blocks, self.entries, self.diagnostics = [], [], []
        block = None
        for n in sorted(self.rows):
            if n <= self.header:
                continue
            d = day(self.get(n, "date"))
            title = month_header(self.rows[n]) if not d else None
            if title:
                if block:
                    block["end"] = n
                block = dict(row=n, end=None, title=title, dates=set(), last=n, nums=[])
                self.blocks.append(block)
            elif d:
                if block is None:
                    raise ValueError(f"{self.name} 第 {n} 行缺少可识别的月份标题")
                block["dates"].add((d.year, d.month))
                block["last"] = n
                seq = self.get(n, "number")
                if isinstance(seq, (int, float)) and seq > 0 and int(seq) == seq:
                    block["nums"].append(int(seq))
                amt = self.get(n, "amount")
                self.entries.append(
                    dict(
                        sheet=self.name,
                        row=n,
                        date=d.isoformat(),
                        merchant=str(self.get(n, "merchant") or ""),
                        category=str(self.get(n, "category") or ""),
                        amount=amt if isinstance(amt, (int, float)) else None,
                    )
                )
            elif self.get(n, "date") is not None:
                raise ValueError(f"{self.name} 第 {n} 行支付日期无法识别，请核对")
        for b in self.blocks:
            dates, title = b["dates"], b["title"]
            b["key"] = next(iter(dates)) if len(dates) == 1 else title
            b["conflict"] = len(dates) > 1 or (
                bool(dates) and (b["key"][1] != title[1] or title[0] not in (None, b["key"][0]))
            )
            if b["conflict"]:
                self.diagnostics.append(
                    f"{self.name} 第 {b['row']} 行月份标题与交易日期冲突，请确认"
                )

    def free(self, n, wanted):
        if not 1 <= n <= 1048576:
            return False
        node = self.nodes.get(n)
        if node is not None and node.get("hidden") in ("1", "true"):
            return False
        if any(c <= 10 and a <= n <= b for c, a, _, b in self.merged + self.reserved):
            return False
        if any(f"{c}{n}" in self.formulas for c in "ABCDEFGHIJ"):
            return False
        return all(c in wanted and v == wanted[c] for c, v in self.rows.get(n, {}).items())

    def write(self, n, vals, template=None, rate=None):
        row = self.nodes.get(n)
        if row is None:
            row = ET.Element(NS + "row", r=str(n))
            before = next((self.nodes[k] for k in sorted(self.nodes) if k > n), None)
            if before is None:
                self.data.append(row)
            else:
                before.addprevious(row)
            self.nodes[n] = row
            if template in self.nodes:
                for attr in ("ht", "customHeight"):
                    if self.nodes[template].get(attr):
                        row.set(attr, self.nodes[template].get(attr))
        # Carry formatting through the empty currency fields on newly added rows.
        for col in "ABCDEFGHIJ":
            src = (
                self.nodes[template].find(f"{NS}c[@r='{col}{template}']")
                if template in self.nodes
                else None
            )
            if col not in vals and (src is None or not src.get("s")):
                continue
            v = vals.get(col)
            cell = row.find(f"{NS}c[@r='{col}{n}']")
            if cell is None:
                cell = ET.Element(NS + "c", r=f"{col}{n}")
                before = next(
                    (
                        e
                        for e in row
                        if e.tag != NS + "c"
                        or (len(e.get("r").rstrip("0123456789")), e.get("r")[0]) > (1, col)
                    ),
                    None,
                )
                if before is None:
                    row.append(cell)
                else:
                    before.addprevious(cell)
            if (
                src is not None
                and src.get("s")
                and (
                    not cell.get("s")
                    or (isinstance(v, dt.date) and int(cell.get("s")) not in self.date_styles)
                )
            ):
                cell.set("s", src.get("s"))
            if col not in vals or col in self.rows.get(n, {}):
                continue  # compatible pre-filled template field
            for e in list(cell):
                if e.tag not in (NS + "is", NS + "v"):
                    raise ValueError(f"{self.name} {col}{n} 存在特殊内容，停止写入")
                cell.remove(e)
            if isinstance(v, str):
                # Treat merchant names, filenames and user text as literal data.
                cell.set("t", "inlineStr")
                ET.SubElement(ET.SubElement(cell, NS + "is"), NS + "t").text = v
            elif isinstance(v, dt.date):
                if int(cell.get("s", 0)) in self.date_styles:
                    cell.set("t", "n")
                    ET.SubElement(cell, NS + "v").text = str(to_excel(v, self.epoch))
                else:
                    cell.set("t", "d")
                    ET.SubElement(cell, NS + "v").text = v.isoformat()
            else:
                cell.set("t", "n")
                if rate is not None and col == self.cols["amount"]:
                    ET.SubElement(
                        cell, NS + "f"
                    ).text = f"{self.cols['foreign_amount']}{n}*{rate:f}"
                    self.formulas.add(f"{col}{n}")
                ET.SubElement(cell, NS + "v").text = (
                    format(v, "f") if isinstance(v, Decimal) else str(v)
                )
        self.rows[n] = dict(vals)
        self.written[n] = dict(vals)

    def add(self, item):
        if self.root.find(NS + "sheetProtection") is not None:
            raise ValueError(f"{self.name} 受保护，停止写入")
        fields = values(item)
        d = fields["date"]
        key = d.year, d.month
        selected = []
        for block in self.blocks:
            if len(block["dates"]) > 1 and (key in block["dates"] or block["title"][1] == d.month):
                raise ValueError(f"{self.name} 第 {block['row']} 行下混有多个月份，请核对模板")
            if block["key"] not in (key, (None, d.month)):
                continue
            if block["conflict"] and item.get("confirm_month") is not True:
                raise ValueError(
                    f"{self.name} 第 {block['row']} 行月份与交易日期冲突。"
                    "请用户确认按交易日期写入后传 confirm_month=true，原标题保持不变。"
                )
            selected.append(block)
        seq = max((i for b in selected for i in b["nums"]), default=0) + 1
        fields["number"] = seq
        cells = {self.cols[k]: v for k, v in fields.items()}
        template = next((b["last"] for b in reversed(selected) if b["dates"]), None)
        if template is None and self.entries:
            template = self.entries[-1]["row"]
        spot = None
        if selected:
            b = selected[-1]
            # Never jump over a subtotal or notes in an open-ended block.
            end = b["end"] or max(self.rows) + 2
            for n in range(b["last"] + 1, end):
                if self.free(n, cells):
                    spot = n
                    break
                if (
                    self.get(n, "amount") is not None
                    or f"{self.cols['amount']}{n}" in self.formulas
                ):
                    break
        if spot is None:
            # Preserve preprinted sequence numbers and any template fragments.
            last = max(n for n, row in self.rows.items() if set(row) != {self.cols["number"]})
            n = last + 1
            while n < 1048576 and not (self.free(n, {}) and self.free(n + 1, cells)):
                n += 1
            if n >= 1048576:
                raise ValueError("没有安全的可写区域")
            heading = f"{d.year}年{d.month}月" + ("（续）" if selected else "")
            prev = self.blocks[-1]["row"] if self.blocks else None
            title = (
                {"A": "月份", "B": heading}
                if prev and norm(self.rows[prev].get("A")) == "月份"
                else {"A": heading}
            )
            self.write(n, title, prev)
            # Reuse a single-row merged title only when it matches the template.
            anchor = 2 if "B" in title else 1
            for left, top, right, bottom in self.merged:
                if left == anchor and top == bottom == prev and right <= 10:
                    merges = self.root.find(NS + "mergeCells")
                    ref = f"{get_column_letter(left)}{n}:{get_column_letter(right)}{n}"
                    ET.SubElement(merges, NS + "mergeCell", ref=ref)
                    merges.set("count", str(len(merges)))
                    self.merged.append((left, n, right, n))
                    break
            spot = n + 1
        rate = Decimal(str(item["rate"])) if "rate" in fields else None
        self.write(spot, cells, template, rate)
        self.scan()
        return spot

    def serialize(self):
        dim = self.root.find(NS + "dimension")
        if dim is not None:
            _, _, right, bottom = range_boundaries(dim.get("ref"))
            dim.set(
                "ref", f"A1:{get_column_letter(max(10, right))}{max(bottom, max(self.written))}"
            )
        return ET.tostring(self.root, xml_declaration=True, encoding="UTF-8", standalone=True)


def read(path):
    with ZipFile(path) as z, open(path, "rb") as stream:
        mapping = parts(z)
        wb = load_workbook(stream, read_only=True, data_only=True, keep_links=False)
        try:
            return {n: Sheet(wb, z, n, p) for n, p in mapping.items()}
        finally:
            wb.close()


def inspect_book(path):
    sheets, diagnostics = {}, []
    for name, s in read(path).items():
        sheets[name] = dict(
            header_row=s.header,
            columns=s.cols,
            records=len(s.entries),
            months=[
                dict(row=b["row"], year=b["key"][0], month=b["key"][1], conflict=b["conflict"])
                for b in s.blocks
            ],
        )
        diagnostics.extend(s.diagnostics)
    return dict(sheets=sheets, diagnostics=diagnostics)


def records(path):
    return [entry for s in read(path).values() for entry in s.entries]


def _same(a, b):
    if isinstance(a, dt.date):
        return a == day(b)
    if isinstance(a, Decimal):
        return isinstance(b, (float, int)) and abs(a - Decimal(str(b))) <= Decimal("0.00000001")
    return a == b


def append(path, output_path, items):
    """Write a separate verified candidate. Caller owns locking, backup and commit."""
    if Path(path).resolve() == Path(output_path).resolve() or (
        Path(output_path).exists() and os.path.samefile(path, output_path)
    ):
        raise ValueError("输出文件必须是独立副本")
    state = read(path)
    rows = []
    for item in items:
        if item.get("sheet") not in SHEETS:
            raise ValueError("只能写入指定的两个工作表")
        rows.append(state[item["sheet"]].add(item))
    changed = {s.part: s.serialize() for s in state.values() if s.written}
    with ZipFile(path) as original, ZipFile(output_path, "w") as output:
        output.comment = original.comment
        for entry in original.infolist():
            data = changed[entry.filename] if entry.filename in changed else original.read(entry)
            output.writestr(entry, data)
    with ZipFile(path) as original, ZipFile(output_path) as output:
        if original.namelist() != output.namelist() or any(
            original.read(p) != output.read(p) for p in original.namelist() if p not in changed
        ):
            raise ValueError("工作簿其他部件发生变化")
    check = read(output_path)
    for name, sheet in state.items():
        for n, expected in sheet.written.items():
            actual = check[name].rows.get(n, {})
            if actual.keys() != expected.keys() or any(
                not _same(v, actual.get(c)) for c, v in expected.items()
            ):
                raise ValueError(f"{name} 第 {n} 行回读校验失败")
    return rows
