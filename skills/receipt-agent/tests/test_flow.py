"""End-to-end bookkeeping tests with generated workbooks and invented values."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import ledger
import receipt
import state as st
from openpyxl import Workbook, load_workbook
from PIL import Image

HEADER = [
    "序号",
    "支払日",
    "受取人",
    "支払内容",
    "金額",
    "幣種",
    "TTM為替レート",
    "日本円",
    "支払証憑",
    "備考",
]
T, M = ledger.SHEETS


def entry(**changes):
    return dict(
        dict(id="p1", date="2031-03-20", merchant="Demo", amount=450, category="駐車料", sheet=T),
        **changes,
    )


class Flow(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        pointer = patch.object(st, "POINTER", self.root / "home" / "active.json")
        pointer.start()
        self.addCleanup(pointer.stop)
        self.book = self.root / "试用.xlsx"
        wb = Workbook()
        for sheet in ledger.SHEETS:
            wb.create_sheet(sheet).append(HEADER)
        wb.save(self.book)
        self.initial = self.book.read_bytes()
        self.call("init", self.book.name)

    def call(self, *args):
        return receipt.run(receipt.parser().parse_args(["--root", str(self.root), *map(str, args)]))

    def photo(self, name="source.png", kind="纸质", color="white"):
        path = self.root / st.INBOX / kind / name
        Image.new("RGB", (8, 8), color).save(path)
        return str(path.relative_to(self.root))

    def process(self, p, items, apply=True):
        f = self.root / "input.json"
        st.save(f, items)
        return self.call("process", p, f, *(["--apply"] if apply else []))

    def test_init_preview_and_commit(self):
        p = self.photo()
        self.call("init", self.book.name)
        a = self.process(p, [entry()], False)
        self.assertTrue(a["preview"])
        self.assertEqual(a["items"][0]["proposed_row"], 3)
        self.assertEqual(self.book.read_bytes(), self.initial)
        self.assertEqual(st.history(self.root), [])
        self.assertTrue((self.root / p).exists())
        a = self.process(p, [entry()])
        self.assertEqual(a["added"], ["p1"])
        self.assertEqual((self.root / a["backup"]).read_bytes(), self.initial)
        self.assertEqual(a["file"], st.DONE + "/2031/03/20310320_Demo_450JPY.png")
        self.assertEqual(ledger.records(self.book)[0]["amount"], 450)

    def test_mixed_resume_across_chats(self):
        p = self.photo(kind="电子")
        a = self.process(p, [entry(), entry(id="p2", sheet=M, category="飲食代", amount=None)])
        self.assertTrue(a["file"].startswith(st.WAIT))
        self.assertEqual(a["added"], ["p1"])
        restored = receipt.run(receipt.parser().parse_args(["pending", a["file"]]))["input"]
        restored[1].pop("question")
        restored[1].update(amount=720, date="2031-04-03")
        b = self.process(a["file"], restored)
        self.assertEqual(b["added"], ["p2"])
        self.assertIn("/跨月/", b["file"])
        self.assertEqual(self.call("pending"), {})
        self.assertEqual(len(ledger.records(self.book)), 2)
        for s in ledger.SHEETS:
            self.assertEqual(load_workbook(self.book)[s]["I3"].value, Path(b["file"]).name)

    def test_exact_and_ambiguous(self):
        self.process(self.photo(), [entry()])
        same = self.process(self.photo(), [entry()])
        self.assertTrue(same["file"].startswith(st.DUP))
        self.assertEqual(same["added"], [])
        unclear = self.process(self.photo(color="red"), [entry()])
        self.assertEqual(unclear["items"][0]["status"], "pending")
        posted = self.process(unclear["file"], [entry(decision="new")])
        self.assertIn("_2.png", posted["file"])
        self.assertEqual(len(ledger.records(self.book)), 2)

    def test_recover_after_swap(self):
        p = self.photo()
        with patch.object(st, "finish", side_effect=OSError("interruption")):
            with self.assertRaises(OSError):
                self.process(p, [entry()])
        self.assertTrue((self.root / p).exists())
        self.call("recover")
        self.call("recover")
        self.assertEqual(len(st.history(self.root)), 1)
        self.assertEqual(len(ledger.records(self.book)), 1)
        self.assertFalse((self.root / p).exists())

    def test_locked_or_changed_workbook(self):
        p = self.photo()
        marker = self.book.with_name("~$" + self.book.name)
        marker.touch()
        with self.assertRaises(ValueError):
            self.process(p, [entry()])
        marker.unlink()
        orig = ledger.append

        def concurrent(*args):
            result = orig(*args)
            self.book.write_bytes(self.initial + b"changed")
            return result

        with patch.object(ledger, "append", side_effect=concurrent):
            with self.assertRaises(ValueError):
                self.process(p, [entry()])
        self.assertTrue((self.root / p).exists())
        self.assertEqual(self.book.read_bytes(), self.initial + b"changed")

    def test_paths_and_formula(self):
        p = self.photo()
        with self.assertRaises(ValueError):
            self.process("../outside.png", [entry()])
        with self.assertRaises(ValueError):
            self.process(p, [entry(merchant="=TEST()")])
        with self.assertRaises(ValueError):
            self.process(p, [entry(), entry()])
        self.assertEqual(self.book.read_bytes(), self.initial)

    def test_mismatch_only_holds_one_item(self):
        import datetime

        w = load_workbook(self.book)
        w[T].append(["月份", "2月"])
        w[T].append([1, datetime.date(2031, 3, 2), "A", "B", None, None, None, 750])
        w.save(self.book)
        a = self.process(self.photo(), [entry(), entry(id="p2", sheet=M, amount=300)])
        self.assertEqual(a["added"], ["p2"])
        b = self.process(
            a["file"], [entry(confirm_month=True), entry(id="p2", sheet=M, amount=300)]
        )
        self.assertEqual(b["added"], ["p1"])
        self.assertEqual(load_workbook(self.book)[T]["B2"].value, "2月")

    def test_merchant_memory_and_import(self):
        self.call("remember", "Example Inc", "Example", "--note", "Use printed service")
        self.assertEqual(
            self.call("lookup", "Example Inc")["rules"]["exampleinc"]["merchant"], "Example"
        )
        source = self.root / "external.png"
        Image.new("RGB", (8, 8)).save(source)
        copied = self.call("import", source, "--kind", "paper")["file"]
        self.assertEqual(source.read_bytes(), (self.root / copied).read_bytes())

    def test_partial_missing_ids_are_rejected(self):
        p = self.photo()
        a = self.process(p, [entry(), entry(id="other", question="unclear")])
        with self.assertRaises(ValueError):
            self.process(a["file"], [entry()])
        self.assertEqual(len(ledger.records(self.book)), 1)

    def test_exclude_personal_on_request(self):
        a = self.process(self.photo(), [entry(), dict(id="p2", decision="exclude")])
        self.assertEqual(a["added"], ["p1"])
        self.assertEqual(a["items"][1]["status"], "excluded")
        self.assertIn("/已录入/", a["file"])
        b = self.process(self.photo(color="blue"), [dict(id="1", decision="exclude")])
        self.assertIn("/不入账/", b["file"])
        self.assertEqual(len(ledger.records(self.book)), 1)

    def test_refuse_changed_receipt(self):
        p = self.photo()
        digest = self.call("fingerprint", p)["sha256"]
        (self.root / p).write_bytes(b"changed")
        f = self.root / "input.json"
        st.save(f, [entry()])
        with self.assertRaises(ValueError):
            self.call("process", p, f, "--expect-sha", digest, "--apply")
        self.assertEqual(self.book.read_bytes(), self.initial)

    def test_distinct_same_day_same_amount_confirmed(self):
        a = self.process(self.photo(), [entry(time="09:00"), entry(id="p2", time="15:00")])
        self.assertEqual(a["items"][1]["status"], "pending")
        self.assertTrue(a["items"][1]["ref"].endswith("/p2"))
        response = self.call("pending", a["file"])["input"]
        response[1].pop("question")
        response[1]["decision"] = "new"
        b = self.process(a["file"], response)
        self.assertEqual(b["added"], ["p2"])
        self.assertEqual(len(ledger.records(self.book)), 2)
