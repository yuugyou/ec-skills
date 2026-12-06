"""Install this extracted and trusted Receipt Agent release into the current Mac account."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

NAME = "receipt-agent"
REQUIRED = (
    "SKILL.md",
    "VERSION",
    "CHANGELOG.md",
    "capabilities.json",
    "requirements.txt",
    "agents/openai.yaml",
    "scripts/bootstrap.py",
    "scripts/receipt.py",
    "scripts/ledger.py",
    "scripts/media.py",
    "scripts/processing.py",
    "scripts/state.py",
)


def package_paths(root: Path) -> list[Path]:
    """One allowlist shared by installation and release. Never walk user folders."""
    files = {Path(p) for p in REQUIRED}
    for directory, pattern in (("references", "*.md"), ("scripts", "*.py")):
        files.update(
            p.relative_to(root)
            for p in (root / directory).glob(pattern)
            if not p.name.startswith(".")
        )
    for rel in sorted(files):
        path = root / rel
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
            raise ValueError(f"安装包不完整或包含链接，请重新下载。请检查 {rel}")
        path.read_text(encoding="utf-8")
    links = re.findall(r"\]\((references/[^)#]+)", (root / "SKILL.md").read_text(encoding="utf-8"))
    for link in links:
        if Path(link) not in files:
            raise ValueError(f"安装包缺少引用文件 {link}")
    return sorted(files)


def matches(root: Path, dest: Path, files: list[Path]) -> bool:
    try:
        return package_paths(dest) == files and all(
            (root / p).read_bytes() == (dest / p).read_bytes() for p in files
        )
    except (OSError, ValueError):
        return False


def setup_env(root: Path, env: Path) -> Path:
    python = env / "bin" / "python"
    if not python.exists():
        subprocess.run([sys.executable, "-m", "venv", str(env)], check=True)
    if not (env / "pyvenv.cfg").is_file() or env.is_symlink():
        raise ValueError(f"请检查专用 Python 环境 {env}")
    subprocess.run(
        [
            str(python),
            "-m",
            "pip",
            "--disable-pip-version-check",
            "install",
            "-r",
            str(root / "requirements.txt"),
        ],
        check=True,
    )
    subprocess.run([str(python), "-m", "pip", "check"], check=True)
    subprocess.run(
        [str(python), "-I", "-c", "import openpyxl, lxml.etree, PIL.Image, pypdfium2"], check=True
    )
    subprocess.run(
        [str(python), "-B", str(root / "scripts" / "receipt.py"), "version"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    return python


def install(root: Path, home: Path, replace: bool = False) -> None:
    if sys.version_info < (3, 10):
        raise ValueError("请使用 Python 3.10 或更新版本。")
    files = package_paths(root)
    dest = home / ".agents" / "skills" / NAME
    data = home / ".local" / "share" / NAME
    if dest.is_symlink() or (dest.exists() and not dest.is_dir()):
        raise ValueError(f"现有路径不是普通目录，已停止。请检查 {dest}")
    changed = dest.exists() and not matches(root, dest, files)
    if changed and not replace:
        raise ValueError("已有不同版本，已保留原文件。确认升级后可使用 --replace，旧目录会备份。")
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    python = setup_env(root, data / "venv")
    if not dest.exists() or changed:
        dest.parent.mkdir(parents=True, exist_ok=True)
        # Keep both staging and backup outside the skill search directory.
        with tempfile.TemporaryDirectory(dir=dest.parent.parent) as temp:
            staged = Path(temp) / NAME
            for rel in files:
                (staged / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(root / rel, staged / rel)
            backup = None
            if changed:
                backup = dest.parent.parent / "receipt-agent-backups" / uuid.uuid4().hex
                backup.parent.mkdir(mode=0o700, exist_ok=True)
                dest.rename(backup)
                print(f"旧版文件已备份到 {backup}")
            try:
                staged.rename(dest)
            except OSError:
                if backup and not dest.exists():
                    backup.rename(dest)
                raise
    print(f"Receipt Agent {(dest / 'VERSION').read_text().strip()} 已安装到 {dest}")
    print(f"运行环境 {python}")
    print(
        "在 Mac 本地 Codex 中打开记账目录，输入 $receipt-agent 开始初始化。"
        "如未显示，请刷新技能列表并新建对话。安装没有绑定或修改任何台账。"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replace", action="store_true", help="备份已有安装并升级")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        install(Path(__file__).resolve().parents[1], Path.home(), args.replace)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"安装未完成。请检查目录权限、Python 版本和网络。\n{exc}\n")


if __name__ == "__main__":
    main()
