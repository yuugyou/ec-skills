"""Offline distribution checks. Run using python tools/test_receipt_package.py."""

import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from package_receipt import build
from bootstrap import REQUIRED, install  # package_receipt adds the bundled scripts directory


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.root, self.out, self.home = base / "source", base / "out", base / "user"
        self.dest = self.home / ".agents" / "skills" / "receipt-agent"
        for rel in REQUIRED:
            file = self.root / rel
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("1.0.0\n" if rel == "VERSION" else "test\n")
        (self.root / "references").mkdir()
        (self.root / "references/help.md").write_text("help")
        for rel in (
            "private.xlsx",
            "agent_data.json",
            "scripts/receipt.pdf",
            "references/test.jpg",
        ):
            (self.root / rel).write_text("must stay out")

    def test_reproducible_minimal_zip(self):
        path = build(self.root, self.out)
        first = path.read_bytes()
        self.assertEqual(first, build(self.root, self.out).read_bytes())
        with zipfile.ZipFile(path) as archive:
            self.assertEqual(
                set(archive.namelist()),
                {"receipt-agent/" + f for f in (*REQUIRED, "references/help.md")},
            )

    def test_reject_link(self):
        (self.root / "scripts/trap.py").symlink_to(self.root / "private.xlsx")
        with self.assertRaises(ValueError):
            build(self.root, self.out)

    @patch("bootstrap.setup_env", return_value="isolated-python")
    def test_safe_install_and_upgrade(self, _):
        install(self.root, self.home)
        install(self.root, self.home)
        self.assertFalse((self.dest / "private.xlsx").exists())
        (self.root / "VERSION").write_text("1.0.1")
        with self.assertRaises(ValueError):
            install(self.root, self.home)
        self.assertEqual((self.dest / "VERSION").read_text().strip(), "1.0.0")
        install(self.root, self.home, replace=True)
        self.assertEqual((self.dest / "VERSION").read_text(), "1.0.1")
        (backup,) = (self.home / ".agents/receipt-agent-backups").glob("*/VERSION")
        self.assertEqual(backup.read_text().strip(), "1.0.0")


if __name__ == "__main__":
    unittest.main()
