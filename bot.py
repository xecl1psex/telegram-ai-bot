import os
import re
import html
import base64
import time
import threading
import json
import random
import urllib.parse
from io import BytesIO
from PIL import Image
import requests
import telebot
from telebot.types import (
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from dotenv import load_dotenv
from pydub import AudioSegment
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import func

from database import (
    SessionLocal, User, Task, Transaction, Achievement, XPLog,
    db_available, mark_db_unavailable,
)

load_dotenv()

TOKEN = os.environ.get("BOT_TOKEN")
API_KEY = os.environ.get("AI_API_KEY")
HF_TOKEN = os.environ.get("HF_TOKEN")

if not TOKEN:
    raise ValueError("Не задан BOT_TOKEN")
if not API_KEY:
    raise ValueError("Не задан AI_API_KEY")

AI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
HEADERS = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json"
}

# === МОДЕЛИ ГЕНЕРАЦИИ КАРТИНОК ===
IMAGE_MODELS = {
    "pollinations": {
        "name": "🌸 Pollinations FLUX",
        "desc": "Бесплатно, без лимитов. Хорошее качество.",
        "provider": "pollinations",
        "model": "flux",
    },
    "pollinations_turbo": {
        "name": "⚡ Pollinations Turbo",
        "desc": "Быстрее, но чуть хуже качество.",
        "provider": "pollinations",
        "model": "turbo",
    },
    "hf_flux_schnell": {
        "name": "✨ HF FLUX.1 Schnell",
        "desc": "HuggingFace. Быстрая, качественная.",
        "provider": "hf",
        "id": "black-forest-labs/FLUX.1-schnell",
    },
    "hf_flux_dev": {
        "name": "🌟 HF FLUX.1 Dev",
        "desc": "HuggingFace. Максимальное качество.",
        "provider": "hf",
        "id": "black-forest-labs/FLUX.1-dev",
    },
    "hf_sd35_large": {
        "name": "🖼 HF SD 3.5 Large",
        "desc": "HuggingFace. Высокая детализация.",
        "provider": "hf",
        "id": "stabilityai/stable-diffusion-3.5-large",
    },
    "hf_sdxl": {
        "name": "🎨 HF SDXL Base 1.0",
        "desc": "HuggingFace. Золотая середина.",
        "provider": "hf",
        "id": "stabilityai/stable-diffusion-xl-base-1.0",
    },
    "hf_sd15": {
        "name": "🖼 HF SD 1.5",
        "desc": "HuggingFace. Классика, быстрая.",
        "provider": "hf",
        "id": "runwayml/stable-diffusion-v1-5",
    },
}

bot = telebot.TeleBot(TOKEN)

DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_THINKING = "medium"
DEFAULT_HISTORY_LEN = 6
DEFAULT_TEMPERATURE = 0.7
DEFAULT_MAX_TOKENS = 4096
DEFAULT_FORMAT = "square"
DEFAULT_IMAGE_MODEL = "pollinations"

MAX_SAVED_ANSWER_LEN = 800
TIMEOUT = 600

TIMEZONE = "Europe/Moscow"
TZ = ZoneInfo(TIMEZONE)

def now_local():
    return datetime.now(TZ).replace(tzinfo=None)

WEEKDAYS_RU = {0: "Пн", 1: "Вт", 2: "Ср", 3: "Чт", 4: "Пт", 5: "Сб", 6: "Вс"}
WEEKDAYS_MAP = {
    "mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6,
    "пн": 0, "вт": 1, "ср": 2, "чт": 3, "пт": 4, "сб": 5, "вс": 6,
}

chat_history = {}

MODEL_INFO = {
    "gemini-3.8-flash": {"name": "🌟 Gemini 3.8 Flash", "desc": "Сложные задачи, рассуждения."},
    "gemini-3.7-flash": {"name": "⚡ Gemini 3.7 Flash", "desc": "Кодинг, видео, агентные задачи."},
    "gemini-3.6-flash": {"name": "🚀 Gemini 3.6 Flash", "desc": "Баланс скорости и качества."},
    "gemini-3.5-flash-lite": {"name": "🍃 Gemini 3.5 Flash-Lite", "desc": "Самая быстрая."},
}

THINKING_LEVELS = {
    "low": "⚡ Быстрый",
    "medium": "🧠 Сбалансированный",
    "high": "🔬 Глубокий",
}

HISTORY_OPTIONS = [3, 6, 10, 20, 50]
TEMPERATURE_OPTIONS = [0.0, 0.3, 0.7, 1.0, 1.5]
MAX_TOKENS_OPTIONS = [512, 1024, 2048, 4096, 8192]

IMAGE_FORMATS = {
    "square": {"name": "⬛ Квадрат 1:1", "desc": "1024×1024", "width": 1024, "height": 1024},
    "wide": {"name": "🖼 Широкий 16:9", "desc": "1344×768", "width": 1344, "height": 768},
    "portrait": {"name": "📱 Вертикальный 9:16", "desc": "768×1344", "width": 768, "height": 1344},
}

ACHIEVEMENTS = {
    "first_task": {"name": "🎯 Первый шаг", "desc": "Первая задача"},
    "tasks_10": {"name": "💪 Трудяга", "desc": "10 задач"},
    "tasks_50": {"name": "🔥 Машина", "desc": "50 задач"},
    "streak_3": {"name": "🥉 3 дня", "desc": "Streak 3"},
    "streak_7": {"name": "🥈 Неделя", "desc": "Streak 7"},
    "streak_30": {"name": "🥇 Месяц", "desc": "Streak 30"},
    "level_5": {"name": "⭐ Опытный", "desc": "Уровень 5"},
    "level_10": {"name": "🌟 Ветеран", "desc": "Уровень 10"},
    "first_income": {"name": "💵 Доход", "desc": "Первый доход"},
    "first_expense": {"name": "🛒 Трата", "desc": "Первая трата"},
    "positive_balance": {"name": "🏦 В плюсе", "desc": "Баланс > 1000"},
    "week_warrior": {"name": "⚔️ Воин", "desc": "10 задач за неделю"},
}

STREAK_BONUSES = {
    "streak_3": 20,
    "streak_7": 50,
    "streak_30": 300,
}

RESET_TITLES = {
    "money": ("💰 Сброс финансов", "Баланс = 0, транзакции удалятся."),
    "xp": ("✨ Сброс XP", "XP, уровень и история XP удалятся."),
    "ach": ("🏆 Сброс достижений", "Все достижения удалятся."),
    "tasks": ("📋 Удаление задач", "Все задачи будут удалены."),
    "all": ("💣 Полный сброс", "Всё удалится: баланс, XP, достижения, задачи."),
}

FALLBACK_DONE_COMMENTS = [
    "Так держать! 🔥",
    "Ещё один шаг к цели.",
    "Отлично, продолжай в том же духе.",
    "Маленькая победа — большой результат.",
    "Ты справился, это важно.",
]

scheduler = BackgroundScheduler(timezone=TIMEZONE)

# === ЗАГЛУШКИ ДЛЯ РАБОТЫ БЕЗ БД ===

class _NullQuery:
    def filter(self, *a, **kw): return self
    def order_by(self, *a, **kw): return self
    def group_by(self, *a, **kw): return self
    def join(self, *a, **kw): return self
    def limit(self, *a, **kw): return self
    def first(self): return None
    def all(self): return []
    def count(self): return 0
    def scalar(self): return 0
    def delete(self, *a, **kw): return 0
    def __iter__(self): return iter([])


class _NullDB:
    def query(self, *a, **kw): return _NullQuery()
    def add(self, *a, **kw): pass
    def commit(self): pass
    def rollback(self): pass
    def refresh(self, *a, **kw): pass
    def close(self): pass


class _FakeUser:
    def __init__(self, telegram_id):
        self.id = None
        self.telegram_id = telegram_id
        self.xp = 0
        self.level = 0
        self.balance = 0.0
        self.model = DEFAULT_MODEL
        self.thinking = DEFAULT_THINKING
        self.history_len = DEFAULT_HISTORY_LEN
        self.temperature = DEFAULT_TEMPERATURE
        self.max_tokens = DEFAULT_MAX_TOKENS
        self.hf_model = DEFAULT_IMAGE_MODEL
        self.format = DEFAULT_FORMAT
        self.last_report_date = None


DB_UNAVAILABLE_MSG = (
    "⚠️ База данных временно недоступна.\n\n"
    "Доступны: общение с ИИ, генерация картинок, помощь.\n"
    "Статистика, задачи и настройки появятся после восстановления БД."
)


def _require_db_message(message) -> bool:
    if db_available():
        return True
    bot.reply_to(message, DB_UNAVAILABLE_MSG, reply_markup=get_main_keyboard())
    return False


def _require_db_callback(call) -> bool:
    if db_available():
        return True
    bot.answer_callback_query(call.id, "⚠️ База данных временно недоступна", show_alert=True)
    return False


# === КЭШ ЗАДАЧ В ПАМЯТИ ===
_tasks_cache = []


def load_tasks_cache():
    """Загружает активные задачи (с telegram_id) в память. Один SELECT."""
    global _tasks_cache
    if not db_available():
        return False
    db = SessionLocal()
    try:
        rows = (
            db.query(Task, User.telegram_id)
            .join(User, Task.user_id == User.id)
            .filter(Task.is_active == True)
            .all()
        )
        _tasks_cache = [
            {
                "id": task.id,
                "user_id": task.user_id,
                "telegram_id": telegram_id,
                "description": task.description,
                "task_type": task.task_type,
                "time_str": task.time_str,
                "days": task.days,
                "streak": task.streak or 0,
                "last_completed": task.last_completed,
                "reminder_sent": task.reminder_sent,
                "comment": getattr(task, "comment", None),
            }
            for task, telegram_id in rows
        ]
        print(f"📦 Кэш задач загружен: {len(_tasks_cache)}", flush=True)
        return True
    except Exception as e:
        print(f"Ошибка загрузки кэша задач: {e}", flush=True)
        mark_db_unavailable()
        return False
    finally:
        db.close()


def check_tasks_from_cache():
    """Проверка напоминаний по кэшу. Каждую минуту. БД трогает только когда пора напомнить."""
    if not _tasks_cache:
        return
    now = now_local()
    now_min = now.replace(second=0, microsecond=0)
    current_weekday = now.weekday()
    due = []

    for t in _tasks_cache:
        try:
            reminder_dt = None

            if t["task_type"] == "one_time":
                if not t["time_str"]:
                    continue
                try:
                    scheduled = datetime.strptime(t["time_str"], "%Y-%m-%d %H:%M")
                except ValueError:
                    continue
                reminder_dt = scheduled - timedelta(minutes=5)
                if (now_min - reminder_dt).total_seconds() > 120:
                    continue
            elif t["task_type"] == "daily":
                if not t["time_str"]:
                    continue
                try:
                    t_time = datetime.strptime(t["time_str"], "%H:%M").time()
                except ValueError:
                    continue
                reminder_dt = datetime.combine(now.date(), t_time) - timedelta(minutes=5)
            elif t["task_type"] == "weekly":
                if not t["time_str"] or not t["days"]:
                    continue
                days_list = []
                for d in t["days"].split(","):
                    d_clean = d.strip().lower()
                    if d_clean in WEEKDAYS_MAP:
                        days_list.append(WEEKDAYS_MAP[d_clean])
                if current_weekday not in days_list:
                    continue
                try:
                    t_time = datetime.strptime(t["time_str"], "%H:%M").time()
                except ValueError:
                    continue
                reminder_dt = datetime.combine(now.date(), t_time) - timedelta(minutes=5)

            if reminder_dt is None:
                continue
            if reminder_dt.replace(second=0, microsecond=0) != now_min:
                continue

            marker = reminder_dt.strftime("%Y-%m-%d %H:%M")
            if t.get("reminder_sent") == marker:
                continue
            due.append((t, marker))
        except Exception as e:
            print(f"Ошибка кэша задачи: {e}", flush=True)

    if not due:
        return

    # 1) Отправляем напоминания (работает даже без БД)
    sent_list = []
    for t_data, marker in due:
        try:
            bot.send_message(t_data["telegram_id"], f"⏰ Через 5 мин: {t_data['description']}")
            t_data["reminder_sent"] = marker
            sent_list.append((t_data, marker))
        except Exception as e:
            print(f"Ошибка напоминания: {e}", flush=True)

    if not sent_list:
        return

    # 2) Пытаемся сохранить marker и сбросить streak в БД
    if not db_available():
        return
    db = SessionLocal()
    try:
        for t_data, marker in sent_list:
            task = db.query(Task).filter(Task.id == t_data["id"]).first()
            if not task or not task.is_active:
                continue
            task.reminder_sent = marker

            if task.task_type in ("daily", "weekly") and task.last_completed:
                days_since = (now.date() - task.last_completed.date()).days
                if task.task_type == "daily" and days_since > 1:
                    task.streak = 0
                    t_data["streak"] = 0
                elif task.task_type == "weekly" and days_since > 7:
                    task.streak = 0
                    t_data["streak"] = 0
        db.commit()
    except Exception as e:
        print(f"Ошибка БД в напоминаниях: {e}", flush=True)
        try:
            db.rollback()
        except Exception:
            pass
        mark_db_unavailable()
    finally:
        db.close()


def image_model_info(model_id):
    return IMAGE_MODELS.get(model_id) or IMAGE_MODELS[DEFAULT_IMAGE_MODEL]

def model_info(model_id):
    return MODEL_INFO.get(model_id) or MODEL_INFO[DEFAULT_MODEL]

def format_info(fmt_id):
    return IMAGE_FORMATS.get(fmt_id) or IMAGE_FORMATS[DEFAULT_FORMAT]


def get_db_user(chat_id):
    """Возвращает (user, db). При недоступной БД — FakeUser и NullDB."""
    if not db_available():
        return _FakeUser(chat_id), _NullDB()
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.telegram_id == chat_id).first()
        if not user:
            user = User(telegram_id=chat_id)
            db.add(user)
            db.commit()
            db.refresh(user)
        if user.hf_model not in IMAGE_MODELS:
            user.hf_model = DEFAULT_IMAGE_MODEL
            db.commit()
        return user, db
    except Exception as e:
        print(f"DB error in get_db_user: {e}", flush=True)
        mark_db_unavailable()
        try:
            db.close()
        except Exception:
            pass
        return _FakeUser(chat_id), _NullDB()


def add_xp(user, amount, source, db):
    if amount <= 0:
        return None
    user.xp += amount
    db.add(XPLog(user_id=user.id, amount=amount, source=source))
    level_up_msg = None
    xp_needed = int(100 * (1.5 ** user.level))
    while user.xp >= xp_needed:
        user.xp -= xp_needed
        user.level += 1
        xp_needed = int(100 * (1.5 ** user.level))
        level_up_msg = f"🎉 Level {user.level}!"
    return level_up_msg

def unlock_achievement(user, code, db):
    existing = db.query(Achievement).filter(
        Achievement.user_id == user.id,
        Achievement.code == code
    ).first()
    if existing:
        return False
    ach = Achievement(user_id=user.id, code=code, unlocked_at=now_local())
    db.add(ach)
    return True

def check_task_achievements(user, db):
    new_achievements = []
    completed_count = db.query(Task).filter(
        Task.user_id == user.id,
        Task.last_completed.isnot(None)
    ).count()
    if completed_count >= 1 and unlock_achievement(user, "first_task", db):
        new_achievements.append("first_task")
    if completed_count >= 10 and unlock_achievement(user, "tasks_10", db):
        new_achievements.append("tasks_10")
    if completed_count >= 50 and unlock_achievement(user, "tasks_50", db):
        new_achievements.append("tasks_50")
    if user.level >= 5 and unlock_achievement(user, "level_5", db):
        new_achievements.append("level_5")
    if user.level >= 10 and unlock_achievement(user, "level_10", db):
        new_achievements.append("level_10")
    max_streak = db.query(func.max(Task.streak)).filter(Task.user_id == user.id).scalar() or 0
    if max_streak >= 3 and unlock_achievement(user, "streak_3", db):
        new_achievements.append("streak_3")
    if max_streak >= 7 and unlock_achievement(user, "streak_7", db):
        new_achievements.append("streak_7")
    if max_streak >= 30 and unlock_achievement(user, "streak_30", db):
        new_achievements.append("streak_30")
    week_ago = now_local() - timedelta(days=7)
    week_count = db.query(Task).filter(
        Task.user_id == user.id,
        Task.last_completed >= week_ago
    ).count()
    if week_count >= 10 and unlock_achievement(user, "week_warrior", db):
        new_achievements.append("week_warrior")
    return new_achievements

def check_money_achievements(user, money_change, db):
    new_achievements = []
    if money_change > 0 and unlock_achievement(user, "first_income", db):
        new_achievements.append("first_income")
    if money_change < 0 and unlock_achievement(user, "first_expense", db):
        new_achievements.append("first_expense")
    if user.balance >= 1000 and unlock_achievement(user, "positive_balance", db):
        new_achievements.append("positive_balance")
    return new_achievements

def format_achievements_msg(codes, user):
    if not codes:
        return "", 0
    lines = ["\n🏆 " + ", ".join(ACHIEVEMENTS.get(c, {}).get("name", c) for c in codes)]
    bonus_xp = sum(STREAK_BONUSES.get(c, 0) for c in codes)
    if bonus_xp > 0:
        lines.append(f"🎁 Бонус: +{bonus_xp} XP")
    return "\n".join(lines), bonus_xp

def get_finance_summary(user, db):
    week_ago = now_local() - timedelta(days=7)
    expenses = db.query(
        Transaction.category,
        func.sum(Transaction.amount).label("total"),
        func.count(Transaction.id).label("count")
    ).filter(
        Transaction.user_id == user.id,
        Transaction.amount < 0,
        Transaction.date >= week_ago
    ).group_by(Transaction.category).order_by(func.sum(Transaction.amount)).all()

    income = db.query(func.sum(Transaction.amount)).filter(
        Transaction.user_id == user.id,
        Transaction.amount > 0,
        Transaction.date >= week_ago
    ).scalar() or 0

    total_expense = db.query(func.sum(Transaction.amount)).filter(
        Transaction.user_id == user.id,
        Transaction.amount < 0,
        Transaction.date >= week_ago
    ).scalar() or 0

    parts = [f"Баланс: {user.balance:.2f}"]
    if income:
        parts.append(f"Доход за 7 дней: +{income:.0f}")
    if total_expense:
        parts.append(f"Расход за 7 дней: {total_expense:.0f}")

    if expenses:
        cat_lines = []
        for cat, total, cnt in expenses[:5]:
            cat_lines.append(f"  {cat}: {total:.0f} ({cnt})")
        parts.append("Расходы по категориям (7 дней):\n" + "\n".join(cat_lines))
    else:
        parts.append("Транзакций за неделю нет.")

    active_tasks = db.query(Task).filter(Task.user_id == user.id, Task.is_active == True).count()
    parts.append(f"Активных задач: {active_tasks}")
    xp_needed = int(100 * (1.5 ** user.level))
    parts.append(f"Уровень: {user.level} (XP {user.xp}/{xp_needed})")

    return "\n".join(parts)

def execute_query(user, db, query):
    try:
        qtype = query.get("type")
        period = query.get("period", "week")
        limit = int(query.get("limit", 10))
        category = query.get("category")

        now = now_local()
        if period == "week":
            start = now - timedelta(days=7)
        elif period == "month":
            start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        elif period == "all":
            start = None
        else:
            start = now - timedelta(days=7)

        if qtype == "balance":
            return {"balance": round(user.balance, 2)}

        if qtype == "expenses_by_category":
            q = db.query(
                Transaction.category,
                func.sum(Transaction.amount).label("total"),
                func.count(Transaction.id).label("count")
            ).filter(Transaction.user_id == user.id, Transaction.amount < 0)
            if start:
                q = q.filter(Transaction.date >= start)
            if category:
                q = q.filter(Transaction.category == category)
            rows = q.group_by(Transaction.category).order_by(func.sum(Transaction.amount)).all()
            total = sum(float(t) for _, t, _ in rows)
            return {
                "period": period,
                "total": round(total, 2),
                "by_category": [{"category": c, "total": round(float(t), 2), "count": n} for c, t, n in rows]
            }

        if qtype == "income_by_category":
            q = db.query(
                Transaction.category,
                func.sum(Transaction.amount).label("total"),
                func.count(Transaction.id).label("count")
            ).filter(Transaction.user_id == user.id, Transaction.amount > 0)
            if start:
                q = q.filter(Transaction.date >= start)
            rows = q.group_by(Transaction.category).order_by(func.sum(Transaction.amount).desc()).all()
            total = sum(float(t) for _, t, _ in rows)
            return {
                "period": period,
                "total": round(total, 2),
                "by_category": [{"category": c, "total": round(float(t), 2), "count": n} for c, t, n in rows]
            }

        if qtype == "recent_transactions":
            q = db.query(Transaction).filter(Transaction.user_id == user.id)
            if category:
                q = q.filter(Transaction.category == category)
            rows = q.order_by(Transaction.date.desc()).limit(limit).all()
            return {
                "transactions": [
                    {
                        "amount": round(t.amount, 2),
                        "category": t.category,
                        "description": t.description,
                        "date": t.date.strftime("%Y-%m-%d %H:%M") if t.date else None
                    }
                    for t in rows
                ]
            }

        if qtype == "top_categories":
            q = db.query(
                Transaction.category,
                func.sum(Transaction.amount).label("total"),
                func.count(Transaction.id).label("count")
            ).filter(Transaction.user_id == user.id, Transaction.amount < 0)
            if start:
                q = q.filter(Transaction.date >= start)
            rows = q.group_by(Transaction.category).order_by(func.sum(Transaction.amount)).limit(limit).all()
            return {
                "period": period,
                "top": [{"category": c, "total": round(float(t), 2), "count": n} for c, t, n in rows]
            }

        return {"error": f"Неизвестный тип: {qtype}"}
    except Exception as e:
        print(f"Ошибка execute_query: {e}", flush=True)
        return {"error": str(e)}

