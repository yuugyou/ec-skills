"""One complete image or PDF per operation. Codex supplies visual observations."""

from __future__ import annotations

import os
import re
import tempfile
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import ledger
import state as st

SHEETS = ("差旅交通", "接待费（含自食玩）")
FIELDS = {
    "id",
    "date",
    "merchant",
    "category",
    "amount",
    "kind",
    "sheet",
    "time",
    "number",
    "location",
    "question",
    "decision",
    "confirm_month",
    "foreign_amount",
    "currency",
    "rate",
}
REQUIRED = ("date", "merchant", "category", "amount", "kind", "sheet")


def positive(x):
    return type(x) in (int, float) and Decimal(str(x)).is_finite() and x > 0


def valid(t):
    if t.get("question"):
        return t["question"]
    missing = [k for k in REQUIRED if not t.get(k)]
    if missing:
        return "请确认 " + ", ".join(missing)
    try:
        if date.fromisoformat(t["date"]).isoformat() != t["date"]:
            return "请使用 YYYY-MM-DD"
    except (TypeError, ValueError):
        return "请确认交易日期"
    if t["sheet"] not in SHEETS:
        return "超出两个指定工作表，请确认归类"
    if t["kind"] not in ("paper", "digital"):
        return "请确认纸质原件还是电子凭证"
    if not positive(t["amount"]):
        return "请确认含税金额"
    if any(t.get(k) is not None for k in ("foreign_amount", "currency", "rate")):
        if (
            not positive(t.get("foreign_amount"))
            or not positive(t.get("rate"))
            or not t.get("currency")
        ):
            return "请补充原币金额、币种和适用汇率"
        if Decimal(str(t["foreign_amount"])) * Decimal(str(t["rate"])) != Decimal(str(t["amount"])):
            return "请核对未舍入的日元换算金额"
    elif int(t["amount"]) != t["amount"]:
        return "请确认日元金额"
    return None


def match(t, row):
    if row.get("amount") is None:
        return False
    if abs(t["amount"] - row["amount"]) > 0.001:
        return False
    try:
        delta = abs((date.fromisoformat(t["date"]) - date.fromisoformat(row["date"])).days)
    except (TypeError, ValueError):
        return False
    return delta == 0 or (delta == 1 and st.norm(t["merchant"]) == st.norm(row["merchant"]))


def same_entry(t, row):
    return (
        t.get("date") == row.get("date")
        and t.get("sheet") == row.get("sheet")
        and st.norm(t.get("merchant")) == st.norm(row.get("merchant"))
        and match(t, row)
    )


def archive_name(items, src, digest):
    dates = sorted(t["date"] for t in items if t.get("date"))
    if any(valid(t) for t in items):
        return f"凭证_{digest[:16]}{src.suffix}"
    if not dates or any(t.get("amount") is None for t in items):
        return f"凭证_{digest[:16]}{src.suffix}"
    start, end = dates[0].replace("-", ""), dates[-1].replace("-", "")[:6]
    if len(items) == 1:
        prefix = start + "_" + st.clean(items[0].get("merchant") or "凭证")
    else:
        prefix = start[:6] + (("-" + end) if start[:6] != end else "") + f"_{len(items)}笔"
    amount = sum(Decimal(str(t["amount"])) for t in items)
    total = format(amount, "f")
    if "." in total:
        total = total.rstrip("0").rstrip(".")
    return f"{prefix}_{total}JPY{src.suffix}"


