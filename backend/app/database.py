import time

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app import config

engine = create_engine(config.DATABASE_URL, pool_pre_ping=True)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(retries: int = 30, delay: float = 2.0) -> None:
    """Crée les tables. Attend la base (démarrage concurrent dans K8s) et
    sérialise les réplicas avec un verrou consultatif PostgreSQL."""
    from app import models  # noqa: F401  (enregistre les modèles)

    for attempt in range(1, retries + 1):
        try:
            with engine.begin() as conn:
                if conn.dialect.name == "postgresql":
                    conn.execute(text("SELECT pg_advisory_xact_lock(727274)"))
                Base.metadata.create_all(bind=conn)
            return
        except Exception:
            if attempt == retries:
                raise
            time.sleep(delay)
