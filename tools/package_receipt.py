"""Build the end-user ZIP from tracked source types, with fixed archive metadata."""

import argparse
import hashlib
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "skills" / "receipt-agent"
sys.path.insert(0, str(ROOT / "scripts"))
from bootstrap import package_paths


def build(root: Path, output: Path) -> Path:
    version = (root / "VERSION").read_text().strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Expected a numeric release version")
    files = package_paths(root)
    output.mkdir(parents=True, exist_ok=True)
    target = output / f"receipt-agent-v{version}.zip"
    with zipfile.ZipFile(target, "w") as archive:
        for name in files:
            info = zipfile.ZipInfo("receipt-agent/" + name.as_posix())
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, (root / name).read_bytes())
    with zipfile.ZipFile(target) as archive:
        if archive.testzip() or archive.namelist() != [
            "receipt-agent/" + p.as_posix() for p in files
        ]:
            raise ValueError("Release verification failed")
    print(hashlib.sha256(target.read_bytes()).hexdigest(), target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Directory outside the source checkout")
    build(ROOT, parser.parse_args().output)
