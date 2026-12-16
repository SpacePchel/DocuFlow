"""Durable outbox. Worker leases expire on process loss. No network calls under a DB lock."""

import logging
from uuid import uuid4

from . import book
from .config import DATA
from .connectors import Problem, Temporary, exchange, payload, unseal
from .db import engine, event, query

WORKBOOK = DATA / "DocuFlow.xlsx"
LOG = logging.getLogger(__name__)


def enqueue(db, did):
    query(
        db,
        """INSERT INTO deliveries(generation,kind,invoice,state)
        SELECT generation,kind,:id,'queued' FROM destinations WHERE automatic FOR SHARE
        ON CONFLICT DO NOTHING""",
        id=did,
    )


def claim():
    with engine.begin() as db:
        # Serialize just the claim across processes, then allow unrelated targets to continue.
        query(db, "SELECT pg_advisory_xact_lock(1860321)")
        return query(
            db,
            """WITH next AS (
            SELECT j.invoice,j.generation,d.secret FROM deliveries j
            JOIN destinations d USING(generation)
            WHERE j.state IN ('queued','running') AND j.available<=now()
            AND NOT EXISTS(SELECT 1 FROM deliveries l WHERE l.generation=j.generation
               AND l.state='running' AND l.available>now())
            ORDER BY j.available LIMIT 1 FOR UPDATE OF j,d SKIP LOCKED)
            UPDATE deliveries j SET state='running',token=gen_random_uuid(),tries=tries+1,
            available=now()+interval '3 minutes',updated=clock_timestamp(),note=''
            FROM next WHERE j.generation=next.generation AND j.invoice=next.invoice
            RETURNING j.*,next.secret""",
        ).first()


def write_excel(token):
    with engine.connect() as db:
        rows = query(db, "SELECT id,snapshot,tariff FROM registry ORDER BY approved,id")
        data = book.export([(r["id"], r["snapshot"], r["tariff"]) for r in rows])
    temp = WORKBOOK.with_suffix("." + str(uuid4()) + ".tmp")
    try:
        temp.write_bytes(data)
        with engine.begin() as db:
            if query(
                db,
                "SELECT invoice FROM deliveries WHERE token=:t AND state='running' FOR UPDATE",
                t=token,
            ).first():
                temp.replace(WORKBOOK)
    finally:
        temp.unlink(missing_ok=True)


def deliver(job):
    state, note, delay = "done", "", 0
    try:
        if job["kind"] == "excel":
            write_excel(job["token"])
        else:
            with engine.connect() as db:
                row = query(
                    db, "SELECT id,snapshot,tariff FROM registry WHERE id=:i", i=job["invoice"]
                ).one()
            exchange(job["kind"], unseal(job["secret"]), "send", payload(row))
    except (Temporary, OSError) as exc:
        note = (
            str(exc)
            if isinstance(exc, Temporary)
            else "Закройте книгу Excel и проверьте доступ к папке"
        )
        delay = (3, 12, 60, 180)[job["tries"] - 1] if job["tries"] < 5 else 0
        state = "queued" if delay else "failed"
    except Problem as exc:
        state, note = "failed", str(exc)
    except Exception as exc:
        LOG.warning("Delivery stopped (%s)", type(exc).__name__)
        state, note = "failed", "Проверьте подключение и формат ответа сервиса"
    with engine.begin() as db:
        changed = query(
            db,
            """UPDATE deliveries SET state=:s,updated=clock_timestamp(),token=NULL,
            available=now()+:seconds * interval '1 second',note=:note
            WHERE token=:token AND state='running' RETURNING invoice""",
            token=job["token"],
            s=state,
            seconds=delay,
            note=note,
        ).first()
        if changed:
            event(
                db,
                job["invoice"],
                {"done": "Счёт выгружен", "queued": "Повтор выгрузки", "failed": "Сбой выгрузки"}[
                    state
                ],
                channel=job["kind"],
                attempt=job["tries"],
                note=note,
            )


def dispatch(stop):
    while not stop.is_set():
        try:
            job = claim()
            if job:
                deliver(job)
                continue
        except Exception as exc:
            LOG.warning("Queue unavailable (%s)", type(exc).__name__)
            stop.wait(3)
        stop.wait(1)
