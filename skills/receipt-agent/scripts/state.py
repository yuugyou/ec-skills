"""Local filesystem operations. One Accounting root, one active writer."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import tempfile
import unicodedata
from pathlib import Path

RECEIPTS = "領収書"
INBOX = RECEIPTS + "/未录入"
WAIT = RECEIPTS + "/待确认"
DONE = RECEIPTS + "/已录入"
DUP = RECEIPTS + "/重复"
SKIP = RECEIPTS + "/不入账"
DIRS = (INBOX + "/纸质", INBOX + "/电子", WAIT, DONE + "/跨月", DUP, "backups", "agent_data")
TYPES = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".pdf"}
POINTER = Path.home() / ".local/share/receipt-agent/active.json"


def read(path, default=None):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    if default is None:
        raise ValueError(f"未找到 {path.name}，请先初始化或恢复配置")
    return default


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True)


def atomic(path, data):
    """Commit a text file atomically in its own directory."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".receipt-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def save(path, value):
    atomic(path, encode(value) + "\n")


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def safe(root, name):
    """Validate even paths read back from a synced metadata file."""
    p = Path(os.path.abspath(root / name))
    if not p.is_relative_to(root) or p.resolve() != p:
        raise ValueError("路径必须留在所选目录内，且不能经过符号链接")
    return p


def rel(root, path):
    return str(path.relative_to(root))


def files(root):
    for folder in (INBOX, WAIT):
        for p in sorted(safe(root, folder).rglob("*")):
            if p.suffix.lower() in TYPES and p.is_file() and not p.name.startswith("."):
                yield rel(root, safe(root, p))


def unique(path):
    i, candidate = 1, path
    while candidate.exists():
        i += 1
        candidate = path.with_name(f"{path.stem}_{i}{path.suffix}")
    return candidate


def clean(s):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f\s]+', "_", s).strip("._")[:44] or "凭证"


def norm(s):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", s or "").casefold())


def copy_new(src, dst, digest):
    """Never overwrite an existing receipt or backup."""
    if sha(src) != digest:
        raise ValueError("源文件发生变化，请重新检查")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with src.open("rb") as f, dst.open("xb") as g:
        shutil.copyfileobj(f, g)
        g.flush()
        os.fsync(g.fileno())
    if sha(dst) != digest:
        raise ValueError("副本校验失败，已保留原件")


@contextlib.contextmanager
def lock(root):
    with safe(root, "agent_data/.writer.lock").open("a+") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("另一个本地记账任务正在运行") from exc
        yield


def ledger_ready(book):
    if (
        book.with_name("~$" + book.name).exists()
        or book.with_name(".~lock." + book.name + "#").exists()
    ):
        raise ValueError("检测到表格锁，请先保存并关闭 Excel")
    if not os.access(book, os.W_OK):
        raise ValueError("台账不可写，请检查本地权限")


def history(root):
    log = safe(root, "agent_data/receipt_log.jsonl")
    return (
        [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
        if log.exists()
        else []
    )


def finish(root, plan):
    """Replay after the workbook was verified and swapped. Operations are idempotent."""
    book = safe(root, plan["book"])
    if sha(book) != plan["after"]:
        raise ValueError("台账与待恢复事务不一致，请保留备份并人工核对")
    src, dst = (safe(root, plan[k]) for k in ("source", "file"))
    if not all(
        any(p.is_relative_to(root / d) for d in (INBOX, WAIT, DONE, DUP, SKIP))
        and p.suffix.lower() in TYPES
        for p in (src, dst)
    ):
        raise ValueError("凭证路径无效")
    digest = plan["sha256"]
    if src != dst:
        if not dst.exists():
            copy_new(src, dst, digest)
        if sha(dst) != digest:
            raise ValueError("归档目标内容不同，已保留源文件")
    elif sha(src) != digest:
        raise ValueError("凭证内容已变化")
    pending_path = safe(root, "agent_data/pending.json")
    pending = read(pending_path)
    pending.pop(plan["source"], None)
    if any(t["status"] == "pending" for t in plan["items"]):
        pending[plan["file"]] = plan
    save(pending_path, pending)
    past = history(root)
    if not any(x["tx"] == plan["tx"] for x in past):
        past.append(plan)
        atomic(safe(root, "agent_data/receipt_log.jsonl"), "".join(encode(x) + "\n" for x in past))
    if src != dst and src.exists():
        if sha(src) != digest or sha(dst) != digest:
            raise ValueError("归档时凭证发生变化，已保留两份文件")
        src.unlink()
    safe(root, "agent_data/transaction.json").unlink()


def recover(root):
    path = safe(root, "agent_data/transaction.json")
    if not path.exists():
        return
    plan = read(path)
    book = safe(root, plan["book"])
    current = sha(book)
    if current == plan["after"]:
        finish(root, plan)
    elif current == plan["before"]:
        # An interrupted pre-swap leaves no committed ledger or receipt changes.
        path.unlink()
    else:
        raise ValueError("中断后台账另有变化，请人工核对 transaction.json 与备份")
