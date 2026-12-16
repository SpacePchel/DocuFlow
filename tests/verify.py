"""Unmodified extraction, decisions and readback use isolated databases."""

import json
import platform
import sys
import time
from collections import Counter

import jsonschema
from openpyxl import load_workbook
from sqlalchemy import create_engine, text

from app.config import ROOT, url
from app.schema import Invoice
from tests.expected import APPROVE, COLUMNS, EXPECTED, HEAD, PROBLEMS
from tests.pilot import ready, sample
from tests.support import fresh, serve

DOCS = ROOT / "docs"


def dump(name, data):
    (DOCS / name).write_text(
        json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8"
    )


def compare(n, raw):
    exp = EXPECTED[n]
    failed = []
    counts = {}
    for i, k in enumerate(HEAD):
        actual = raw[k]["value"] if raw else None
        if actual != exp[i]:
            failed.append([k, actual, exp[i]])
        if exp[i] is not None:
            counts[k] = [int(actual == exp[i]), 1]
    observed = [tuple(row[k]["value"] for k in COLUMNS) for row in raw["lines"]] if raw else []
    correct = sum((Counter(observed) & Counter(exp[-1])).values())
    counts["lines"] = [correct, max(len(observed), len(exp[-1]))]
    if Counter(observed) != Counter(exp[-1]):
        failed.append(["lines", observed, exp[-1]])
    if raw and raw["currency"]["value"] != "RUB":
        failed.append(["currency", raw["currency"]["value"], "RUB"])
    return failed, counts


def add(group, counts):
    for k, (a, b) in counts.items():
        current = group.setdefault(k, [0, 0])
        current[0] += a
        current[1] += b


def send(http, n):
    f = sample(n)
    r = http.post("/api/documents", files={"file": (f.name, f.read_bytes())})
    r.raise_for_status()
    return r.json()


def benchmark(output):
    db = fresh("score")
    report = {
        "system": platform.platform(),
        "python": sys.version.split()[0],
        "command": "python -m tests.verify " + ("--first" if output == "first.json" else "--measure"),
        "manual_changes": 0,
        "scores": {},
        "files": {},
    }
    schema = Invoice.model_json_schema()
    dump("invoice-v1.schema.json", schema)
    validate = jsonschema.Draft202012Validator(schema)
    with serve(db) as (_, http):
        for n in range(1, 13):
            start = time.perf_counter()
            result = send(http, n)
            row = ready(http, result["id"])
            elapsed = round(time.perf_counter() - start, 3)
            raw = http.get("/api/documents/" + row["id"] + "/raw").json()
            method = "failed"
            if raw:
                validate.validate(raw)
                method = raw["vendor"]["method"]
            errors, counts = compare(n, raw)
            if n not in (9, 10):
                for group in (
                    "all",
                    method,
                    "tuning" if n <= 4 else "check",
                    method + ("-tuning" if n <= 4 else "-check"),
                ):
                    add(report["scores"].setdefault(group, {}), counts)
            states = {k: raw[k]["state"] for k in HEAD if raw and raw[k]["value"] is None}
            report["files"][f"D{n:02}"] = dict(
                seconds=elapsed,
                engine=method,
                errors=errors,
                status=row["processing"],
                states=states,
                issues=row.get("issues"),
                counts=counts,
                identical=result["duplicate"],
                linked=bool(row.get("other")),
                failure=row["error"],
            )
            print(n, elapsed, method, states, str(errors)[:150], flush=True)
            dump(output, report)
    return report


