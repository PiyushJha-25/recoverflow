import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
configured_url = os.getenv("DATABASE_URL", "").strip()
url = configured_url or f"sqlite:///{(ROOT / 'recoverflow.db').as_posix()}"
for prefix in ("postgres://", "postgresql://"):
    if url.startswith(prefix):
        url = "postgresql+psycopg://" + url[len(prefix):]
        break
if os.getenv("REQUIRE_POSTGRES", "").lower() == "true" and not url.startswith("postgresql+psycopg://"):
    raise RuntimeError("Set DATABASE_URL to a PostgreSQL connection URL.")
engine = create_engine(url, pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass
