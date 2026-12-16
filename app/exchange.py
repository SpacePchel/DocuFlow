import csv
import json
from io import StringIO
from typing import Literal, NoReturn
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import prices
from .book import export
from .connectors import Problem, configuration, exchange, payload, seal, unseal
from .db import engine, query
from .delivery import WORKBOOK

router = APIRouter(prefix="/api/exchange")
Kind = Literal["excel", "sheets", "onec"]
Remote = Literal["sheets", "onec"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def active(db):
    return query(db, "SELECT * FROM tariffs WHERE active").one()


def fail(msg, status=409) -> NoReturn:
    raise HTTPException(status, msg)


def target(db, kind, generation, lock=False):
    row = query(
        db, "SELECT * FROM destinations WHERE kind=:k" + (" FOR UPDATE" if lock else ""), k=kind
    ).first()
    if not row or row["generation"] != generation:
        fail("Подключение изменилось. Обновите страницу.")
    return row


@router.get("")
def overview():
    with engine.connect() as db:
        price = active(db)
        return {
            "version": price["version"],
            "source": price["source"],
            "count": len(prices.flat(price["data"])),
            "workbook": WORKBOOK.is_file(),
            "approved": query(db, "SELECT count(*) n FROM registry").one()["n"],
            "links": [
                dict(r)
                for r in query(
                    db,
                    """SELECT d.kind,d.generation,d.label,d.automatic,
            count(*) filter(where j.state='done') done, count(*) filter(where j.state='failed') failed,
            count(*) filter(where j.state in ('queued','running')) pending
            FROM destinations d LEFT JOIN deliveries j USING(generation) GROUP BY d.kind""",
                )
            ],
            "jobs": [
                dict(r)
                for r in query(
                    db,
                    """SELECT j.kind,j.invoice,j.state,j.tries,j.note,j.updated,
            r.snapshot->'vendor'->>'value' vendor,r.snapshot->'number'->>'value' number,
            r.snapshot->'total'->'value' total FROM deliveries j JOIN registry r ON j.invoice=r.id
            JOIN destinations d USING(generation)
            ORDER BY (j.state='failed') DESC,j.updated DESC LIMIT 50""",
                )
            ],
        }


def remote(kind, config, mode):
    try:
        return exchange(kind, config, mode)
    except Problem as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(422, "Проверьте доступ, адрес и формат данных сервиса") from exc


@router.post("/connect/{kind}")
def connect(
    kind: Remote,
    location: str = Form(..., max_length=512),
    username: str = Form("", max_length=160),
    password: str = Form("", max_length=512),
    key: UploadFile | None = File(None),
):
    try:
        cfg = configuration(kind, location, username, password, key.file.read(24000) if key else b"")
    except Problem as exc:
        raise HTTPException(422, str(exc)) from exc
    label = remote(kind, cfg, "check")
    with engine.begin() as db:
        if not query(
            db,
            """INSERT INTO destinations(kind,label,secret,generation)
            VALUES(:k,:label,:secret,:generation) ON CONFLICT DO NOTHING RETURNING kind""",
            k=kind,
            label=label,
            secret=seal(cfg),
            generation=uuid4(),
        ).first():
            fail("Подключение уже настроено. Обновите страницу.")
    return {"label": label}


class Change(BaseModel):
    generation: UUID
    action: Literal["send", "retry", "enable", "disable", "disconnect"]


@router.post("/links/{kind}")
def change(kind: Kind, body: Change):
    with engine.begin() as db:
        gen = body.generation
        target(db, kind, gen, True)
        if body.action in ("enable", "disable"):
            query(
                db,
                "UPDATE destinations SET automatic=:a WHERE generation=:g",
                a=body.action == "enable",
                g=gen,
            )
        elif body.action == "disconnect":
            if kind == "excel":
                fail("Локальная книга доступна всегда")
            if query(
                db,
                "SELECT 1 FROM deliveries WHERE generation=:g AND state='running' AND available>now()",
                g=gen,
            ).first():
                fail("Дождитесь завершения текущей отправки")
            query(
                db,
                "UPDATE deliveries SET state='cancelled',token=NULL WHERE generation=:g AND state IN ('queued','running','failed')",
                g=gen,
            )
            query(db, "DELETE FROM destinations WHERE generation=:g", g=gen)
        elif body.action == "retry":
            query(
                db,
                """UPDATE deliveries SET state='queued',tries=0,note='',available=now(),updated=clock_timestamp()
                WHERE generation=:g AND state='failed'""",
                g=gen,
            )
        else:
            query(
                db,
                """INSERT INTO deliveries (generation,kind,invoice,state)
                SELECT :g,:k,id,'queued' FROM registry ORDER BY approved ON CONFLICT DO NOTHING""",
                g=gen,
                k=kind,
            )
            if kind == "excel" and not WORKBOOK.exists():
                query(
                    db,
                    """UPDATE deliveries SET state='queued',tries=0,available=now()
                    WHERE generation=:g AND state='done'""",
                    g=gen,
                )
    return {"ok": True}


@router.get("/book.xlsx")
def book():
    if not WORKBOOK.exists():
        fail("Книга ещё не создана")
    return FileResponse(WORKBOOK, filename="DocuFlow.xlsx", media_type=XLSX)


@router.get("/onec.json")
def bundle():
    with engine.connect() as db:
        records = [
            payload(r) for r in query(db, "SELECT id,snapshot,tariff FROM registry ORDER BY approved")
        ]
    return Response(
        json.dumps({"invoices": records}, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": "attachment; filename=DocuFlow-1C.json"},
    )


@router.get("/template.xlsx")
def sheet_template():
    with engine.connect() as db:
        data = active(db)["data"]
    return Response(
        export([], data),
        media_type=XLSX,
        headers={"Content-Disposition": "attachment; filename=DocuFlow-Sheets.xlsx"},
    )


@router.get("/prices.xlsx")
def template():
    with engine.connect() as db:
        price = active(db)
    return Response(
        prices.template(price["data"]),
        media_type=XLSX,
        headers={"Content-Disposition": f"""attachment; filename=Price-{price["version"]}.xlsx"""},
    )


@router.post("/preview/{kind}")
def preview(
    kind: Literal["excel", "sheets", "onec", "paste"],
    pasted: str = Form("", max_length=500000),
    file: UploadFile | None = File(None),
    generation: UUID | None = Form(None),
):
    with engine.connect() as db:
        current = active(db)
        if kind in ("sheets", "onec"):
            link = target(db, kind, generation)
    try:
        if kind == "paste":
            try:
                rows = list(csv.reader(StringIO(pasted), delimiter="\t", strict=True))
            except csv.Error as exc:
                raise ValueError("Скопируйте четыре столбца вместе с заголовками") from exc
        elif kind == "excel":
            if not file:
                fail("Выберите XLSX", 422)
            rows = prices.spreadsheet(file.file.read(2_000_001))
        else:
            rows = remote(kind, unseal(link["secret"]), "prices")
        if not isinstance(rows, list) or any(not isinstance(row, list) for row in rows):
            raise ValueError("Проверьте строки прайса")
        data = prices.canonical(rows)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    diff = prices.changes(current["data"], data)
    token = uuid4()
    with engine.begin() as db:
        query(db, "DELETE FROM price_previews WHERE created < now()-interval '30 minutes'")
        if diff:
            query(
                db,
                """INSERT INTO price_previews(token,base,source,data)
                VALUES(:token,:base,:source,CAST(:data AS jsonb))""",
                token=token,
                base=current["version"],
                source={
                    "paste": "Буфер обмена",
                    "excel": "Excel",
                    "sheets": "Google Таблицы",
                    "onec": "1С",
                }[kind],
                data=json.dumps(data),
            )
    return {
        "base": current["version"],
        "token": token,
        "changes": diff,
        "count": len(prices.flat(data)),
    }


@router.post("/apply/{token}")
def apply(token: UUID):
    with engine.begin() as db:
        query(db, "SELECT pg_advisory_xact_lock(1860322)")
        item = query(
            db,
            """DELETE FROM price_previews WHERE token=:t AND created>=now()-interval '30 minutes'
                              RETURNING base,data,source""",
            t=token,
        ).first()
        if not item or item["base"] != active(db)["version"]:
            fail("Прайс изменился или истекли 30 минут. Проведите сравнение заново.")
        version = "R" + str(int(item["base"][1:]) + 1)
        query(db, "UPDATE tariffs SET active=false WHERE active")
        query(
            db,
            """INSERT INTO tariffs(version,data,source,active) VALUES(:v,CAST(:d AS jsonb),:s,true)""",
            v=version,
            d=json.dumps(dict(item["data"], version=version)),
            s=item["source"],
        )
    return {"version": version}
