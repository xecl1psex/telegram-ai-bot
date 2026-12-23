import os
import time
import logging
from sqlalchemy import (
    create_engine, Column, Integer, String, Float, Boolean, DateTime, ForeignKey, text,
)
from sqlalchemy.orm import declarative_base, sessionmaker
from datetime import datetime

logger = logging.getLogger(__name__)

DATABASE_URL = os.environ.get("DATABASE_URL")
if not DATABASE_URL:
    raise ValueError("Не задан DATABASE_URL")

if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    connect_args={"connect_timeout": 3},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    telegram_id = Column(Integer, unique=True, index=True, nullable=False)
    xp = Column(Integer, default=0)
    level = Column(Integer, default=0)
    balance = Column(Float, default=0.0)
    model = Column(String, default="gemini-3.5-flash-lite")
    thinking = Column(String, default="medium")
    history_len = Column(Integer, default=6)
    temperature = Column(Float, default=0.7)
    max_tokens = Column(Integer, default=4096)
    hf_model = Column(String, default="sdxl")
    format = Column(String, default="square")
    last_report_date = Column(String, nullable=True)


class Task(Base):
    __tablename__ = "tasks"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    description = Column(String)
    task_type = Column(String)
    time_str = Column(String)
    days = Column(String)
    streak = Column(Integer, default=0)
    last_completed = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True)
    reminder_sent = Column(String, nullable=True)
    comment = Column(String, nullable=True)


class Transaction(Base):
    __tablename__ = "transactions"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    amount = Column(Float)
    category = Column(String)
    description = Column(String)
    date = Column(DateTime, default=datetime.utcnow)


class Achievement(Base):
    __tablename__ = "achievements"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    code = Column(String)
    unlocked_at = Column(DateTime, default=datetime.utcnow)


class XPLog(Base):
    __tablename__ = "xp_log"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    amount = Column(Integer)
    source = Column(String)
    date = Column(DateTime, default=datetime.utcnow)


_DB_READY = False
_LAST_CHECK = 0.0
_CHECK_COOLDOWN = 60


def init_db() -> bool:
    global _DB_READY, _LAST_CHECK
    _LAST_CHECK = time.time()
    try:
        Base.metadata.create_all(bind=engine)
        # Миграция: добавить колонку comment, если её ещё нет
        try:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE tasks ADD COLUMN IF NOT EXISTS comment TEXT"))
        except Exception as e:
            logger.warning("Migration comment column failed: %s", e)
        _DB_READY = True
        logger.info("DB initialized successfully")
        return True
    except Exception as e:
        _DB_READY = False
        logger.warning("DB init failed: %s", e)
        return False


def db_available() -> bool:
    global _DB_READY, _LAST_CHECK
    if _DB_READY:
        return True
    now = time.time()
    if now - _LAST_CHECK < _CHECK_COOLDOWN:
        return False
    return init_db()


def mark_db_unavailable() -> None:
    global _DB_READY
    _DB_READY = False


init_db()
