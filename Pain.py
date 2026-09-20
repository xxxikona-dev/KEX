import asyncio
import os
import logging
import sys
import textwrap
import re
import random
import sqlite3
from io import BytesIO
from datetime import datetime
import uuid
from typing import Optional, List, Tuple, Dict, Any

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    InlineKeyboardButton, InlineKeyboardMarkup,
    FSInputFile, BufferedInputFile
)
from aiogram.client.session.aiohttp import AiohttpSession
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
from dotenv import load_dotenv

# Импорт для CryptoBot API
try:
    from aiocryptopay import AioCryptoPay, Networks
    CRYPTOPAY_AVAILABLE = True
except ImportError:
    print("⚠️ Библиотека aiocryptopay не установлена. Установите: pip install aiocryptopay")
    CRYPTOPAY_AVAILABLE = False

# --- КОНФИГУРАЦИЯ ---
load_dotenv()

TOKEN = os.getenv("BOT_TOKEN")
CRYPTOBOT_TOKEN = os.getenv("CRYPTOBOT_TOKEN")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
FONTS_DIR = os.path.join(BASE_DIR, "fonts")
DB_PATH = os.path.join(BASE_DIR, "users.db")
LABEL_PATH = os.path.join(BASE_DIR, "Label.JPG")

# ID администраторов
ADMIN_IDS = [5153650495, 8225633174]

# Канал для проверки подписки
REQUIRED_CHANNEL = "@cdgg_shopz"

# Цена одной генерации в USDT
PRICE_PER_PHOTO = 1

# Настройки генерации
JPEG_QUALITY = 95
PREVIEW_QUALITY = 85
DEFAULT_CHARS_LIMIT = 30
DEFAULT_MAX_LINES = 3
DEFAULT_LINE_SPACING = 10
DEFAULT_BLUR = 0.25
NOISE_INTENSITY = 8

# Настройки рассылки
BROADCAST_DELAY = 0.05
BROADCAST_UPDATE_INTERVAL = 10

# --- ЛОГИРОВАНИЕ ---
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    stream=sys.stdout
)
logger = logging.getLogger(__name__)

# --- ИНИЦИАЛИЗАЦИЯ БОТА ---
bot = Bot(token=TOKEN, session=AiohttpSession())
dp = Dispatcher()

# Инициализация CryptoBot
crypto: Optional[AioCryptoPay] = None
if CRYPTOBOT_TOKEN and CRYPTOPAY_AVAILABLE:
    try:
        crypto = AioCryptoPay(token=CRYPTOBOT_TOKEN, network=Networks.MAIN_NET)
        logger.info("✅ CryptoBot API инициализирован")
    except Exception as e:
        logger.error(f"❌ Ошибка инициализации CryptoBot: {e}")
        crypto = None


# ==================== ЭМОДЗИ И ИКОНКИ ====================

class Emoji:
    """Централизованное хранилище эмодзи"""
    # Основные
    WAVE = "👋"
    SPARKLES = "✨"
    CROWN = "👑"
    STAR = "⭐"
    FIRE = "🔥"
    HEART = "❤️"
    CHECK = "✅"
    CROSS = "❌"
    WARNING = "⚠️"
    INFO = "ℹ️"
    LOCK = "🔒"
    KEY = "🔑"
    SHIELD = "🛡️"
    
    # Навигация
    ARROW_LEFT = "⬅️"
    ARROW_RIGHT = "➡️"
    ARROW_UP = "⬆️"
    ARROW_DOWN = "⬇️"
    BACK = "🔙"
    HOME = "🏠"
    
    # Категории и документы
    FOLDER = "📁"
    DOCUMENT = "📄"
    PASSPORT = "🛂"
    ID_CARD = "🪪"
    IMAGE = "🖼"
    CAMERA = "📸"
    
    # Действия
    CHOOSE = "✅"
    CANCEL = "🚫"
    REFRESH = "🔄"
    SEARCH = "🔍"
    SEND = "📤"
    EDIT = "✏️"
    
    # Оплата
    MONEY = "💰"
    CARD = "💳"
    COIN = "🪙"
    GIFT = "🎁"
    DIAMOND = "💎"
    
    # Статистика
    CHART = "📊"
    USERS = "👥"
    SUCCESS = "✅"
    TIME = "⏱"
    
    # Прочее
    WAND = "🪄"
    MAGIC = "✨"
    ROCKET = "🚀"
    LIGHTNING = "⚡"
    GEAR = "⚙️"
    MEGAPHONE = "📢"
    BELL = "🔔"


# ==================== КОНСТАНТЫ UI ====================

