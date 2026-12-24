import psycopg2
import hashlib
import time
import os
import secrets

# ===== ИМПОРТ WERKZEUG С АВТОУСТАНОВКОЙ =====
try:
    from werkzeug.security import generate_password_hash, check_password_hash
except ImportError:
    import subprocess
    subprocess.check_call([os.sys.executable, "-m", "pip", "install", "werkzeug"])
    from werkzeug.security import generate_password_hash, check_password_hash

DATABASE_URL = os.environ.get('DATABASE_URL')

def get_connection():
    if not DATABASE_URL:
        raise ValueError("Переменная окружения DATABASE_URL не задана!")
    return psycopg2.connect(DATABASE_URL)

# ===== БЕЗОПАСНОСТЬ =====

def hash_password(password):
    return generate_password_hash(str(password).strip())

def is_werkzeug_hash(stored_hash):
    if not stored_hash:
        return False
    if len(stored_hash) == 64 and ':' not in stored_hash:
        return False
    return True

def verify_password(stored_hash, password):
    password = str(password).strip()
    if is_werkzeug_hash(stored_hash):
        try:
            return check_password_hash(stored_hash, password)
        except Exception:
            return False
    return hashlib.sha256(password.encode()).hexdigest() == stored_hash

def needs_rehash(stored_hash):
    return not is_werkzeug_hash(stored_hash)

# ===== УРОВНИ / XP =====

def level_of(xp):
    """level = floor(sqrt(xp/100)) + 1"""
    xp = max(0, int(xp or 0))
    return int((xp / 100.0) ** 0.5) + 1

def xp_bounds(level):
    """XP-границы уровня: [start, next)"""
    start = 100 * (level - 1) ** 2
    nxt = 100 * level ** 2
    return start, nxt

def level_info(xp):
    xp = max(0, int(xp or 0))
    lvl = level_of(xp)
    start, nxt = xp_bounds(lvl)
    span = max(1, nxt - start)
    into = xp - start
    return {
        "xp": xp,
        "level": lvl,
        "into": into,
        "span": span,
        "next": nxt,
        "progress": round(min(100.0, into / span * 100.0), 1),
        "to_next": max(0, nxt - xp),
    }

def add_xp(user_id, amount):
    if not amount:
        return
    conn = get_connection()
    c = conn.cursor()
    c.execute("UPDATE users SET xp = COALESCE(xp,0) + %s WHERE id = %s", (int(amount), user_id))
    conn.commit()
    conn.close()

# ===== ИНИЦИАЛИЗАЦИЯ БД =====