def get_main_keyboard():
    markup = ReplyKeyboardMarkup(row_width=2, resize_keyboard=True)
    markup.add(
        KeyboardButton("👤 Профиль"), KeyboardButton("📋 Задачи"),
        KeyboardButton("🏆 Достижения"), KeyboardButton("📊 Неделя"),
        KeyboardButton("🧠 Модели"), KeyboardButton("⚙️ Настройки"),
        KeyboardButton("🎨 Нарисовать"), KeyboardButton("🎨 Модель картинок"),
        KeyboardButton("📐 Формат"), KeyboardButton("🔄 Сбросить историю"),
        KeyboardButton("🗑 Сброс статистики"), KeyboardButton("ℹ️ Помощь"),
        KeyboardButton("📊 Статус"),
    )
    return markup

def get_history(chat_id):
    if chat_id not in chat_history:
        chat_history[chat_id] = []
    return chat_history[chat_id]

def trim_history(chat_id):
    history = get_history(chat_id)
    user, db = get_db_user(chat_id)
    limit = user.history_len
    db.close()
    if len(history) > limit + 1:
        non_system = [m for m in history if m["role"] != "system"]
        if len(non_system) > limit:
            non_system = non_system[-limit:]
        chat_history[chat_id] = non_system

def update_history(chat_id, role, content):
    history = get_history(chat_id)
    if history and history[-1]["role"] == role and history[-1]["content"] == content:
        return
    if role == "assistant" and len(content) > MAX_SAVED_ANSWER_LEN:
        content = content[:MAX_SAVED_ANSWER_LEN] + "..."
    history.append({"role": role, "content": content})
    trim_history(chat_id)

def clear_history(chat_id):
    chat_history[chat_id] = []

def format_plain_text(text):
    escaped = html.escape(text, quote=False)
    return re.sub(r'`([^`\n]+)`', r'<code>\1</code>', escaped)

def markdown_to_html(text):
    parts = re.split(r'```(\w*)\n?(.*?)```', text, flags=re.DOTALL)
    result = []
    i = 0
    while i < len(parts):
        if i % 3 == 0:
            result.append(format_plain_text(parts[i]))
            i += 1
        elif i % 3 == 1:
            lang = parts[i]
            code = parts[i + 1] if i + 1 < len(parts) else ""
            escaped_code = html.escape(code, quote=False)
            if lang:
                result.append(f'<pre><code class="language-{lang}">{escaped_code}</code></pre>')
            else:
                result.append(f'<pre>{escaped_code}</pre>')
            i += 2
        else:
            result.append(html.escape(parts[i], quote=False))
            i += 1
    return ''.join(result)

def split_for_telegram(text, max_len=3500):
    if len(text) <= max_len:
        return [text]
    parts = re.split(r'(```\w*\n?.*?```)', text, flags=re.DOTALL)
    chunks, current = [], ""
    for part in parts:
        if not part:
            continue
        if len(current) + len(part) <= max_len:
            current += part
        else:
            if current:
                chunks.append(current)
            if len(part) > max_len:
                remaining = part
                while len(remaining) > max_len:
                    sub = remaining[:max_len]
                    cut = -1
                    for sep in ('\n\n', '\n', '. ', ' '):
                        p = sub.rfind(sep)
                        if p > max_len // 2:
                            cut = p + len(sep)
                            break
                    if cut == -1:
                        cut = max_len
                    chunks.append(remaining[:cut])
                    remaining = remaining[cut:]
                current = remaining
            else:
                current = part
    if current:
        chunks.append(current)
    return chunks

def send_long_message(chat_id, text, reply_to_message_id=None):
    if not text:
        return
    chunks = split_for_telegram(text)
    for i, chunk in enumerate(chunks):
        html_chunk = markdown_to_html(chunk)
        try:
            if i == 0:
                bot.send_message(chat_id, html_chunk, parse_mode='HTML', reply_to_message_id=reply_to_message_id)
            else:
                bot.send_message(chat_id, html_chunk, parse_mode='HTML')
        except Exception as e:
            print(f"⚠️ HTML fallback: {e}", flush=True)
            if i == 0:
                bot.send_message(chat_id, chunk, reply_to_message_id=reply_to_message_id)
            else:
                bot.send_message(chat_id, chunk)
        if i < len(chunks) - 1:
            time.sleep(0.5)

def translate_to_english(text):
    try:
        payload = {
            "model": "gemini-3.5-flash-lite",
            "messages": [{
                "role": "user",
                "content": f"Translate to English. Output ONLY the translation: {text}"
            }],
            "max_tokens": 300,
            "temperature": 0.1
        }
        r = requests.post(AI_URL, json=payload, headers=HEADERS, timeout=30)
        data = r.json()
        if 'choices' in data and data['choices']:
            english = data['choices'][0]['message']['content'].strip().strip('"\'')
            if english and len(english) > 2:
                return english
    except Exception as e:
        print(f"⚠️ Ошибка перевода: {e}", flush=True)
    return text

def generate_completion_comment(description, streak, model):
    """Короткий комментарий от бота по выполненной задаче. При ошибке — фолбэк."""
    try:
        payload = {
            "model": model or DEFAULT_MODEL,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Ты мотивирующий ассистент. Ответь ОДНОЙ короткой фразой на русском "
                        "(до 100 символов), поздравляя с выполнением задачи. Тон дружелюбный, "
                        "смайлы приветствуются, можно с лёгким юмором. "
                        "Не используй markdown-разметку (**жирный**, *курсив*, `код`) — "
                        "сообщение отправится с parse_mode='Markdown', и лишние символы его сломают."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Задача выполнена: «{description}». "
                        f"Streak: {streak}. Дай короткий комментарий."
                    ),
                },
            ],
            "max_tokens": 80,
            "temperature": 0.9,
        }
        r = requests.post(AI_URL, json=payload, headers=HEADERS, timeout=10)
        data = r.json()
        if "choices" in data and data["choices"]:
            text_out = data["choices"][0]["message"]["content"].strip()
            text_out = text_out.strip('"\'«»').strip()
            text_out = text_out.replace("*", "").replace("`", "").replace("_", "")
            if text_out:
                return text_out[:150]
    except Exception as e:
        print(f"⚠️ Ошибка комментария выполнения: {e}", flush=True)
    return random.choice(FALLBACK_DONE_COMMENTS)