class UIText:
    """Централизованные тексты интерфейса"""
    
    # Главное меню
    MAIN_MENU_TITLE = f"{Emoji.WAVE} <b>Добро пожаловать!</b>"
    MAIN_MENU_SUBTITLE = "Профессиональный генератор документов"
    MAIN_MENU_CHOOSE = f"{Emoji.FOLDER} <b>Выберите категорию:</b>"
    MAIN_MENU_ADMIN_PRICE = f"{Emoji.CROWN} <b>Бесплатный доступ</b> (админ)"
    MAIN_MENU_USER_PRICE = f"{Emoji.MONEY} <b>Стоимость:</b> {{price}} USDT за фото"
    
    # Подписка
    SUBSCRIPTION_TITLE = f"{Emoji.LOCK} <b>Требуется подписка</b>"
    SUBSCRIPTION_TEXT = (
        f"Для использования бота необходимо\n"
        f"подписаться на наш канал.\n\n"
        f"{Emoji.SPARKLES} Это займёт всего пару секунд!"
    )
    SUBSCRIPTION_BUTTON = f"{Emoji.MEGAPHONE} Подписаться"
    SUBSCRIPTION_CHECK = f"{Emoji.CHECK} Я подписался"
    SUBSCRIPTION_SUCCESS = f"{Emoji.CHECK} Подписка подтверждена!"
    SUBSCRIPTION_FAILED = f"{Emoji.CROSS} Вы ещё не подписались"
    
    # Выбор шаблона
    TEMPLATE_TITLE = f"{Emoji.IMAGE} <b>Выбор шаблона</b>"
    TEMPLATE_CATEGORY = f"{Emoji.FOLDER} <b>Категория:</b> {{category}}"
    TEMPLATE_NAME = f"{Emoji.DOCUMENT} <b>Шаблон:</b> {{name}}"
    TEMPLATE_COUNTER = f"{{current}} / {{total}}"
    TEMPLATE_WATERMARK_NOTE = f"<i>{Emoji.WARNING} Предпросмотр с водяными знаками</i>"
    TEMPLATE_CHOOSE = f"{Emoji.CHOOSE} Выбрать"
    
    # Ввод данных
    INPUT_TITLE = f"{Emoji.EDIT} <b>Введите данные</b>"
    INPUT_FIELDS_HEADER = f"{Emoji.DOCUMENT} <b>10 строк данных:</b>"
    INPUT_EXAMPLE_HEADER = f"{Emoji.SPARKLES} <b>Пример:</b>"
    INPUT_HINT = f"{Emoji.INFO} Отправьте данные одним сообщением"
    INPUT_ERROR = f"{Emoji.WARNING} Нужно ровно 10 строк! Сейчас: {{count}}"
    
    # Оплата
    PAYMENT_TITLE = f"{Emoji.CARD} <b>Счёт на оплату</b>"
    PAYMENT_AMOUNT = f"{Emoji.COIN} <b>Сумма:</b> {{amount}} USDT"
    PAYMENT_ID = f"{Emoji.KEY} <b>ID:</b> <code>{{id}}</code>"
    PAYMENT_STEPS = (
        f"1️⃣ Нажмите «{Emoji.MONEY} Оплатить»\n"
        f"2️⃣ Оплатите счёт в @CryptoBot\n"
        f"3️⃣ Нажмите «{Emoji.CHECK} Я оплатил»"
    )
    PAYMENT_BUTTON_PAY = f"{Emoji.MONEY} Оплатить"
    PAYMENT_BUTTON_CHECK = f"{Emoji.CHECK} Я оплатил"
    PAYMENT_SUCCESS = f"{Emoji.SUCCESS} <b>Фото готово!</b>\n\nСпасибо за покупку {Emoji.HEART}"
    PAYMENT_PENDING = f"{Emoji.TIME} Платёж ещё не обнаружен"
    PAYMENT_ERROR = f"{Emoji.CROSS} Ошибка создания счёта"
    
    # Админ
    ADMIN_FREE_MODE = f"{Emoji.CROWN} <b>Админский режим</b>\n\nГенерация бесплатно"
    ADMIN_RESULT = f"{Emoji.SUCCESS} <b>Фото готово!</b>\n\n{Emoji.CROWN} Админский режим"
    ADMIN_BROADCAST_TITLE = f"{Emoji.MEGAPHONE} <b>Режим рассылки</b>"
    ADMIN_BROADCAST_HINT = "Отправьте сообщение для рассылки всем пользователям"
    ADMIN_BROADCAST_CANCEL = f"{Emoji.CANCEL} Отменить рассылку"
    ADMIN_BROADCAST_STARTED = f"{Emoji.ROCKET} Начинаю рассылку...\n{Emoji.USERS} Получателей: {{count}}"
    ADMIN_BROADCAST_PROGRESS = (
        f"{Emoji.REFRESH} <b>Рассылка...</b>\n\n"
        f"{Emoji.SUCCESS} Отправлено: {{success}}\n"
        f"{Emoji.CROSS} Ошибок: {{failed}}\n"
        f"{Emoji.TIME} Осталось: {{left}}"
    )
    ADMIN_BROADCAST_DONE = (
        f"{Emoji.CHECK} <b>Рассылка завершена!</b>\n\n"
        f"{Emoji.CHART} <b>Статистика:</b>\n"
        f"• {Emoji.SUCCESS} Успешно: {{success}}\n"
        f"• {Emoji.CROSS} Ошибок: {{failed}}\n"
        f"• {Emoji.USERS} Всего: {{total}}"
    )
    ADMIN_BROADCAST_CANCELLED = f"{Emoji.CHECK} Рассылка отменена"
    ADMIN_NO_USERS = f"{Emoji.CROSS} Нет пользователей для рассылки"
    ADMIN_NO_RIGHTS = f"{Emoji.CROSS} Недостаточно прав"
    
    # Статистика
    STATS_TITLE = f"{Emoji.CHART} <b>Статистика бота</b>"
    
    # Ошибки
    ERROR_GENERIC = f"{Emoji.CROSS} Произошла ошибка. Попробуйте позже"
    ERROR_SESSION = f"{Emoji.WARNING} Сессия истекла. Введите /start"
    ERROR_NO_TEMPLATES = f"{Emoji.CROSS} Нет доступных шаблонов"
    ERROR_PAYMENT_UNAVAILABLE = f"{Emoji.CROSS} Платёжная система недоступна"


# ==================== УТИЛИТЫ ====================

class ConfigParser:
    """Парсер конфигурационных файлов"""
    
    @staticmethod
    def parse_line(line: str) -> Optional[Dict[str, Any]]:
        try:
            vals = [float(x.strip()) for x in line.split(',')]
            return {
                "coord": (vals[0], vals[1]),
                "size": int(vals[2]),
                "rotate": vals[3],
                "color": (int(vals[4]), int(vals[5]), int(vals[6])),
                "alpha": int(vals[7]),
                "width": int(vals[8]) if int(vals[8]) > 0 else DEFAULT_CHARS_LIMIT,
                "spacing": vals[9],
                "lines": int(vals[10]),
                "blur": vals[11] if len(vals) > 11 else DEFAULT_BLUR
            }
        except (ValueError, IndexError) as e:
            logger.warning(f"Ошибка парсинга строки конфига: {line} - {e}")
            return None


class FontManager:
    """Менеджер шрифтов"""
    
    FONT_EXTENSIONS = ['.ttf', '.otf', '.TTF', '.OTF']
    
    @classmethod
    def get_font_path(cls, category: str, font_type: str = "1") -> Optional[str]:
        folder = os.path.join(FONTS_DIR, category)
        if not os.path.exists(folder):
            return None
        
        for ext in cls.FONT_EXTENSIONS:
            path = os.path.join(folder, font_type + ext)
            if os.path.exists(path):
                return path
        
        for file in os.listdir(folder):
            if file.startswith(font_type):
                if any(file.lower().endswith(ext.lower()) for ext in cls.FONT_EXTENSIONS):
                    return os.path.join(folder, file)
        
        return None
    
    @classmethod
    def load_font(cls, path: Optional[str], size: int) -> ImageFont.FreeTypeFont:
        if path and os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception as e:
                logger.warning(f"Ошибка загрузки шрифта {path}: {e}")
        
        fallback_fonts = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
            "arialbd.ttf",
            "arial.ttf",
        ]
        
        for font_path in fallback_fonts:
            if os.path.exists(font_path):
                try:
                    return ImageFont.truetype(font_path, size)
                except:
                    continue
        
        return ImageFont.load_default()


class Transliterator:
    """Транслитерация русских букв в английские"""
    
    TRANSLIT_DICT = {
        'А': 'A', 'Б': 'B', 'В': 'V', 'Г': 'G', 'Д': 'D', 'Е': 'E', 'Ё': '2',
        'Ж': 'J', 'З': 'Z', 'И': 'I', 'Й': 'Q', 'К': 'K', 'Л': 'L', 'М': 'M',
        'Н': 'N', 'О': 'O', 'П': 'P', 'Р': 'R', 'С': 'S', 'Т': 'T', 'У': 'U',
        'Ф': 'F', 'Х': 'H', 'Ц': 'C', 'Ч': '3', 'Ш': '4', 'Щ': 'W', 'Ъ': 'X',
        'Ы': 'Y', 'Ь': '9', 'Э': '6', 'Ю': '7', 'Я': '8',
        'а': 'A', 'б': 'B', 'в': 'V', 'г': 'G', 'д': 'D', 'е': 'E', 'ё': '2',
        'ж': 'J', 'з': 'Z', 'и': 'I', 'й': 'Q', 'к': 'K', 'л': 'L', 'м': 'M',
        'н': 'N', 'о': 'O', 'п': 'P', 'р': 'R', 'с': 'S', 'т': 'T', 'у': 'U',
        'ф': 'F', 'х': 'H', 'ц': 'C', 'ч': '3', 'ш': '4', 'щ': 'W', 'ъ': 'X',
        'ы': 'Y', 'ь': '9', 'э': '6', 'ю': '7', 'я': '8'
    }
    
    @classmethod
    def transliterate(cls, text: str) -> str:
        result = []
        for char in text:
            if char in cls.TRANSLIT_DICT:
                result.append(cls.TRANSLIT_DICT[char])
            elif char.isalpha() and char.isascii():
                result.append(char.upper())
            elif char.isdigit():
                result.append(char)
        return ''.join(result)


