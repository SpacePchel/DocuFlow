from alembic import context
from sqlalchemy import create_engine

from app.config import url

with create_engine(url()).connect() as conn:
    context.configure(connection=conn, transactional_ddl=True)
    with context.begin_transaction():
        context.run_migrations()
