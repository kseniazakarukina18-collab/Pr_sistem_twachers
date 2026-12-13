from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import DATABASE_URL

sqlite = DATABASE_URL.startswith("sqlite")
engine = create_engine(
    DATABASE_URL, connect_args={"check_same_thread": False, "timeout": 12} if sqlite else {},
    pool_pre_ping=True, hide_parameters=True,
)
if engine.dialect.name not in {"sqlite", "postgresql"}:
    raise RuntimeError("Поддерживаются SQLite и PostgreSQL")

if sqlite:
    @event.listens_for(engine, "connect")
    def sqlite_settings(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    with SessionLocal() as db:
        yield db