class DataGenerator:
    """Генератор случайных данных"""
    
    FIRST_NAMES = [
        "АЛЕКСАНДР", "ДМИТРИЙ", "МАКСИМ", "СЕРГЕЙ", "АНДРЕЙ",
        "АЛЕКСЕЙ", "ИВАН", "ЕВГЕНИЙ", "МИХАИЛ", "ВЛАДИМИР"
    ]
    LAST_NAMES = [
        "ИВАНОВ", "ПЕТРОВ", "СИДОРОВ", "СМИРНОВ", "КУЗНЕЦОВ",
        "ПОПОВ", "ВАСИЛЬЕВ", "ЗАЙЦЕВ", "СОКОЛОВ", "МИХАЙЛОВ"
    ]
    PATRONYMICS = [
        "АЛЕКСАНДРОВИЧ", "ДМИТРИЕВИЧ", "МАКСИМОВИЧ", "СЕРГЕЕВИЧ", "АНДРЕЕВИЧ",
        "АЛЕКСЕЕВИЧ", "ИВАНОВИЧ", "ЕВГЕНЬЕВИЧ", "МИХАЙЛОВИЧ", "ВЛАДИМИРОВИЧ"
    ]
    BIRTH_PLACES = [
        "ГОР. МОСКВА", "ГОР. САНКТ-ПЕТЕРБУРГ", "ГОР. НОВОСИБИРСК",
        "ГОР. ЕКАТЕРИНБУРГ", "ГОР. КАЗАНЬ"
    ]
    ISSUED_BY = [
        "ОТДЕЛОМ ВНУТРЕННИХ ДЕЛ ГОР. МОСКВЫ",
        "УПРАВЛЕНИЕМ ВНУТРЕННИХ ДЕЛ ПО ЦАО",
        "ОТДЕЛОМ ВНУТРЕННИХ ДЕЛ ГОР. САНКТ-ПЕТЕРБУРГА"
    ]
    
    @classmethod
    def generate(cls) -> List[str]:
        year = random.randint(1970, 2000)
        month = random.randint(1, 12)
        day = random.randint(1, 28)
        birth_date = f"{day:02d}.{month:02d}.{year}"
        
        issue_year = year + random.randint(18, 25)
        issue_date = f"{random.randint(1, 28):02d}.{random.randint(1, 12):02d}.{issue_year}"
        
        passport_num = f"{random.randint(1000, 9999)}{random.randint(100000, 999999)}"
        
        return [
            random.choice(cls.LAST_NAMES)[:9],
            random.choice(cls.FIRST_NAMES)[:7],
            random.choice(cls.PATRONYMICS)[:8],
            birth_date,
            random.choice(cls.BIRTH_PLACES),
            random.choice(["МУЖ.", "ЖЕН."]),
            random.choice(cls.ISSUED_BY),
            issue_date,
            f"{random.randint(100, 999):03d}{random.randint(100, 999):03d}",
            passport_num[:10]
        ]


# ==================== БАЗА ДАННЫХ ====================

