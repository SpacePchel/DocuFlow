"""Independent processing, decisions, audit and immutable snapshots."""

from alembic import op

revision = "001"
down_revision = None


def upgrade():
    op.execute("""
    CREATE TABLE documents(
        id uuid PRIMARY KEY,
        sha char(64) NOT NULL UNIQUE,
        filename text NOT NULL,
        mime text NOT NULL,
        original text NOT NULL UNIQUE,
        created timestamptz NOT NULL DEFAULT clock_timestamp(),
        processing text NOT NULL DEFAULT 'queued' CHECK(processing IN ('queued','running','failed','ready')),
        decision text NOT NULL DEFAULT 'pending' CHECK(decision IN ('pending','clarify','rejected','duplicate','approved')),
        version integer NOT NULL DEFAULT 1 CHECK(version>0),
        attempt integer NOT NULL DEFAULT 0,
        failures integer NOT NULL DEFAULT 0,
        lease timestamptz,
        error text,
        raw jsonb,
        current_data jsonb,
        invoice_key text,
        tariff text NOT NULL DEFAULT 'R1',
        training boolean NOT NULL DEFAULT false,
        CHECK(decision='pending' OR processing='ready'),
        CHECK(processing <> 'ready' OR (current_data IS NOT NULL AND raw IS NOT NULL))
    );
    CREATE INDEX queue_idx ON documents(created) WHERE processing IN ('queued','running');
    CREATE INDEX keys_idx ON documents(invoice_key,created) WHERE invoice_key IS NOT NULL;
    CREATE TABLE events(
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        document_id uuid NOT NULL REFERENCES documents(id),
        at timestamptz NOT NULL DEFAULT clock_timestamp(),
        actor text NOT NULL,
        action text NOT NULL,
        detail jsonb NOT NULL
    );
    CREATE INDEX events_idx ON events(document_id,id);
    CREATE TABLE registry(
        id uuid PRIMARY KEY REFERENCES documents(id),
        invoice_key text NOT NULL UNIQUE,
        snapshot jsonb NOT NULL,
        tariff text NOT NULL,
        approved timestamptz NOT NULL DEFAULT clock_timestamp()
    );
    CREATE FUNCTION protect_invoice() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF OLD.decision='approved' OR (OLD.raw IS NOT NULL AND OLD.raw IS DISTINCT FROM NEW.raw) THEN
            RAISE EXCEPTION 'Immutable invoice';
        END IF;
        RETURN NEW;
    END $$;
    CREATE TRIGGER protect_document BEFORE UPDATE ON documents FOR EACH ROW EXECUTE FUNCTION protect_invoice();
    CREATE RULE immutable_registry AS ON UPDATE TO registry DO INSTEAD NOTHING;
    CREATE RULE keep_registry AS ON DELETE TO registry DO INSTEAD NOTHING;
    """)


def downgrade():
    op.execute("DROP TABLE registry, events, documents; DROP FUNCTION protect_invoice();")