def verify_xlsx(path, ids, db):
    book = load_workbook(path)
    assert book.sheetnames == ["Реестр", "Позиции"]
    invoices, lines = book.worksheets
    assert (invoices.max_row, lines.max_row) == (5, 11)
    assert all(s.freeze_panes and s.auto_filter.ref for s in book)
    mapping = {ids[n]: n for n in APPROVE}
    with create_engine(url(db)).connect() as con:
        registry = {
            str(r.id): r.snapshot for r in con.execute(text("SELECT id,snapshot FROM registry"))
        }
    assert registry.keys() == mapping.keys()
    values = {}
    for ident, vendor, num, day, amount, currency, version in list(invoices.rows)[1:]:
        did = ident.value
        n = mapping[did]
        assert [c.data_type for c in (ident, vendor, num, day, amount, currency, version)] == list(
            "sssdnss"
        )
        assert currency.value == "RUB" and version.value == "R1"
        assert (
            vendor.value,
            num.value,
            day.value.date().isoformat(),
            round(amount.value * 100),
        ) == EXPECTED[n][:4]
        assert tuple(registry[did][k]["value"] for k in HEAD) == EXPECTED[n][:4]
        values[did] = round(amount.value * 100)
    grouped = {k: [] for k in mapping}
    for ident, code, name, qty, price, amount in list(lines.rows)[1:]:
        assert [c.data_type for c in (ident, code, name, qty, price, amount)] == list("sssnnn")
        grouped[ident.value].append(
            (code.value, name.value, qty.value, round(price.value * 100), round(amount.value * 100))
        )
    for did, n in mapping.items():
        assert grouped[did] == EXPECTED[n][-1]
        assert grouped[did] == [tuple(r[k]["value"] for k in COLUMNS) for r in registry[did]["lines"]]
        assert values[did] == sum(line[-1] for line in grouped[did])
    assert sum(values.values()) == 3297650
    book.close()
    return {
        "invoice_rows": len(values),
        "line_rows": sum(map(len, grouped.values())),
        "invoice_cents": sum(values.values()),
        "line_cents": sum(r[-1] for lines in grouped.values() for r in lines),
        "typed_and_linked": True,
    }


def full():
    db = fresh("registry")
    out = {"command": "python -m tests.verify", "database": db, "files": {}}
    start = time.perf_counter()
    with serve(db) as (_, http):
        result = {n: send(http, n) for n in range(1, 13)}
        ids = {n: r["id"] for n, r in result.items()}
        assert len(set(ids.values())) == 11 and result[9]["duplicate"] and ids[9] == ids[2]
        for n, did in ids.items():
            row = ready(http, did)
            if n == 9:
                out["files"]["D09"] = {"action": "exact", "id": did}
                continue
            assert row["processing"] == "ready", (n, row["error"])
            errors, _ = compare(n, row["doc"])
            assert not errors, (n, errors)
            if n == 5:
                assert row["total"] == 1180000 and row["calculated"] == 1130000
            if n in (6, 7, 8):
                field = row["doc"][PROBLEMS[n]]
                assert field["value"] is None and field["state"] == (
                    "unreadable" if n == 8 else "missing"
                )
            if n in (3, 5, 6, 7, 8):
                wrong = http.post(
                    f"/api/documents/{did}/action",
                    json={
                        "version": row["version"],
                        "action": "edit",
                        "path": PROBLEMS[n],
                        "value": {3: "1800", 5: "11300", 6: "046", 7: "7000", 8: "27.01.2027"}[n],
                        "reason": "Тест подгонки",
                    },
                )
                assert wrong.status_code == 409, (n, wrong.status_code)
            path = f"/api/documents/{did}/action"
            issues = row["issues"]
            if n in APPROVE:
                assert not issues, (n, issues)
                action = "approve"
            elif n == 10:
                assert row["other"] and row["other"]["id"] == ids[2]
                assert row["total"] == row["other"]["current_data"]["total"]["value"]
                assert all(
                    a[k]["value"] == b[k]["value"]
                    for a, b in zip(
                        row["doc"]["lines"], row["other"]["current_data"]["lines"], strict=True
                    )
                    for k in COLUMNS
                )
                action = "duplicate"
            else:
                assert any(i["path"] == PROBLEMS[n] for i in issues), (n, issues)
                assert (
                    http.post(path, json={"version": row["version"], "action": "approve"}).status_code
                    == 409
                )
                action = "clarify"
            response = http.post(
                path,
                json={
                    "version": row["version"],
                    "action": action,
                    "reason": issues[0]["reason"] if issues else "",
                },
            )
            response.raise_for_status()
            out["files"][f"D{n:02}"] = dict(id=did, action=response.json()["decision"], issues=issues)
            dump("results.json", out)
        selected = [r["id"] for r in http.get("/api/documents").json() if r["decision"] == "approved"]
        assert len(selected) == 4
        file = http.get("/api/registry.xlsx", params={"ids": ",".join(selected)})
        file.raise_for_status()
        path = DOCS / "register.xlsx"
        path.write_bytes(file.content)
        out["excel"] = verify_xlsx(path, ids, db)
    out["seconds"] = round(time.perf_counter() - start, 2)
    dump("results.json", out)
    print("Registry OK", out["excel"], out["seconds"], flush=True)


if __name__ == "__main__":
    if "--first" in sys.argv:
        if not (DOCS / "first.json").exists():
            benchmark("first.json")
        else:
            raise RuntimeError("The initial run is immutable.")
    else:
        if "--measure" in sys.argv:
            benchmark("recognition.json")
        full()
