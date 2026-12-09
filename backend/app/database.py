"""SQLite database engine, session factory, and connection-level safeguards."""

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import DATABASE_URL


class Base(DeclarativeBase):
    """Declarative base for all MediSupply AI ORM models."""


@event.listens_for(Engine, "connect")
def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    """Enforce foreign keys, WAL journaling, and busy timeout on every SQLite connection."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys = ON;")
    cursor.execute("PRAGMA journal_mode = WAL;")
    cursor.execute("PRAGMA synchronous = NORMAL;")
    cursor.execute("PRAGMA busy_timeout = 5000;")
    cursor.close()


def create_app_engine(database_url: str = DATABASE_URL) -> Engine:
    """Create a SQLAlchemy engine configured for SQLite concurrency and integrity."""
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(
        database_url,
        connect_args=connect_args,
        future=True,
    )


engine = create_app_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


SQLITE_TRIGGERS = [
    # Safeguard 4: Never allow an expired or quarantined batch to become ACTIVE via manual update.
    """
    CREATE TRIGGER IF NOT EXISTS trg_prevent_reactivate_expired_or_quarantined
    BEFORE UPDATE OF status ON medicine_batches
    FOR EACH ROW
    WHEN NEW.status = 'ACTIVE' AND (
        OLD.status IN ('EXPIRED', 'QUARANTINED')
        OR NEW.expiry_date <= date('now')
    )
    BEGIN
        SELECT RAISE(ABORT, 'Safeguard violation: expired or quarantined batch cannot become ACTIVE');
    END;
    """,
    # Safeguard 5: Preserve original expiry_date and supplier_id across transfer lineage.
    """
    CREATE TRIGGER IF NOT EXISTS trg_preserve_transfer_lineage_insert
    BEFORE INSERT ON medicine_batches
    FOR EACH ROW
    WHEN NEW.origin_batch_id IS NOT NULL
    BEGIN
        SELECT CASE
            WHEN NOT EXISTS (SELECT 1 FROM medicine_batches WHERE id = NEW.origin_batch_id)
            THEN RAISE(ABORT, 'Safeguard violation: origin_batch_id does not exist')
            WHEN NEW.expiry_date != (SELECT expiry_date FROM medicine_batches WHERE id = NEW.origin_batch_id)
            THEN RAISE(ABORT, 'Safeguard violation: transferred batch must preserve origin expiry_date')
            WHEN COALESCE(NEW.supplier_id, -1) != COALESCE((SELECT supplier_id FROM medicine_batches WHERE id = NEW.origin_batch_id), -1)
            THEN RAISE(ABORT, 'Safeguard violation: transferred batch must preserve origin supplier_id')
        END;
    END;
    """,
]


def init_db(target_engine: Engine | None = None) -> None:
    """Create all 11 tables and install SQLite integrity triggers."""
    from app import models  # noqa: F401 - ensure all models are registered on Base.metadata

    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    with eng.begin() as conn:
        for ddl in SQLITE_TRIGGERS:
            conn.execute(text(ddl))


def get_db():
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()