# === ГЕНЕРАЦИЯ — POLLINATIONS ===
def generate_pollinations(prompt, width, height, model="flux"):
    try:
        encoded = urllib.parse.quote(prompt)
        seed = int(time.time()) % 1000000
        url = (
            f"https://image.pollinations.ai/prompt/{encoded}"
            f"?width={width}&height={height}&seed={seed}&nologo=true&model={model}"
        )
        print(f"🎨 Pollinations ({model}): {width}x{height}", flush=True)
        r = requests.get(url, timeout=120)
        if r.status_code == 200 and r.content and len(r.content) > 1000:
            return r.content
        print(f"⚠️ Pollinations статус {r.status_code}", flush=True)
    except Exception as e:
        print(f"❌ Pollinations: {e}", flush=True)
    return None

# === ГЕНЕРАЦИЯ — HUGGING FACE ===
def generate_huggingface(prompt, width, height, model_id):
    try:
        url = f"https://router.huggingface.co/hf-inference/models/{model_id}"
        headers = {
            "Authorization": f"Bearer {HF_TOKEN}",
            "Content-Type": "application/json",
            "x-wait-for-model": "true",
        }
        payload = {
            "inputs": prompt,
            "parameters": {"width": width, "height": height},
        }
        print(f"🎨 HF: {model_id} {width}x{height}", flush=True)
        r = requests.post(url, headers=headers, json=payload, timeout=180)
        if r.status_code == 200 and r.content and len(r.content) > 1000:
            return r.content
        print(f"⚠️ HF {r.status_code}: {r.text[:200]}", flush=True)
        try:
            err_json = r.json()
            if isinstance(err_json, dict):
                err_msg = str(err_json.get("error", "")).lower()
                if any(kw in err_msg for kw in ("limit", "quota", "credit", "payment", "upgrade", "pro")):
                    return {"error": "limit"}
        except Exception:
            pass
    except Exception as e:
        print(f"❌ HF: {e}", flush=True)
    return None

def call_gemini(messages, model, temperature, max_tokens):
    payload = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    r = requests.post(AI_URL, json=payload, headers=HEADERS, timeout=TIMEOUT)
    data = r.json()
    if 'choices' not in data or not data['choices']:
        raise ValueError(f"Нет choices: {str(data)[:300]}")
    return data['choices'][0]['message']['content'].strip()

def parse_gemini_json(raw_reply):
    cleaned = re.sub(r'^```(?:json)?\s*', '', raw_reply)
    cleaned = re.sub(r'\s*```$', '', cleaned)
    parsed = None
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r'\{[\s\S]*\}', raw_reply)
        if match:
            try:
                parsed = json.loads(match.group(0))
            except json.JSONDecodeError:
                pass
    if isinstance(parsed, list):
        parsed = parsed[0] if parsed else {}
    if not isinstance(parsed, dict):
        return None
    return parsed

def build_system_prompt(user, db):
    now = now_local()
    today_str = now.strftime("%Y-%m-%d")
    weekday_str = WEEKDAYS_RU[now.weekday()]
    time_str = now.strftime("%H:%M")
    finance_summary = get_finance_summary(user, db)

    return (
        "Ты — ассистент. Отвечай кратко.\n\n"
        f"Дата: {today_str} ({weekday_str}), {time_str} МСК.\n\n"
        f"Данные пользователя:\n{finance_summary}\n\n"
        "=== XP — СТРОГИЕ ПРАВИЛА ===\n"
        "XP начисляй ТОЛЬКО когда пользователь сообщает о РЕАЛЬНО ВЫПОЛНЕННОМ деле:\n"
        "  • «сделал зарядку / пробежал 5 км / потренировался» → xp 15-30\n"
        "  • «убрал комнату / помыл посуду / постирал» → xp 10-15\n"
        "  • «почистил зубы / выпил воду» → xp 5\n"
        "  • «закрыл проект / сдал экзамен / закончил смену» → xp 30-100\n"
        "  • «читал 30 минут / учил английский» → xp 10-20\n\n"
        "XP НЕ начисляй (xp: 0):\n"
        "  • Приветствия («ку», «привет», «хай», «здарова»)\n"
        "  • Вопросы («как дела?», «что такое X?»)\n"
        "  • Болтовня, шутки, флирт\n"
        "  • Просьбы поставить задачу / напомнить\n"
        "  • Запись траты / дохода / баланса\n"
        "  • Стикеры, «ок», «да», «нет», «спасибо»\n"
        "  • Фото / голосовое без сообщения о выполнении дела\n"
        "  • Будущее время («сделаю», «планирую»)\n\n"
        "ПРАВИЛО: если сомневаешься — xp: 0.\n\n"
        "=== ФИНАНСЫ ===\n"
        "1) money — ИЗМЕНИТЬ баланс (прибавить/вычесть):\n"
        "   • «потратил 500 на еду» → money: -500, category: \"Еда\"\n"
        "   • «зарплата 50000» → money: 50000, category: \"Зарплата\"\n\n"
        "2) set_balance — УСТАНОВИТЬ баланс в точное значение (ЗАМЕНИТЬ):\n"
        "   • «установи баланс 3327.62» → set_balance: 3327.62\n"
        "   • «мой баланс 5000» → set_balance: 5000\n"
        "   • «на карте 3327» → set_balance: 3327\n\n"
        "Если пользователь называет точное число → set_balance, money: 0.\n"
        "Если ЗАРАБОТАЛ или ПОТРАТИЛ → money, set_balance: null.\n\n"
        "=== ЗАДАЧИ ===\n"
        "- one_time: description + date (YYYY-MM-DD) + time (HH:MM). "
        "Если «в четверг» без времени — найди ближайший четверг, time=09:00.\n"
        "- daily: description + time (HH:MM).\n"
        "- weekly: description + time + days (Mon,Wed).\n"
        "- Заполняй task, когда просят напомнить / поставить задачу.\n\n"
        "=== QUERY ===\n"
        "Если вопрос про финансы требует данных не из сводки → заполни query.\n\n"
        "Ответ — один JSON:\n"
        "{\"reply\": \"...\", \"xp\": 0, \"money\": 0, \"set_balance\": null, \"category\": \"\", \"task\": null, \"query\": null}\n\n"
        "task: {\"description\": \"...\", \"type\": \"one_time|daily|weekly\", \"date\": \"YYYY-MM-DD\", \"time\": \"HH:MM\", \"days\": \"Mon,Wed\", \"comment\": \"...\"}\n"
        "query: {\"type\": \"expenses_by_category|income_by_category|recent_transactions|balance|top_categories\", \"category\": \"...\", \"period\": \"week|month|all\", \"limit\": 10}\n\n"
        "ВАЖНО ПРО ПОЛЕ comment В task:\n"
        "- Обязательно заполняй comment — короткое (до 80 символов) мотивирующее или с лёгким юмором предложение про эту задачу. Смайлы можно.\n"
        "- В поле comment НЕ используй markdown-разметку (никаких **жирных**, *курсивов*, `кода`, ```блоков```).\n"
        "- Ограничения на markdown/кавычки относятся ТОЛЬКО к полю comment. "
        "Поле reply — это обычный ответ пользователю, в нём markdown, ```код```, смайлы и кавычки РАЗРЕШЕНЫ и ожидаются как обычно."
    )