class Database:
    """Класс для работы с базой данных"""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()
    
    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn
    
    def _init_db(self):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    first_name TEXT,
                    last_name TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS payments (
                    payment_id TEXT PRIMARY KEY,
                    user_id INTEGER,
                    status TEXT DEFAULT 'pending',
                    invoice_id TEXT,
                    category TEXT,
                    template TEXT,
                    user_data TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    completed_at TIMESTAMP
                )
            ''')
            
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_payments_user_id ON payments(user_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_payments_status ON payments(status)')
            
            conn.commit()
    
    def add_user(self, user_id: int, username: str = None, 
                 first_name: str = None, last_name: str = None):
        with self._get_connection() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO users (user_id, username, first_name, last_name) VALUES (?, ?, ?, ?)",
                (user_id, username, first_name, last_name)
            )
            conn.commit()
    
    def create_payment(self, payment_id: str, user_id: int, invoice_id: str,
                       category: str, template: str, user_data: str) -> str:
        with self._get_connection() as conn:
            conn.execute(
                """INSERT INTO payments 
                   (payment_id, user_id, invoice_id, category, template, user_data, status) 
                   VALUES (?, ?, ?, ?, ?, ?, 'pending')""",
                (payment_id, user_id, invoice_id, category, template, user_data)
            )
            conn.commit()
        return payment_id
    
    def update_payment_status(self, payment_id: str, status: str):
        with self._get_connection() as conn:
            conn.execute(
                "UPDATE payments SET status = ?, completed_at = CURRENT_TIMESTAMP WHERE payment_id = ?",
                (status, payment_id)
            )
            conn.commit()
    
    def get_payment(self, payment_id: str) -> Optional[Dict]:
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT * FROM payments WHERE payment_id = ?",
                (payment_id,)
            )
            row = cursor.fetchone()
            return dict(row) if row else None
    
    def get_all_user_ids(self) -> List[int]:
        user_ids = set()
        with self._get_connection() as conn:
            try:
                cursor = conn.execute("SELECT user_id FROM users")
                user_ids.update(row[0] for row in cursor.fetchall())
            except Exception as e:
                logger.warning(f"Ошибка чтения users: {e}")
            
            try:
                cursor = conn.execute("SELECT DISTINCT user_id FROM payments")
                user_ids.update(row[0] for row in cursor.fetchall())
            except Exception as e:
                logger.warning(f"Ошибка чтения payments: {e}")
        return list(user_ids)
    
    def get_stats(self) -> Dict[str, int]:
        with self._get_connection() as conn:
            total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            total_payments = conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0]
            completed_payments = conn.execute(
                "SELECT COUNT(*) FROM payments WHERE status = 'completed'"
            ).fetchone()[0]
            
            return {
                "total_users": total_users,
                "total_payments": total_payments,
                "completed_payments": completed_payments
            }


db = Database(DB_PATH)


# ==================== СОСТОЯНИЯ FSM ====================

class Form(StatesGroup):
    choosing_category = State()
    browsing_templates = State()
    inputting_data = State()
    waiting_payment = State()
    waiting_post_message = State()


# ==================== ФУНКЦИИ РАБОТЫ С ШАБЛОНАМИ ====================

def get_categories() -> List[str]:
    if not os.path.exists(TEMPLATES_DIR):
        return []
    return [
        d for d in os.listdir(TEMPLATES_DIR)
        if os.path.isdir(os.path.join(TEMPLATES_DIR, d))
    ]


def get_config(category: str) -> Tuple[Optional[List[Dict]], Optional[Dict], bool]:
    path = os.path.join(TEMPLATES_DIR, category, "coo.txt")
    if not os.path.exists(path):
        return None, None, False
    
    config = []
    scode_config = None
    has_scode = False
    
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()
            scode_line_num = -1
            
            for i, line in enumerate(lines):
                line_num = i + 1
                clean_line = line.split('#')[0].strip()
                
                if not clean_line:
                    continue
                
                if clean_line.lower() == 'scode':
                    has_scode = True
                    scode_line_num = line_num
                    continue
                
                cfg = ConfigParser.parse_line(clean_line)
                if cfg is None:
                    continue
                
                if has_scode and line_num == scode_line_num + 1:
                    scode_config = cfg
                else:
                    config.append(cfg)
        
        return config, scode_config, has_scode
    except Exception as e:
        logger.error(f"Ошибка загрузки конфига {category}: {e}")
        return None, None, False


def format_passport_number(text: str) -> str:
    clean = text.replace(" ", "")
    if len(clean) == 10 and clean.isdigit():
        return f"{clean[:2]}  {clean[2:4]}  {clean[4:]}"
    return text


def generate_scode_lines(data: List[str]) -> List[str]:
    lastname = Transliterator.transliterate(data[0])
    firstname = Transliterator.transliterate(data[1])
    patronymic = Transliterator.transliterate(data[2])
    birth_date = data[3].strip()
    
    raw_gender = data[5].strip().upper()
    if raw_gender in ('М', 'МУЖ.', 'M'):
        gender_code = 'M'
    elif raw_gender in ('Ж', 'ЖЕН.', 'F'):
        gender_code = 'F'
    else:
        gender_code = 'M'
    
    issue_date = data[7].strip()
    department_code = re.sub(r'[^0-9]', '', data[8])
    passport_number = re.sub(r'[^0-9]', '', data[9])
    
    try:
        birth_day, birth_month, birth_year = birth_date.split('.')
        issue_day, issue_month, issue_year = issue_date.split('.')
        birth_short = f"{birth_year[-2:]}{birth_month}{birth_day}"
        issue_short = f"{issue_year[-2:]}{issue_month}{issue_day}"
    except (ValueError, IndexError):
        birth_short = "000000"
        issue_short = "000000"
    
    # После отчества ставится '<' вместо '3'
    line1 = f"PNRUS{lastname}<<{firstname}<{patronymic}<"
    line1 = line1.ljust(44, '<')
    
    random_digits = f"{random.randint(0, 99):02d}"
    line2 = f"{passport_number}RUS{birth_short}{gender_code}{'<' * 7}7{issue_short}{department_code}<{random_digits}"
    line2 = line2.ljust(44, '<')
    
    return [line1, line2]


# ==================== УЛУЧШЕННЫЕ ВОДЯНЫЕ ЗНАКИ ====================

class WatermarkEngine:
    """
    Улучшенный движок водяных знаков.
    
    Особенности:
    - Многослойные водяные знаки (крупные + мелкие)
    - Диагональная сетка
    - Центральный крупный знак
    - Микротекст по краям
    - Разные стили для разных типов
    - Плавная прозрачность
    """
    
    MAIN_TEXTS = ["DEMO", "SAMPLE", "NOT VALID"]
    RU_TEXTS = ["ОБРАЗЕЦ", "ТЕСТ", "НЕДЕЙСТВИТЕЛЕН"]
    MICRO_TEXT = "DEMO • SAMPLE • NOT VALID • ОБРАЗЕЦ • ТЕСТ • "
    
    @classmethod
    def _get_font(cls, size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
        """Загружает шрифт для водяных знаков"""
        font_names = (
            ["arialbd.ttf", "Arial_Bold.ttf", "DejaVuSans-Bold.ttf"]
            if bold else
            ["arial.ttf", "Arial.ttf", "DejaVuSans.ttf"]
        )
        
        search_paths = [
            "/usr/share/fonts/truetype/dejavu/",
            "/usr/share/fonts/truetype/liberation/",
            "/usr/share/fonts/truetype/freefont/",
            "/usr/share/fonts/",
            "",
        ]
        
        for path in search_paths:
            for name in font_names:
                full_path = os.path.join(path, name) if path else name
                if os.path.exists(full_path):
                    try:
                        return ImageFont.truetype(full_path, size)
                    except:
                        continue
        
        return ImageFont.load_default()
    
    @classmethod
    def _create_diagonal_grid(cls, size: Tuple[int, int]) -> Image.Image:
        """Создаёт слой с диагональной сеткой текста"""
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        
        width, height = size
        font = cls._get_font(72, bold=True)
        
        # Диагональные линии под углом -30°
        spacing_x = 340
        spacing_y = 180
        
        texts = cls.MAIN_TEXTS + cls.RU_TEXTS
        
        for y in range(-height, height * 2, spacing_y):
            for x in range(-width, width * 2, spacing_x):
                text = random.choice(texts)
                
                # Создаём отдельный слой для повёрнутого текста
                bbox = draw.textbbox((0, 0), text, font=font)
                tw = bbox[2] - bbox[0]
                th = bbox[3] - bbox[1]
                
                txt_layer = Image.new(
                    "RGBA",
                    (tw + 80, th + 80),
                    (0, 0, 0, 0)
                )
                txt_draw = ImageDraw.Draw(txt_layer)
                
                # Мягкая прозрачность
                opacity = random.randint(50, 75)
                
                # Тень для объёма
                txt_draw.text(
                    (40 + tw // 2 + 1, 40 + th // 2 + 1),
                    text, font=font,
                    fill=(0, 0, 0, opacity // 3),
                    anchor="mm"
                )
                
                # Основной текст
                txt_draw.text(
                    (40 + tw // 2, 40 + th // 2),
                    text, font=font,
                    fill=(255, 255, 255, opacity),
                    anchor="mm"
                )
                
                # Поворот
                angle = random.randint(-35, -25)
                txt_layer = txt_layer.rotate(
                    angle, expand=1, resample=Image.BICUBIC
                )
                
                layer.alpha_composite(txt_layer, (x, y))
        
        return layer
    
    @classmethod
    def _create_center_stamp(cls, size: Tuple[int, int]) -> Image.Image:
        """Создаёт крупный центральный водяной знак"""
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        
        width, height = size
        
        # Размер шрифта пропорционален ширине изображения
        font_size = int(width * 0.18)
        font = cls._get_font(font_size, bold=True)
        
        text = "DEMO"
        
        # Двойной контур для чёткости
        for offset in [(2, 2), (-2, -2), (0, 0)]:
            bbox = draw.textbbox((0, 0), text, font=font)
            tw = bbox[2] - bbox[0]
            th = bbox[3] - bbox[1]
            
            center_x = width // 2 + offset[0]
            center_y = height // 2 + offset[1]
            
            draw.text(
                (center_x, center_y),
                text, font=font,
                fill=(255, 255, 255, 30),
                anchor="mm",
                stroke_width=2,
                stroke_fill=(255, 255, 255, 20)
            )
        
        # Поворот на -25°
        layer = layer.rotate(-25, expand=0, resample=Image.BICUBIC, fillcolor=(0, 0, 0, 0))
        
        return layer
    
    @classmethod
    def _create_microtext_border(cls, size: Tuple[int, int]) -> Image.Image:
        """Создаёт микротекст по краям изображения"""
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        
        width, height = size
        font = cls._get_font(14, bold=False)
        
        # Верхняя граница
        text = cls.MICRO_TEXT * ((width // 200) + 2)
        draw.text((10, 8), text, font=font, fill=(255, 255, 255, 55))
        
        # Нижняя граница
        draw.text((10, height - 22), text, font=font, fill=(255, 255, 255, 55))
        
        # Левая граница (вертикально)
        for y in range(30, height - 30, 20):
            draw.text((6, y), "D", font=font, fill=(255, 255, 255, 45))
        
        # Правая граница
        for y in range(30, height - 30, 20):
            draw.text((width - 18, y), "S", font=font, fill=(255, 255, 255, 45))
        
        return layer
    
    @classmethod
    def _add_noise_and_grain(cls, image: Image.Image) -> Image.Image:
        """Добавляет шум и зернистость"""
        # Конвертируем в RGB для добавления шума
        rgb_image = image.convert("RGB")
        pixels = rgb_image.load()
        
        width, height = rgb_image.size
        
        # Случайный шум
        for _ in range(width * height // 150):
            x = random.randint(0, width - 1)
            y = random.randint(0, height - 1)
            r, g, b = pixels[x, y]
            noise = random.randint(-20, 20)
            pixels[x, y] = (
                max(0, min(255, r + noise)),
                max(0, min(255, g + noise)),
                max(0, min(255, b + noise))
            )
        
        # Возвращаем RGBA
        return rgb_image.convert("RGBA")
    
    @classmethod
    def apply(cls, image: Image.Image) -> Image.Image:
        """
        Применяет полный набор водяных знаков к изображению.
        
        Слои (снизу вверх):
        1. Диагональная сетка текста
        2. Центральный крупный знак
        3. Микротекст по краям
        4. Шум и зернистость
        """
        base = image.copy().convert("RGBA")
        width, height = base.size
        
        # Слой 1: Диагональная сетка
        grid = cls._create_diagonal_grid((width, height))
        base = Image.alpha_composite(base, grid)
        
        # Слой 2: Центральный знак
        center = cls._create_center_stamp((width, height))
        base = Image.alpha_composite(base, center)
        
        # Слой 3: Микротекст
        microtext = cls._create_microtext_border((width, height))
        base = Image.alpha_composite(base, microtext)
        
        # Слой 4: Шум
        base = cls._add_noise_and_grain(base)
        
        # Лёгкое понижение контраста для "размытия" водяных знаков
        enhancer = ImageEnhance.Contrast(base.convert("RGB"))
        base = enhancer.enhance(0.98).convert("RGBA")
        
        return base


# ==================== ОБРАБОТКА ИЗОБРАЖЕНИЙ ====================

class ImageProcessor:
    """Класс для обработки изображений"""
    
    @staticmethod
    def add_noise(layer: Image.Image, intensity: int = NOISE_INTENSITY) -> Image.Image:
        width, height = layer.size
        pixels = layer.load()
        
        for y in range(height):
            for x in range(width):
                try:
                    r, g, b, a = pixels[x, y]
                    if a > 0:
                        noise = random.randint(-intensity, intensity)
                        new_a = max(20, min(255, a + noise))
                        pixels[x, y] = (r, g, b, new_a)
                except (IndexError, TypeError):
                    pass
        
        return layer
    
    @staticmethod
    def draw_text_on_layer(img: Image.Image, text: str, font: ImageFont.FreeTypeFont,
                           config: Dict[str, Any]) -> None:
        text = str(text).upper()
        
        bbox = font.getbbox(text)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        
        padding = 100
        txt_layer = Image.new("RGBA", (tw + padding * 2, th + padding * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(txt_layer)
        
        fill_color = config["color"] + (config.get("alpha", 225),)
        d.text(
            (padding + tw // 2, padding + th // 2),
            text, font=font, fill=fill_color, anchor="mm"
        )
        
        txt_layer = ImageProcessor.add_noise(txt_layer, NOISE_INTENSITY)
        
        if config.get("rotate", 0) != 0:
            txt_layer = txt_layer.rotate(
                config["rotate"], expand=True,
                resample=Image.BICUBIC, fillcolor=(0, 0, 0, 0)
            )
        
        if config.get("blur", 0) > 0:
            txt_layer = txt_layer.filter(
                ImageFilter.GaussianBlur(radius=config["blur"])
            )
        
        lw, lh = txt_layer.size
        offset_x = int(config["coord"][0] - (lw // 2))
        offset_y = int(config["coord"][1] - (lh // 2))
        
        img.alpha_composite(txt_layer, (offset_x, offset_y))
    
    @staticmethod
    def process_field(img: Image.Image, text: str, font: ImageFont.FreeTypeFont,
                      config: Dict[str, Any]) -> None:
        text = text.upper()
        
        if config.get("lines", 1) > 1:
            chars_limit = int(config.get("width", DEFAULT_CHARS_LIMIT))
            if chars_limit <= 0:
                chars_limit = DEFAULT_CHARS_LIMIT
            
            max_lines = int(config.get("lines", DEFAULT_MAX_LINES))
            line_spacing = float(config.get("spacing", DEFAULT_LINE_SPACING))
            
            lines = textwrap.wrap(text, width=chars_limit, break_long_words=False)
            lines = lines[:max_lines]
            
            base_x, base_y = config["coord"]
            line_height = config["size"] + line_spacing
            start_y = base_y - line_height
            
            for i, line in enumerate(lines):
                line_cfg = config.copy()
                line_cfg["coord"] = (base_x, start_y + (i * line_height))
                ImageProcessor.draw_text_on_layer(img, line, font, line_cfg)
        else:
            ImageProcessor.draw_text_on_layer(img, text, font, config)


def render_document(category: str, template: str, data: List[str],
                    apply_watermark: bool = False) -> Optional[BytesIO]:
    """Рендерит документ с данными"""
    try:
        config, scode_config, has_scode = get_config(category)
        if not config:
            logger.error(f"Не удалось загрузить конфиг для {category}")
            return None
        
        f1 = FontManager.get_font_path(category, "1")
        f2 = FontManager.get_font_path(category, "2")
        f3 = FontManager.get_font_path(category, "3")
        f_num = FontManager.get_font_path(category, "num")
        
        if not f1:
            logger.error(f"Не найден основной шрифт для {category}")
            return None
        
        template_path = os.path.join(TEMPLATES_DIR, category, template)
        
        with Image.open(template_path) as img:
            img = img.convert("RGBA")
            
            for i, cfg in enumerate(config):
                if i in (9, 10):
                    text = format_passport_number(data[9])
                    curr_f = f_num if f_num else f1
                elif i < len(data):
                    text = str(data[i])
                    if f2 and re.fullmatch(r'[0-9.\-/ ]+', text):
                        curr_f = f2
                    else:
                        curr_f = f1
                else:
                    continue
                
                font = FontManager.load_font(curr_f, cfg["size"])
                ImageProcessor.process_field(img, text, font, cfg)
            
            if has_scode and scode_config and f3:
                scode_lines = generate_scode_lines(data)
                line_height = scode_config["size"] + scode_config.get("spacing", DEFAULT_LINE_SPACING)
                
                for j, line in enumerate(scode_lines):
                    line_cfg = scode_config.copy()
                    if j == 1:
                        line_cfg["coord"] = (
                            scode_config["coord"][0],
                            scode_config["coord"][1] + line_height
                        )
                    
                    font = FontManager.load_font(f3, line_cfg["size"])
                    ImageProcessor.process_field(img, line, font, line_cfg)
            
            if apply_watermark:
                img = WatermarkEngine.apply(img)
                quality = PREVIEW_QUALITY
            else:
                quality = JPEG_QUALITY
            
            res = img.convert("RGB")
            buf = BytesIO()
            res.save(buf, format="JPEG", quality=quality)
            buf.seek(0)
            
            return buf
    
    except Exception as e:
        logger.error(f"Ошибка рендеринга документа: {e}")
        return None


# ==================== ПРОВЕРКА ПОДПИСКИ ====================

async def check_subscription(user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(chat_id=REQUIRED_CHANNEL, user_id=user_id)
        return member.status in ('member', 'administrator', 'creator')
    except Exception as e:
        logger.error(f"Ошибка проверки подписки для {user_id}: {e}")
        return True


# ==================== КЛАВИАТУРЫ ====================

class Keyboards:
    """Централизованная фабрика клавиатур"""
    
    @staticmethod
    def subscription(channel_link: str) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(
                text=UIText.SUBSCRIPTION_BUTTON,
                url=channel_link
            )],
            [InlineKeyboardButton(
                text=UIText.SUBSCRIPTION_CHECK,
                callback_data="check_subscription"
            )]
        ])
    
    @staticmethod
    def main_menu(categories: List[str]) -> InlineKeyboardMarkup:
        buttons = []
        
        # По две категории в ряд для компактности
        for i in range(0, len(categories), 2):
            row = []
            for cat in categories[i:i + 2]:
                row.append(InlineKeyboardButton(
                    text=f"{Emoji.FOLDER} {cat}",
                    callback_data=f"cat_{cat}"
                ))
            buttons.append(row)
        
        return InlineKeyboardMarkup(inline_keyboard=buttons)
    
    @staticmethod
    def template_nav(current: int, total: int) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=Emoji.ARROW_LEFT,
                    callback_data=f"p_{current}"
                ),
                InlineKeyboardButton(
                    text=f"{Emoji.CHOOSE} Выбрать",
                    callback_data=f"s_{current}"
                ),
                InlineKeyboardButton(
                    text=Emoji.ARROW_RIGHT,
                    callback_data=f"n_{current}"
                )
            ],
            [
                InlineKeyboardButton(
                    text=f"{Emoji.HOME} В меню",
                    callback_data="back_to_menu"
                )
            ]
        ])
    
    @staticmethod
    def payment(pay_url: str, payment_id: str) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(
                text=UIText.PAYMENT_BUTTON_PAY,
                url=pay_url
            )],
            [InlineKeyboardButton(
                text=UIText.PAYMENT_BUTTON_CHECK,
                callback_data=f"check_payment_{payment_id}"
            )]
        ])
    
    @staticmethod
    def cancel_broadcast() -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(
                text=UIText.ADMIN_BROADCAST_CANCEL,
                callback_data="cancel_post"
            )]
        ])
    
    @staticmethod
    def back_to_menu() -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(
                text=f"{Emoji.HOME} В главное меню",
                callback_data="back_to_menu"
            )]
        ])


# ==================== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ UI ====================

def format_input_guide(random_data: List[str]) -> str:
    """Формирует красивое руководство по вводу данных"""
    fields = [
        ("1", "Фамилия", "ИВАНОВ"),
        ("2", "Имя", "ИВАН"),
        ("3", "Отчество", "ИВАНОВИЧ"),
        ("4", "Дата рождения", "01.01.1990"),
        ("5", "Место рождения", "ГОР. МОСКВА"),
        ("6", "Пол", "М или Ж"),
        ("7", "Кем выдан", "ОВД ГОР. МОСКВЫ"),
        ("8", "Дата выдачи", "01.01.2010"),
        ("9", "Код подразделения", "123-456"),
        ("10", "Серия и номер", "1234567890"),
    ]
    
    lines = [f"{Emoji.DOCUMENT} <b>10 строк данных:</b>\n"]
    
    for num, name, example in fields:
        lines.append(f"<b>{num}.</b> {name} <i>({example})</i>")
    
    lines.append(f"\n{Emoji.SPARKLES} <b>Пример заполнения:</b>\n")
    
    example_text = "\n".join(random_data)
    lines.append(f"<blockquote>{example_text}</blockquote>")
    
    lines.append(f"\n{Emoji.INFO} <i>Отправьте данные одним сообщением</i>")
    
    return "\n".join(lines)


def format_template_caption(category: str, template_name: str, 
                            current: int, total: int) -> str:
    """Формирует подпись к фото шаблона"""
    return (
        f"{UIText.TEMPLATE_TITLE}\n\n"
        f"{Emoji.FOLDER} <b>Категория:</b> {category}\n"
        f"{Emoji.DOCUMENT} <b>Шаблон:</b> {template_name}\n"
        f"{Emoji.CHART} <b>Позиция:</b> {current}/{total}\n\n"
        f"{UIText.TEMPLATE_WATERMARK_NOTE}"
    )


# ==================== ХЕНДЛЕРЫ ====================

@dp.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    """Обработчик команды /start"""
    await state.clear()
    
    user_id = message.from_user.id
    
    db.add_user(
        user_id=user_id,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
        last_name=message.from_user.last_name
    )
    
    is_subscribed = await check_subscription(user_id)
    
    if not is_subscribed:
        channel_link = (
            f"https://t.me/{REQUIRED_CHANNEL[1:]}"
            if REQUIRED_CHANNEL.startswith('@')
            else REQUIRED_CHANNEL
        )
        
        await message.answer(
            f"{UIText.SUBSCRIPTION_TITLE}\n\n"
            f"{UIText.SUBSCRIPTION_TEXT}",
            reply_markup=Keyboards.subscription(channel_link),
            parse_mode="HTML"
        )
        return
    
    await show_main_menu(message, user_id)
    await state.set_state(Form.choosing_category)


async def show_main_menu(message: types.Message, user_id: int):
    """Показывает главное меню"""
    categories = get_categories()
    
    if not categories:
        await message.answer(UIText.ERROR_NO_TEMPLATES)
        return
    
    if user_id in ADMIN_IDS:
        price_text = UIText.MAIN_MENU_ADMIN_PRICE
    else:
        price_text = UIText.MAIN_MENU_USER_PRICE.format(price=PRICE_PER_PHOTO)
    
    caption = (
        f"{UIText.MAIN_MENU_TITLE}\n"
        f"<i>{UIText.MAIN_MENU_SUBTITLE}</i>\n\n"
        f"{UIText.MAIN_MENU_CHOOSE}\n"
        f"<i>Нажмите на категорию ниже 👇</i>\n\n"
        f"{price_text}"
    )
    
    kb = Keyboards.main_menu(categories)
    
    if os.path.exists(LABEL_PATH):
        await message.answer_photo(
            photo=FSInputFile(LABEL_PATH),
            caption=caption,
            reply_markup=kb,
            parse_mode="HTML"
        )
    else:
        await message.answer(
            caption,
            reply_markup=kb,
            parse_mode="HTML"
        )


@dp.callback_query(F.data == "back_to_menu")
async def back_to_menu(call: types.CallbackQuery, state: FSMContext):
    """Возврат в главное меню"""
    await state.clear()
    await call.message.delete()
    await show_main_menu(call.message, call.from_user.id)
    await state.set_state(Form.choosing_category)
    await call.answer()


@dp.callback_query(F.data == "check_subscription")
async def check_subscription_callback(call: types.CallbackQuery, state: FSMContext):
    """Проверка подписки по кнопке"""
    user_id = call.from_user.id
    is_subscribed = await check_subscription(user_id)
    
    if is_subscribed:
        await call.message.delete()
        await show_main_menu(call.message, user_id)
        await state.set_state(Form.choosing_category)
        await call.answer(UIText.SUBSCRIPTION_SUCCESS, show_alert=True)
    else:
        await call.answer(
            UIText.SUBSCRIPTION_FAILED,
            show_alert=True
        )


@dp.callback_query(F.data.startswith("cat_"))
async def choose_cat(call: types.CallbackQuery, state: FSMContext):
    """Выбор категории"""
    category = call.data.split("_", 1)[1]
    cat_path = os.path.join(TEMPLATES_DIR, category)
    
    if not os.path.exists(cat_path):
        return await call.answer(UIText.ERROR_NO_TEMPLATES, show_alert=True)
    
    tpls = sorted([
        f for f in os.listdir(cat_path)
        if f.lower().endswith(('.jpg', '.jpeg', '.png'))
    ])
    
    if not tpls:
        return await call.answer(UIText.ERROR_NO_TEMPLATES, show_alert=True)
    
    config, scode_config, has_scode = get_config(category)
    
    await state.update_data(
        category=category,
        tpls=tpls,
        current_index=0,
        scode_config=scode_config,
        has_scode=has_scode
    )
    
    random_data = DataGenerator.generate()
    await state.update_data(preview_data=random_data)
    
    preview_buf = render_document(category, tpls[0], random_data, apply_watermark=True)
    
    if preview_buf:
        total_templates = len(tpls)
        caption = format_template_caption(category, tpls[0], 1, total_templates)
        
        await call.message.answer_photo(
            BufferedInputFile(preview_buf.read(), filename="preview.jpg"),
            caption=caption,
            reply_markup=Keyboards.template_nav(0, total_templates),
            parse_mode="HTML"
        )
    
    await state.set_state(Form.browsing_templates)
    await call.answer()


@dp.callback_query(F.data.startswith(("p_", "n_", "s_")))
async def nav_callback(call: types.CallbackQuery, state: FSMContext):
    """Навигация по шаблонам"""
    data = await state.get_data()
    category = data.get("category")
    tpls = data.get("tpls")
    scode_config = data.get("scode_config")
    has_scode = data.get("has_scode", False)
    
    if not category or not tpls:
        return await call.answer(UIText.ERROR_SESSION, show_alert=True)
    
    act, idx = call.data.split("_", 1)
    idx = int(idx)
    total_templates = len(tpls)
    
    if act == "s":
        await state.update_data(chosen_tpl=tpls[idx])
        
        random_data = data.get("preview_data", DataGenerator.generate())
        guide = format_input_guide(random_data)
        
        await call.message.answer(guide, parse_mode="HTML")
        await state.set_state(Form.inputting_data)
    else:
        if act == "p":
            new_idx = (idx - 1) % total_templates
        else:
            new_idx = (idx + 1) % total_templates
        
        await state.update_data(current_index=new_idx)
        
        random_data = DataGenerator.generate()
        await state.update_data(preview_data=random_data)
        
        preview_buf = render_document(category, tpls[new_idx], random_data, apply_watermark=True)
        
        if preview_buf:
            caption = format_template_caption(
                category, tpls[new_idx], new_idx + 1, total_templates
            )
            
            await call.message.delete()
            await call.message.answer_photo(
                BufferedInputFile(preview_buf.read(), filename="preview.jpg"),
                caption=caption,
                reply_markup=Keyboards.template_nav(new_idx, total_templates),
                parse_mode="HTML"
            )
    
    await call.answer()


@dp.message(Form.inputting_data)
async def process_data(message: types.Message, state: FSMContext):
    """Обработка введенных данных"""
    lines = [l.strip() for l in message.text.split('\n') if l.strip()]
    
    if len(lines) < 10:
        return await message.answer(
            UIText.INPUT_ERROR.format(count=len(lines)),
            parse_mode="HTML"
        )
    
    data = await state.get_data()
    category = data['category']
    template = data['chosen_tpl']
    user_id = message.from_user.id
    user_data = "\n".join(lines)
    
    # Админы получают бесплатно
    if user_id in ADMIN_IDS:
        result_buf = render_document(category, template, lines, apply_watermark=False)
        
        if result_buf:
            await message.answer_photo(
                BufferedInputFile(result_buf.read(), filename="result.jpg"),
                caption=UIText.ADMIN_RESULT,
                parse_mode="HTML"
            )
        else:
            await message.answer(UIText.ERROR_GENERIC)
        
        await state.clear()
        return
    
    # Обычные пользователи - оплата
    if not crypto:
        await message.answer(UIText.ERROR_PAYMENT_UNAVAILABLE)
        return
    
    payment_id = str(uuid.uuid4())
    
    try:
        invoice = await crypto.create_invoice(
            asset='USDT',
            amount=PRICE_PER_PHOTO,
            description=f"Генерация фото в категории {category}",
            payload=payment_id
        )
        
        pay_url = None
        for attr in ('pay_url', 'url', 'bot_invoice_url', 'mini_app_invoice_url'):
            if hasattr(invoice, attr):
                pay_url = getattr(invoice, attr)
                if pay_url:
                    break
        
        if not pay_url and isinstance(invoice, dict):
            pay_url = (
                invoice.get('pay_url') or
                invoice.get('url') or
                invoice.get('bot_invoice_url')
            )
        
        if not pay_url:
            raise Exception("CryptoBot не вернул ссылку на оплату")
        
        invoice_id = None
        for attr in ('invoice_id', 'id'):
            if hasattr(invoice, attr):
                invoice_id = getattr(invoice, attr)
                if invoice_id:
                    break
        
        if not invoice_id and isinstance(invoice, dict):
            invoice_id = invoice.get('invoice_id') or invoice.get('id')
        
        if not invoice_id:
            raise Exception("Не удалось получить ID инвойса")
        
        db.create_payment(payment_id, user_id, invoice_id, category, template, user_data)
        
        caption = (
            f"{UIText.PAYMENT_TITLE}\n\n"
            f"{UIText.PAYMENT_AMOUNT.format(amount=PRICE_PER_PHOTO)}\n"
            f"{UIText.PAYMENT_ID.format(id=payment_id)}\n\n"
            f"{UIText.PAYMENT_STEPS}"
        )
        
        await message.answer(
            caption,
            reply_markup=Keyboards.payment(pay_url, payment_id),
            parse_mode="HTML"
        )
        
        await state.set_state(Form.waiting_payment)
        
    except Exception as e:
        logger.error(f"Error creating invoice: {e}")
        await message.answer(
            f"{UIText.PAYMENT_ERROR}\n\n<code>{str(e)}</code>",
            parse_mode="HTML"
        )


@dp.callback_query(F.data.startswith("check_payment_"))
async def check_payment(call: types.CallbackQuery, state: FSMContext):
    """Проверка оплаты"""
    payment_id = call.data.replace("check_payment_", "")
    user_id = call.from_user.id
    
    if not crypto:
        await call.answer(UIText.ERROR_PAYMENT_UNAVAILABLE, show_alert=True)
        return
    
    try:
        payment_info = db.get_payment(payment_id)
        
        if not payment_info:
            await call.answer(UIText.ERROR_GENERIC, show_alert=True)
            return
        
        if payment_info['user_id'] != user_id:
            await call.answer(f"{Emoji.CROSS} Это не ваш платёж!", show_alert=True)
            return
        
        if payment_info['status'] == "completed":
            await call.answer(f"{Emoji.CHECK} Платёж уже обработан!", show_alert=True)
            return
        
        invoice_id = payment_info['invoice_id']
        
        if invoice_id:
            try:
                invoices = await crypto.get_invoices(invoice_ids=[invoice_id])
                invoice = invoices[0] if invoices else None
            except Exception as e:
                logger.error(f"Ошибка получения инвойса: {e}")
                invoice = None
            
            if invoice and getattr(invoice, 'status', None) == 'paid':
                db.update_payment_status(payment_id, "completed")
                
                data_lines = payment_info['user_data'].split('\n')
                category = payment_info['category']
                template = payment_info['template']
                
                result_buf = render_document(category, template, data_lines, apply_watermark=False)
                
                if result_buf:
                    await call.message.delete()
                    await call.message.answer_photo(
                        BufferedInputFile(result_buf.read(), filename="result.jpg"),
                        caption=UIText.PAYMENT_SUCCESS,
                        parse_mode="HTML"
                    )
                    await state.clear()
                    return
                else:
                    await call.message.edit_text(UIText.ERROR_GENERIC)
                    return
        
        await call.answer(UIText.PAYMENT_PENDING, show_alert=True)
            
    except Exception as e:
        logger.error(f"Error checking payment: {e}")
        await call.answer(f"{Emoji.CROSS} Ошибка проверки", show_alert=True)


@dp.message(Command("post"))
async def cmd_post(message: types.Message, state: FSMContext):
    """Команда для рассылки (только для админов)"""
    user_id = message.from_user.id
    
    if user_id not in ADMIN_IDS:
        await message.answer(UIText.ADMIN_NO_RIGHTS)
        return
    
    await message.answer(
        f"{UIText.ADMIN_BROADCAST_TITLE}\n\n"
        f"{UIText.ADMIN_BROADCAST_HINT}",
        reply_markup=Keyboards.cancel_broadcast(),
        parse_mode="HTML"
    )
    
    await state.set_state(Form.waiting_post_message)


@dp.callback_query(F.data == "cancel_post")
async def cancel_post(call: types.CallbackQuery, state: FSMContext):
    """Отмена рассылки"""
    await state.clear()
    await call.message.edit_text(UIText.ADMIN_BROADCAST_CANCELLED)
    await call.answer()


@dp.message(Form.waiting_post_message)
async def process_post_message(message: types.Message, state: FSMContext):
    """Обработка сообщения для рассылки"""
    user_id = message.from_user.id
    
    if user_id not in ADMIN_IDS:
        await state.clear()
        return
    
    users = db.get_all_user_ids()
    
    if not users:
        await message.answer(UIText.ADMIN_NO_USERS)
        await state.clear()
        return
    
    status_msg = await message.answer(
        UIText.ADMIN_BROADCAST_STARTED.format(count=len(users)),
        parse_mode="HTML"
    )
    
    success = 0
    failed = 0
    
    for i, target_user_id in enumerate(users):
        try:
            if target_user_id == user_id:
                continue
            
            await message.copy_to(chat_id=target_user_id)
            success += 1
            
            if (i + 1) % BROADCAST_UPDATE_INTERVAL == 0:
                await status_msg.edit_text(
                    UIText.ADMIN_BROADCAST_PROGRESS.format(
                        success=success,
                        failed=failed,
                        left=len(users) - i - 1
                    ),
                    parse_mode="HTML"
                )
            
            await asyncio.sleep(BROADCAST_DELAY)
            
        except Exception as e:
            failed += 1
            logger.error(f"Ошибка при отправке пользователю {target_user_id}: {e}")
    
    await status_msg.edit_text(
        UIText.ADMIN_BROADCAST_DONE.format(
            success=success,
            failed=failed,
            total=len(users)
        ),
        parse_mode="HTML"
    )
    
    await state.clear()


@dp.message(Command("stats"))
async def cmd_stats(message: types.Message):
    """Статистика (только для админов)"""
    if message.from_user.id not in ADMIN_IDS:
        return
    
    stats = db.get_stats()
    
    stats_text = (
        f"{UIText.STATS_TITLE}\n\n"
        f"{Emoji.USERS} <b>Пользователей:</b> {stats['total_users']}\n"
        f"{Emoji.MONEY} <b>Платежей:</b> {stats['total_payments']}\n"
        f"{Emoji.SUCCESS} <b>Успешных:</b> {stats['completed_payments']}"
    )
    
    await message.answer(stats_text, parse_mode="HTML")


@dp.message(Command("help"))
async def cmd_help(message: types.Message):
    """Справка по командам"""
    user_id = message.from_user.id
    
    text = (
        f"{Emoji.INFO} <b>Справка</b>\n\n"
        f"{Emoji.ROCKET} /start — Запустить бота\n"
        f"{Emoji.STAR} /help — Показать справку\n"
    )
    
    if user_id in ADMIN_IDS:
        text += (
            f"\n{Emoji.CROWN} <b>Команды админа:</b>\n"
            f"{Emoji.MEGAPHONE} /post — Рассылка пользователям\n"
            f"{Emoji.CHART} /stats — Статистика бота\n"
        )
    
    await message.answer(text, parse_mode="HTML")


# ==================== ЗАПУСК ====================

async def main():
    """Точка входа"""
    logger.info(f"{Emoji.ROCKET} Запуск бота...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
