"""Receipt Agent. Local Codex handles visual interpretation. All output is JSON."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import ledger
import processing
import state as st

PACKAGE = Path(__file__).resolve().parents[1]


def version():
    return dict(
        version=(PACKAGE / "VERSION").read_text().strip(), **st.read(PACKAGE / "capabilities.json")
    )


def setup(root, file, replace):
    book = st.safe(root, file)
    if book.parent != root or book.suffix.lower() != ".xlsx" or book.name.startswith("~$"):
        raise ValueError("请选择根目录中的正式 .xlsx 文件")
    summary = ledger.inspect_book(book)
    st.ledger_ready(book)
    for folder in st.DIRS:
        st.safe(root, folder).mkdir(parents=True, exist_ok=True)
    with st.lock(root):
        st.recover(root)
        cfg = st.safe(root, "agent_data/config.json")
        old = st.read(cfg, {})
        if old and old["workbook"] != book.name:
            if not replace:
                raise ValueError("已有绑定，请用户确认后用 init 新文件 --replace")
            if st.read(st.safe(root, "agent_data/pending.json")):
                raise ValueError("请先完成本目录待确认事项，或使用独立的新根目录")
        for name in ("merchant_rules.json", "pending.json"):
            p = st.safe(root, "agent_data/" + name)
            if not p.exists():
                st.save(p, {})
        st.safe(root, "agent_data/receipt_log.jsonl").touch(exist_ok=True)
        st.save(cfg, dict(workbook=book.name, sheets=list(processing.SHEETS), schema=1))
        st.POINTER.parent.mkdir(parents=True, exist_ok=True)
        st.save(st.POINTER, dict(root=str(root)))
    return dict(root=str(root), workbook=book.name, **summary)


def run(args):
    op = args.op
    if op == "version":
        return version()
    name = args.root or st.read(st.POINTER, {}).get("root")
    if not name:
        if op == "status":
            return dict(initialized=False, **version())
        raise ValueError("请用 --root 指定用户的记账目录")
    root = Path(name).expanduser().resolve(strict=True)
    if op == "discover":
        return dict(
            root=str(root),
            workbooks=sorted(
                p.name
                for p in root.iterdir()
                if p.is_file()
                and p.suffix.lower() == ".xlsx"
                and not p.name.startswith(("~$", "."))
            ),
        )
    if op == "inspect":
        return ledger.inspect_book(st.safe(root, args.workbook))
    if op == "init":
        return setup(root, args.workbook, args.replace)
    config_path = st.safe(root, "agent_data/config.json")
    if op == "status" and not config_path.exists():
        return dict(initialized=False, root=str(root), **version())
    config = st.read(config_path)
    book = st.safe(root, config["workbook"])
    if book.parent != root or book.suffix.lower() != ".xlsx":
        raise ValueError("无效的台账绑定")
    pending = st.safe(root, "agent_data/pending.json")
    rules = st.safe(root, "agent_data/merchant_rules.json")
    journal = st.safe(root, "agent_data/transaction.json")
    if op == "recover":
        with st.lock(root):
            st.recover(root)
        return dict(recovered=True, rerun_status=True)
    if journal.exists():
        raise ValueError("有中断的本地操作。请先执行 recover 再查看 status")
    if op == "status":
        listing = list(st.files(root))
        return dict(
            initialized=True,
            version=version()["version"],
            root=str(root),
            config=config,
            workbook_exists=book.is_file(),
            inbox=[p for p in listing if p.startswith(st.INBOX + "/")],
            waiting=list(st.read(pending)),
            missing=[p for p in st.read(pending) if p not in listing],
            sync="unverified",
        )
    if op == "fingerprint":
        source = st.safe(root, args.file)
        if st.rel(root, source) not in st.files(root):
            raise ValueError("请指定待处理文件")
        return dict(sha256=st.sha(source))
    if op == "pending":
        data = st.read(pending)
        if args.file:
            plan = data[args.file]
            return dict(
                file=args.file,
                items=plan["items"],
                input=[
                    {k: v for k, v in t.items() if k in processing.FIELDS} for t in plan["items"]
                ],
            )
        return data
    if op == "history":
        return [t for t in st.history(root) if t["book"] == book.name][-args.limit :]
    if op == "lookup":
        q = st.norm(args.merchant)
        return dict(
            rules={k: v for k, v in st.read(rules).items() if q in k or k in q},
            examples=[r for r in ledger.records(book) if q in st.norm(r["merchant"])][-15:],
        )
    if op == "process" and not args.apply:
        return processing.process(
            root, config, args.file, st.read(Path(args.items)), expected=args.expect_sha
        )
    with st.lock(root):
        if journal.exists() or st.read(config_path) != config:
            raise ValueError("状态发生变化，请重新检查")
        if op == "process":
            return processing.process(
                root, config, args.file, st.read(Path(args.items)), True, expected=args.expect_sha
            )
        if op == "remember":
            data = st.read(rules)
            key = st.norm(args.merchant)
            if not key or not args.preferred.strip():
                raise ValueError("请提供商户和规范名称")
            data[key] = dict(merchant=args.preferred, note=args.note)
            st.save(rules, data)
            return data[key]
        if op == "import":
            src = Path(args.source).expanduser().resolve(strict=True)
            if src.suffix.lower() not in st.TYPES or src.name.startswith("."):
                raise ValueError("不支持此文件")
            folder = {"paper": "纸质", "digital": "电子", "unknown": ""}[args.kind]
            dst = st.unique(st.safe(root, Path(st.INBOX) / folder / src.name))
            st.copy_new(src, dst, st.sha(src))
            return dict(file=st.rel(root, dst))
    raise ValueError("未知操作")


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", help="Accounting directory (default: locally selected directory)")
    sub = p.add_subparsers(dest="op", required=True)
    for op in ("version", "status", "discover", "recover"):
        sub.add_parser(op)
    sub.add_parser("inspect").add_argument("workbook")
    s = sub.add_parser("init")
    s.add_argument("workbook")
    s.add_argument("--replace", action="store_true")
    sub.add_parser("fingerprint").add_argument("file")
    sub.add_parser("pending").add_argument("file", nargs="?")
    sub.add_parser("history").add_argument("--limit", type=int, default=10)
    sub.add_parser("lookup").add_argument("merchant")
    s = sub.add_parser("remember")
    s.add_argument("merchant")
    s.add_argument("preferred")
    s.add_argument("--note", default="")
    s = sub.add_parser("import")
    s.add_argument("source")
    s.add_argument("--kind", choices=["paper", "digital", "unknown"], default="unknown")
    s = sub.add_parser("process", help="Preview one complete source. Only --apply commits changes.")
    s.add_argument("file", help="Relative path in inbox or pending")
    s.add_argument("items", help="Private UTF-8 JSON observations, see references/protocol.md")
    s.add_argument("--expect-sha", help="Require the same receipt bytes seen before rendering")
    s.add_argument("--apply", action="store_true")
    return p


if __name__ == "__main__":
    os.umask(0o077)
    try:
        print(st.encode(run(parser().parse_args())))
    except Exception as exc:
        print(json.dumps({"error": str(exc), "type": type(exc).__name__}, ensure_ascii=False))
        sys.exit(1)