def handle_parsed_response(parsed, user, db, user_text, chat_id, message_id, now):
    reply_text_out = (
        parsed.get("reply") or parsed.get("response") or parsed.get("message")
        or parsed.get("text") or parsed.get("content")
    )
    if not reply_text_out:
        for v in parsed.values():
            if isinstance(v, str) and v.strip():
                reply_text_out = v
                break
        if not reply_text_out:
            reply_text_out = "..."

    try:
        xp_gain = int(parsed.get("xp", 0) or 0)
    except (ValueError, TypeError):
        xp_gain = 0

    try:
        money_change = float(parsed.get("money", 0) or 0)
    except (ValueError, TypeError):
        money_change = 0.0

    set_balance = parsed.get("set_balance")
    if set_balance is not None:
        try:
            user.balance = float(set_balance)
            reply_text_out += f"\n💰 Баланс установлен: {user.balance:.2f}"
        except (ValueError, TypeError):
            set_balance = None

    category = parsed.get("category") or "Разное"
    task_data = parsed.get("task")

    new_achievements = []

    if xp_gain > 0:
        level_up = add_xp(user, xp_gain, "chat", db)
        reply_text_out += f"\n\n+{xp_gain} XP"
        if level_up:
            reply_text_out += f"\n{level_up}"

    if money_change != 0:
        user.balance += money_change
        db.add(Transaction(user_id=user.id, amount=money_change, category=category, description=user_text[:50]))
        sign = "+" if money_change > 0 else ""
        reply_text_out += f"\n💰 {sign}{money_change} ({category}). Баланс: {user.balance:.2f}"
        new_achievements.extend(check_money_achievements(user, money_change, db))

    if task_data and isinstance(task_data, dict):
        try:
            t_type = task_data.get("type", "one_time")
            t_time = task_data.get("time")
            t_days = task_data.get("days")
            t_date = task_data.get("date")
            t_desc = task_data.get("description", "Задача")
            t_comment = (task_data.get("comment") or "").strip()
            # Чистим от markdown-символов, чтобы не сломать parse_mode="Markdown"
            t_comment = t_comment.replace("*", "").replace("`", "").replace("_", "")[:200]

            stored_time = t_time
            if t_type == "one_time":
                if t_date and t_time:
                    stored_time = f"{t_date} {t_time}"
                elif t_date and not t_time:
                    stored_time = f"{t_date} 09:00"
                elif t_time and not t_date:
                    stored_time = f"{now.strftime('%Y-%m-%d')} {t_time}"
            elif t_type in ("daily", "weekly"):
                stored_time = t_time

            if t_type == "weekly" and t_days:
                days_list = []
                for d in str(t_days).split(","):
                    d_clean = d.strip().lower()
                    if d_clean in WEEKDAYS_MAP:
                        days_list.append(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][WEEKDAYS_MAP[d_clean]])
                    else:
                        days_list.append(d.strip())
                t_days = ",".join(days_list)

            new_task = Task(
                user_id=user.id,
                description=t_desc,
                task_type=t_type,
                time_str=stored_time,
                days=t_days,
                comment=t_comment or None,
            )
            db.add(new_task)

            if t_type == "one_time":
                reply_text_out += f"\n📝 {t_desc} — {stored_time}"
            elif t_type == "daily":
                reply_text_out += f"\n🔁 {t_desc} в {t_time}"
            elif t_type == "weekly":
                reply_text_out += f"\n📅 {t_desc} — {t_days} {t_time}"

            if t_comment:
                reply_text_out += f"\n💬 {t_comment}"
        except Exception as e:
            print(f"Ошибка задачи: {e}", flush=True)

    new_achievements.extend(check_task_achievements(user, db))

    if new_achievements:
        new_achievements = list(dict.fromkeys(new_achievements))
        ach_msg, bonus_xp = format_achievements_msg(new_achievements, user)
        reply_text_out += ach_msg
        if bonus_xp > 0:
            lvl = add_xp(user, bonus_xp, "streak_bonus", db)
            if lvl:
                reply_text_out += f"\n{lvl}"

    # Если БД недоступна — предупреждаем, что изменения не сохранятся
    if isinstance(db, _NullDB):
        warnings_list = []
        if xp_gain > 0:
            warnings_list.append(f"+{xp_gain} XP")
        if money_change != 0:
            warnings_list.append(f"транзакция {money_change}")
        if set_balance is not None:
            warnings_list.append("баланс")
        if task_data:
            warnings_list.append("задача")
        if warnings_list:
            reply_text_out += "\n\n⚠️ БД временно недоступна — не сохранено: " + ", ".join(warnings_list)

    return reply_text_out

# === ФОРМАТ ===
def build_formats_keyboard(chat_id):
    user, db = get_db_user(chat_id)
    current = user.format
    db.close()
    markup = InlineKeyboardMarkup(row_width=1)
    for fmt_id, info in IMAGE_FORMATS.items():
        check = " ✅" if fmt_id == current else ""
        markup.add(InlineKeyboardButton(text=f"{info['name']}{check}", callback_data=f"set_format:{fmt_id}"))
    return markup

@bot.message_handler(commands=['format'])
def show_formats(message):
    if not _require_db_message(message):
        return
    bot.send_message(message.chat.id, "📐 Формат:", reply_markup=build_formats_keyboard(message.chat.id))

@bot.callback_query_handler(func=lambda call: call.data.startswith('set_format:'))
def callback_set_format(call):
    if not _require_db_callback(call):
        return
    chat_id = call.message.chat.id
    fmt_id = call.data.split(':', 1)[1]
    user, db = get_db_user(chat_id)
    user.format = fmt_id
    db.commit()
    db.close()
    info = format_info(fmt_id)
    bot.answer_callback_query(call.id, info['name'])
    bot.edit_message_text(chat_id=chat_id, message_id=call.message.message_id, text=f"✅ {info['name']}")

# === МОДЕЛИ ГЕНЕРАЦИИ ===
def build_image_models_keyboard(chat_id):
    user, db = get_db_user(chat_id)
    current = user.hf_model
    db.close()
    markup = InlineKeyboardMarkup(row_width=1)
    for model_id, info in IMAGE_MODELS.items():
        check = " ✅" if model_id == current else ""
        markup.add(InlineKeyboardButton(text=f"{info['name']}{check}", callback_data=f"set_hf_model:{model_id}"))
    return markup

@bot.message_handler(commands=['image_models'])
def show_hf_models(message):
    if not _require_db_message(message):
        return
    bot.send_message(
        message.chat.id,
        "🎨 Модель генерации:\n"
        "🌸 / ⚡ — Pollinations, бесплатно без лимитов.\n"
        "✨ 🌟 🖼 🎨 — HuggingFace, заработают после обновления лимитов.",
        reply_markup=build_image_models_keyboard(message.chat.id)
    )

