"""Tariff snapshots, local connections and durable delivery queue."""

from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.execute("""
    CREATE TABLE tariffs(
      version text PRIMARY KEY, source text NOT NULL, data jsonb NOT NULL,
      active boolean NOT NULL DEFAULT false, created timestamptz NOT NULL DEFAULT now());
    CREATE UNIQUE INDEX current_tariff ON tariffs(active) WHERE active;
    INSERT INTO tariffs VALUES('R1','DocuFlow',
    '{"version": "R1","vendors": {"Линия": {"S": 350000,"D": 180000,"M": 250000,"C": 12550},"Смена": {"S": 400000,"D": 170000,"M": 280000}},"names": {"S": "Экран на сутки","D": "Доставка","M": "Монтаж","C": "Кабель","L": "Светильник"}}',true,now());
    ALTER TABLE documents ADD CONSTRAINT price_version FOREIGN KEY(tariff) REFERENCES tariffs(version);
    CREATE TABLE price_previews(token uuid PRIMARY KEY, base text NOT NULL, source text NOT NULL,
      data jsonb NOT NULL, created timestamptz NOT NULL DEFAULT now());
    CREATE TABLE destinations(
      kind text PRIMARY KEY CHECK(kind IN ('excel','sheets','onec')), label text NOT NULL, secret bytea,
      generation uuid NOT NULL UNIQUE, automatic boolean NOT NULL DEFAULT false);
    INSERT INTO destinations(kind,label,generation) VALUES ('excel','DocuFlow.xlsx',gen_random_uuid());
    CREATE TABLE deliveries(
      generation uuid NOT NULL, kind text NOT NULL, invoice uuid NOT NULL REFERENCES registry(id),
      state text NOT NULL CHECK(state IN ('queued','running','done','failed','cancelled')),
      tries int NOT NULL DEFAULT 0, token uuid, available timestamptz NOT NULL DEFAULT now(),
      updated timestamptz NOT NULL DEFAULT clock_timestamp(), note text NOT NULL DEFAULT '',
      PRIMARY KEY(generation,invoice));
    CREATE INDEX delivery_queue ON deliveries(available) WHERE state IN ('queued','running');
    CREATE INDEX delivery_history ON deliveries(updated DESC);
    """)


def downgrade():
    op.execute(
        "DROP TABLE deliveries,destinations,price_previews; ALTER TABLE documents DROP CONSTRAINT price_version; DROP TABLE tariffs;"
    )
