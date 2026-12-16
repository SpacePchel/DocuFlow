import json
import subprocess
import sys
import time
from copy import deepcopy
from pathlib import Path
from threading import Event

import psutil

from .config import DATA, ROOT
from .db import engine, event, query
from .rules import natural_key
from .schema import Invoice

TIMEOUT = 50
MEMORY = 960 * 1024 * 1024


def run_parser(path: Path, timeout: float = TIMEOUT):
    """No database connection in the child. Bound wall clock and process tree size."""
    import tempfile

    with tempfile.TemporaryFile() as output:
        child = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-m", "app.extract", str(path)],
            cwd=ROOT,
            stdout=output,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        root = psutil.Process(child.pid)
        end = time.monotonic() + timeout
        try:
            while child.poll() is None:
                if time.monotonic() > end:
                    raise TimeoutError
                try:
                    if (
                        sum(p.memory_info().rss for p in [root, *root.children(recursive=True)])
                        > MEMORY
                    ):
                        raise MemoryError
                except psutil.NoSuchProcess:
                    pass
                time.sleep(0.15)
        finally:
            if child.poll() is None:
                try:
                    for p in root.children(recursive=True):
                        p.kill()
                except psutil.NoSuchProcess:
                    pass
                child.kill()
                child.wait()
        if child.returncode or output.tell() > 4_000_000:
            raise RuntimeError
        output.seek(0)
        data = json.load(output)
        if "error" in data:
            raise ValueError(data["error"])
        return Invoice.model_validate(data).model_dump(mode="json")


def claim():
    with engine.begin() as db:
        row = query(
            db,
            """SELECT * FROM documents WHERE processing='queued'
            OR (processing='running' AND lease<now())
            ORDER BY created FOR UPDATE SKIP LOCKED LIMIT 1""",
        ).first()
        if not row:
            return
        if row["processing"] == "running":
            event(db, row["id"], "Прервана обработка", attempt=row["attempt"])
            if row["failures"] >= 1:
                query(
                    db,
                    "UPDATE documents SET processing='failed',error='Прервана обработка',lease=NULL WHERE id=:id",
                    id=row["id"],
                )
                return
            query(db, "UPDATE documents SET failures=failures+1 WHERE id=:id", id=row["id"])
        job = query(
            db,
            """UPDATE documents SET processing='running',attempt=attempt+1,
            lease=now()+interval '65 seconds',error=NULL WHERE id=:id RETURNING *""",
            id=row["id"],
        ).one()
        event(db, job["id"], "Извлечение начато", attempt=job["attempt"])
        return job


def finish(job, raw=None, error=None, retry=False):
    with engine.begin() as db:
        doc = query(
            db,
            """SELECT * FROM documents WHERE id=:id AND attempt=:attempt AND version=:version
            AND processing='running' AND decision='pending' FOR UPDATE""",
            id=job["id"],
            attempt=job["attempt"],
            version=job["version"],
        ).first()
        if not doc:
            return False
        if error:
            status = "queued" if retry and job["failures"] < 1 else "failed"
            query(
                db,
                "UPDATE documents SET processing=:s,failures=failures+1,lease=NULL,error=:err WHERE id=:id",
                s=status,
                err=error,
                id=job["id"],
            )
            event(db, job["id"], "Ошибка обработки", attempt=job["attempt"], reason=error)
        else:
            current = deepcopy(raw)
            event(db, job["id"], "Распознавание завершено", attempt=job["attempt"])
            if job["training"] and current["total"]["value"] is not None:
                f = current["total"]
                old = f["value"]
                f.update(value=old + 50000, method="simulation", review=True)
                event(
                    db,
                    job["id"],
                    "Учебная ошибка OCR",
                    path="total",
                    old=old,
                    new=f["value"],
                    page=f["page"],
                    box=f["box"],
                )
            query(
                db,
                """UPDATE documents SET raw=CAST(:raw AS jsonb), current_data=CAST(:doc AS jsonb),
                invoice_key=:key,processing='ready',lease=NULL,version=version+1 WHERE id=:id""",
                id=job["id"],
                raw=json.dumps(raw),
                doc=json.dumps(current),
                key=natural_key(current),
            )
        return True


def process(job):
    try:
        raw = run_parser(DATA / job["original"])
    except TimeoutError:
        finish(job, error="Превышено время распознавания", retry=True)
    except MemoryError:
        finish(job, error="Превышен лимит памяти")
    except ValueError as exc:
        msg = str(exc)
        finish(
            job,
            error=msg
            if msg.startswith(
                (
                    "PDF ",
                    "Поддерживаются",
                    "Слишком ",
                    "Допустимо",
                    "Недопустимый",
                    "Лимит",
                    "Повреждённое",
                )
            )
            else "Не удалось извлечь данные",
        )
    except Exception:
        finish(job, error="Не удалось обработать файл", retry=True)
    else:
        finish(job, raw=raw)


def loop(stop: Event):
    while not stop.is_set():
        try:
            job = claim()
            if job:
                process(job)
                continue
        except Exception as exc:
            print("Worker:", type(exc).__name__, flush=True)
            stop.wait(1)
        stop.wait(0.45)