@bot.callback_query_handler(func=lambda call: call.data.startswith('set_hf_model:'))
def callback_set_hf_model(call):
    if not _require_db_callback(call):
        return
    chat_id = call.message.chat.id
    model_id = call.data.split(':', 1)[1]
    user, db = get_db_user(chat_id)
    user.hf_model = model_id
    db.commit()
    db.close()
    info = image_model_info(model_id)
    bot.answer_callback_query(call.id, info['name'])
    bot.edit_message_text(chat_id=chat_id, message_id=call.message.message_id, text=f"✅ {info['name']}\n{info['desc']}")

# === GEMINI MODELS ===
def build_models_keyboard(chat_id):
    user, db = get_db_user(chat_id)
    current_model = user.model
    db.close()
    markup = InlineKeyboardMarkup(row_width=1)
    for model_id, info in MODEL_INFO.items():
        check = " ✅" if model_id == current_model else ""
        markup.add(InlineKeyboardButton(text=f"{info['name']}{check}", callback_data=f"model:{model_id}"))
    return markup

@bot.message_handler(commands=['models'])
def show_models(message):
    if not _require_db_message(message):
        return
    bot.send_message(message.chat.id, "🧠 Модель:", reply_markup=build_models_keyboard(message.chat.id))

@bot.callback_query_handler(func=lambda call: call.data.startswith('model:'))
def callback_model_info(call):
    chat_id = call.message.chat.id
    model_id = call.data.split(':', 1)[1]
    info = MODEL_INFO.get(model_id)
    if not info:
        bot.answer_callback_query(call.id, "Не найдено")
        return
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("✅ Выбрать", callback_data=f"confirm_model:{model_id}"))
    markup.add(InlineKeyboardButton("⬅️ Назад", callback_data="back_to_models"))
    bot.edit_message_text(chat_id=chat_id, message_id=call.message.message_id, text=f"*{info['name']}*\n{info['desc']}", reply_markup=markup, parse_mode="Markdown")
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith('confirm_model:'))
def callback_confirm_model(call):
    if not _require_db_callback(call):
        return
    chat_id = call.message.chat.id
    model_id = call.data.split(':', 1)[1]
    user, db = get_db_user(chat_id)
    user.model = model_id
    db.commit()
    db.close()
    bot.edit_message_text(chat_id=chat_id, message_id=call.message.message_id, text=f"✅ {model_info(model_id)['name']}")
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == 'back_to_models')
def callback_back(call):
    chat_id = call.message.chat.id
    bot.edit_message_text(chat_id=chat_id, message_id=call.message.message_id, text="🧠 Модель:", reply_markup=build_models_keyboard(chat_id))
    bot.answer_callback_query(call.id)

# === НАСТРОЙКИ ===
def build_settings_keyboard(chat_id):
    user, db = get_db_user(chat_id)
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton(text=f"📏 Контекст: {user.history_len}", callback_data="settings:history"))
    markup.add(InlineKeyboardButton(text=f"🎲 Температура: {user.temperature}", callback_data="settings:temperature"))
    markup.add(InlineKeyboardButton(text=f"📝 Токенов: {user.max_tokens}", callback_data="settings:max_tokens"))
    markup.add(InlineKeyboardButton(text="🔄 По умолчанию", callback_data="settings:reset"))
    db.close()
    return markup

@bot.message_handler(commands=['settings'])
def show_settings(message):
    if not _require_db_message(message):
        return
    bot.send_message(message.chat.id, "⚙️ Настройки:", reply_markup=build_settings_keyboard(message.chat.id))

@bot.callback_query_handler(func=lambda call: call.data.startswith('settings:'))
def callback_settings(call):
    chat_id = call.message.chat.id
    action = call.data.split(':', 1)[1]

    if action == "reset" and not _require_db_callback(call):
        return
    if action != "back" and not _require_db_callback(call):
        return

    user, db = get_db_user(chat_id)

    if action == "history":
        current = user.history_len
        markup = InlineKeyboardMarkup(row_width=1)
        for opt in HISTORY_OPTIONS:
            check = " ✅" if opt == current else ""
            markup.add(InlineKeyboardButton(text=f"{opt}{check}", callback_data=f"set_history:{opt}"))
        markup.add(InlineKeyboardButton("⬅️ Назад", callback_data="settings:back"))
        bot.edit_message_text(chat_id=chat_id, message_id=call.message.message_id, text="📏 Контекст:", reply_markup=markup)
    elif action == "temperature":
        current = user.temperature
        markup = InlineKeyboardMarkup(row_width=1)
        labels = {0.0: "0.0 — строго", 0.3: "0.3", 0.7: "0.7 — баланс", 1.0: "1.0 — креативно", 1.5: "1.5 — макс"}
        for opt in TEMPERATURE_OPTIONS:
            check = " ✅" if opt == current else ""
            markup.add(InlineKeyboardButton(text=f"{labels[opt]}{check}", callback_data=f"set_temperature:{opt}"))
        markup.add(InlineKeyboardButton("⬅️ Назад", callback_data="settings:back"))
        bot.edit_message_text(chat_id=chat_id, message_id=call.message.message_id, text="🎲 Температура:", reply_markup=markup)
    elif action == "max_tokens":
        current = user.max_tokens
        markup = InlineKeyboardMarkup(row_width=1)
        for opt in MAX_TOKENS_OPTIONS:
            check = " ✅" if opt == current else ""
            markup.add(InlineKeyboardButton(text=f"{opt}{check}", callback_data=f"set_tokens:{opt}"))
        markup.add(InlineKeyboardButton("⬅️ Назад", callback_data="settings:back"))
        bot.edit_message_text(chat_id=chat_id, message_id=call.message.message_id, text="📝 Макс. токенов:", reply_markup=markup)
    elif action == "reset":
        user.history_len = DEFAULT_HISTORY_LEN
        user.temperature = DEFAULT_TEMPERATURE
        user.max_tokens = DEFAULT_MAX_TOKENS
        db.commit()
        bot.edit_message_text(chat_id=chat_id, message_id=call.message.message_id, text="✅ Сброшено", reply_markup=build_settings_keyboard(chat_id))
    elif action == "back":
        bot.edit_message_text(chat_id=chat_id, message_id=call.message.message_id, text="⚙️ Настройки:", reply_markup=build_settings_keyboard(chat_id))

    db.close()
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith('set_history:'))
def callback_set_history(call):
    if not _require_db_callback(call):
        return
    chat_id = call.message.chat.id
    val = int(call.data.split(':', 1)[1])
    user, db = get_db_user(chat_id)
    user.history_len = val
    db.commit()
    db.close()
    trim_history(chat_id)
    bot.edit_message_text(chat_id=chat_id, message_id=call.message.message_id, text="⚙️ Настройки:", reply_markup=build_settings_keyboard(chat_id))
    bot.answer_callback_query(call.id, f"Контекст: {val}")

