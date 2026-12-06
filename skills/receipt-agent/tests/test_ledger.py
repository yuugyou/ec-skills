"""All fixtures are temporary synthetic workbooks. No customer's files are needed."""

import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

import ledger
import openpyxl
from openpyxl.styles import Font

TRAVEL, MEAL = ledger.SHEETS
HEADER = [
    "序号",
    "支払日",
    "受取人",
    "支払内容",
    " 金額 ",
    "幣種",
    "TTM為替レート",
    "日本円",
    "支払証憑",
    "備考",
]


def item(**changes):
    return dict(
        dict(
            sheet=TRAVEL,
            date="2028-02-17",
            merchant="Sample Store",
            category="駐車料",
            amount=350,
            kind="paper",
            evidence="input.pdf",
        ),
        **changes,
    )


class LedgerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name) / "source.xlsx"
        self.dst = Path(tmp.name) / "candidate.xlsx"
        self.w = openpyxl.Workbook()
        self.w.active["B2"] = f"='{TRAVEL}'!H4"
        for name in ledger.SHEETS:
            s = self.w.create_sheet(name)
            s.append(["instructions"])
            s.append(HEADER)
            s.append(["月份", "1月"])
            s.merge_cells("B3:J3")
            s.append([1, dt.date(2028, 1, 4), "Other", "Example", None, None, None, 100])
            s.append(["2月"])
            s.append([1, dt.date(2028, 2, 4), "Example", "Sample", None, None, None, 200])
            s["B6"].number_format = "yyyy/m/d"
            s["D6"].font = Font(bold=True)
            s.append([2, None, None, None, None, None, None, None, "2月份領収書", "纸质版"])
            s["Z260"] = "tail"
        self.s = self.w[TRAVEL]
        self.w.save(self.src)

    def test_preserve_parts_style_merge_and_literal(self):
        before = self.src.read_bytes()
        self.assertEqual(ledger.append(self.src, self.dst, [item(merchant="=1+2")]), [7])
        self.assertEqual(self.src.read_bytes(), before)
        with ZipFile(self.src) as a, ZipFile(self.dst) as b:
            self.assertEqual(a.namelist(), b.namelist())
            self.assertEqual(
                [p for p in a.namelist() if a.read(p) != b.read(p)], ["xl/worksheets/sheet2.xml"]
            )
        wb = openpyxl.load_workbook(self.dst)
        s = wb[TRAVEL]
        self.assertEqual(s["C7"].data_type, "s")
        self.assertEqual(s["C7"].value, "=1+2")
        self.assertEqual(s["B7"].number_format, "yyyy/m/d")
        self.assertTrue(s["D7"].font.bold)
        self.assertIn("B3:J3", s.merged_cells)
        self.assertEqual(s["Z260"].value, "tail")
        self.assertEqual(ledger.records(self.dst)[2]["date"], "2028-02-17")

    def test_full_month_and_rollover_preserve_references(self):
        rows = ledger.append(
            self.src,
            self.dst,
            [item(date="2028-01-09"), item(date="2028-01-11"), item(date="2029-01-03")],
        )
        s = openpyxl.load_workbook(self.dst)[TRAVEL]
        self.assertEqual([s[f"A{r}"].value for r in rows], [2, 3, 1])
        self.assertEqual(s["A5"].value, "2月")
        self.assertEqual(s["B6"].value.date(), dt.date(2028, 2, 4))
        self.assertIn("2028年1月", s[f"A{rows[0] - 1}"].value)
        self.assertIn("2029年1月", s[f"A{rows[2] - 1}"].value)

    def test_conflict_needs_explicit_ack(self):
        self.s["A5"] = "1月"
        self.w.save(self.src)
        info = ledger.inspect_book(self.src)
        json.dumps(info)
        self.assertTrue(info["diagnostics"])
        with self.assertRaisesRegex(ValueError, "confirm_month"):
            ledger.append(self.src, self.dst, [item()])
        self.assertEqual(ledger.append(self.src, self.dst, [item(confirm_month=True)]), [7])
        self.assertEqual(openpyxl.load_workbook(self.dst)[TRAVEL]["A5"].value, "1月")

    def test_foreign_formula_and_cache(self):
        (row,) = ledger.append(
            self.src,
            self.dst,
            [
                item(
                    sheet=MEAL,
                    foreign_amount=2.5,
                    rate=22.2,
                    currency="RMB",
                    amount=55.5,
                    kind="digital",
                )
            ],
        )
        s = openpyxl.load_workbook(self.dst)[MEAL]
        self.assertEqual(s[f"H{row}"].value, f"=E{row}*22.2")
        self.assertEqual(s[f"I{row}"].value, "input.pdf")
        self.assertEqual(s[f"J{row}"].value, "电子凭证")
        self.assertEqual(ledger.records(self.dst)[-1]["amount"], 55.5)
        self.assertEqual(s["I7"].value, "2月份領収書")
        with self.assertRaises(ValueError):
            ledger.append(self.src, self.dst, [item(currency="RMB")])

    def test_reordered_columns_and_empty_template(self):
        self.s.delete_rows(3, 258)
        self.s.merged_cells = openpyxl.worksheet.cell_range.MultiCellRange()
        self.s["D2"], self.s["C2"] = "受取人", "支払内容"
        self.w.save(self.src)
        (row,) = ledger.append(self.src, self.dst, [item()])
        s = openpyxl.load_workbook(self.dst)[TRAVEL]
        self.assertEqual(s[f"D{row}"].value, "Sample Store")
        self.assertEqual(s[f"C{row}"].value, "駐車料")

    def test_month_title_merge_and_temp_suffix(self):
        self.s["A5"], self.s["B5"] = "月份", "2月"
        self.s.merge_cells("B5:J5")
        self.w.save(self.src)
        out = self.dst.with_suffix(".tmp")
        (row,) = ledger.append(self.src, out, [item(date="2028-03-06")])
        with out.open("rb") as stream:
            s = openpyxl.load_workbook(stream)[TRAVEL]
            self.assertIn(f"B{row - 1}:J{row - 1}", s.merged_cells)
            self.assertEqual(s[f"B{row - 1}"].value, "2028年3月")

    def test_reject_invalid_destinations(self):
        with self.assertRaises(ValueError):
            ledger.append(self.src, self.src, [item()])
        with self.assertRaises(ValueError):
            ledger.append(self.src, self.dst, [item(sheet="Sheet")])
        self.s.protection.sheet = True
        self.w.save(self.src)
        with self.assertRaises(ValueError):
            ledger.append(self.src, self.dst, [item()])
        self.s["C2"] = "unexpected"
        self.w.save(self.src)
        with self.assertRaises(ValueError):
            ledger.inspect_book(self.src)

    def test_formula_placeholder_never_overwritten(self):
        self.s["H7"] = "=1+2"
        self.w.save(self.src)
        (row,) = ledger.append(self.src, self.dst, [item()])
        self.assertNotEqual(row, 7)
        self.assertEqual(openpyxl.load_workbook(self.dst)[TRAVEL]["H7"].value, "=1+2")


if __name__ == "__main__":
    unittest.main()
