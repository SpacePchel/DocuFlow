import json

from sqlalchemy import create_engine, text

from .config import url

engine = create_engine(url(), pool_size=6, max_overflow=6, pool_pre_ping=True, hide_parameters=True)


def query(db, sql, **args):
    return db.execute(text(sql), args).mappings()


def event(db, doc_id, action, actor="Система", **detail):
    query(
        db,
        """INSERT INTO events(document_id,actor,action,detail)
       VALUES(:id,:actor,:action,CAST(:detail AS jsonb))""",
        id=doc_id,
        actor=actor,
        action=action,
        detail=json.dumps(detail, ensure_ascii=False),
    )