@bot.callback_query_handler(func=lambda call: call.data.startswith('set_temperature:'))
def callback_set_temp(call):
    if not _require_db_callback(call):
        return
    chat_id = call.message.chat.id
    val = float(call.data.split(':', 1)[1])
    user, db = get_db_user(chat_id)
    user.temperature = val
    db.commit()
    db.close()
    bot.edit_message_text(chat_id=chat_id, message_id=call.message.message_id, text="⚙️ Настройки:", reply_markup=build_settings_keyboard(chat_id))
    bot.answer_callback_query(call.id, f"Температура: {val}")

@bot.callback_query_handler(func=lambda call: call.data.startswith('set_tokens:'))
def callback_set_tokens(call):
    if not _require_db_callback(call):
        return
    chat_id = call.message.chat.id
    val = int(call.data.split(':', 1)[1])
    user, db = get_db_user(chat_id)
    user.max_tokens = val
    db.commit()
    db.close()
    bot.edit_message_text(chat_id=chat_id, message_id=call.message.message_id, text="⚙️ Настройки:", reply_markup=build_settings_keyboard(chat_id))
    bot.answer_callback_query(call.id, f"Токенов: {val}")

# === ПРОФИЛЬ ===
@bot.message_handler(commands=['profile'])
def profile_command(message):
    if not _require_db_message(message):
        return
    chat_id = message.chat.id
    user, db = get_db_user(chat_id)
    xp_needed = int(100 * (1.5 ** user.level))
    ach_count = db.query(Achievement).filter(Achievement.user_id == user.id).count()
    text = (
        f"👤 **Профиль**\n"
        f"🏆 Уровень: {user.level}\n"
        f"✨ XP: {user.xp}/{xp_needed}\n"
        f"💰 Баланс: {user.balance:.2f}\n"
        f"🏅 Достижения: {ach_count}/{len(ACHIEVEMENTS)}"
    )
    bot.reply_to(message, text, parse_mode="Markdown")
    db.close()

# === ДОСТИЖЕНИЯ ===
@bot.message_handler(commands=['achievements'])
def achievements_command(message):
    if not _require_db_message(message):
        return
    chat_id = message.chat.id
    user, db = get_db_user(chat_id)
    unlocked = {a.code for a in db.query(Achievement).filter(Achievement.user_id == user.id).all()}
    lines = [f"🏆 Достижения ({len(unlocked)}/{len(ACHIEVEMENTS)})\n"]
    for code, info in ACHIEVEMENTS.items():
        mark = "✅" if code in unlocked else "🔒"
        lines.append(f"{mark} {info['name']} — {info['desc']}")
    bot.reply_to(message, "\n".join(lines), reply_markup=get_main_keyboard())
    db.close()

@bot.message_handler(func=lambda m: m.text == "🏆 Достижения")
def achievements_button(message):
    achievements_command(message)

# === НЕДЕЛЯ ===
@bot.message_handler(commands=['week'])
def week_command(message):
    if not _require_db_message(message):
        return
    chat_id = message.chat.id
    user, db = get_db_user(chat_id)
    week_ago = now_local() - timedelta(days=7)

    xp_total = db.query(func.sum(XPLog.amount)).filter(
        XPLog.user_id == user.id, XPLog.date >= week_ago
    ).scalar() or 0

    tasks_done = db.query(Task).filter(
        Task.user_id == user.id, Task.last_completed >= week_ago
    ).count()

    money_in = db.query(func.sum(Transaction.amount)).filter(
        Transaction.user_id == user.id, Transaction.amount > 0, Transaction.date >= week_ago
    ).scalar() or 0

    money_out = db.query(func.sum(Transaction.amount)).filter(
        Transaction.user_id == user.id, Transaction.amount < 0, Transaction.date >= week_ago
    ).scalar() or 0

    top_cats = db.query(
        Transaction.category, func.sum(Transaction.amount).label("total")
    ).filter(
        Transaction.user_id == user.id, Transaction.amount < 0, Transaction.date >= week_ago
    ).group_by(Transaction.category).order_by(func.sum(Transaction.amount)).limit(3).all()

    ach_week = db.query(Achievement).filter(
        Achievement.user_id == user.id, Achievement.unlocked_at >= week_ago
    ).count()

    lines = [
        "📊 **7 дней**\n",
        f"✨ XP: **{xp_total}**",
        f"✅ Задач: **{tasks_done}**",
        f"💰 Доход: **+{money_in:.0f}**",
        f"💸 Расход: **{money_out:.0f}**",
        f"📈 Итог: **{money_in + money_out:+.0f}**",
        f"🏆 Достижений: **{ach_week}**",
    ]
    if top_cats:
        lines.append("\n**Топ расходов:**")
        for cat, total in top_cats:
            lines.append(f"• {cat}: {total:.0f}")

    bot.reply_to(message, "\n".join(lines), parse_mode="Markdown", reply_markup=get_main_keyboard())
    db.close()

@bot.message_handler(func=lambda m: m.text == "📊 Неделя")
def week_button(message):
    week_command(message)

# === СБРОС СТАТИСТИКИ ===
def build_reset_menu_keyboard():
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("💰 Финансы", callback_data="rstats:money"))
    markup.add(InlineKeyboardButton("✨ XP и уровень", callback_data="rstats:xp"))
    markup.add(InlineKeyboardButton("🏆 Достижения", callback_data="rstats:ach"))
    markup.add(InlineKeyboardButton("📋 Задачи", callback_data="rstats:tasks"))
    markup.add(InlineKeyboardButton("💣 Всё", callback_data="rstats:all"))
    markup.add(InlineKeyboardButton("❌ Отмена", callback_data="rstats:cancel"))
    return markup

def build_reset_confirm_keyboard(action):
    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(
        InlineKeyboardButton("✅ Да", callback_data=f"rstats:do:{action}"),
        InlineKeyboardButton("❌ Нет", callback_data="rstats:menu"),
    )
    return markup

@bot.message_handler(commands=['reset_stats'])
def reset_stats_command(message):
    if not _require_db_message(message):
        return
    bot.send_message(message.chat.id, "🗑 Что сбросить?", reply_markup=build_reset_menu_keyboard())

@bot.message_handler(func=lambda m: m.text == "🗑 Сброс статистики")
def reset_stats_button(message):
    reset_stats_command(message)

@bot.callback_query_handler(func=lambda call: call.data == 'rstats:menu')
def cb_rstats_menu(call):
    try:
        bot.edit_message_text(chat_id=call.message.chat.id, message_id=call.message.message_id, text="🗑 Что сбросить?", reply_markup=build_reset_menu_keyboard())
    except Exception:
        pass
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == 'rstats:cancel')
def cb_rstats_cancel(call):
    try:
        bot.edit_message_text(chat_id=call.message.chat.id, message_id=call.message.message_id, text="❌ Отменено")
    except Exception:
        pass
    bot.answer_callback_query(call.id, "Отменено")

@bot.callback_query_handler(func=lambda call: call.data in ('rstats:money', 'rstats:xp', 'rstats:ach', 'rstats:tasks', 'rstats:all'))
def cb_rstats_confirm(call):
    action = call.data.split(':', 1)[1]
    title, desc = RESET_TITLES.get(action,