def init_db():
    conn = get_connection()
    c = conn.cursor()

    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id SERIAL PRIMARY KEY,
        username TEXT UNIQUE,
        password_hash TEXT,
        display_name TEXT,
        last_seen DOUBLE PRECISION DEFAULT 0,
        balance DOUBLE PRECISION DEFAULT 1000,
        xp INTEGER DEFAULT 0,
        total_spent DOUBLE PRECISION DEFAULT 0,
        total_won DOUBLE PRECISION DEFAULT 0,
        spent_cases DOUBLE PRECISION DEFAULT 0,
        won_cases DOUBLE PRECISION DEFAULT 0,
        cases_opened INTEGER DEFAULT 0,
        spent_upgrades DOUBLE PRECISION DEFAULT 0,
        won_upgrades DOUBLE PRECISION DEFAULT 0,
        total_upgrades INTEGER DEFAULT 0,
        spent_contracts DOUBLE PRECISION DEFAULT 0,
        won_contracts DOUBLE PRECISION DEFAULT 0,
        total_contracts INTEGER DEFAULT 0,
        best_win_streak INTEGER DEFAULT 0,
        current_win_streak INTEGER DEFAULT 0,
        battle_wins INTEGER DEFAULT 0,
        battle_losses INTEGER DEFAULT 0,
        consecutive_battle_wins INTEGER DEFAULT 0,
        best_battle_streak INTEGER DEFAULT 0,
        upgrade_wins INTEGER DEFAULT 0,
        upgrade_losses INTEGER DEFAULT 0,
        consecutive_upgrade_wins INTEGER DEFAULT 0,
        contract_wins INTEGER DEFAULT 0,
        items_sold INTEGER DEFAULT 0,
        money_earned INTEGER DEFAULT 0,
        highest_balance DOUBLE PRECISION DEFAULT 0,
        hardest_upgrade_chance DOUBLE PRECISION DEFAULT 100,
        days_played INTEGER DEFAULT 0,
        last_login_date TEXT
    )''')
    c.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS xp INTEGER DEFAULT 0")

    c.execute('''CREATE TABLE IF NOT EXISTS inventory (
        id SERIAL PRIMARY KEY,
        user_id INTEGER,
        name TEXT,
        price DOUBLE PRECISION,
        rarity TEXT,
        image TEXT
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS drop_feed (
        id SERIAL PRIMARY KEY,
        user_id INTEGER,
        user_name TEXT,
        item_name TEXT,
        item_price DOUBLE PRECISION,
        item_image TEXT,
        case_name TEXT,
        timestamp DOUBLE PRECISION
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS transactions (
        id SERIAL PRIMARY KEY,
        user_id INTEGER,
        type TEXT,
        amount DOUBLE PRECISION,
        balance_after DOUBLE PRECISION,
        description TEXT,
        timestamp DOUBLE PRECISION
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS battles (
        id SERIAL PRIMARY KEY,
        code TEXT UNIQUE,
        creator_id INTEGER,
        case_type TEXT,
        rounds INTEGER DEFAULT 3,
        max_players INTEGER DEFAULT 5,
        status TEXT DEFAULT 'waiting',
        current_round INTEGER DEFAULT 0,
        round_started_at DOUBLE PRECISION DEFAULT 0,
        created_at DOUBLE PRECISION,
        bots_enabled BOOLEAN DEFAULT TRUE
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS battle_players (
        battle_id INTEGER,
        user_id INTEGER,
        display_name TEXT,
        ready BOOLEAN DEFAULT FALSE,
        score DOUBLE PRECISION DEFAULT 0,
        round_wins INTEGER DEFAULT 0,
        joined_at DOUBLE PRECISION,
        PRIMARY KEY (battle_id, user_id)
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS battle_drops (
        id SERIAL PRIMARY KEY,
        battle_id INTEGER,
        round INTEGER,
        user_id INTEGER,
        item_name TEXT,
        item_price DOUBLE PRECISION,
        item_image TEXT,
        rarity TEXT,
        dropped_at DOUBLE PRECISION DEFAULT 0,
        UNIQUE (battle_id, round, user_id)
    )''')
    c.execute("ALTER TABLE battle_drops ADD COLUMN IF NOT EXISTS dropped_at DOUBLE PRECISION DEFAULT 0")

    conn.commit()
    conn.close()

def init_equipped_table():
    conn = get_connection()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS equipped_items (
        user_id INTEGER PRIMARY KEY,
        weapon_item_id INTEGER,
        gloves_item_id INTEGER,
        torso_item_id INTEGER,
        legs_item_id INTEGER,
        headgear_item_id INTEGER
    )''')
    conn.commit()
    conn.close()

def init_achievements_db():
    conn = get_connection()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS achievements (
        id SERIAL PRIMARY KEY,
        code TEXT UNIQUE,
        name TEXT,
        description TEXT,
        icon TEXT,
        category TEXT,
        reward INTEGER DEFAULT 0,
        requirement INTEGER DEFAULT 1
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS user_achievements (
        user_id INTEGER,
        achievement_id INTEGER,
        unlocked_at DOUBLE PRECISION,
        progress INTEGER DEFAULT 0,
        PRIMARY KEY (user_id, achievement_id)
    )''')
    conn.commit()
    conn.close()
    populate_achievements_catalog()

def populate_achievements_catalog():
    ACHIEVEMENTS = [
        ("first_case", "Первый кейс", "Открой свой первый кейс", "🎁", "cases", 500, 1),
        ("case_addict", "Кейсоман", "Открой 10 кейсов", "📦", "cases", 1000, 10),
        ("case_manic", "Зависимый", "Открой 100 кейсов", "🌀", "cases", 5000, 100),
        ("case_legend", "Легенда кейсов", "Открой 500 кейсов", "👑", "cases", 25000, 500),
        ("big_spender", "Транжира", "Потрать 1,000,000 на кейсы", "💸", "cases", 10000, 1000000),
        ("uncommon_luck", "Необычный улов", "Выбей необычный предмет", "🟢", "rarity", 300, 1),
        ("rare_find", "Редкая находка", "Выбей редкий предмет", "🔵", "rarity", 1000, 1),
        ("epic_moment", "Эпический момент", "Выбей эпический предмет", "🟣", "rarity", 3000, 1),
        ("legendary_drop", "Легенда!", "Выбей легендарный предмет", "🟠", "rarity", 10000, 1),
        ("mythic_god", "Прикосновение бога", "Выбей мифический предмет", "🔴", "rarity", 50000, 1),
        ("jackpot", "ДЖЕКПОТ", "Выбей предмет дороже кейса в 100 раз", "💎", "rarity", 100000, 1),
        ("first_million", "Первый миллион", "Накопи 1,000,000 на балансе", "💰", "money", 5000, 1000000),
        ("rich", "Богач", "Накопи 10,000,000 на балансе", "🏦", "money", 50000, 10000000),
        ("seller", "Продавец", "Продай 50 предметов", "🏷️", "money", 1000, 50),
        ("trader", "Торговец", "Продай на 1,000,000 суммарно", "💼", "money", 10000, 1000000),
        ("first_upgrade", "Первый апгрейд", "Сделай первый апгрейд", "⬆️", "upgrade", 500, 1),
        ("upgrade_gambler", "Азартный", "Сделай 25 апгрейдов", "🎲", "upgrade", 2500, 25),
        ("lucky_streak", "Полоса удачи", "5 успешных апгрейдов подряд", "🍀", "upgrade", 5000, 5),
        ("madman", "Безумец", "Успешный апгрейд с шансом <5%", "🤯", "upgrade", 15000, 1),
        ("first_contract", "Первый контракт", "Выполни первый контракт", "📜", "contract", 500, 1),
        ("contractor", "Контрактник", "Выполни 25 контрактов", "📋", "contract", 2500, 25),
        ("risk_taker", "Рисковый", "Успешный hard-контракт", "⚡", "contract", 5000, 1),
        ("first_battle", "Первый баттл", "Сыграй первый баттл", "⚔️", "battle", 1000, 1),
        ("fighter", "Боец", "Сыграй 10 баттлов", "🥊", "battle", 3000, 10),
        ("champion", "Чемпион", "Выиграй 5 баттлов", "🏆", "battle", 10000, 5),
        ("dominator", "Доминатор", "Выиграй баттл 3-0", "👊", "battle", 15000, 1),
        ("battle_streak", "Серия побед", "3 победы в баттлах подряд", "🔥", "battle", 8000, 3),
        ("collector", "Коллекционер", "Имей 30 предметов одновременно", "🎒", "other", 2000, 30),
        ("equipped", "Экипирован", "Надень полный комплект (5 слотов)", "🛡️", "other", 3000, 5),
        ("veteran", "Ветеран", "Заходи 7 разных дней", "📅", "other", 5000, 7),
    ]
    conn = get_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT COUNT(*) FROM achievements")
        if c.fetchone()[0] == 0:
            for ach in ACHIEVEMENTS:
                c.execute("""INSERT INTO achievements (code, name, description, icon, category, reward, requirement)
                             VALUES (%s,%s,%s,%s,%s,%s,%s)""", ach)
            conn.commit()
    finally:
        conn.close()

# ===== АВТОРИЗАЦИЯ =====

def register_user(username, password, display_name):
    username = str(username).strip()
    password = str(password).strip()
    display_name = str(display_name).strip()
    if len(password) < 6:
        return {"success": False, "message": "Пароль должен быть не короче 6 символов!"}
    if len(username) < 3:
        return {"success": False, "message": "Логин должен быть не короче 3 символов!"}
    if not display_name:
        return {"success": False, "message": "Введите отображаемый ник!"}
    conn = get_connection()
    c = conn.cursor()
    try:
        hashed = hash_password(password)
        c.execute("""INSERT INTO users (username, password_hash, display_name, balance)
                     VALUES (%s, %s, %s, %s) RETURNING id""",
                  (username, hashed, display_name, 1000))
        user_id = c.fetchone()[0]
        conn.commit()
        return {"success": True, "user_id": user_id, "balance": 1000}
    except psycopg2.IntegrityError:
        conn.rollback()
        return {"success": False, "message": "Этот логин уже занят!"}
    except Exception as e:
        conn.rollback()
        return {"success": False, "message": f"Ошибка: {str(e)}"}
    finally:
        conn.close()

def login_user(username, password):
    username = str(username).strip()
    password = str(password).strip()
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT id, password_hash, balance, display_name FROM users WHERE username = %s", (username,))
    user = c.fetchone()
    if not user:
        conn.close()
        return {"success": False, "message": "Неверный логин или пароль!"}
    user_id, stored_hash, balance, display_name = user
    if not verify_password(stored_hash, password):
        conn.close()
        return {"success": False, "message": "Неверный логин или пароль!"}
    if needs_rehash(stored_hash):
        c.execute("UPDATE users SET password_hash = %s WHERE id = %s", (hash_password(password), user_id))
        conn.commit()
    conn.close()
    return {"success": True, "user_id": user_id, "balance": balance, "display_name": display_name}

# ===== ПОЛЬЗОВАТЕЛЬ =====

def get_user_data(user_id):
    conn = get_connection()
    c = conn.cursor()
    c.execute('''SELECT balance, total_spent, total_won, cases_opened, display_name, last_seen,
                 total_upgrades, total_contracts,
                 spent_cases, won_cases, spent_upgrades, won_upgrades, spent_contracts, won_contracts,
                 COALESCE(xp,0)
                 FROM users WHERE id = %s''', (user_id,))
    data = c.fetchone()
    conn.close()
    if not data:
        return None
    return {
        "balance": data[0], "spent": data[1], "won": data[2], "opened": data[3],
        "display_name": data[4], "last_seen": data[5], "upgrades": data[6], "contracts": data[7],
        "spent_cases": data[8], "won_cases": data[9],
        "spent_upgrades": data[10], "won_upgrades": data[11],
        "spent_contracts": data[12], "won_contracts": data[13],
        "xp": data[14]
    }

def update_balance(user_id, amount):
    conn = get_connection()
    c = conn.cursor()
    c.execute("UPDATE users SET balance = balance + %s WHERE id = %s", (amount, user_id))
    conn.commit()
    conn.close()

def update_stats(user_id, spent=0, won=0, cases=0, upgrades=0, contracts=0,
                 spent_cases=0, won_cases=0, spent_upgrades=0, won_upgrades=0, spent_contracts=0, won_contracts=0):
    conn = get_connection()
    c = conn.cursor()
    c.execute('''UPDATE users SET
        total_spent = total_spent + %s, total_won = total_won + %s,
        cases_opened = cases_opened + %s, total_upgrades = total_upgrades + %s,
        total_contracts = total_contracts + %s,
        spent_cases = spent_cases + %s, won_cases = won_cases + %s,
        spent_upgrades = spent_upgrades + %s, won_upgrades = won_upgrades + %s,
        spent_contracts = spent_contracts + %s, won_contracts = won_contracts + %s
        WHERE id = %s''',
        (spent, won, cases, upgrades, contracts,
         spent_cases, won_cases, spent_upgrades, won_upgrades, spent_contracts, won_contracts, user_id))
    conn.commit()
    conn.close()

def update_last_seen(user_id):
    conn = get_connection()
    c = conn.cursor()
    c.execute("UPDATE users SET last_seen = %s WHERE id = %s", (time.time(), user_id))
    conn.commit()
    conn.close()

def reset_user_stats(user_id):
    conn = get_connection()
    c = conn.cursor()
    c.execute('''UPDATE users SET
        total_spent = 0, total_won = 0, cases_opened = 0, total_upgrades = 0, total_contracts = 0,
        spent_cases = 0, won_cases = 0, spent_upgrades = 0, won_upgrades = 0, spent_contracts = 0, won_contracts = 0
        WHERE id = %s''', (user_id,))
    conn.commit()
    conn.close()

# ===== ИНВЕНТАРЬ =====

def add_item(user_id, name, price, rarity, image=""):
    conn = get_connection()
    c = conn.cursor()
    c.execute("INSERT INTO inventory (user_id, name, price, rarity, image) VALUES (%s, %s, %s, %s, %s) RETURNING id",
              (user_id, name, price, rarity, image))
    item_id = c.fetchone()[0]
    conn.commit()
    conn.close()
    return item_id

def get_inventory(user_id):
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT id, name, price, rarity, image FROM inventory WHERE user_id = %s", (user_id,))
    items = [{"id": row[0], "name": row[1], "price": row[2], "rarity": row[3], "image": row[4]} for row in c.fetchall()]
    conn.close()
    return items

def remove_item(user_id, item_id):
    conn = get_connection()
    c = conn.cursor()
    c.execute("DELETE FROM inventory WHERE id = %s AND user_id = %s", (item_id, user_id))
    conn.commit()
    conn.close()

def sell_item(user_id, item_id):
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT price FROM inventory WHERE id = %s AND user_id = %s", (item_id, user_id))
    res = c.fetchone()
    if not res:
        conn.close()
        return 0
    price = res[0]
    c.execute("DELETE FROM inventory WHERE id = %s AND user_id = %s", (item_id, user_id))
    c.execute("UPDATE users SET balance = balance + %s WHERE id = %s", (price, user_id))
    conn.commit()
    conn.close()
    return price

# ===== ДРОП-ЛЕНТА =====

def add_drop_feed(user_id, user_name, item_name, item_price, item_image, case_name):
    conn = get_connection()
    c = conn.cursor()
    c.execute("INSERT INTO drop_feed (user_id, user_name, item_name, item_price, item_image, case_name, timestamp) VALUES (%s, %s, %s, %s, %s, %s, %s)",
              (user_id, user_name, item_name, item_price, item_image, case_name, time.time()))
    conn.commit()
    c.execute("DELETE FROM drop_feed WHERE id NOT IN (SELECT id FROM drop_feed ORDER BY timestamp DESC LIMIT 50)")
    conn.commit()
    conn.close()

def get_drop_feed(limit=20):
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT user_name, item_name, item_price, item_image, case_name, timestamp FROM drop_feed ORDER BY timestamp DESC LIMIT %s", (limit,))
    rows = c.fetchall()
    conn.close()
    return [{"user": row[0], "item": row[1], "price": row[2], "image": row[3], "case": row[4], "time": row[5]} for row in rows]

def get_online_users():
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT display_name FROM users WHERE last_seen > %s", (time.time() - 300,))
    users = [row[0] for row in c.fetchall()]
    conn.close()
    return users

# ===== ТРАНЗАКЦИИ =====

def add_transaction(user_id, type, amount, balance_after, description=""):
    conn = get_connection()
    c = conn.cursor()
    c.execute("INSERT INTO transactions (user_id, type, amount, balance_after, description, timestamp) VALUES (%s, %s, %s, %s, %s, %s)",
              (user_id, type, amount, balance_after, description, time.time()))
    conn.commit()
    conn.close()

def get_transactions(user_id, limit=20):
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT type, amount, balance_after, description, timestamp FROM transactions WHERE user_id = %s ORDER BY timestamp DESC LIMIT %s", (user_id, limit))
    rows = c.fetchall()
    conn.close()
    return [{"type": row[0], "amount": row[1], "balance_after": row[2], "description": row[3], "time": row[4]} for row in rows]

# ===== ЭКИПИРОВКА (ИСПРАВЛЕНО: защита от SQL injection) =====

def get_equipped(user_id):
    conn = get_connection()
    c = conn.cursor()
    c.execute("""SELECT weapon_item_id, gloves_item_id, torso_item_id, legs_item_id, headgear_item_id
                 FROM equipped_items WHERE user_id=%s""", (user_id,))
    row = c.fetchone()
    conn.close()
    if not row:
        return {"weapon": None, "gloves": None, "torso": None, "legs": None, "headgear": None}
    return {"weapon": row[0], "gloves": row[1], "torso": row[2], "legs": row[3], "headgear": row[4]}

def equip_item(user_id, item_id, item_type):
    SLOT_MAP = {
        "Пистолет": "weapon", "Пистолет-пулемёт": "weapon", "Дробовик": "weapon",
        "Винтовка": "weapon", "Штурмовая винтовка": "weapon", "Снайперская": "weapon",
        "Нож": "weapon", "Перчатки": "gloves", "Торс": "torso",
        "Ноги": "legs", "Голова": "headgear"
    }
    
    # 🔒 БЕЗОПАСНОСТЬ: whitelist для слотов предотвращает SQL injection
    VALID_SLOTS = {"weapon", "gloves", "torso", "legs", "headgear"}
    slot = SLOT_MAP.get(item_type)
    if not slot or slot not in VALID_SLOTS:
        return {"success": False, "message": "Этот предмет нельзя надеть"}
    
    conn = get_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT id FROM inventory WHERE id=%s AND user_id=%s", (item_id, user_id))
        if not c.fetchone():
            return {"success": False, "message": "Предмет не найден в инвентаре"}
        
        # Безопасно т.к. slot проверен через whitelist выше
        column_name = f"{slot}_item_id"
        
        c.execute(f"""INSERT INTO equipped_items (user_id, {column_name})
                      VALUES (%s, %s)
                      ON CONFLICT (user_id) DO UPDATE SET {column_name} = EXCLUDED.{column_name}""",
                  (user_id, item_id))
        conn.commit()
        return {"success": True, "slot": slot, "item_id": item_id}
    except Exception as e:
        conn.rollback()
        return {"success": False, "message": str(e)}
    finally:
        conn.close()

def unequip_item(user_id, slot):
    # 🔒 БЕЗОПАСНОСТЬ: строгая валидация через whitelist
    VALID_SLOTS = ["weapon", "gloves", "torso", "legs", "headgear"]
    if slot not in VALID_SLOTS:
        return {"success": False, "message": "Неверный слот"}
    
    conn = get_connection()
    c = conn.cursor()
    try:
        # Безопасно т.к. slot проверен через whitelist
        column_name = f"{slot}_item_id"
        c.execute(f"UPDATE equipped_items SET {column_name} = NULL WHERE user_id=%s", (user_id,))
        conn.commit()
        return {"success": True, "slot": slot}
    finally:
        conn.close()

def get_equipped_items_full(user_id):
    equipped_ids = get_equipped(user_id)
    result = {}
    conn = get_connection()
    c = conn.cursor()
    for slot, item_id in equipped_ids.items():
        if item_id:
            c.execute("SELECT id, name, price, rarity, image FROM inventory WHERE id=%s AND user_id=%s", (item_id, user_id))
            row = c.fetchone()
            if row:
                result[slot] = {"id": row[0], "name": row[1], "price": row[2], "rarity": row[3], "image": row[4]}
            else:
                result[slot] = None
        else:
            result[slot] = None
    conn.close()
    return result

# ===== АЧИВКИ =====

def check_and_unlock_achievement(user_id, achievement_code, current_progress):
    conn = get_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT id, requirement, reward FROM achievements WHERE code=%s", (achievement_code,))
        row = c.fetchone()
        if not row:
            return False
        ach_id, requirement, reward = row
        c.execute("SELECT 1 FROM user_achievements WHERE user_id=%s AND achievement_id=%s", (user_id, ach_id))
        if c.fetchone():
            return False
        c.execute("""INSERT INTO user_achievements (user_id, achievement_id, progress, unlocked_at)
                     VALUES (%s,%s,%s,%s)
                     ON CONFLICT (user_id, achievement_id) DO UPDATE SET progress = %s""",
                  (user_id, ach_id, current_progress, None, current_progress))
        if current_progress >= requirement:
            c.execute("UPDATE user_achievements SET unlocked_at = %s WHERE user_id=%s AND achievement_id=%s",
                      (time.time(), user_id, ach_id))
            # награда деньгами + XP за ачивку
            c.execute("UPDATE users SET balance = balance + %s, xp = COALESCE(xp,0) + 100 WHERE id = %s",
                      (reward, user_id))
            conn.commit()
            return True
        else:
            conn.commit()
            return False
    except Exception:
        conn.rollback()
        return False
    finally:
        conn.close()

def get_user_achievements(user_id):
    conn = get_connection()
    c = conn.cursor()
    c.execute("""SELECT a.id, a.code, a.name, a.description, a.icon, a.category, a.reward, a.requirement,
                        ua.progress, ua.unlocked_at
                 FROM achievements a
                 LEFT JOIN user_achievements ua ON ua.achievement_id = a.id AND ua.user_id = %s
                 ORDER BY a.category, a.id""", (user_id,))
    rows = c.fetchall()
    conn.close()
    return [{
        "id": r[0], "code": r[1], "name": r[2], "description": r[3],
        "icon": r[4], "category": r[5], "reward": r[6], "requirement": r[7],
        "progress": r[8] or 0, "unlocked": r[9] is not None, "unlocked_at": r[9]
    } for r in rows]

def get_achievements_summary(user_id):
    achievements = get_user_achievements(user_id)
    total = len(achievements)
    unlocked = sum(1 for a in achievements if a['unlocked'])
    total_reward = sum(a['reward'] for a in achievements if a['unlocked'])
    return {"total": total, "unlocked": unlocked, "reward": total_reward}

def run_achievement_checks(user_id, event_type, event_data):
    unlocked_new = []
    user = get_user_data(user_id)
    if not user:
        return []
    conn = get_connection()
    c = conn.cursor()
    try:
        if event_type == 'case_opened':
            check_and_unlock_achievement(user_id, 'first_case', user['opened'])
            check_and_unlock_achievement(user_id, 'case_addict', user['opened'])
            check_and_unlock_achievement(user_id, 'case_manic', user['opened'])
            check_and_unlock_achievement(user_id, 'case_legend', user['opened'])
            check_and_unlock_achievement(user_id, 'big_spender', int(user['spent_cases'] or 0))
            rarity = event_data.get('rarity')
            rarity_map = {
                'uncommon': 'uncommon_luck', 'rare': 'rare_find', 'epic': 'epic_moment',
                'legendary': 'legendary_drop', 'mythic': 'mythic_god'
            }
            if rarity in rarity_map:
                if check_and_unlock_achievement(user_id, rarity_map[rarity], 1):
                    unlocked_new.append(rarity_map[rarity])
            item_price = event_data.get('item_price', 0)
            case_price = event_data.get('case_price', 1)
            if item_price >= case_price * 100:
                if check_and_unlock_achievement(user_id, 'jackpot', 1):
                    unlocked_new.append('jackpot')
            if item_price > case_price:
                c.execute("UPDATE users SET current_win_streak = current_win_streak + 1 WHERE id = %s", (user_id,))
            else:
                c.execute("UPDATE users SET current_win_streak = 0 WHERE id = %s", (user_id,))
            c.execute("SELECT current_win_streak, best_win_streak FROM users WHERE id = %s", (user_id,))
            streak_row = c.fetchone()
            if streak_row and streak_row[0] > (streak_row[1] or 0):
                c.execute("UPDATE users SET best_win_streak = current_win_streak WHERE id = %s", (user_id,))
            conn.commit()

        elif event_type == 'item_sold':
            c.execute("SELECT items_sold, money_earned FROM users WHERE id = %s", (user_id,))
            row = c.fetchone()
            sold_count = (row[0] or 0) + 1
            money_earned = (row[1] or 0) + event_data.get('price', 0)
            c.execute("UPDATE users SET items_sold = %s, money_earned = %s WHERE id = %s",
                      (sold_count, money_earned, user_id))
            conn.commit()
            check_and_unlock_achievement(user_id, 'seller', sold_count)
            check_and_unlock_achievement(user_id, 'trader', int(money_earned))

        elif event_type == 'upgrade_done':
            c.execute("SELECT upgrade_wins, upgrade_losses FROM users WHERE id = %s", (user_id,))
            row = c.fetchone()
            wins = row[0] or 0
            losses = row[1] or 0
            if event_data.get('success'):
                wins += 1
                c.execute("UPDATE users SET upgrade_wins = %s WHERE id = %s", (wins, user_id))
                c.execute("UPDATE users SET consecutive_upgrade_wins = COALESCE(consecutive_upgrade_wins, 0) + 1 WHERE id = %s", (user_id,))
            else:
                losses += 1
                c.execute("UPDATE users SET upgrade_losses = %s, consecutive_upgrade_wins = 0 WHERE id = %s", (losses, user_id))
            conn.commit()
            total_upgrades = wins + losses
            check_and_unlock_achievement(user_id, 'first_upgrade', total_upgrades)
            check_and_unlock_achievement(user_id, 'upgrade_gambler', total_upgrades)
            c.execute("SELECT consecutive_upgrade_wins FROM users WHERE id = %s", (user_id,))
            streak = c.fetchone()[0] or 0
            check_and_unlock_achievement(user_id, 'lucky_streak', streak)
            if event_data.get('chance') and event_data['chance'] < 5 and event_data.get('success'):
                check_and_unlock_achievement(user_id, 'madman', 1)

        elif event_type == 'contract_done':
            c.execute("SELECT contract_wins FROM users WHERE id = %s", (user_id,))
            wins = (c.fetchone()[0] or 0) + (1 if event_data.get('success') else 0)
            c.execute("UPDATE users SET contract_wins = %s WHERE id = %s", (wins, user_id))
            conn.commit()
            check_and_unlock_achievement(user_id, 'first_contract', wins)
            check_and_unlock_achievement(user_id, 'contractor', wins)
            if event_data.get('difficulty') == 'hard' and event_data.get('success'):
                check_and_unlock_achievement(user_id, 'risk_taker', 1)

        elif event_type == 'battle_finished':
            c.execute("SELECT battle_wins, battle_losses, consecutive_battle_wins, best_battle_streak FROM users WHERE id = %s", (user_id,))
            row = c.fetchone()
            bw = row[0] or 0
            bl = row[1] or 0
            cbw = row[2] or 0
            bbs = row[3] or 0
            if event_data.get('won'):
                bw += 1
                cbw += 1
                if cbw > bbs:
                    bbs = cbw
                c.execute("UPDATE users SET xp = COALESCE(xp,0) + 50 WHERE id = %s", (user_id,))
            else:
                bl += 1
                cbw = 0
            c.execute("""UPDATE users SET battle_wins=%s, battle_losses=%s,
                         consecutive_battle_wins=%s, best_battle_streak=%s WHERE id=%s""",
                      (bw, bl, cbw, bbs, user_id))
            conn.commit()
            total_battles = bw + bl
            check_and_unlock_achievement(user_id, 'first_battle', total_battles)
            check_and_unlock_achievement(user_id, 'fighter', total_battles)
            check_and_unlock_achievement(user_id, 'champion', bw)
            check_and_unlock_achievement(user_id, 'battle_streak', cbw)
            if event_data.get('perfect_win'):
                check_and_unlock_achievement(user_id, 'dominator', 1)

        elif event_type == 'equipped_full':
            if event_data.get('slots_filled', 0) >= 5:
                if check_and_unlock_achievement(user_id, 'equipped', 5):
                    unlocked_new.append('equipped')

        elif event_type == 'inventory_check':
            check_and_unlock_achievement(user_id, 'collector', event_data.get('count', 0))

        elif event_type == 'daily_login':
            c.execute("SELECT days_played FROM users WHERE id = %s", (user_id,))
            days = (c.fetchone()[0] or 0) + 1
            c.execute("UPDATE users SET days_played = %s WHERE id = %s", (days, user_id))
            conn.commit()
            check_and_unlock_achievement(user_id, 'veteran', days)

        check_and_unlock_achievement(user_id, 'first_million', int(user['balance'] or 0))
        check_and_unlock_achievement(user_id, 'rich', int(user['balance'] or 0))
        if (user['balance'] or 0) > (user.get('highest_balance') or 0):
            c.execute("UPDATE users SET highest_balance = %s WHERE id = %s", (user['balance'], user_id))
            conn.commit()

    except Exception:
        conn.rollback()
    finally:
        conn.close()
    return unlocked_new

# ===== БАТТЛЫ + БОТЫ =====

BATTLE_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
BOT_NAMES = ["РобоКоля", "LuckyBot", "CaseMaster_3000", "ЖелезнаяРука", "NightHunter_AI",
             "КриптоКидала", "СтальнойНерв", "ФантомBot", "ТурбоТапок", "БешеныйДилер"]

def get_battle_meta(battle_id):
    conn = get_connection()
    c = conn.cursor()
    c.execute("""SELECT status, current_round, round_started_at, bots_enabled, max_players, created_at, case_type
                 FROM battles WHERE id=%s""", (battle_id,))
    r = c.fetchone()
    conn.close()
    if not r:
        return None
    return {"status": r[0], "current_round": r[1], "round_started_at": r[2],
            "bots_enabled": r[3], "max_players": r[4], "created_at": r[5], "case_type": r[6]}

def add_bot(battle_id):
    conn = get_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT max_players, status FROM battles WHERE id=%s", (battle_id,))
        r = c.fetchone()
        if not r or r[1] != 'waiting':
            return None
        c.execute("SELECT COUNT(*) FROM battle_players WHERE battle_id=%s", (battle_id,))
        if c.fetchone()[0] >= r[0]:
            return None
        c.execute("SELECT COUNT(*) FROM battle_players WHERE battle_id=%s AND user_id < 0", (battle_id,))
        bot_count = c.fetchone()[0]
        bot_id = -(battle_id * 100 + bot_count + 1)
        name = "🤖 " + BOT_NAMES[bot_count % len(BOT_NAMES)]
        c.execute("""INSERT INTO battle_players (battle_id, user_id, display_name, ready, joined_at)
                     VALUES (%s,%s,%s,TRUE,%s)""", (battle_id, bot_id, name, time.time()))
        conn.commit()
        return {"user_id": bot_id, "name": name}
    except psycopg2.IntegrityError:
        conn.rollback()
        return None
    finally:
        conn.close()

def get_bots_without_drop(battle_id, rnd):
    conn = get_connection()
    c = conn.cursor()
    c.execute("""SELECT bp.user_id, bp.display_name FROM battle_players bp
                 LEFT JOIN battle_drops bd ON bd.battle_id = bp.battle_id AND bd.round = %s AND bd.user_id = bp.user_id
                 WHERE bp.battle_id = %s AND bp.user_id < 0 AND bd.id IS NULL""", (rnd, battle_id))
    rows = c.fetchall()
    conn.close()
    return rows

def create_battle(creator_id, display_name, case_type, rounds, max_players, bots_enabled=True):
    conn = get_connection()
    c = conn.cursor()
    try:
        while True:
            code = ''.join(secrets.choice(BATTLE_CODE_ALPHABET) for _ in range(4))
            try:
                c.execute("""INSERT INTO battles (code, creator_id, case_type, rounds, max_players, bots_enabled, created_at)
                             VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                          (code, creator_id, case_type, rounds, max_players, bots_enabled, time.time()))
                bid = c.fetchone()[0]
                c.execute("""INSERT INTO battle_players (battle_id, user_id, display_name, ready, joined_at)
                             VALUES (%s,%s,%s,TRUE,%s)""", (bid, creator_id, display_name, time.time()))
                conn.commit()
                return {"id": bid, "code": code}
            except psycopg2.IntegrityError:
                conn.rollback()
    finally:
        conn.close()

def get_battle_by_code(code):
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT id, code, creator_id, case_type, rounds, max_players, status, current_round, round_started_at FROM battles WHERE code = %s", (code,))
    r = c.fetchone()
    conn.close()
    if not r:
        return None
    return {"id": r[0], "code": r[1], "creator_id": r[2], "case_type": r[3], "rounds": r[4],
            "max_players": r[5], "status": r[6], "current_round": r[7], "round_started_at": r[8]}

def join_battle(battle_id, user_id, display_name):
    conn = get_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT max_players, status FROM battles WHERE id=%s", (battle_id,))
        r = c.fetchone()
        if not r:
            return {"success": False, "message": "Комната не найдена"}
        if r[1] != 'waiting':
            return {"success": False, "message": "Баттл уже идёт"}
        c.execute("SELECT COUNT(*) FROM battle_players WHERE battle_id=%s", (battle_id,))
        if c.fetchone()[0] >= r[0]:
            return {"success": False, "message": "Комната заполнена"}
        c.execute("SELECT 1 FROM battle_players WHERE battle_id=%s AND user_id=%s", (battle_id, user_id))
        if c.fetchone():
            return {"success": False, "message": "Ты уже в этой комнате"}
        c.execute("INSERT INTO battle_players (battle_id, user_id, display_name, ready, joined_at) VALUES (%s,%s,%s,FALSE,%s)",
                  (battle_id, user_id, display_name, time.time()))
        conn.commit()
        return {"success": True}
    finally:
        conn.close()

def leave_battle(battle_id, user_id):
    conn = get_connection()
    c = conn.cursor()
    c.execute("DELETE FROM battle_players WHERE battle_id=%s AND user_id=%s", (battle_id, user_id))
    conn.commit()
    conn.close()

def set_ready(battle_id, user_id, ready):
    conn = get_connection()
    c = conn.cursor()
    c.execute("UPDATE battle_players SET ready=%s WHERE battle_id=%s AND user_id=%s", (ready, battle_id, user_id))
    conn.commit()
    conn.close()

def start_battle(battle_id, entry_fee):
    conn = get_connection()
    c = conn.cursor()
    try:
        # 🔒 Блокировка строки баттла для предотвращения race condition
        c.execute("SELECT status FROM battles WHERE id=%s FOR UPDATE", (battle_id,))
        battle_row = c.fetchone()
        if not battle_row or battle_row[0] != 'waiting':
            return {"success": False, "message": "Баттл уже начат или не существует"}
        
        c.execute("SELECT user_id FROM battle_players WHERE battle_id=%s", (battle_id,))
        uids = [r[0] for r in c.fetchall()]
        if len(uids) < 2:
            return {"success": False, "message": "Нужно минимум 2 игрока"}
        
        humans = [u for u in uids if u > 0]
        
        # Проверяем баланс ВСЕХ пользователей перед списанием
        if humans:
            c.execute("SELECT id, balance FROM users WHERE id = ANY(%s)", (humans,))
            balances = {row[0]: row[1] for row in c.fetchall()}
            
            for uid in humans:
                if balances.get(uid, 0) < entry_fee:
                    return {"success": False, "message": "Не у всех хватает баланса на вход"}
        
        # Теперь списываем
        c.execute("""UPDATE battles SET status='active', current_round=1, round_started_at=%s
                     WHERE id=%s AND status='waiting'""", (time.time(), battle_id))
        
        for uid in humans:
            c.execute("UPDATE users SET balance = balance - %s WHERE id=%s",
                      (entry_fee, uid))
        
        conn.commit()
        return {"success": True, "players": uids}
    except Exception as e:
        conn.rollback()
        return {"success": False, "message": str(e)}
    finally:
        conn.close()

def record_battle_drop(battle_id, rnd, user_id, item):
    conn = get_connection()
    c = conn.cursor()
    try:
        c.execute("""INSERT INTO battle_drops (battle_id, round, user_id, item_name, item_price, item_image, rarity, dropped_at)
                     VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (battle_id, round, user_id) DO NOTHING""",
                  (battle_id, rnd, user_id, item['name'], item['price'], item.get('image', ''), item['rarity'], time.time()))
        inserted = c.rowcount == 1
        conn.commit()
        return inserted
    finally:
        conn.close()

def get_last_drop_time(battle_id, rnd):
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT MAX(dropped_at) FROM battle_drops WHERE battle_id=%s AND round=%s", (battle_id, rnd))
    r = c.fetchone()
    conn.close()
    return r[0] if r else None

def get_players_without_drop(battle_id, rnd):
    conn = get_connection()
    c = conn.cursor()
    c.execute("""SELECT bp.user_id FROM battle_players bp
                 LEFT JOIN battle_drops bd ON bd.battle_id = bp.battle_id AND bd.round = %s AND bd.user_id = bp.user_id
                 WHERE bp.battle_id = %s AND bd.id IS NULL""", (rnd, battle_id))
    rows = [r[0] for r in c.fetchall()]
    conn.close()
    return rows

def resolve_and_advance(battle_id, rnd, total_rounds):
    conn = get_connection()
    c = conn.cursor()
    finished = False
    try:
        c.execute("SELECT user_id, item_price FROM battle_drops WHERE battle_id=%s AND round=%s", (battle_id, rnd))
        rows = c.fetchall()
        if not rows:
            return
        mx = max(r[1] for r in rows)
        for uid, price in rows:
            c.execute("UPDATE battle_players SET score = score + %s WHERE battle_id=%s AND user_id=%s", (price, battle_id, uid))
            if price == mx:
                c.execute("UPDATE battle_players SET round_wins = round_wins + 1 WHERE battle_id=%s AND user_id=%s", (battle_id, uid))
        if rnd >= total_rounds:
            c.execute("UPDATE battles SET status='finished' WHERE id=%s", (battle_id,))
            finished = True
        else:
            c.execute("UPDATE battles SET current_round=%s, round_started_at=%s WHERE id=%s", (rnd + 1, time.time(), battle_id))
        conn.commit()
    finally:
        conn.close()
    if finished:
        st = get_battle_state(battle_id)
        if st and st['players']:
            winner = max(st['players'], key=lambda p: p['score'])
            for p in st['players']:
                try:
                    run_achievement_checks(p['user_id'], 'battle_finished', {
                        'won': p['user_id'] == winner['user_id'],
                        'perfect_win': p['wins'] >= total_rounds
                    })
                except Exception:
                    pass

def get_battle_state(battle_id):
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT code, case_type, rounds, max_players, status, current_round, creator_id FROM battles WHERE id=%s", (battle_id,))
    b = c.fetchone()
    if not b:
        conn.close()
        return None
    c.execute("SELECT user_id, display_name, ready, score, round_wins FROM battle_players WHERE battle_id=%s ORDER BY joined_at", (battle_id,))
    players = [{"user_id": r[0], "name": r[1], "ready": r[2], "score": r[3], "wins": r[4]} for r in c.fetchall()]
    c.execute("SELECT round, user_id, item_name, item_price, item_image, rarity FROM battle_drops WHERE battle_id=%s ORDER BY id", (battle_id,))
    drops = [{"round": r[0], "user_id": r[1], "name": r[2], "price": r[3], "image": r[4], "rarity": r[5]} for r in c.fetchall()]
    conn.close()
    return {"battle": {"code": b[0], "case_type": b[1], "rounds": b[2], "max_players": b[3],
                       "status": b[4], "current_round": b[5], "creator_id": b[6]},
            "players": players, "drops": drops}