def destination(root, src, items, previous, digest):
    statuses = {t["status"] for t in items}
    if "pending" in statuses:
        if src.parent == root / st.WAIT:
            return src
        return st.unique(st.safe(root, st.WAIT) / src.name)
    months = {
        t["date"][:7]
        for t in items
        if isinstance(t.get("date"), str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", t["date"])
    }
    if statuses == {"duplicate"}:
        folder = st.DUP
    elif statuses.issubset({"duplicate", "excluded"}):
        folder = st.SKIP
    elif len(months) == 1:
        folder = st.DONE + "/" + next(iter(months)).replace("-", "/")
    else:
        folder = st.DONE + "/跨月"
    named = [t for t in items if t["status"] in ("posted", "ready")] or items
    name = previous.get("reserved") or archive_name(named, src, digest)
    dest = st.safe(root, Path(folder) / name)
    if previous.get("reserved") and dest.exists():
        raise ValueError("预留的电子凭证文件名已被占用，请先核对")
    return st.unique(dest)


def validate_input(raw):
    if not isinstance(raw, list) or not raw:
        raise ValueError("每份文件需要完整且非空的交易列表")
    seen = set()
    for t in raw:
        if not isinstance(t, dict) or set(t) - FIELDS:
            raise ValueError("未知字段，请检查交易输入格式")
        ident = t.get("id")
        if not isinstance(ident, str) or not ident.strip() or ident in seen:
            raise ValueError("每笔交易必须有唯一且稳定的字符串 id")
        seen.add(ident)
        if t.get("decision") not in (None, "new", "duplicate", "exclude"):
            raise ValueError("无效的人工决策")
        if type(t.get("confirm_month", False)) is not bool:
            raise ValueError("confirm_month 必须为布尔值")
        for k, v in t.items():
            if k in ("amount", "foreign_amount", "rate", "confirm_month") or v is None:
                continue
            if (
                not isinstance(v, str)
                or len(v) > 500
                or v.lstrip().startswith(("=", "+", "-", "@"))
            ):
                raise ValueError("文本无效或可能被解释为公式，请核对 " + k)
            t[k] = v.strip()


def classify(raw, previous, kind, rows, logs, digest):
    validate_input(raw)
    old = {t["id"]: t for t in previous.get("items", [])}
    if old and set(old) != {t["id"] for t in raw}:
        raise ValueError("续办必须沿用原文件全部交易 id，请查看 pending")
    posted = [t for event in logs for t in event["items"] if t["status"] == "posted"]
    exact = [
        event
        for event in logs
        if event["sha256"] == digest and all(t["status"] != "pending" for t in event["items"])
    ]
    result = []
    for t in raw:
        ident = t["id"]
        if ident in old and old[ident]["status"] != "pending":
            frozen = old[ident]
            if frozen["status"] == "posted" and not any(same_entry(frozen, r) for r in rows):
                raise ValueError("已写入交易与当前台账不一致，请先核对")
            result.append(frozen)
            continue
        if kind and t.get("kind") and kind != t["kind"]:
            raise ValueError("文件夹与凭证类型不一致，请确认并放入正确目录")
        t["kind"] = kind or t.get("kind")
        if t.get("decision") == "exclude" and not t.get("question"):
            t["status"] = "excluded"
        elif t.get("decision") == "duplicate" and not t.get("question"):
            t["status"] = "duplicate"
        elif reason := valid(t):
            t.update(status="pending", question=reason)
        else:
            candidates = [r for r in rows if match(t, r)]
            within = [r for r in result if r.get("status") in ("ready", "posted") and match(t, r)]
            prior = [r for r in posted if match(t, r)]
            proven = any(
                same_entry(t, r) and r["status"] == "posted" for e in exact for r in e["items"]
            )
            strong = any(
                same_entry(t, r)
                and t.get("number")
                and r.get("number") == t["number"]
                and t.get("time")
                and r.get("time") == t["time"]
                for r in prior
            )
            conflict = any(not any(same_entry(p, r) for r in rows) for p in prior)
            if t.get("decision") == "new":
                t["status"] = "ready"
            elif (proven or strong) and not conflict and any(same_entry(t, r) for r in candidates):
                t["status"] = "duplicate"
            elif candidates or within or prior or exact:
                why = "历史记录与 Excel 有差异" if conflict else "可能已录入或与同批票据重复"
                t.update(
                    status="pending",
                    question=why + "，请核对票号、时间并选择新增或跳过",
                    candidates=candidates[:10],
                )
            else:
                t["status"] = "ready"
        result.append(t)
    return result


def process(root, config, source, raw, apply=False, expected=None):
    book = st.safe(root, config["workbook"])
    src = st.safe(root, source)
    key = st.rel(root, src)
    if key not in st.files(root):
        raise ValueError("请选择未录入或待确认目录中的受支持文件")
    previous = st.read(st.safe(root, "agent_data/pending.json")).get(key, {})
    if src.is_relative_to(root / st.WAIT) and not previous:
        raise ValueError("待确认文件缺少对应记录，请检查同步和文件名")
    digest, before = st.sha(src), st.sha(book)
    if expected and expected != digest:
        raise ValueError("识别后原件已变化，请重新查看")
    if previous and (previous["sha256"] != digest or previous["book"] != config["workbook"]):
        raise ValueError("待确认原件或台账已更换，请核对")
    folder = Path(key).parts[2]
    kind = previous.get("kind") or {"纸质": "paper", "电子": "digital"}.get(folder)
    logs = [e for e in st.history(root) if e["book"] == config["workbook"]]
    sheets = ledger.read(book)
    rows = [r for sheet in sheets.values() for r in sheet.entries]
    items = classify(raw, previous, kind, rows, logs, digest)
    for t in items:
        if t["status"] != "ready":
            continue
        d = date.fromisoformat(t["date"])
        for b in sheets[t["sheet"]].blocks:
            if (
                b["conflict"]
                and (d.year, d.month) in b["dates"]
                and (len(b["dates"]) > 1 or not t.get("confirm_month"))
            ):
                t.update(
                    status="pending",
                    question=f"第 {b['row']} 行月份标题与实际日期冲突，请确认归属月份",
                )
                break
    for t in items:
        if t["status"] == "pending":
            t["ref"] = digest[:10] + "/" + t["id"]
    new = [t for t in items if t["status"] == "ready"]
    dst = destination(root, src, items, previous, digest)
    reserved = previous.get("reserved")
    if any(t["kind"] == "digital" for t in new) and dst.parent == root / st.WAIT:
        # A later clarification can change the total. Keep the Excel evidence reference stable.
        reserved = reserved or f"凭证_{digest[:20]}{src.suffix}"
    for t in new:
        t["evidence"] = (
            f"{date.fromisoformat(t['date']).month}月份領収書"
            if t["kind"] == "paper"
            else reserved or dst.name
        )
    tx = uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    plan = dict(
        tx=tx,
        at=now.isoformat(),
        book=config["workbook"],
        source=key,
        original=previous.get("original", key),
        kind=kind,
        sha256=digest,
        file=st.rel(root, dst),
        reserved=reserved,
        items=items,
        before=before,
        after=before,
        added=[t["id"] for t in new],
        backup=None,
    )
    if not apply:
        # Use the exact allocator on the in-memory sheets. No ledger or archive mutation.
        for t in new:
            t["proposed_row"] = sheets[t["sheet"]].add(t)
        return dict(plan, preview=True)
    journal = st.safe(root, "agent_data/transaction.json")
    if new:
        st.ledger_ready(book)
        backup = st.safe(root, "backups") / (
            now.strftime("%Y%m%dT%H%M%SZ") + "_" + tx[:10] + ".xlsx"
        )
        with tempfile.TemporaryDirectory(prefix=".receipt-", dir=book.parent) as tmp:
            staged = Path(tmp) / "verified.xlsx"
            indices = ledger.append(book, staged, new)
            for t, index in zip(new, indices, strict=True):
                t.update(status="posted", row=index)
            os.chmod(staged, book.stat().st_mode & 0o777)
            plan.update(after=st.sha(staged), backup=st.rel(root, backup))
            st.copy_new(book, backup, before)
            st.ledger_ready(book)
            if st.sha(src) != digest or st.sha(book) != before:
                raise ValueError("凭证或台账已改变，请重新预览")
            st.save(journal, plan)
            os.replace(staged, book)
    else:
        if st.sha(book) != before or st.sha(src) != digest:
            raise ValueError("凭证或台账已改变，请重新预览")
        st.save(journal, plan)
    st.finish(root, plan)
    return plan
