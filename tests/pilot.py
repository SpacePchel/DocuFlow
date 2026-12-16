import time
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from app.config import DB


def sample(n):
    directory = Path("fixtures")
    name = (directory / "index.txt").read_text().splitlines()[n - 1].split()[1]
    return directory / "examples" / name


def ready(api, did):
    for _ in range(260):
        card = api.get("/api/documents/" + did).json()
        if card["processing"] in ("failed", "ready"):
            return card
        time.sleep(0.5)
    raise TimeoutError


def pilot(api, n):
    path = sample(n)
    r = api.post("/api/documents", files={"file": (path.name, path.read_bytes())})
    r.raise_for_status()
    did = r.json()["id"]
    row = ready(api, did)
    assert row["processing"] == "ready", row["error"]
    print(n, row["number"], row["vendor"], row["date"], row["total"], row["issues"], flush=True)
    assert not row["issues"]
    assert row["decision"] == "pending"
    r = api.post(f"/api/documents/{did}/action", json={"action": "approve", "version": row["version"]})
    assert r.is_success, r.text[:160]
    r = api.get("/api/registry.xlsx", params={"ids": did})
    r.raise_for_status()
    book = load_workbook(BytesIO(r.content))
    (Path(".local") / f"pilot-{n}.xlsx").write_bytes(r.content)
    main, lines = book.worksheets
    number, total, count = {1: ("041", 5300, 2), 2: ("042", 11300, 3), 4: ("044", 3876.5, 2)}[n]
    assert main.max_row == 2 and main["C2"].value == number and main["C2"].data_type == "s"
    assert main["D2"].is_date and main["E2"].value == total
    assert lines.max_row == count + 1 and sum(r[5].value for r in list(lines.rows)[1:]) == total
    assert all(r[0].value == did for r in list(lines.rows)[1:])
    print("Excel OK", number, total, count, flush=True)


if __name__ == "__main__":
    import sys

    from fastapi.testclient import TestClient

    from app.main import app

    assert DB.startswith("docuflow_pilot")
    with TestClient(app) as api:
        for i in sys.argv[1:]:
            pilot(api, int(i))
