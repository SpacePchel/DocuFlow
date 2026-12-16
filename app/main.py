import json
from contextlib import asynccontextmanager
from copy import deepcopy
from hashlib import sha256
from threading import Event, Thread
from typing import Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .book import export
from .config import DATA, ROOT
from .db import engine, event, query
from .delivery import dispatch, enqueue
from .exchange import router
from .extract import normalize
from .rules import LABELS, check, field, natural_key
from .worker import loop

LIMIT = 12 * 1024 * 1024


@asynccontextmanager
async def lifespan(app):
    DATA.mkdir(parents=True, exist_ok=True)
    stop = Event()
    worker = Thread(target=loop, args=(stop,), daemon=True)
    worker.start()
    courier = Thread(target=dispatch, args=(stop,), daemon=True)
    courier.start()
    yield
    stop.set()
    worker.join(2)
    courier.join(2)
    engine.dispose()


app = FastAPI(title="DocuFlow", version="1.1", lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def local_requests(request: Request, call_next):
    if request.method == "POST":
        if request.headers.get("origin", str(request.base_url).rstrip("/")) != str(
            request.base_url
        ).rstrip("/"):
            return Response(status_code=403)
        if (
            not request.headers.get("content-length", "").isdigit()
            or int(request.headers["content-length"]) > LIMIT + 32768
        ):
            return Response('{"detail":"Лимит файла — 12 МБ"}', 413, media_type="application/json")
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = (
        "no-store" if request.url.path.startswith("/api") else "no-cache"
    )
    return response


def error(message, code=409):
    raise HTTPException(code, message)


@app.post("/api/documents")
def upload(file: UploadFile = File(...), training: bool = False):
    data = file.file.read(LIMIT + 1)
    if len(data) > LIMIT:
        error("Лимит файла — 12 МБ", 413)
    digest = sha256(data).hexdigest()
    did = uuid4()
    name = (file.filename or "Документ").replace("\\", "/").split("/")[-1][:180]
    mime = next(
        (
            v
            for k, v in [
                (b"%PDF-", "application/pdf"),
                (b"\xff\xd8\xff", "image/jpeg"),
                (b"\x89PNG\r\n\x1a\n", "image/png"),
            ]
            if data.startswith(k)
        ),
        "application/octet-stream",
    )
    with engine.begin() as db:
        key = str(did) + ".bin"
        row = query(
            db,
            """INSERT INTO documents (id,sha,filename,original,mime,training,tariff)
            VALUES(:id,:sha,:name,:path,:mime,:training,(SELECT version FROM tariffs WHERE active)) ON CONFLICT (sha) DO NOTHING RETURNING id""",
            id=did,
            sha=digest,
            name=name,
            path=key,
            mime=mime,
            training=training,
        ).first()
        if not row:
            did = query(db, "SELECT id FROM documents WHERE sha=:sha", sha=digest).one()["id"]
            event(db, did, "Точный повтор файла", filename=name)
            return {"id": did, "duplicate": True}
        with (DATA / key).open("xb") as out:
            out.write(data)
        event(db, did, "Файл загружен", filename=name)
    return {"id": did, "duplicate": False}


def fetch(db, did, lock=False):
    row = query(
        db,
        "SELECT d.*,t.data AS tariff_data FROM documents d JOIN tariffs t ON t.version=d.tariff WHERE d.id=:id"
        + (" FOR UPDATE OF d" if lock else ""),
        id=did,
    ).first()
    if not row:
        error("Документ не найден", 404)
    return row


def match(db, row):
    if not row["invoice_key"] or row["decision"] == "approved":
        return None
    other = query(
        db,
        """SELECT id,filename,current_data,decision FROM documents WHERE invoice_key=:key
        AND id<>:id AND decision NOT IN ('rejected','duplicate')
        AND (created<:created OR decision='approved')
        ORDER BY (decision='approved') DESC, created LIMIT 1""",
        key=row["invoice_key"],
        id=row["id"],
        created=row["created"],
    ).first()
    return dict(other) if other else None


def card(db, row, detail=False):
    doc = row["current_data"]
    data = {
        k: row[k]
        for k in (
            "id",
            "filename",
            "mime",
            "processing",
            "decision",
            "version",
            "training",
            "error",
            "attempt",
            "created",
        )
    }
    if doc:
        data.update({k: doc[k]["value"] for k in ("number", "date", "vendor", "total")})
        other = match(db, row) if detail else row["has_prior"]
        result = check(doc, row["tariff_data"])
        if other:
            result["issues"].insert(0, dict(path="number", reason="Возможный дубль по реквизитам"))
        data.update(result)
        if detail:
            data.update(doc=doc, other=other)
    if detail:
        data["events"] = [
            dict(e)
            for e in query(
                db,
                """SELECT at,actor,action,detail FROM events
            WHERE document_id=:id ORDER BY id DESC""",
                id=row["id"],
            )
        ]
    return data


@app.get("/api/documents")
def listing():
    with engine.connect() as db:
        rows = query(
            db,
            """SELECT d.id,d.filename,d.mime,d.processing,d.decision,d.version,
          d.training,d.error,d.attempt,d.created,d.current_data,t.data AS tariff_data,
          d.decision <> 'approved' AND EXISTS (
            SELECT 1 FROM documents p WHERE p.invoice_key=d.invoice_key AND p.id<>d.id
            AND p.decision NOT IN ('rejected','duplicate')
            AND (p.created<d.created OR p.decision='approved')) AS has_prior
          FROM documents d JOIN tariffs t ON t.version=d.tariff ORDER BY d.created DESC""",
        )
        return [card(db, r) for r in rows]


@app.get("/api/documents/{did}")
def document(did: UUID):
    with engine.connect() as db:
        return card(db, fetch(db, did), True)


@app.get("/api/documents/{did}/source")
def source(did: UUID):
    with engine.connect() as db:
        row = fetch(db, did)
        return FileResponse(DATA / row["original"], media_type=row["mime"])


@app.get("/api/documents/{did}/raw")
def raw(did: UUID):
    with engine.connect() as db:
        return fetch(db, did)["raw"]


class Action(BaseModel):
    version: int
    action: Literal["edit", "approve", "clarify", "reject", "duplicate", "retry"]
    reason: str = Field(default="", max_length=800)
    path: str = Field(
        default="",
        pattern=r"^(?:|number|vendor|date|total|currency|lines\.[0-9]{1,3}\.(?:name|code|qty|price|amount))$",
    )
    value: str = Field(default="", max_length=160)


@app.post("/api/documents/{did}/action")
def decide(did: UUID, body: Action):
    with engine.begin() as db:
        row = fetch(db, did, True)
        if row["version"] != body.version:
            error("Версия изменилась в другом окне. Черновик сохранён. Обновите данные.")
        if row["decision"] != "pending":
            error("Решение уже принято")
        actor = "Бухгалтер"
        if body.action == "retry" and row["processing"] == "failed":
            query(
                db,
                "UPDATE documents SET processing='queued',failures=0,error=NULL,version=version+1 WHERE id=:id",
                id=did,
            )
            event(db, did, "Повтор вручную", actor)
        elif row["processing"] != "ready":
            error("Документ не готов")
        elif body.action == "edit":
            if not body.reason.strip() or not body.path or not body.value.strip():
                error("Заполните значение и причину", 422)
            doc = deepcopy(row["current_data"])
            try:
                f = field(doc, body.path)
                if f["state"] in ("missing", "unreadable"):
                    error("На оригинале нет читаемого значения. Запросите уточнение.")
                k = body.path.split(".")[-1]
                new = normalize(k, body.value)
            except (ValueError, KeyError, IndexError):
                error("Проверьте значение и формат поля", 422)
            if new == f["value"]:
                error("Значение не изменилось", 422)
            original = field(row["raw"], body.path)
            if (
                original["value"] is not None
                and original["method"] == "text"
                and new != original["value"]
            ):
                error("В текстовом слое напечатано другое значение. Запросите уточнение.")
            event(
                db,
                did,
                "Исправление · " + LABELS[k],
                actor,
                path=body.path,
                old=f["value"],
                new=new,
                reason=body.reason.strip(),
                page=f["page"],
                box=f["box"],
            )
            f.update(value=new, state="ok", review=False, method="manual")
            new_key = natural_key(doc)
            if new_key and new_key != row["invoice_key"]:
                query(db, "SELECT pg_advisory_xact_lock(hashtextextended(:k,0))", k=new_key)
            query(
                db,
                """UPDATE documents SET current_data=CAST(:doc AS jsonb),invoice_key=:key,
                version=version+1 WHERE id=:id""",
                id=did,
                doc=json.dumps(doc),
                key=new_key,
            )
        else:
            doc = row["current_data"]
            if row["invoice_key"]:
                query(db, "SELECT pg_advisory_xact_lock(hashtextextended(:k,0))", k=row["invoice_key"])
            other = match(db, row)
            reason = body.reason.strip()
            if body.action == "approve":
                result = check(doc, row["tariff_data"])
                if result["issues"] or other or not natural_key(doc):
                    error("Сначала устраните расхождения или проверьте дубль")
                try:
                    query(
                        db,
                        """INSERT INTO registry (id,invoice_key,snapshot,tariff)
                       SELECT id,invoice_key,current_data,tariff FROM documents WHERE id=:id""",
                        id=did,
                    )
                except IntegrityError:
                    error("Такой счёт уже в реестре")
                enqueue(db, did)
                decision, title = "approved", "Добавлено в реестр"
            elif body.action == "duplicate" and other:
                decision, title = "duplicate", "Отмечен повтор"
                reason = str(other["id"])
            elif body.action in ("clarify", "reject") and reason:
                decision, title = (
                    ("clarify", "Запрошено уточнение · локально")
                    if body.action == "clarify"
                    else ("rejected", "Отклонено")
                )
            else:
                error("Проверьте действие и причину", 422)
            query(
                db,
                "UPDATE documents SET decision=:d,version=version+1 WHERE id=:id",
                id=did,
                d=decision,
            )
            event(db, did, title, actor, reason=reason)
        return card(db, fetch(db, did), True)


@app.get("/api/registry.xlsx")
def book(ids: str):
    try:
        selected = list(dict.fromkeys(UUID(i) for i in ids.split(",")))
    except ValueError:
        error("Выберите счета", 422)
    with engine.connect() as db:
        records = query(
            db,
            "SELECT id,snapshot,tariff FROM registry WHERE id=ANY(:ids) ORDER BY approved",
            ids=selected,
        ).all()
        if len(records) != len(selected):
            error("Состав реестра изменился")
        body = export([(r["id"], r["snapshot"], r["tariff"]) for r in records])
    return Response(
        body,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="DocuFlow.xlsx"'},
    )


app.include_router(router)
app.mount("/", StaticFiles(directory=ROOT / "dist", html=True, check_dir=False))
