import asyncio
import os
import logging
import sys
import textwrap
import re
import random
import sqlite3
import json
import math
import hashlib
import time
from io import BytesIO
import uuid
from datetime import datetime
from difflib import SequenceMatcher
from typing import Optional, List, Tuple, Dict, Any

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    InlineKeyboardButton, InlineKeyboardMarkup,
    FSInputFile, BufferedInputFile, InputMediaPhoto
)
from aiogram.exceptions import TelegramBadRequest
from aiogram.client.session.aiohttp import AiohttpSession
from PIL import Image, ImageDraw, ImageFont, ImageChops, ImageStat, ImageOps, ImageFilter
from dotenv import load_dotenv

try:
    from psd_tools import PSDImage
except ImportError:
    print("⚠️ Установите: pip install \"psd-tools[composite]\"")
    sys.exit(1)

try:
    from fontTools.ttLib import TTFont
    FONTTOOLS_AVAILABLE = True
except ImportError:
    FONTTOOLS_AVAILABLE = False

try:
    from aiocryptopay import AioCryptoPay, Networks
    CRYPTOPAY_AVAILABLE = True
except ImportError:
    CRYPTOPAY_AVAILABLE = False

try:
    from google import genai
    GEMINI_AVAILABLE = True
except ImportError:
    GEMINI_AVAILABLE = False

try:
    from rembg import remove as rembg_remove
    REMBG_AVAILABLE = True
except ImportError:
    REMBG_AVAILABLE = False

load_dotenv()

TOKEN = os.getenv("BOT_TOKEN")
CRYPTOBOT_TOKEN = os.getenv("CRYPTOBOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
FONTS_DIR = os.path.join(BASE_DIR, "fonts")
PHOTO_TEMP_DIR = os.path.join(BASE_DIR, "photo_temp")
DB_PATH = os.path.join(BASE_DIR, "users.db")
LABEL_PATH = os.path.join(BASE_DIR, "Label.JPG")

ADMIN_IDS = [5153650495, 8225633174]
REQUIRED_CHANNEL = "@fhtgrhtscdf"
REQUIRED_CHANNEL_LINK = "https://t.me/fhtgrhtscdf"
PRICE_PER_PHOTO = 1

FORCE_LAYER_ORDER_REVERSE = True
EDIT_PREFIX = "ED"
NOED_PREFIX = "noED"
JPEG_QUALITY = 95
PREVIEW_QUALITY = 85
PNG_COMPRESS_LEVEL = 1

FINAL_FORMAT = "PNG"
FINAL_JPEG_QUALITY = 100
FINAL_FILENAME_EXT = {"PNG": "png", "JPEG": "jpg"}

BROADCAST_DELAY = 0.05
BROADCAST_UPDATE_INTERVAL = 10

FONT_FORCE_DEFAULT: Optional[str] = None
FONT_MAP_OVERRIDE: Dict[str, str] = {}

# FIX: лица обрабатываются "как есть" — фон не вырезаем, не кропаем
_FACE_BG_REMOVE_ENABLED = True

# FIX: если эвристика порядка слоёв промахнётся — можно форсировать
# True  = реверсить итерацию
# False = не реверсить
# None  = автоопределение
FORCE_LAYER_ORDER_REVERSE: Optional[bool] = None

GEMINI_MODEL = "gemini-2.5-flash-image"
GEMINI_MAX_INPUT_SIDE = 1024
_gemini_quota_exhausted = False

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    stream=sys.stdout
)
logger = logging.getLogger(__name__)

if not TOKEN:
    print(f"❌ BOT_TOKEN не найден. Проверь файл: {os.path.join(BASE_DIR, '.env')}")
    sys.exit(1)

try:
    from aiogram.client.default import DefaultBotProperties
    from aiogram.enums import ParseMode
    bot = Bot(
        token=TOKEN,
        session=AiohttpSession(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
except ImportError:
    try:
        bot = Bot(token=TOKEN, session=AiohttpSession(), parse_mode="HTML")
    except TypeError:
        bot = Bot(token=TOKEN, session=AiohttpSession())

dp = Dispatcher()

crypto: Optional[AioCryptoPay] = None
if CRYPTOBOT_TOKEN and CRYPTOPAY_AVAILABLE:
    try:
        crypto = AioCryptoPay(token=CRYPTOBOT_TOKEN, network=Networks.MAIN_NET)
        logger.info("✅ CryptoBot API инициализирован")
    except Exception as e:
        logger.error(f"❌ Ошибка CryptoBot: {e}")
        crypto = None

gemini_client = None
if GEMINI_API_KEY and GEMINI_AVAILABLE:
    try:
        gemini_client = genai.Client(api_key=GEMINI_API_KEY)
        logger.info("✅ Gemini API инициализирован")
    except Exception as e:
        logger.error(f"❌ Ошибка Gemini: {e}")
        gemini_client = None

if not REMBG_AVAILABLE:
    logger.warning("⚠️ rembg не установлен — фоллбэк для фото недоступен. pip install 'rembg[cpu]'")


class Emoji:
    WAVE = "👋"; SPARKLES = "✨"; CROWN = "👑"; STAR = "⭐"; FIRE = "🔥"
    HEART = "❤️"; CHECK = "✅"; CROSS = "❌"; WARNING = "⚠️"; INFO = "ℹ️"
    LOCK = "🔒"; KEY = "🔑"; SHIELD = "🛡️"
    ARROW_LEFT = "⬅️"; ARROW_RIGHT = "➡️"; BACK = "◀️"; HOME = "🏠"
    FOLDER = "📁"; DOCUMENT = "📄"; IMAGE = "🖼"; CAMERA = "📸"
    CHOOSE = "✅"; CANCEL = "🚫"; REFRESH = "🔄"; SEARCH = "🔍"
    SEND = "📤"; EDIT = "✏️"; MONEY = "💰"; CARD = "💳"; COIN = "🪙"
    GIFT = "🎁"; DIAMOND = "💎"; CHART = "📊"; USERS = "👥"; SUCCESS = "✅"
    TIME = "⏱"; WAND = "🪄"; ROCKET = "🚀"; GEAR = "⚙️"; MEGAPHONE = "📢"
    MALE = "👨"; FEMALE = "👩"; CAKE = "🎂"; DICE = "🎲"; EYES = "👀"; NUM = "🔢"


class UIText:
    MAIN_MENU_TITLE = f"{Emoji.WAND} <b>Добро пожаловать!</b>"
    MAIN_MENU_SUBTITLE = "Профессиональный генератор документов"
    MAIN_MENU_CHOOSE = f"{Emoji.FOLDER} <b>Выберите категорию:</b>"
    MAIN_MENU_ADMIN_PRICE = f"{Emoji.CROWN} <b>Бесплатный доступ</b> (админ)"
    MAIN_MENU_USER_PRICE = f"{Emoji.MONEY} <b>Стоимость:</b> {{price}} USDT за фото"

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

    DOC_CHOOSE = "Выберите раздел:"
    GENDER_CHOOSE = f"{Emoji.WAVE} <b>Выберите лицо</b>"
    AGE_CHOOSE = f"{Emoji.CAKE} <b>Выберите возраст</b>"
    FACE_CHOOSE = (
        f"{Emoji.NUM} <b>Выберите номер лица</b>\n\n"
        f"<blockquote>Full = у лица есть все позиции и по 2 варианта.</blockquote>"
    )
    BG_CHOOSE = (
        f"{Emoji.IMAGE} <b>Выберите фон</b>\n"
        f"Текущий выбор: №{{idx}}\n\n"
        f"<blockquote>{Emoji.WARNING} Готовая работа будет в более высоком качестве.</blockquote>"
    )

    TEMPLATE_TITLE = f"{Emoji.IMAGE} <b>Предпросмотр</b>"
    TEMPLATE_WATERMARK_NOTE = f"<i>{Emoji.WARNING} Предпросмотр с водяными знаками</i>"

    RENDERING = f"{Emoji.TIME} Рендерю..."
    RENDERING_FACE = f"{Emoji.TIME} Применяю лицо..."
    RENDERING_DOC = f"{Emoji.TIME} Рендерю документ..."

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
    PAYMENT_SUCCESS = f"{Emoji.SUCCESS} <b>Готово!</b>\n\nСпасибо за покупку {Emoji.HEART}"
    PAYMENT_PENDING = f"{Emoji.TIME} Платёж ещё не обнаружен"
    PAYMENT_ERROR = f"{Emoji.CROSS} Ошибка создания счёта"

    ADMIN_RESULT = f"{Emoji.SUCCESS} <b>Готово!</b>\n\n{Emoji.CROWN} Админский режим"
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
    STATS_TITLE = f"{Emoji.CHART} <b>Статистика бота</b>"

    ERROR_GENERIC = f"{Emoji.CROSS} Произошла ошибка. Попробуйте позже"
    ERROR_SESSION = f"{Emoji.WARNING} Сессия истекла. Введите /start"
    ERROR_NO_TEMPLATES = f"{Emoji.CROSS} Нет доступных шаблонов"
    ERROR_PAYMENT_UNAVAILABLE = f"{Emoji.CROSS} Платёжная система недоступна"
    ERROR_NO_FACES = f"{Emoji.CROSS} В этой категории нет папки Faces"


_PATH_REG: Dict[str, str] = {}


def _path_sid(rel_path: str) -> str:
    sid = hashlib.md5(rel_path.encode('utf-8')).hexdigest()[:10]
    _PATH_REG[sid] = rel_path
    return sid


def _sid_path(sid: str) -> Optional[str]:
    if sid in _PATH_REG:
        return _PATH_REG[sid]
    _rebuild_registry()
    return _PATH_REG.get(sid)


def _rebuild_registry() -> None:
    _PATH_REG.clear()
    if not os.path.isdir(TEMPLATES_DIR):
        return

    def walk(rel_path: str) -> None:
        base = os.path.join(TEMPLATES_DIR, rel_path) if rel_path else TEMPLATES_DIR
        if not os.path.isdir(base):
            return
        _path_sid(rel_path)
        for entry in os.listdir(base):
            full = os.path.join(base, entry)
            if not os.path.isdir(full):
                continue
            if entry.lower() in ('faces', 'backgrounds'):
                continue
            child = f"{rel_path}/{entry}" if rel_path else entry
            walk(child)

    for country, _ in get_countries():
        walk(country)
        fbase = get_faces_base(country)
        if fbase:
            for _, gpath in get_genders(country):
                _path_sid(gpath)
                for _, apath in get_ages(gpath):
                    _path_sid(apath)


_COUNTRY_FLAGS = {
    'россия': '🇷🇺', 'russia': '🇷🇺', 'украина': '🇺🇦', 'ukraine': '🇺🇦',
    'казахстан': '🇰🇿', 'kazakhstan': '🇰🇿', 'беларусь': '🇧🇾', 'белоруссия': '🇧🇾',
    'belarus': '🇧🇾', 'польша': '🇵🇱', 'poland': '🇵🇱', 'германия': '🇩🇪',
    'germany': '🇩🇪', 'сша': '🇺🇸', 'usa': '🇺🇸', 'чехия': '🇨🇿', 'czechia': '🇨🇿',
    'словакия': '🇸🇰', 'slovakia': '🇸🇰', 'нидерланды': '🇳🇱', 'netherlands': '🇳🇱',
    'молдова': '🇲🇩', 'moldova': '🇲🇩', 'узбекистан': '🇺🇿', 'uzbekistan': '🇺🇿',
    'грузия': '🇬🇪', 'georgia': '🇬🇪', 'армения': '🇦🇲', 'armenia': '🇦🇲',
    'азербайджан': '🇦🇿', 'azerbaijan': '🇦🇿', 'киргизия': '🇰🇬', 'кыргызстан': '🇰🇬',
    'kyrgyzstan': '🇰🇬', 'таджикистан': '🇹🇯', 'tajikistan': '🇹🇯', 'латвия': '🇱🇻',
    'latvia': '🇱🇻', 'литва': '🇱🇹', 'lithuania': '🇱🇹', 'эстония': '🇪🇪',
    'estonia': '🇪🇪', 'франция': '🇫🇷', 'france': '🇫🇷', 'италия': '🇮🇹',
    'italy': '🇮🇹', 'испания': '🇪🇸', 'spain': '🇪🇸', 'турция': '🇹🇷',
    'turkey': '🇹🇷', 'великобритания': '🇬🇧', 'англия': '🇬🇧', 'uk': '🇬🇧',
    'канада': '🇨🇦', 'canada': '🇨🇦',
}


def _flag_for(name: str) -> str:
    return _COUNTRY_FLAGS.get(name.strip().lower(), '🌐')


# ==================== FONTS / TRANSLIT / DB ====================

class FontManager:
    FONT_EXTENSIONS = ('.ttf', '.otf', '.TTF', '.OTF')

    SYSTEM_REGULAR = [
        r"C:\Windows\Fonts\tahoma.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\times.ttf",
        r"C:\Windows\Fonts\calibri.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    ]
    SYSTEM_BOLD = [
        r"C:\Windows\Fonts\tahomabd.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\timesbd.ttf",
        r"C:\Windows\Fonts\calibrib.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    ]
    MATCH_THRESHOLD = 55.0

    _WEIGHT_TOKENS = [
        ('extrabold', 800), ('ultrabold', 800), ('semibold', 600), ('demibold', 600),
        ('extralight', 200), ('ultralight', 200), ('heavy', 800), ('black', 900),
        ('bold', 700), ('medium', 500), ('light', 300), ('thin', 100),
        ('regular', 400), ('normal', 400), ('book', 400), ('roman', 400),
    ]
    _ITALIC_TOKENS = ('italic', 'oblique')
    _NOISE_TOKENS = ('psmt', 'mt', 'ps', 'std', 'pro', 'bt', 'cyrillic', 'cyr')
    _TAIL_RES: Dict[bool, Any] = {}

    _records: List[Dict[str, Any]] = []
    _all_fonts: List[Tuple[str, str, str]] = []
    _loaded: Dict[Tuple[str, float], ImageFont.FreeTypeFont] = {}
    _resolve_cache: Dict[str, Optional[Dict[str, Any]]] = {}

    @classmethod
    def _normalize(cls, name: str) -> str:
        base = os.path.splitext(os.path.basename(name))[0]
        return re.sub(r'[^a-zA-Z0-9]', '', base).lower()

    @classmethod
    def parse_name(cls, name: str, from_file: bool = False) -> Tuple[str, int, bool]:
        rx = cls._TAIL_RES.get(from_file)
        if rx is None:
            toks = [t for t, _ in cls._WEIGHT_TOKENS] + list(cls._ITALIC_TOKENS) + list(cls._NOISE_TOKENS)
            if from_file:
                toks += ['bd', 'bi']
            toks.sort(key=len, reverse=True)
            rx = re.compile(r'^(.+?)((?:' + '|'.join(toks) + r')*)$')
            cls._TAIL_RES[from_file] = rx
        norm = cls._normalize(name)
        m = rx.match(norm)
        fam, tail = (m.group(1), m.group(2)) if m else (norm, '')
        weight, italic = 400, False
        for tok, w in cls._WEIGHT_TOKENS:
            if tok in tail:
                weight = w
                break
        if any(t in tail for t in cls._ITALIC_TOKENS):
            italic = True
        if from_file:
            if tail.endswith('bd') or 'bd' in tail:
                weight = max(weight, 700)
            if tail.endswith('bi'):
                weight, italic = max(weight, 700), True
        return fam, weight, italic

    @classmethod
    def _family_key(cls, name: str) -> str:
        return cls.parse_name(name)[0]

    @classmethod
    def _read_font_meta(cls, path: str) -> Optional[Dict[str, Any]]:
        fname = os.path.basename(path)
        stem_fam, stem_w, stem_it = cls.parse_name(fname, from_file=True)
        rec = {
            'path': path,
            'fams': {stem_fam},
            'weight': stem_w,
            'italic': stem_it,
            'idents': {cls._normalize(fname)},
        }
        if not FONTTOOLS_AVAILABLE:
            return rec
        try:
            tt = TTFont(path, fontNumber=0, lazy=True)
            nm = tt['name']

            def gn(i):
                try:
                    s = nm.getDebugName(i)
                    return s or ""
                except Exception:
                    return ""

            fam_names = [gn(16), gn(1)]
            sub = gn(17) or gn(2)
            for n in fam_names:
                if n:
                    rec['fams'].add(cls._family_key(n))
            for i in (4, 6):
                s = gn(i)
                if s:
                    rec['idents'].add(cls._normalize(s))
            weight, italic = None, None
            try:
                os2 = tt['OS/2']
                weight = int(os2.usWeightClass)
                italic = bool(os2.fsSelection & 0x01)
                if os2.fsSelection & 0x20:
                    weight = max(weight, 700)
            except Exception:
                pass
            try:
                mac = tt['head'].macStyle
                if weight is None and mac & 0x01:
                    weight = 700
                if italic is None:
                    italic = bool(mac & 0x02)
            except Exception:
                pass
            if sub:
                _, sw, sit = cls.parse_name("X-" + sub)
                if weight is None:
                    weight = sw
                if italic is None:
                    italic = sit
                italic = italic or sit
            if weight is not None:
                rec['weight'] = weight
            if italic is not None:
                rec['italic'] = italic
            tt.close()
        except Exception as e:
            logger.debug(f"font meta {path}: {e}")
        return rec

    @classmethod
    def scan_fonts(cls) -> int:
        cls._records = []
        cls._all_fonts = []
        cls._loaded.clear()
        cls._resolve_cache.clear()
        seen_paths = set()

        if not os.path.isdir(FONTS_DIR):
            logger.warning(f"Папка шрифтов не найдена: {FONTS_DIR}")
            return 0

        for root, _, files in os.walk(FONTS_DIR):
            for f in sorted(files):
                if not f.endswith(cls.FONT_EXTENSIONS):
                    continue
                path = os.path.join(root, f)
                if path in seen_paths:
                    continue
                seen_paths.add(path)
                rec = cls._read_font_meta(path)
                if rec:
                    cls._records.append(rec)
                    cls._all_fonts.append((cls._normalize(f), path, f))

        if cls._records:
            logger.info(f"📁 Зарегистрировано шрифтов из {FONTS_DIR}: {len(cls._records)}")
        else:
            logger.warning(f"⚠️ В {FONTS_DIR} нет шрифтов — будут системные.")
        return len(cls._records)

    @classmethod
    def _family_score(cls, fam: str, rec: Dict[str, Any]) -> float:
        best = 0.0
        for cf in rec['fams']:
            if not cf or not fam:
                continue
            if cf == fam:
                return 100.0
            if cf in fam or fam in cf:
                s = 70.0 + (min(len(cf), len(fam)) / max(len(cf), len(fam))) * 25.0
            else:
                s = SequenceMatcher(None, fam, cf).ratio() * 100.0
            best = max(best, s)
        return best

    @classmethod
    def _find_best(cls, engine_name: str) -> Tuple[Optional[Dict[str, Any]], float]:
        eng_norm = cls._normalize(engine_name)
        for rec in cls._records:
            if eng_norm in rec['idents']:
                return rec, 100.0
        fam, want_w, want_it = cls.parse_name(engine_name)
        best_rec, best_total, best_fam = None, -1.0, 0.0
        for rec in cls._records:
            fs = cls._family_score(fam, rec)
            if fs < cls.MATCH_THRESHOLD:
                continue
            total = fs - abs(want_w - rec['weight']) / 10.0 - (20.0 if want_it != rec['italic'] else 0.0)
            if total > best_total:
                best_rec, best_total, best_fam = rec, total, fs
        return best_rec, best_fam

    @classmethod
    def _find_by_name(cls, name: str) -> Optional[str]:
        if not cls._records:
            cls.scan_fonts()
        rec, _ = cls._find_best(name)
        return rec['path'] if rec else None

    @classmethod
    def resolve_ex(cls, engine_name: Optional[str], size: float) -> Tuple[ImageFont.FreeTypeFont, int, int]:
        if not cls._records:
            cls.scan_fonts()

        want_w = cls.parse_name(engine_name)[1] if engine_name else 400

        if FONT_FORCE_DEFAULT:
            path = cls._find_by_name(FONT_FORCE_DEFAULT)
            if path:
                return cls._load(path, size), want_w, want_w
            logger.warning(f"⚠️ FONT_FORCE_DEFAULT='{FONT_FORCE_DEFAULT}' не найден в fonts/")
            return cls._system_fallback(size, want_w >= 600), want_w, want_w

        if not engine_name or not cls._records:
            return cls._system_fallback(size, want_w >= 600), (700 if want_w >= 600 else 400), want_w

        key = cls._normalize(engine_name)
        if key in cls._resolve_cache:
            rec = cls._resolve_cache[key]
        else:
            rec = None
            override = FONT_MAP_OVERRIDE.get(engine_name)
            if not override:
                for k, v in FONT_MAP_OVERRIDE.items():
                    if k.lower() == engine_name.lower():
                        override = v
                        break
            if override:
                rec, _ = cls._find_best(override)
                if rec:
                    logger.info(f"🎨 Шрифт '{engine_name}' → {os.path.basename(rec['path'])} (override)")
            if rec is None:
                rec, score = cls._find_best(engine_name)
                if rec is None:
                    logger.info(f"🎨 Шрифт '{engine_name}' не найден в fonts/ → системный")
                else:
                    logger.info(f"🎨 Шрифт '{engine_name}' → {os.path.basename(rec['path'])} "
                                f"(семейство={score:.0f}, вес={rec['weight']})")
            cls._resolve_cache[key] = rec

        if rec is None:
            return cls._system_fallback(size, want_w >= 600), (700 if want_w >= 600 else 400), want_w
        return cls._load(rec['path'], size), rec['weight'], want_w

    @classmethod
    def resolve(cls, engine_name: Optional[str], size: float) -> ImageFont.FreeTypeFont:
        return cls.resolve_ex(engine_name, size)[0]

    @classmethod
    def _load(cls, path: Optional[str], size: float) -> ImageFont.FreeTypeFont:
        if not path:
            return cls._system_fallback(size)
        size = round(float(size), 1)
        key = (path, size)
        cached = cls._loaded.get(key)
        if cached is not None:
            return cached
        try:
            try:
                font = ImageFont.truetype(path, size)
            except TypeError:
                font = ImageFont.truetype(path, max(1, int(round(size))))
            cls._loaded[key] = font
            return font
        except Exception as e:
            logger.warning(f"Не удалось загрузить {path} ({size}px): {e}")
            return cls._system_fallback(size)

    @classmethod
    def _system_fallback(cls, size: float, bold: bool = False) -> ImageFont.FreeTypeFont:
        size = max(1.0, float(size))
        order = (cls.SYSTEM_BOLD + cls.SYSTEM_REGULAR) if bold else (cls.SYSTEM_REGULAR + cls.SYSTEM_BOLD)
        for p in order:
            if os.path.exists(p):
                for s_ in (size, int(round(size))):
                    try:
                        return ImageFont.truetype(p, s_)
                    except Exception:
                        continue
        names = ("arialbd.ttf", "DejaVuSans-Bold.ttf") if bold else ("arial.ttf", "DejaVuSans.ttf", "tahoma.ttf")
        for name in names:
            try:
                return ImageFont.truetype(name, int(round(size)))
            except Exception:
                continue
        try:
            return ImageFont.load_default(int(round(size)))
        except TypeError:
            return ImageFont.load_default()


class Transliterator:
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
        'ы': 'Y', 'ь': '9', 'э': '6', 'ю': '7', 'я': '8',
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
    FIRST_NAMES = ["АЛЕКСАНДР", "ДМИТРИЙ", "МАКСИМ", "СЕРГЕЙ", "АНДРЕЙ",
                   "АЛЕКСЕЙ", "ИВАН", "ЕВГЕНИЙ", "МИХАИЛ", "ВЛАДИМИР"]
    LAST_NAMES = ["ИВАНОВ", "ПЕТРОВ", "СИДОРОВ", "СМИРНОВ", "КУЗНЕЦОВ",
                  "ПОПОВ", "ВАСИЛЬЕВ", "ЗАЙЦЕВ", "СОКОЛОВ", "МИХАЙЛОВ"]
    PATRONYMICS = ["АЛЕКСАНДРОВИЧ", "ДМИТРИЕВИЧ", "МАКСИМОВИЧ", "СЕРГЕЕВИЧ", "АНДРЕЕВИЧ",
                   "АЛЕКСЕЕВИЧ", "ИВАНОВИЧ", "ЕВГЕНЬЕВИЧ", "МИХАЙЛОВИЧ", "ВЛАДИМИРОВИЧ"]
    BIRTH_PLACES = ["ГОР. МОСКВА", "ГОР. САНКТ-ПЕТЕРБУРГ", "ГОР. НОВОСИБИРСК",
                    "ГОР. ЕКАТЕРИНБУРГ", "ГОР. КАЗАНЬ"]
    ISSUED_BY = ["ОТДЕЛОМ ВНУТРЕННИХ ДЕЛ ГОР. МОСКВЫ",
                 "УПРАВЛЕНИЕМ ВНУТРЕННИХ ДЕЛ ПО ЦАО",
                 "ОТДЕЛОМ ВНУТРЕННИХ ДЕЛ ГОР. САНКТ-ПЕТЕРБУРГА"]

    @classmethod
    def generate_for_label(cls, label: str) -> str:
        ll = label.lower()
        if any(w in ll for w in ('фамил', 'surn', 'lastname', 'last_name', 'last-name')):
            return random.choice(cls.LAST_NAMES)
        if any(w in ll for w in ('отчеств', 'patronym')):
            return random.choice(cls.PATRONYMICS)
        if ('имя' in ll or 'firstname' in ll or 'first_name' in ll or 'given' in ll) \
                and 'отчеств' not in ll:
            return random.choice(cls.FIRST_NAMES)
        if ('рожд' in ll and 'мест' in ll) or 'birthplace' in ll or 'birth_place' in ll:
            return random.choice(cls.BIRTH_PLACES)
        if 'рожд' in ll or 'birthdate' in ll or 'birth_date' in ll or 'birthday' in ll:
            return f"{random.randint(1,28):02d}.{random.randint(1,12):02d}.{random.randint(1970,2000)}"
        if ll == 'пол' or 'gender' in ll or 'sex' in ll:
            return random.choice(["МУЖ.", "ЖЕН."])
        if ('кем' in ll and 'выдан' in ll) or 'issuedby' in ll or 'issued_by' in ll:
            return random.choice(cls.ISSUED_BY)
        if 'выдач' in ll or 'issuedate' in ll or 'issue_date' in ll:
            return f"{random.randint(1,28):02d}.{random.randint(1,12):02d}.{random.randint(2010,2020)}"
        if 'подраздел' in ll or 'department' in ll or ('код' in ll and 'выдан' not in ll):
            return f"{random.randint(100,999):03d}-{random.randint(100,999):03d}"
        if ('серия' in ll and 'номер' in ll) or 'passport' in ll or ('series' in ll and 'number' in ll):
            return f"{random.randint(1000,9999)}{random.randint(100000,999999)}"
        return ""


class Database:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _get_connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute('''CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT, first_name TEXT, last_name TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
            cur.execute('''CREATE TABLE IF NOT EXISTS payments (
                payment_id TEXT PRIMARY KEY, user_id INTEGER,
                status TEXT DEFAULT 'pending', invoice_id TEXT,
                category TEXT, template TEXT, user_data TEXT,
                labels TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP)''')
            cur.execute('CREATE INDEX IF NOT EXISTS idx_payments_user_id ON payments(user_id)')
            cur.execute('CREATE INDEX IF NOT EXISTS idx_payments_status ON payments(status)')
            conn.commit()

    def add_user(self, user_id, username=None, first_name=None, last_name=None):
        with self._get_connection() as conn:
            conn.execute("INSERT OR IGNORE INTO users (user_id, username, first_name, last_name) VALUES (?, ?, ?, ?)",
                         (user_id, username, first_name, last_name))
            conn.commit()

    def create_payment(self, payment_id, user_id, invoice_id, category, template, user_data, labels):
        with self._get_connection() as conn:
            conn.execute("""INSERT INTO payments
                (payment_id, user_id, invoice_id, category, template, user_data, labels, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')""",
                         (payment_id, user_id, invoice_id, category, template, user_data, labels))
            conn.commit()
        return payment_id

    def update_payment_status(self, payment_id, status):
        with self._get_connection() as conn:
            conn.execute("UPDATE payments SET status=?, completed_at=CURRENT_TIMESTAMP WHERE payment_id=?",
                         (status, payment_id))
            conn.commit()

    def get_payment(self, payment_id) -> Optional[Dict]:
        with self._get_connection() as conn:
            cur = conn.execute("SELECT * FROM payments WHERE payment_id=?", (payment_id,))
            row = cur.fetchone()
            return dict(row) if row else None

    def get_all_user_ids(self) -> List[int]:
        ids = set()
        with self._get_connection() as conn:
            try:
                for row in conn.execute("SELECT user_id FROM users"):
                    ids.add(row[0])
            except Exception:
                pass
            try:
                for row in conn.execute("SELECT DISTINCT user_id FROM payments"):
                    ids.add(row[0])
            except Exception:
                pass
        return list(ids)

    def get_stats(self) -> Dict[str, int]:
        with self._get_connection() as conn:
            return {
                "total_users": conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
                "total_payments": conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0],
                "completed_payments": conn.execute("SELECT COUNT(*) FROM payments WHERE status='completed'").fetchone()[0],
            }


db = Database(DB_PATH)

USER_FIELD_CACHE: Dict[int, Dict[str, str]] = {}


def _remember_fields(user_id: int, data_map: Dict[str, str]) -> None:
    store = USER_FIELD_CACHE.setdefault(user_id, {})
    for k, v in data_map.items():
        store[_norm_key(k)] = v


def _known_fields(user_id: int, labels: List[str]) -> Dict[str, str]:
    store = USER_FIELD_CACHE.get(user_id, {})
    return {l: store[_norm_key(l)] for l in labels if _norm_key(l) in store}


class Form(StatesGroup):
    choosing_country = State()
    choosing_doc = State()
    choosing_gender = State()
    choosing_age = State()
    choosing_face = State()
    choosing_bg = State()
    inputting_data = State()
    waiting_photo = State()
    waiting_payment = State()
    waiting_post_message = State()


# ==================== PSD LAYERS & TEXT RENDERING ====================

def _iter_layers(container):
    for layer in container:
        yield layer
        if layer.kind == 'group':
            yield from _iter_layers(layer)


def _detect_order_by_names(items) -> bool:
    """FIX: фоллбэк-эвристика по именам, если bbox не дал ответа."""
    top_hints = ('holo', 'голограмм', 'watermark', 'wm', 'overlay', 'chip',
                 'glow', 'блик', 'star', 'svg', 'hologram', 'shadow',
                 'тень', 'effect', 'sparkle')
    bottom_hints = ('background', 'bg', 'фон', 'back', 'base', 'подлож')

    def name_of(l):
        return (getattr(l, 'name', '') or '').lower()

    fn = name_of(items[0])
    ln = name_of(items[-1])

    first_top = any(h in fn for h in top_hints)
    first_bottom = any(h in fn for h in bottom_hints)
    last_top = any(h in ln for h in top_hints)
    last_bottom = any(h in ln for h in bottom_hints)

    if first_top and not last_top:
        return True
    if last_bottom and not first_bottom:
        return True
    return False


def _iter_document_order(container):
    """FIX: итерирует листья в порядке PSD (снизу вверх, для рендера).

    Определяет направление итерации по bbox: полноразмерный слой (фон)
    обычно внизу. Если он в конце итерации — значит итерация top-to-bottom,
    надо реверсить. Имена слоёв — только фоллбэк.
    """
    items = list(container)
    if not items:
        return

    need_reverse = FORCE_LAYER_ORDER_REVERSE

    if need_reverse is None:
        try:
            psd_size = None
            if hasattr(container, 'size'):
                psd_size = container.size
            elif hasattr(container, '_psd'):
                psd_size = container._psd.size
        except Exception:
            psd_size = None

        if psd_size:
            pw, ph = psd_size

            def is_full(l):
                try:
                    x0, y0, x1, y1 = l.bbox
                    return (x1 - x0) >= pw * 0.9 and (y1 - y0) >= ph * 0.9
                except Exception:
                    return False

            first_full = is_full(items[0])
            last_full = is_full(items[-1])

            if last_full and not first_full:
                need_reverse = True
            elif first_full and not last_full:
                need_reverse = False
            else:
                need_reverse = _detect_order_by_names(items)
        else:
            need_reverse = _detect_order_by_names(items)

    if need_reverse:
        logger.info(
            f"_iter_document_order: REVERSED "
            f"(first='{getattr(items[0], 'name', '?')}', "
            f"last='{getattr(items[-1], 'name', '?')}')"
        )
        items = list(reversed(items))
    else:
        logger.info(
            f"_iter_document_order: as-is "
            f"(first='{getattr(items[0], 'name', '?')}', "
            f"last='{getattr(items[-1], 'name', '?')}')"
        )

    for layer in items:
        if layer.kind == 'group':
            yield from _iter_document_order(layer)
        else:
            yield layer


def _composite_segment(psd, include_layers):
    if not include_layers:
        return Image.new("RGBA", psd.size, (0, 0, 0, 0))

    include_ids = set()
    for l in include_layers:
        include_ids.add(id(l))
        p = getattr(l, 'parent', None)
        while p is not None and hasattr(p, 'kind'):
            include_ids.add(id(p))
            p = getattr(p, 'parent', None)

    all_layers = list(_iter_layers(psd))
    saved = []
    for l in all_layers:
        try:
            saved.append((l, l.visible))
            l.visible = id(l) in include_ids
        except Exception:
            pass
    try:
        img = psd.composite(force=True)
    finally:
        for l, v in saved:
            try:
                l.visible = v
            except Exception:
                pass
    if img is None:
        return Image.new("RGBA", psd.size, (0, 0, 0, 0))
    return img.convert("RGBA")


def _is_editable(layer) -> bool:
    if layer.kind != 'type':
        return False
    name = layer.name.strip()
    return name[:2].upper() == EDIT_PREFIX


def _is_noed_layer(layer) -> bool:
    if layer.kind != 'type':
        return False
    name = layer.name.strip()
    return name[:4].lower() == NOED_PREFIX.lower()


def _noed_kind(layer) -> Optional[str]:
    if not _is_noed_layer(layer):
        return None
    name = layer.name.strip()[4:].strip().lower()
    if any(kw in name for kw in ('зона', 'mrz', 'zone', 'td1', 'td2', 'td3', 'mrv')):
        return 'mrz'
    return None


def _is_photo_layer(layer) -> bool:
    if layer.kind not in ('pixel', 'shape'):
        return False
    name = layer.name.strip().lower()
    return 'photo' in name or 'фото' in name


def _find_photo_layer(psd) -> Optional[Any]:
    if psd is None:
        return None
    noed_candidates = []
    bare_candidates = []
    for layer in _iter_layers(psd):
        if not _is_photo_layer(layer):
            continue
        name = layer.name.strip().lower()
        if name.startswith('noed'):
            noed_candidates.append(layer)
        else:
            bare_candidates.append(layer)
    if noed_candidates:
        return noed_candidates[0]
    if bare_candidates:
        logger.info(f"_find_photo_layer: no noEDPhoto, fallback to '{bare_candidates[0].name}'")
        return bare_candidates[0]
    return None


def _label_of(layer) -> str:
    return layer.name.strip()[2:].strip()


def _norm_key(s: str) -> str:
    return re.sub(r'[^a-zа-яё0-9]', '', s.lower())


def _find_field(data_map: Dict[str, str], patterns: List[str]) -> str:
    norm_map = {_norm_key(k): v for k, v in data_map.items()}
    norm_pat = [_norm_key(p) for p in patterns if _norm_key(p)]
    for np in norm_pat:
        if np in norm_map:
            return norm_map[np]
    for np in norm_pat:
        for k, v in norm_map.items():
            if np in k:
                return v
    return ""


def _is_passport_field(label: str) -> bool:
    ll = label.lower()
    if 'passport' in ll:
        return True
    nk = _norm_key(label)
    if 'серияиномер' in nk or 'seriesnumber' in nk or 'seriesandnumber' in nk:
        return True
    if ('серия' in ll or 'series' in ll) and ('номер' in ll or 'number' in ll):
        return True
    return False


def _to_list(obj) -> Optional[list]:
    if obj is None:
        return None
    if isinstance(obj, list):
        return obj
    if isinstance(obj, tuple):
        return list(obj)
    if hasattr(obj, '_items'):
        try:
            return list(obj._items)
        except Exception:
            pass
    if hasattr(obj, '__iter__') and not isinstance(obj, (str, bytes)):
        try:
            return list(obj)
        except Exception:
            pass
    if hasattr(obj, '__len__') and hasattr(obj, '__getitem__'):
        try:
            return [obj[i] for i in range(len(obj))]
        except Exception:
            pass
    return None


def _get_dict(obj, key):
    if obj is None:
        return None
    if hasattr(obj, 'get'):
        try:
            v = obj.get(key)
            if v is not None:
                return v
        except Exception:
            pass
    try:
        return obj[key]
    except Exception:
        pass
    try:
        return getattr(obj, key, None)
    except Exception:
        return None


def _get_resource_dict(layer) -> Optional[Any]:
    try:
        rd = layer.resource_dict
        if rd is not None and _get_dict(rd, 'FontSet'):
            return rd
    except Exception:
        pass
    return None


def _get_style_sheet_data(layer) -> Optional[Any]:
    try:
        ed = layer.engine_dict
        if ed is None:
            return None
        sr = _get_dict(ed, 'StyleRun')
        if sr is None:
            inner = _get_dict(ed, 'EngineDict')
            sr = _get_dict(inner, 'StyleRun')
        if sr is None:
            return None
        ra = _to_list(_get_dict(sr, 'RunArray'))
        if not ra:
            return None
        idx = 0
        try:
            lens = _to_list(_get_dict(sr, 'RunLengthArray'))
            if lens:
                vals = [int(float(x)) for x in lens]
                idx = max(range(len(vals)), key=lambda i: vals[i])
        except Exception:
            idx = 0
        run0 = ra[idx] if idx < len(ra) else ra[0]
        ss = _get_dict(run0, 'StyleSheet')
        if ss is None:
            return None
        return _get_dict(ss, 'StyleSheetData')
    except Exception as e:
        logger.debug(f"_get_style_sheet_data: {e}")
        return None


def _get_base_style_sheet_data(layer) -> Optional[Any]:
    rd = _get_resource_dict(layer)
    if rd is None:
        return None
    try:
        normal_idx = _get_dict(rd, 'TheNormalStyleSheet')
        if normal_idx is None:
            return None
        idx = int(normal_idx)
        ss_list = _to_list(_get_dict(rd, 'StyleSheetSet'))
        if ss_list and 0 <= idx < len(ss_list):
            return ss_list[idx]
    except Exception:
        pass
    return None


def _extract_font_name(layer, inline_sd, base_sd) -> Optional[str]:
    rd = _get_resource_dict(layer)
    if rd is None:
        return None

    font_idx = None
    for sd in (inline_sd, base_sd):
        if sd is None:
            continue
        v = _get_dict(sd, 'Font')
        if v is not None:
            try:
                font_idx = int(v)
                break
            except (TypeError, ValueError):
                pass

    fs = _to_list(_get_dict(rd, 'FontSet'))
    if font_idx is not None and fs and 0 <= font_idx < len(fs):
        entry = fs[font_idx]
        nm = _get_dict(entry, 'Name')
        if nm:
            return str(nm)

    if fs:
        entry = fs[0]
        nm = _get_dict(entry, 'Name')
        if nm and str(nm) != 'AdobeInvisFont':
            return str(nm)

    return None


def _to_bool(v) -> bool:
    if isinstance(v, str):
        return v.strip().lower() in ('1', 'true', 'yes')
    try:
        return bool(v)
    except Exception:
        return False


def _first_style_value(key: str, *sds):
    for sd in sds:
        if sd is None:
            continue
        v = _get_dict(sd, key)
        if v is not None:
            return v
    return None


def _to_float(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _parse_fill_color(fill) -> Optional[Tuple[int, int, int]]:
    if fill is None:
        return None
    vals = _get_dict(fill, 'Values')
    if vals is None and isinstance(fill, (list, tuple)):
        vals = fill
    vals = _to_list(vals) if vals is not None else None
    if not vals:
        return None
    try:
        v = [float(x) for x in vals]
    except (TypeError, ValueError):
        return None
    ctype = _get_dict(fill, 'Type')
    try:
        ctype = int(ctype) if ctype is not None else None
    except (TypeError, ValueError):
        ctype = None

    if ctype == 2 and len(v) >= 4:
        c, m, y, k = v[:4]
        rgb = ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    elif len(v) >= 4:
        rgb = v[1:4]
    elif len(v) == 3:
        rgb = v[:3]
    elif len(v) == 2:
        rgb = (v[1],) * 3
    elif len(v) == 1:
        rgb = (v[0],) * 3
    else:
        return None
    scale = 255.0 if max(rgb) <= 1.0001 else 1.0
    return tuple(int(round(max(0.0, min(255.0, c * scale)))) for c in rgb)


def _get_transform_scale(layer) -> float:
    try:
        t = layer.transform
        if t is not None and len(t) >= 4:
            sc = math.hypot(float(t[2]), float(t[3]))
            if 0.05 <= sc <= 50:
                return sc
    except Exception:
        pass
    return 1.0


def _get_justification(layer) -> int:
    try:
        ed = layer.engine_dict
        pr = _get_dict(ed, 'ParagraphRun')
        ra = _to_list(_get_dict(pr, 'RunArray'))
        if not ra:
            return 0
        ps = _get_dict(ra[0], 'ParagraphSheet')
        props = _get_dict(ps, 'Properties')
        j = _get_dict(props, 'Justification')
        j = int(j) if j is not None else 0
        return j if j in (1, 2) else 0
    except Exception:
        return 0


def _extract_style_ex(layer) -> Dict[str, Any]:
    info: Dict[str, Any] = dict(
        size=30.0, color=(0, 0, 0), font=None, tracking=0.0, leading=None,
        auto_leading=True, faux_bold=False, faux_italic=False, caps=0,
        scale=1.0, justification=0, raw_size=None, ok=False,
        leading_raw=None, hscale=1.0, vscale=1.0)
    try:
        inline_sd = _get_style_sheet_data(layer)
        base_sd = _get_base_style_sheet_data(layer)
        if inline_sd is None and base_sd is None:
            logger.warning(f"Не удалось прочитать стиль слоя '{layer.name}' — "
                           f"используется размер по умолчанию {info['size']:.0f}px")
            return info

        raw_size = _to_float(_first_style_value('FontSize', inline_sd, base_sd))
        scale = _get_transform_scale(layer)
        if raw_size:
            info['raw_size'] = raw_size
            info['size'] = raw_size * scale
        info['scale'] = scale

        for sd in (inline_sd, base_sd):
            if sd is None:
                continue
            col = _parse_fill_color(_get_dict(sd, 'FillColor'))
            if col is not None:
                info['color'] = col
                break

        info['font'] = _extract_font_name(layer, inline_sd, base_sd)

        tr = _to_float(_first_style_value('Tracking', inline_sd, base_sd), 0.0)
        info['tracking'] = tr or 0.0

        auto = _first_style_value('AutoLeading', inline_sd, base_sd)
        info['auto_leading'] = True if auto is None else _to_bool(auto)
        lead = _to_float(_first_style_value('Leading', inline_sd, base_sd))
        if lead and lead > 0:
            info['leading'] = lead * scale
            info['leading_raw'] = lead
        hsv = _to_float(_first_style_value('HorizontalScale', inline_sd, base_sd), 1.0)
        vsv = _to_float(_first_style_value('VerticalScale', inline_sd, base_sd), 1.0)
        info['hscale'] = hsv if hsv and hsv > 0 else 1.0
        info['vscale'] = vsv if vsv and vsv > 0 else 1.0

        info['faux_bold'] = _to_bool(_first_style_value('FauxBold', inline_sd, base_sd))
        info['faux_italic'] = _to_bool(_first_style_value('FauxItalic', inline_sd, base_sd))
        caps = _first_style_value('FontCaps', inline_sd, base_sd)
        try:
            info['caps'] = int(caps) if caps is not None else 0
        except (TypeError, ValueError):
            info['caps'] = 0

        info['justification'] = _get_justification(layer)
        info['ok'] = raw_size is not None
        if raw_size is None:
            logger.warning(f"В слое '{layer.name}' нет FontSize — размер по умолчанию")
    except Exception as e:
        logger.debug(f"_extract_style_ex failed: {e}")
    return info


def _extract_style(layer) -> Tuple[float, Tuple[int, int, int], Optional[str]]:
    st = _extract_style_ex(layer)
    return st['size'], st['color'], st['font']


def _find_main_smart_object(psd):
    for layer in _iter_layers(psd):
        try:
            if layer.kind == 'smartobject' and layer.name.strip().lower() == 'main':
                return layer
        except Exception:
            continue
    return None


def _load_embedded_psd(smart_layer):
    try:
        so = getattr(smart_layer, 'smart_object', None)
        if so is None:
            return None
        if getattr(so, 'kind', None) != 'data':
            return None
        data = getattr(so, 'data', None)
        if not data:
            return None
        return PSDImage.open(BytesIO(data))
    except Exception as e:
        logger.warning(f"smart object load failed: {e}")
        return None


def _get_smart_quad(so_layer) -> List[Tuple[float, float]]:
    x0, y0, x1, y1 = so_layer.bbox
    try:
        so = getattr(so_layer, 'smart_object', None)
        tb = getattr(so, 'transform_box', None) if so is not None else None
        if tb is not None:
            if len(tb) == 8:
                pts = [
                    (float(tb[0]), float(tb[1])),
                    (float(tb[2]), float(tb[3])),
                    (float(tb[4]), float(tb[5])),
                    (float(tb[6]), float(tb[7])),
                ]
                if any(abs(p[0] - pts[0][0]) + abs(p[1] - pts[0][1]) > 0.01 for p in pts[1:]):
                    return pts
            elif len(tb) == 4:
                pts = []
                for p in tb:
                    if hasattr(p, 'x'):
                        pts.append((float(p.x), float(p.y)))
                    else:
                        pts.append((float(p[0]), float(p[1])))
                return pts
    except Exception:
        pass
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _solve_perspective_coeffs(src_pts, dst_pts):
    rows = []
    for (X, Y), (U, V) in zip(dst_pts, src_pts):
        rows.append([X, Y, 1.0, 0.0, 0.0, 0.0, -X * U, -Y * U, U])
        rows.append([0.0, 0.0, 0.0, X, Y, 1.0, -X * V, -Y * V, V])
    n = 8
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(rows[r][col]))
        if abs(rows[pivot][col]) < 1e-12:
            return None
        rows[col], rows[pivot] = rows[pivot], rows[col]
        div = rows[col][col]
        rows[col] = [v / div for v in rows[col]]
        for r in range(n):
            if r != col:
                f = rows[r][col]
                if f:
                    rows[r] = [rows[r][c] - f * rows[col][c] for c in range(n + 1)]
    return tuple(rows[i][n] for i in range(n))


def _warp_rgba_to_quad(img: Image.Image, quad, canvas_size):
    xs = [p[0] for p in quad]
    ys = [p[1] for p in quad]
    min_x = int(math.floor(min(xs))) - 1
    min_y = int(math.floor(min(ys))) - 1
    max_x = int(math.ceil(max(xs))) + 1
    max_y = int(math.ceil(max(ys))) + 1
    w, h = max_x - min_x, max_y - min_y
    if w <= 0 or h <= 0:
        return None
    local_dst = [(p[0] - min_x, p[1] - min_y) for p in quad]
    src_pts = [(0.0, 0.0), (float(img.width), 0.0), (float(img.width), float(img.height)), (0.0, float(img.height))]
    coeffs = _solve_perspective_coeffs(src_pts, local_dst)
    if not coeffs:
        return None
    warped = img.transform((w, h), Image.PERSPECTIVE, coeffs, resample=Image.BICUBIC)
    return warped, (min_x, min_y)


def _layer_rotation_deg(layer) -> float:
    try:
        t = _get_transform(layer)
        xx, xy, yx, yy = t[:4]
        if abs(xy) < 1e-4 and abs(yx) < 1e-4:
            return 0.0
        return math.degrees(math.atan2(xy, xx))
    except Exception:
        return 0.0


# FIX: helper — blend mode
_BLEND_MAP = {
    'norm': 'normal', 'normal': 'normal',
    'mul': 'multiply', 'mul ': 'multiply', 'multiply': 'multiply',
    'scrn': 'screen', 'screen': 'screen',
    'over': 'overlay', 'overlay': 'overlay',
    'dark': 'darken', 'darken': 'darken',
    'lite': 'lighten', 'lighten': 'lighten',
    'diff': 'difference', 'difference': 'difference',
    'lddg': 'add', 'linear_dodge': 'add', 'add': 'add',
    'pass': 'normal', 'pass_through': 'normal',
}


def _get_layer_blend_mode(layer) -> str:
    """FIX: нормализует blend mode слоя в строку ('normal', 'multiply', ...)."""
    try:
        bm = getattr(layer, 'blend_mode', None)
        if bm is None:
            return 'normal'
        if hasattr(bm, 'value'):
            bm = bm.value
        if isinstance(bm, bytes):
            bm = bm.decode('ascii', errors='ignore')
        bm_s = str(bm).lower().strip()
        return _BLEND_MAP.get(bm_s, _BLEND_MAP.get(bm_s.rstrip(), 'normal'))
    except Exception:
        return 'normal'


def _apply_opacity_to_rgba(img: Image.Image, opacity: int) -> Image.Image:
    if opacity >= 255:
        return img
    if opacity <= 0:
        return Image.new("RGBA", img.size, (0, 0, 0, 0))
    img = img.copy()
    alpha = img.getchannel('A')
    alpha = alpha.point(lambda v: v * opacity // 255)
    img.putalpha(alpha)
    return img


# FIX: универсальный композит с blend mode (база должна быть RGBA)
def _composite_at(base: Image.Image, img: Image.Image, pos: Tuple[int, int],
                  blend_mode: str = 'normal') -> None:
    """Композитит img (RGBA) на base (RGBA) в позицию pos с учётом blend mode."""
    x, y = pos
    w, h = img.size
    if w <= 0 or h <= 0:
        return

    if blend_mode == 'normal' or not blend_mode:
        base.alpha_composite(img, (x, y))
        return

    region = base.crop((x, y, x + w, y + h))
    region_rgb = region.convert('RGB')
    img_rgb = img.convert('RGB')
    alpha = img.getchannel('A') if img.mode == 'RGBA' else None

    blend_fn = {
        'multiply': ImageChops.multiply,
        'screen': ImageChops.screen,
        'overlay': ImageChops.overlay,
        'darken': ImageChops.darker,
        'lighten': ImageChops.lighter,
        'difference': ImageChops.difference,
        'add': ImageChops.add,
    }.get(blend_mode)

    if blend_fn is None:
        base.alpha_composite(img, (x, y))
        return

    blended_rgb = blend_fn(region_rgb, img_rgb)
    result = region.copy()
    blended_rgba = blended_rgb.convert('RGBA')
    if alpha is not None:
        result.paste(blended_rgba, (0, 0), alpha)
    else:
        result.paste(blended_rgba, (0, 0))
    base.paste(result, (x, y))


def _get_layer_opacity(layer) -> int:
    try:
        raw = getattr(layer, 'opacity', 255)
    except Exception:
        return 255
    try:
        if isinstance(raw, float) and raw <= 1.0:
            return max(0, min(255, int(round(raw * 255))))
        return max(0, min(255, int(raw)))
    except Exception:
        return 255


# FIX: фото-слой — содержательная часть (без кропа, с blend)
def _paste_photo(base: Image.Image, photo_bytes: bytes,
                 bbox: Tuple[int, int, int, int],
                 opacity: int = 255, blend_mode: str = 'normal') -> None:
    try:
        x0, y0, x1, y1 = bbox
        w, h = x1 - x0, y1 - y0
        if w <= 0 or h <= 0:
            return

        src = Image.open(BytesIO(photo_bytes)).convert("RGBA")
        if src.width < 1 or src.height < 1:
            return

        # FIX: "как есть" — contain (без обрезки), центрируем
        fit = ImageOps.contain(src, (w, h), method=Image.LANCZOS)
        px = (w - fit.width) // 2
        py = (h - fit.height) // 2

        if opacity < 255:
            fit = _apply_opacity_to_rgba(fit, opacity)

        _composite_at(base, fit, (x0 + px, y0 + py), blend_mode)

        logger.info(
            f"✅ Фото вписано в bbox ({x0},{y0},{x1},{y1}) "
            f"opacity={opacity} blend={blend_mode}"
        )
    except Exception as e:
        logger.error(f"Ошибка вставки фото: {e}", exc_info=True)


# FIX: верхний уровень — учитывает rotation + opacity + blend
def _paste_photo_to_layer(base: Image.Image, photo_bytes: bytes, layer) -> None:
    try:
        x0, y0, x1, y1 = layer.bbox
        w, h = x1 - x0, y1 - y0
        if w <= 0 or h <= 0:
            return

        src = Image.open(BytesIO(photo_bytes)).convert("RGBA")
        if src.width < 1 or src.height < 1:
            return

        opacity = _get_layer_opacity(layer)
        blend = _get_layer_blend_mode(layer)

        angle = _layer_rotation_deg(layer)
        if abs(angle) > 0.5:
            fit = ImageOps.contain(src, (w, h), method=Image.LANCZOS)
            rot = fit.rotate(-angle, expand=True, resample=Image.BICUBIC)
            if opacity < 255:
                rot = _apply_opacity_to_rgba(rot, opacity)
            cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
            px = cx - rot.width // 2
            py = cy - rot.height // 2
            _composite_at(base, rot, (px, py), blend)
            logger.info(f"✅ Фото (повёрнутое) opacity={opacity} blend={blend}")
        else:
            _paste_photo(base, photo_bytes, layer.bbox,
                         opacity=opacity, blend_mode=blend)
    except Exception as e:
        logger.error(f"_paste_photo_to_layer error: {e}", exc_info=True)


def _classify_fields(psd) -> Tuple[List[str], List[str]]:
    user_labels, auto_labels = [], []
    seen = set()

    def _collect(container):
        for layer in _iter_layers(container):
            if not _is_editable(layer):
                continue
            label = _label_of(layer)
            if not label or label in seen:
                continue
            seen.add(label)
            if label.lower().startswith('scode'):
                auto_labels.append(label)
            else:
                user_labels.append(label)

    _collect(psd)

    if not user_labels and not auto_labels:
        so_layer = _find_main_smart_object(psd)
        if so_layer is not None:
            inner = _load_embedded_psd(so_layer)
            if inner is not None:
                _collect(inner)

    return user_labels, auto_labels


def _set_layer_text(layer, text: str) -> bool:
    clean = text.replace('\n', '\r').replace('\r\n', '\r')
    try:
        ed = layer.engine_dict
        if ed is not None:
            setter = getattr(ed, 'set_text', None)
            if callable(setter):
                setter(clean)
                return True
    except Exception:
        pass
    try:
        ed = layer.engine_dict
        if ed is not None:
            root = _get_dict(ed, 'EngineDict') if hasattr(ed, 'get') else ed
            if root is not None:
                editor = _get_dict(root, 'Editor')
                if editor is not None:
                    text_obj = _get_dict(editor, 'Text')
                    if text_obj is not None and hasattr(text_obj, 'value'):
                        try:
                            text_obj.value = clean
                            return True
                        except Exception:
                            pass
                    try:
                        editor['Text'] = clean
                        return True
                    except Exception:
                        pass
    except Exception:
        pass
    try:
        layer.text = clean
        return True
    except AttributeError:
        return False


def _measure_line(font, line: str, track_px: float = 0.0) -> float:
    if not line:
        return 0.0
    if not track_px:
        return float(font.getlength(line))
    return sum(font.getlength(ch) for ch in line) + track_px * (len(line) - 1)


def _draw_line(draw, x: float, baseline: float, line: str, font, fill,
               track_px: float = 0.0, stroke: int = 0, size: float = 30.0) -> None:
    kw = {'stroke_width': stroke, 'stroke_fill': fill} if stroke else {}
    try:
        if not track_px:
            draw.text((x, baseline), line, font=font, fill=fill, anchor='ls', **kw)
            return
        cx = x
        for ch in line:
            draw.text((cx, baseline), ch, font=font, fill=fill, anchor='ls', **kw)
            cx += font.getlength(ch) + track_px
    except ValueError:
        draw.text((x, baseline - size), line, font=font, fill=fill)


def _cap_height(font, size: float) -> float:
    try:
        return float(-font.getbbox("H", anchor="ls")[1])
    except Exception:
        return size * 0.7


def _wrap_for_bbox(text: str, size: float, bbox: Tuple[int, int, int, int],
                   font=None, track_px: float = 0.0) -> str:
    if '\n' in text or '\r' in text:
        return text
    x0, y0, x1, y1 = bbox
    w = max(1, x1 - x0)
    h = max(1, y1 - y0)
    if h <= size * 1.6:
        return text
    if font is not None:
        lines, cur = [], ''
        for word in text.split(' '):
            trial = f"{cur} {word}" if cur else word
            if not cur or _measure_line(font, trial, track_px) <= w:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
        return '\r'.join(lines)
    max_chars = max(1, int(w / (size * 0.55)))
    lines = textwrap.wrap(text, width=max_chars) or [text]
    return '\r'.join(lines)


def _format_passport_number(text: str) -> str:
    clean = re.sub(r'\s+', '', text)
    if len(clean) == 10 and clean.isdigit():
        return f"{clean[:2]}  {clean[2:4]}  {clean[4:]}"
    return text


def _generate_scode_lines(data_map: Dict[str, str]) -> List[str]:
    lastname = Transliterator.transliterate(_find_field(data_map, [
        'фамилия', 'lastname', 'surname', 'last_name', 'фамил', 'surn']))
    firstname = Transliterator.transliterate(_find_field(data_map, [
        'firstname', 'first_name', 'имя', 'first', 'given']))
    patronymic = Transliterator.transliterate(_find_field(data_map, [
        'отчество', 'patronymic', 'patronym', 'отчеств']))

    birth_date = _find_field(data_map, [
        'датарожд', 'birthdate', 'birth_date', 'birthday'])
    raw_gender = _find_field(data_map, ['пол', 'gender', 'sex']).strip().upper()
    issue_date = _find_field(data_map, [
        'датавыдач', 'issuedate', 'issue_date'])
    dept = re.sub(r'[^0-9]', '', _find_field(data_map, [
        'кодподраздел', 'departmentcode', 'department_code',
        'подраздел', 'department', 'код']))
    pnum = re.sub(r'[^0-9]', '', _find_field(data_map, [
        'серияиномер', 'passportnumber', 'passport_number',
        'серия', 'passport', 'номер', 'series', 'number']))

    gender_code = 'F' if raw_gender in ('Ж', 'ЖЕН.', 'F', 'FEMALE') else 'M'

    try:
        bd, bm, by = birth_date.split('.')
        idd, idm, idy = issue_date.split('.')
        birth_short = f"{by[-2:]}{bm}{bd}"
        issue_short = f"{idy[-2:]}{idm}{idd}"
    except (ValueError, IndexError):
        birth_short = "000000"
        issue_short = "000000"

    line1 = f"PNRUS{lastname}<<{firstname}<{patronymic}<".ljust(44, '<')
    rand = f"{random.randint(0, 99):02d}"
    line2 = f"{pnum}RUS{birth_short}{gender_code}{'<' * 7}7{issue_short}{dept}<{rand}".ljust(44, '<')
    return [line1, line2]


# ==================== MRZ ====================

_COUNTRY_MAP: Dict[str, str] = {
    'ukraine': 'UKR', 'украина': 'UKR', 'україна': 'UKR', 'ukr': 'UKR',
    'russia': 'RUS', 'россия': 'RUS', 'russian federation': 'RUS', 'rus': 'RUS',
    'belarus': 'BLR', 'беларусь': 'BLR', 'белоруссия': 'BLR', 'blr': 'BLR',
    'kazakhstan': 'KAZ', 'казахстан': 'KAZ', 'kaz': 'KAZ',
    'uzbekistan': 'UZB', 'узбекистан': 'UZB', 'uzb': 'UZB',
    'georgia': 'GEO', 'грузия': 'GEO', 'geo': 'GEO',
    'armenia': 'ARM', 'армения': 'ARM', 'arm': 'ARM',
    'azerbaijan': 'AZE', 'азербайджан': 'AZE', 'aze': 'AZE',
    'moldova': 'MDA', 'молдова': 'MDA', 'молдавия': 'MDA', 'mda': 'MDA',
    'tajikistan': 'TJK', 'таджикистан': 'TJK', 'tjk': 'TJK',
    'turkmenistan': 'TKM', 'туркменистан': 'TKM', 'tkm': 'TKM',
    'kyrgyzstan': 'KGZ', 'киргизия': 'KGZ', 'кыргызстан': 'KGZ', 'kgz': 'KGZ',
    'latvia': 'LVA', 'латвия': 'LVA', 'lva': 'LVA',
    'lithuania': 'LTU', 'литва': 'LTU', 'ltu': 'LTU',
    'estonia': 'EST', 'эстония': 'EST', 'est': 'EST',
    'germany': 'DEU', 'германия': 'DEU', 'deu': 'DEU',
    'france': 'FRA', 'франция': 'FRA', 'fra': 'FRA',
    'italy': 'ITA', 'италия': 'ITA', 'ita': 'ITA',
    'spain': 'ESP', 'испания': 'ESP', 'esp': 'ESP',
    'poland': 'POL', 'польша': 'POL', 'pol': 'POL',
    'czech republic': 'CZE', 'czechia': 'CZE', 'чехия': 'CZE', 'cze': 'CZE',
    'slovakia': 'SVK', 'словакия': 'SVK', 'svk': 'SVK',
    'hungary': 'HUN', 'венгрия': 'HUN', 'hun': 'HUN',
    'romania': 'ROU', 'румыния': 'ROU', 'rou': 'ROU',
    'bulgaria': 'BGR', 'болгария': 'BGR', 'bgr': 'BGR',
    'greece': 'GRC', 'греция': 'GRC', 'grc': 'GRC',
    'turkey': 'TUR', 'турция': 'TUR', 'tur': 'TUR',
    'cyprus': 'CYP', 'кипр': 'CYP', 'cyp': 'CYP',
    'united kingdom': 'GBR', 'great britain': 'GBR', 'england': 'GBR',
    'великобритания': 'GBR', 'англия': 'GBR', 'gbr': 'GBR',
    'netherlands': 'NLD', 'голландия': 'NLD', 'нидерланды': 'NLD', 'nld': 'NLD',
    'belgium': 'BEL', 'бельгия': 'BEL', 'bel': 'BEL',
    'switzerland': 'CHE', 'швейцария': 'CHE', 'che': 'CHE',
    'austria': 'AUT', 'австрия': 'AUT', 'aut': 'AUT',
    'sweden': 'SWE', 'швеция': 'SWE', 'swe': 'SWE',
    'norway': 'NOR', 'норвегия': 'NOR', 'nor': 'NOR',
    'denmark': 'DNK', 'дания': 'DNK', 'dnk': 'DNK',
    'finland': 'FIN', 'финляндия': 'FIN', 'fin': 'FIN',
    'portugal': 'PRT', 'португалия': 'PRT', 'prt': 'PRT',
    'ireland': 'IRL', 'ирландия': 'IRL', 'irl': 'IRL',
    'usa': 'USA', 'united states': 'USA', 'сша': 'USA', 'америка': 'USA',
    'canada': 'CAN', 'канада': 'CAN', 'can': 'CAN',
    'brazil': 'BRA', 'бразилия': 'BRA', 'bra': 'BRA',
    'mexico': 'MEX', 'мексика': 'MEX', 'mex': 'MEX',
    'argentina': 'ARG', 'аргентина': 'ARG', 'arg': 'ARG',
    'china': 'CHN', 'китай': 'CHN', 'chn': 'CHN',
    'japan': 'JPN', 'япония': 'JPN', 'jpn': 'JPN',
    'korea': 'KOR', 'корея': 'KOR', 'south korea': 'KOR', 'kor': 'KOR',
    'india': 'IND', 'индия': 'IND', 'ind': 'IND',
    'israel': 'ISR', 'израиль': 'ISR', 'isr': 'ISR',
    'australia': 'AUS', 'австралия': 'AUS', 'aus': 'AUS',
}


def _detect_country_from_path(category: str) -> Optional[str]:
    if not category:
        return None
    parts = category.replace('\\', '/').split('/')
    for part in reversed(parts):
        key = part.strip().lower()
        if key in _COUNTRY_MAP:
            return _COUNTRY_MAP[key]
    for part in reversed(parts):
        key = part.strip().lower()
        for name, code in _COUNTRY_MAP.items():
            if len(name) >= 4 and re.search(r'\b' + re.escape(name) + r'\b', key):
                return code
    return None


def _default_doc_type(mrz_type: str) -> str:
    if mrz_type in ('TD3', 'TD2'):
        return 'P<'
    if mrz_type == 'TD1':
        return 'I<'
    if mrz_type in ('MRV_A', 'MRV_B'):
        return 'V<'
    return 'P<'


class MRZSpec:
    def __init__(self, mrz_type: str = 'TD3', country: Optional[str] = None,
                 doc_type: Optional[str] = None):
        self.mrz_type = (mrz_type or 'TD3').upper()
        self.country = country
        self.doc_type = doc_type or _default_doc_type(self.mrz_type)


def _load_mrz_spec(category: str, layer_name: str, data_map: Dict[str, str]) -> MRZSpec:
    spec = MRZSpec()

    base = os.path.join(TEMPLATES_DIR, category) if category else TEMPLATES_DIR
    cfg_path = os.path.join(base, 'mrz.json')
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
            if cfg.get('type'):
                spec.mrz_type = str(cfg['type']).upper().replace('-', '_')
            if cfg.get('country'):
                spec.country = str(cfg['country']).upper()
            if cfg.get('doc_type'):
                spec.doc_type = str(cfg['doc_type'])
        except Exception as e:
            logger.warning(f"Не удалось прочитать mrz.json ({cfg_path}): {e}")

    if layer_name:
        layer_clean = layer_name.strip()[4:].upper()
        layer_clean = re.sub(r'[^A-Z0-9_]', '_', layer_clean)
        m = re.search(r'(MRV[_]?[AB]|TD[123])', layer_clean)
        if m:
            t = m.group(1)
            if t.startswith('MRV') and len(t) == 4:
                t = t[:3] + '_' + t[3]
            if spec.mrz_type == 'TD3' or not spec.mrz_type:
                spec.mrz_type = t
        if not spec.country:
            m = re.search(r'_([A-Z]{3})(?:_|$)', layer_clean)
            if m:
                spec.country = m.group(1)

    if not spec.country:
        country_raw = _find_field(data_map, [
            'страна', 'гражданство', 'country', 'nationality', 'nation'])
        if country_raw:
            m = re.search(r'\b([A-Z]{3})\b', country_raw.upper())
            if m:
                spec.country = m.group(1)
    if not spec.country:
        birthplace = _find_field(data_map, [
            'месторождения', 'место рождения', 'birthplace', 'birth_place'])
        if birthplace and '/' in birthplace:
            tail = birthplace.split('/')[-1].strip().upper()
            if re.match(r'^[A-Z]{3}$', tail):
                spec.country = tail

    if not spec.country:
        spec.country = _detect_country_from_path(category)

    if not spec.country:
        spec.country = 'UKR'

    return spec


def _parse_sex(raw: str) -> str:
    if not raw:
        return 'M'
    s = raw.strip().upper()
    if s.startswith('Ж') or s in ('F', 'FEMALE'):
        return 'F'
    if s.startswith('М') or s in ('M', 'MALE', 'MASC'):
        return 'M'
    return 'M'


def _mrz_check_digit(s: str) -> str:
    if not s or all(c == '<' for c in s):
        return '<'
    weights = (7, 3, 1)
    total = 0
    for i, ch in enumerate(s):
        if ch == '<':
            v = 0
        elif ch.isdigit():
            v = int(ch)
        elif ch.isalpha():
            v = ord(ch.upper()) - ord('A') + 10
        else:
            v = 0
        total += v * weights[i % 3]
    return str(total % 10)


def _extract_latin(s: str) -> str:
    if not s:
        return ''
    if '/' in s:
        parts = s.split('/', 1)
        latin = parts[1].strip()
        if latin:
            l = re.sub(r'[^A-Za-z0-9]', '', latin).upper()
            if l:
                return l
    return re.sub(r'[^A-Z0-9]', '', Transliterator.transliterate(s).upper())


_MONTHS: Dict[str, str] = {
    'jan': '01', 'feb': '02', 'mar': '03', 'apr': '04', 'may': '05', 'jun': '06',
    'jul': '07', 'aug': '08', 'sep': '09', 'oct': '10', 'nov': '11', 'dec': '12',
    'січ': '01', 'лют': '02', 'бер': '03', 'кві': '04', 'тра': '05', 'чер': '06',
    'лип': '07', 'сер': '08', 'вер': '09', 'жов': '10', 'лис': '11', 'гру': '12',
    'янв': '01', 'фев': '02', 'мар': '03', 'апр': '04', 'май': '05', 'июн': '06',
    'июл': '07', 'авг': '08', 'сен': '09', 'окт': '10', 'ноя': '11', 'дек': '12',
    'mär': '03', 'mrz': '03', 'mai': '05', 'okt': '10', 'dez': '12',
    'avr': '04', 'aou': '08', 'juin': '06', 'juil': '07',
}


def _parse_date_mrz(s: str) -> Optional[str]:
    if not s:
        return None
    s = s.strip()
    if not s:
        return None
    if re.match(r'^\d{6}$', s):
        return s
    m = re.match(r'^(\d{4})-(\d{1,2})-(\d{1,2})$', s)
    if m:
        y, mo, d = m.group(1), m.group(2), m.group(3)
        return f"{y[2:]}{mo.zfill(2)}{d.zfill(2)}"
    m = re.match(r'^(\d{1,2})[.\-/\s](\d{1,2})[.\-/\s](\d{2,4})$', s)
    if m:
        d, mo, y = m.group(1), m.group(2), m.group(3)
        if len(y) == 4:
            y = y[2:]
        return f"{y.zfill(2)}{mo.zfill(2)}{d.zfill(2)}"
    m = re.match(
        r'^(\d{1,2})\s+([А-Яа-яЁёA-Za-zÄÖÜäöü]+)'
        r'(?:/([А-Яа-яЁёA-Za-zÄÖÜäöü]+))?\s+(\d{2,4})$', s)
    if m:
        d = m.group(1).zfill(2)
        mon1 = m.group(2).lower()
        mon2 = m.group(3).lower() if m.group(3) else ''
        y = m.group(4)
        if len(y) == 4:
            y = y[2:]
        mon = _MONTHS.get(mon1) or _MONTHS.get(mon2)
        if mon:
            return f"{y.zfill(2)}{mon}{d}"
    return None


def _extract_mrz_fields(data_map: Dict[str, str]) -> Dict[str, str]:
    return {
        'docnum': _find_field(data_map, [
            'номерпаспорта', 'паспорт', 'passport', 'passportnumber', 'passport_number',
            'docnum', 'documentnumber', 'document_number', 'passno', 'pass_no',
            'серияиномер', 'seriesnumber', 'series_number']),
        'surname': _find_field(data_map, [
            'фамилия', 'фамил', 'surname', 'lastname', 'last_name',
            'familyname', 'family_name', 'family']),
        'given': _find_field(data_map, [
            'имя', 'givenname', 'given_name', 'firstname', 'first_name',
            'given', 'names', 'name']),
        'dob': _find_field(data_map, [
            'датарождения', 'датарожд', 'birthdate', 'birth_date',
            'birthday', 'dob', 'dateofbirth', 'date_of_birth']),
        'expiry': _find_field(data_map, [
            'датаистечения', 'истечение', 'expiry', 'expirydate', 'expiry_date',
            'expiration', 'expirationdate', 'датаокончания', 'срокдействия',
            'validuntil', 'valid_until']),
        'personal': _find_field(data_map, [
            'номерзаписи', 'записи', 'recordnumber', 'record_number',
            'personalnumber', 'personal_number', 'personal', 'optional']),
        'sex': _find_field(data_map, ['пол', 'sex', 'gender']),
    }


def _clean_mrz_name(s: str, max_len: int = 40) -> str:
    return re.sub(r'[^A-Z]', '', _extract_latin(s))[:max_len]


def _clean_mrz_alnum(s: str, max_len: int = 9) -> str:
    return re.sub(r'[^A-Z0-9]', '', _extract_latin(s))[:max_len]


def _mrz_td3(spec: MRZSpec, f: Dict[str, str]) -> Optional[str]:
    country = re.sub(r'[^A-Z]', '', spec.country.upper())[:3].ljust(3, '<')
    doc_type = re.sub(r'[^A-Z<]', '', spec.doc_type.upper())[:2].ljust(2, '<')
    docnum = _clean_mrz_alnum(f['docnum'], 9).ljust(9, '<')
    docnum_cd = _mrz_check_digit(docnum)
    surname = _clean_mrz_name(f['surname'], 40)
    given = _clean_mrz_name(f['given'], 40)
    dob = _parse_date_mrz(f['dob']) or '<<<<<<'
    dob_cd = _mrz_check_digit(dob) if dob != '<<<<<<' else '<'
    expiry = _parse_date_mrz(f['expiry']) or '<<<<<<'
    expiry_cd = _mrz_check_digit(expiry) if expiry != '<<<<<<' else '<'
    sex_char = _parse_sex(f['sex'])
    personal = _clean_mrz_alnum(f['personal'], 14).ljust(14, '<')
    personal_cd = _mrz_check_digit(personal)
    line1 = f"{doc_type}{country}{surname}<<{given}"[:44].ljust(44, '<')
    l2_prefix = (
        f"{docnum}{docnum_cd}{country}{dob}{dob_cd}{sex_char}"
        f"{expiry}{expiry_cd}{personal}{personal_cd}"
    )
    try:
        composite = _mrz_check_digit(l2_prefix[0:10] + l2_prefix[13:20] + l2_prefix[21:43])
    except Exception:
        composite = '<'
    line2 = (l2_prefix + composite)[:44].ljust(44, '<')
    return f"{line1}\n{line2}"


def _mrz_td1(spec: MRZSpec, f: Dict[str, str]) -> Optional[str]:
    country = re.sub(r'[^A-Z]', '', spec.country.upper())[:3].ljust(3, '<')
    doc_type = re.sub(r'[^A-Z<]', '', spec.doc_type.upper())[:2].ljust(2, '<')
    docnum = _clean_mrz_alnum(f['docnum'], 9).ljust(9, '<')
    docnum_cd = _mrz_check_digit(docnum)
    surname = _clean_mrz_name(f['surname'], 30)
    given = _clean_mrz_name(f['given'], 30)
    dob = _parse_date_mrz(f['dob']) or '<<<<<<'
    dob_cd = _mrz_check_digit(dob) if dob != '<<<<<<' else '<'
    expiry = _parse_date_mrz(f['expiry']) or '<<<<<<'
    expiry_cd = _mrz_check_digit(expiry) if expiry != '<<<<<<' else '<'
    sex_char = _parse_sex(f['sex'])
    personal = _clean_mrz_alnum(f['personal'], 11).ljust(11, '<')
    line1 = f"{doc_type}{country}{docnum}{docnum_cd}".ljust(30, '<')
    l2_prefix = f"{dob}{dob_cd}{sex_char}{expiry}{expiry_cd}{country}{personal}"
    try:
        composite = _mrz_check_digit(
            line1[5:30] + l2_prefix[0:7] + l2_prefix[8:15] + l2_prefix[18:29]
        )
    except Exception:
        composite = '<'
    line2 = (l2_prefix + composite)[:30].ljust(30, '<')
    line3 = f"{surname}<<{given}"[:30].ljust(30, '<')
    return f"{line1}\n{line2}\n{line3}"


def _mrz_td2(spec: MRZSpec, f: Dict[str, str]) -> Optional[str]:
    country = re.sub(r'[^A-Z]', '', spec.country.upper())[:3].ljust(3, '<')
    doc_type = re.sub(r'[^A-Z<]', '', spec.doc_type.upper())[:2].ljust(2, '<')
    docnum = _clean_mrz_alnum(f['docnum'], 9).ljust(9, '<')
    docnum_cd = _mrz_check_digit(docnum)
    surname = _clean_mrz_name(f['surname'], 40)
    given = _clean_mrz_name(f['given'], 40)
    dob = _parse_date_mrz(f['dob']) or '<<<<<<'
    dob_cd = _mrz_check_digit(dob) if dob != '<<<<<<' else '<'
    expiry = _parse_date_mrz(f['expiry']) or '<<<<<<'
    expiry_cd = _mrz_check_digit(expiry) if expiry != '<<<<<<' else '<'
    sex_char = _parse_sex(f['sex'])
    personal = _clean_mrz_alnum(f['personal'], 7).ljust(7, '<')
    line1 = f"{doc_type}{country}{surname}<<{given}"[:36].ljust(36, '<')
    l2_prefix = (
        f"{docnum}{docnum_cd}{country}{dob}{dob_cd}{sex_char}"
        f"{expiry}{expiry_cd}{personal}"
    )
    try:
        composite = _mrz_check_digit(l2_prefix[0:10] + l2_prefix[13:20] + l2_prefix[21:35])
    except Exception:
        composite = '<'
    line2 = (l2_prefix + composite)[:36].ljust(36, '<')
    return f"{line1}\n{line2}"


def _mrz_mrv_a(spec: MRZSpec, f: Dict[str, str]) -> Optional[str]:
    country = re.sub(r'[^A-Z]', '', spec.country.upper())[:3].ljust(3, '<')
    doc_type = re.sub(r'[^A-Z<]', '', spec.doc_type.upper())[:2].ljust(2, '<')
    docnum = _clean_mrz_alnum(f['docnum'], 9).ljust(9, '<')
    docnum_cd = _mrz_check_digit(docnum)
    surname = _clean_mrz_name(f['surname'], 40)
    given = _clean_mrz_name(f['given'], 40)
    dob = _parse_date_mrz(f['dob']) or '<<<<<<'
    dob_cd = _mrz_check_digit(dob) if dob != '<<<<<<' else '<'
    expiry = _parse_date_mrz(f['expiry']) or '<<<<<<'
    expiry_cd = _mrz_check_digit(expiry) if expiry != '<<<<<<' else '<'
    sex_char = _parse_sex(f['sex'])
    personal = _clean_mrz_alnum(f['personal'], 16).ljust(16, '<')
    line1 = f"{doc_type}{country}{surname}<<{given}"[:44].ljust(44, '<')
    line2 = (
        f"{docnum}{docnum_cd}{country}{dob}{dob_cd}{sex_char}"
        f"{expiry}{expiry_cd}{personal}"
    )[:44].ljust(44, '<')
    return f"{line1}\n{line2}"


def _mrz_mrv_b(spec: MRZSpec, f: Dict[str, str]) -> Optional[str]:
    country = re.sub(r'[^A-Z]', '', spec.country.upper())[:3].ljust(3, '<')
    doc_type = re.sub(r'[^A-Z<]', '', spec.doc_type.upper())[:2].ljust(2, '<')
    docnum = _clean_mrz_alnum(f['docnum'], 9).ljust(9, '<')
    docnum_cd = _mrz_check_digit(docnum)
    surname = _clean_mrz_name(f['surname'], 40)
    given = _clean_mrz_name(f['given'], 40)
    dob = _parse_date_mrz(f['dob']) or '<<<<<<'
    dob_cd = _mrz_check_digit(dob) if dob != '<<<<<<' else '<'
    expiry = _parse_date_mrz(f['expiry']) or '<<<<<<'
    expiry_cd = _mrz_check_digit(expiry) if expiry != '<<<<<<' else '<'
    sex_char = _parse_sex(f['sex'])
    personal = _clean_mrz_alnum(f['personal'], 8).ljust(8, '<')
    line1 = f"{doc_type}{country}{surname}<<{given}"[:36].ljust(36, '<')
    line2 = (
        f"{docnum}{docnum_cd}{country}{dob}{dob_cd}{sex_char}"
        f"{expiry}{expiry_cd}{personal}"
    )[:36].ljust(36, '<')
    return f"{line1}\n{line2}"


_MRZ_GENERATORS = {
    'TD3': _mrz_td3,
    'TD1': _mrz_td1,
    'TD2': _mrz_td2,
    'MRV_A': _mrz_mrv_a,
    'MRV_B': _mrz_mrv_b,
}


def _generate_mrz_text(data_map: Dict[str, str], category: str = '',
                       layer_name: str = '') -> Optional[str]:
    spec = _load_mrz_spec(category, layer_name, data_map)
    fields = _extract_mrz_fields(data_map)
    gen = _MRZ_GENERATORS.get(spec.mrz_type) or _mrz_td3
    try:
        result = gen(spec, fields)
        if result:
            logger.info(f"MRZ ({spec.mrz_type}/{spec.country}):\n{result}")
        return result
    except Exception as e:
        logger.error(f"MRZ generation failed: {e}", exc_info=True)
        return None


# ==================== ФОТООБРАБОТКА (Gemini/rembg) ====================

PASSPORT_PHOTO_PROMPT = (
    "Convert this photo into a standard passport-style ID photograph. "
    "Requirements:\n"
    "- plain pure white background (#FFFFFF), no shadows, no gradient\n"
    "- neutral facial expression, mouth closed, eyes open and clearly visible\n"
    "- no hat, no sunglasses, no hair covering the face, ears visible\n"
    "- even studio lighting, no shadows on face, sharp focus\n"
    "- head and shoulders centered, head occupies 70-80% of the frame height\n"
    "- portrait orientation (3:4 aspect ratio), photorealistic\n"
    "- Preserve the person's EXACT facial features, identity, skin tone, "
    "hairstyle, and age. Do NOT alter the face or make it look like a "
    "different person. Only change background, framing, and lighting.\n"
    "Output a clean, professional ID photograph."
)


def _prepare_input_image(image_bytes: bytes) -> Image.Image:
    img = Image.open(BytesIO(image_bytes)).convert("RGB")
    w, h = img.size
    m = max(w, h)
    if m > GEMINI_MAX_INPUT_SIDE:
        ratio = GEMINI_MAX_INPUT_SIDE / m
        new_size = (int(w * ratio), int(h * ratio))
        img = img.resize(new_size, Image.LANCZOS)
    return img


def _rembg_process(image_bytes: bytes) -> Optional[bytes]:
    if not REMBG_AVAILABLE:
        return None
    try:
        img = Image.open(BytesIO(image_bytes)).convert("RGB")
        removed = rembg_remove(img)
        if removed is None:
            return None
        if removed.mode == "RGBA":
            bg = Image.new("RGB", removed.size, (255, 255, 255))
            bg.paste(removed, mask=removed.split()[3])
        else:
            bg = removed.convert("RGB")
        buf = BytesIO()
        bg.save(buf, format="PNG")
        return buf.getvalue()
    except Exception as e:
        logger.error(f"rembg error: {e}", exc_info=True)
        return None


def _gemini_process(image_bytes: bytes) -> Optional[bytes]:
    global _gemini_quota_exhausted
    if not gemini_client or _gemini_quota_exhausted:
        return None
    try:
        input_img = _prepare_input_image(image_bytes)
        response = gemini_client.models.generate_content(
            model=GEMINI_MODEL,
            contents=[PASSPORT_PHOTO_PROMPT, input_img],
        )
        out_bytes = None
        try:
            if hasattr(response, 'parts'):
                for part in response.parts:
                    inline = getattr(part, 'inline_data', None)
                    if inline is not None:
                        data = getattr(inline, 'data', None)
                        if data:
                            out_bytes = data
                            break
        except Exception as e:
            logger.debug(f"Gemini parts: {e}")

        if out_bytes is None:
            try:
                cands = getattr(response, 'candidates', None)
                if cands:
                    for cand in cands:
                        content = getattr(cand, 'content', None)
                        if content is None:
                            continue
                        for part in content.parts:
                            inline = getattr(part, 'inline_data', None)
                            if inline is not None and getattr(inline, 'data', None):
                                out_bytes = inline.data
                                break
                        if out_bytes:
                            break
            except Exception as e:
                logger.debug(f"Gemini cands: {e}")

        if out_bytes is None:
            return None

        try:
            test = Image.open(BytesIO(out_bytes))
            test.verify()
        except Exception:
            return None

        return out_bytes
    except Exception as e:
        err_str = str(e)
        if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
            _gemini_quota_exhausted = True
            logger.warning("Gemini quota exhausted — переключаюсь на rembg")
        else:
            logger.error(f"Gemini error: {e}")
        return None


async def _process_passport_photo(image_bytes: bytes) -> Tuple[bytes, bool]:
    out = _gemini_process(image_bytes)
    if out is not None:
        return out, True
    out = _rembg_process(image_bytes)
    if out is not None:
        return out, True
    return image_bytes, False


# ==================== ТЕКСТОВЫЙ РЕНДЕР ====================

_IDENT = ((1.0, 0.0), (0.0, 1.0))


def _mm(A, B):
    return ((A[0][0] * B[0][0] + A[0][1] * B[1][0], A[0][0] * B[0][1] + A[0][1] * B[1][1]),
            (A[1][0] * B[0][0] + A[1][1] * B[1][0], A[1][0] * B[0][1] + A[1][1] * B[1][1]))


def _minv(A):
    det = A[0][0] * A[1][1] - A[0][1] * A[1][0]
    if abs(det) < 1e-12:
        return _IDENT
    return ((A[1][1] / det, -A[0][1] / det), (-A[1][0] / det, A[0][0] / det))


def _is_identity(N, eps=1e-3) -> bool:
    return (abs(N[0][0] - 1) < eps and abs(N[1][1] - 1) < eps
            and abs(N[0][1]) < eps and abs(N[1][0]) < eps)


def _get_transform(layer) -> Tuple[float, ...]:
    try:
        t = layer.transform
        if t is not None and len(t) >= 6:
            return tuple(float(v) for v in t[:6])
    except Exception:
        pass
    return (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _doc_matrix(t, conv: str):
    xx, xy, yx, yy = t[:4]
    M = ((xx, yx), (xy, yy)) if conv == 'A' else ((xx, xy), (yx, yy))
    sy = math.hypot(M[0][1], M[1][1]) or 1.0
    return ((M[0][0] / sy, M[0][1] / sy), (M[1][0] / sy, M[1][1] / sy)), sy


def _layout_mask(lines, font, track_px, lead, align, stroke, fx=0.0, fy=0.0):
    ascent, descent = font.getmetrics()
    widths = [_measure_line(font, l, track_px) for l in lines]
    xs = [0.0 if align == 0 else (-w if align == 1 else -w / 2.0) for w in widths]
    pad = int(math.ceil(ascent * 0.3)) + stroke + 3
    left = min(xs) if xs else 0.0
    right = max((x + w for x, w in zip(xs, widths)), default=0.0)
    ox = pad + math.ceil(-left) + fx
    oy = pad + math.ceil(ascent) + fy
    W = int(math.ceil(ox + max(right, 0.0) + pad)) + 2
    H = int(math.ceil(oy + (len(lines) - 1) * lead + descent + pad)) + 2
    mask = Image.new('L', (max(1, W), max(1, H)), 0)
    d = ImageDraw.Draw(mask)
    for i, (line, x) in enumerate(zip(lines, xs)):
        if line:
            _draw_line(d, ox + x, oy + i * lead, line, font, 255,
                       track_px=track_px, stroke=stroke, size=float(ascent))
    return mask, (ox, oy)


def _render_text_mask(lines, st, Fs, lead, align, N, P, font_name, ss=4):
    ident = _is_identity(N)
    k = 1 if ident else ss
    font, got_w, want_w = FontManager.resolve_ex(font_name, Fs * k)
    track_px = st['tracking'] / 1000.0 * Fs * k
    stroke = 0
    if st['faux_bold'] or (want_w >= 600 and got_w < 600):
        stroke = max(1, int(round(Fs * k / 32.0)))

    if ident:
        fx, fy = P[0] - math.floor(P[0]), P[1] - math.floor(P[1])
        mask, (ox, oy) = _layout_mask(lines, font, track_px, lead * k, align, stroke, fx, fy)
        return mask, (int(round(P[0] - ox)), int(round(P[1] - oy)))

    mask, (ox, oy) = _layout_mask(lines, font, track_px, lead * k, align, stroke)
    o = (ox / k, oy / k)
    corners = []
    for qx, qy in ((0, 0), (mask.width, 0), (0, mask.height), (mask.width, mask.height)):
        lx, ly = qx / k - o[0], qy / k - o[1]
        corners.append((N[0][0] * lx + N[0][1] * ly + P[0], N[1][0] * lx + N[1][1] * ly + P[1]))
    X0 = int(math.floor(min(c[0] for c in corners))) - 1
    Y0 = int(math.floor(min(c[1] for c in corners))) - 1
    W = int(math.ceil(max(c[0] for c in corners))) - X0 + 2
    H = int(math.ceil(max(c[1] for c in corners))) - Y0 + 2
    Ninv = _minv(N)
    cx = k * (P[0] - X0 - (N[0][0] * o[0] + N[0][1] * o[1]))
    cy = k * (P[1] - Y0 - (N[1][0] * o[0] + N[1][1] * o[1]))
    coeffs = (Ninv[0][0], Ninv[0][1], -(Ninv[0][0] * cx + Ninv[0][1] * cy),
              Ninv[1][0], Ninv[1][1], -(Ninv[1][0] * cx + Ninv[1][1] * cy))
    big = mask.transform((W * k, H * k), Image.AFFINE, coeffs, resample=Image.BICUBIC)
    return big.resize((W, H), Image.BOX), (X0, Y0)


def _mask_centroid(mask) -> Optional[Tuple[float, float]]:
    try:
        import numpy as np
        a = np.asarray(mask, dtype=np.float64)
        tot = a.sum()
        if tot <= 0:
            return None
        ys, xs = np.indices(a.shape)
        return float((a * xs).sum() / tot) + 0.5, float((a * ys).sum() / tot) + 0.5
    except Exception:
        return None


def _mask_iou(m1, p1, m2, p2) -> float:
    x0, y0 = min(p1[0], p2[0]), min(p1[1], p2[1])
    x1 = max(p1[0] + m1.width, p2[0] + m2.width)
    y1 = max(p1[1] + m1.height, p2[1] + m2.height)
    c1 = Image.new('L', (x1 - x0, y1 - y0), 0)
    c2 = Image.new('L', (x1 - x0, y1 - y0), 0)
    c1.paste(m1, (p1[0] - x0, p1[1] - y0))
    c2.paste(m2, (p2[0] - x0, p2[1] - y0))
    inter = ImageStat.Stat(ImageChops.darker(c1, c2)).sum[0]
    union = ImageStat.Stat(ImageChops.lighter(c1, c2)).sum[0]
    return inter / union if union else 0.0


def _get_box_width(layer) -> Optional[float]:
    try:
        ed = layer.engine_dict
        shapes = _get_dict(_get_dict(ed, 'Rendered'), 'Shapes')
        ch = _to_list(_get_dict(shapes, 'Children'))
        ph = _get_dict(_get_dict(ch[0], 'Cookie'), 'Photoshop')
        if int(_get_dict(ph, 'ShapeType') or 0) != 1:
            return None
        bb = _to_list(_get_dict(ph, 'BoxBounds'))
        if bb and len(bb) >= 4:
            w = float(bb[2]) - float(bb[0])
            return w if w > 0 else None
    except Exception:
        pass
    return None


def _wrap_to_width(text: str, font, width: float, track_px: float = 0.0) -> str:
    if '\n' in text or '\r' in text or width <= 0:
        return text
    lines, cur = [], ''
    for word in text.split(' '):
        trial = f"{cur} {word}" if cur else word
        if not cur or _measure_line(font, trial, track_px) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return '\r'.join(lines)


def _draw_layer_text(base: Image.Image, layer, text: str) -> None:
    st = _extract_style_ex(layer)
    t = _get_transform(layer)
    raw = st['raw_size'] or (st['size'] / (st['scale'] or 1.0))
    align = st['justification']
    vs = st['vscale'] or 1.0
    hs = st['hscale'] or 1.0
    shear = -0.2 if st['faux_italic'] else 0.0
    local = _mm(((hs / vs, 0.0), (0.0, 1.0)), ((1.0, shear), (0.0, 1.0)))

    ph_text = ""
    try:
        ph_text = getattr(layer, 'text', '') or ''
    except Exception:
        pass
    ph_lines = [l for l in re.split(r'[\r\n\x03]', ph_text)]
    while ph_lines and not ph_lines[-1].strip():
        ph_lines.pop()
    if st['caps'] == 2:
        ph_lines = [l.upper() for l in ph_lines]
        text = text.upper()

    L, T, R, B = layer.bbox
    rotated = abs(t[1]) > 1e-4 or abs(t[2]) > 1e-4
    ref_alpha = None
    if rotated:
        try:
            ref = layer.topil()
            if ref is not None:
                ref_alpha = ref.convert('RGBA').getchannel('A')
        except Exception:
            ref_alpha = None

    def geometry(conv):
        N0, sy = _doc_matrix(t, conv)
        Ntot = _mm(N0, local)
        Fs = raw * vs * sy
        lead = (st['leading_raw'] * sy) if (st['leading_raw'] and not st['auto_leading']) else Fs * 1.2
        return Ntot, sy, Fs, lead

    def calibrate(conv):
        Ntot, sy, Fs, lead = geometry(conv)
        P = (t[4], t[5])
        lines = ph_lines or []
        if not any(l.strip() for l in lines):
            return None
        mask, (X0, Y0) = _render_text_mask(lines, st, Fs, lead, align, Ntot, P, st['font'])
        bb = mask.getbbox()
        if not bb:
            return None
        if rotated and ref_alpha is not None:
            mc = _mask_centroid(mask)
            rc = _mask_centroid(ref_alpha)
            if mc and rc:
                return (L + rc[0]) - (X0 + mc[0]), (T + rc[1]) - (Y0 + mc[1]), mask, (X0, Y0)
        bx0, by0, bx1, by1 = X0 + bb[0], Y0 + bb[1], X0 + bb[2], Y0 + bb[3]
        if rotated or align == 2:
            dx = (L + R) / 2.0 - (bx0 + bx1) / 2.0
        elif align == 1:
            dx = R - bx1
        else:
            dx = L - bx0
        dy = (T + B) / 2.0 - (by0 + by1) / 2.0
        return dx, dy, mask, (X0, Y0)

    conv = 'A'
    cal = calibrate('A')
    if rotated and ref_alpha is not None:
        cal_b = calibrate('B')

        def score(c):
            if c is None:
                return -1.0
            dx, dy, mk, (X0, Y0) = c
            return _mask_iou(mk, (X0 + int(round(dx)), Y0 + int(round(dy))), ref_alpha, (L, T))

        sa, sb = score(cal), score(cal_b)
        logger.info(f"Поворот слоя '{layer.name}': IoU A={sa:.3f} B={sb:.3f}")
        if sb > sa:
            conv, cal = 'B', cal_b

    Ntot, sy, Fs, lead = geometry(conv)
    P = [t[4], t[5]]
    if cal is not None:
        dx, dy = cal[0], cal[1]
        if abs(dx) > max(Fs, 1) * 4 + (R - L) or abs(dy) > max(Fs, 1) * 4 + (B - T):
            logger.warning(f"Калибровка слоя '{layer.name}' дала подозрительный сдвиг ({dx:.0f},{dy:.0f}) — пропущена")
        else:
            P[0] += dx
            P[1] += dy
    else:
        logger.warning(f"Слой '{layer.name}': нет исходного текста для калибровки позиции")

    track_px = st['tracking'] / 1000.0 * Fs
    font_m = FontManager.resolve_ex(st['font'], Fs)[0]
    box_w = _get_box_width(layer)
    h = hs / vs
    if box_w:
        text = _wrap_to_width(text, font_m, box_w * sy / (h or 1.0), track_px)
    elif len(ph_lines) > 1 and ph_lines:
        ref_w = max(_measure_line(font_m, l, track_px) for l in ph_lines)
        text = _wrap_to_width(text, font_m, ref_w * 1.02, track_px)
    lines = text.replace('\r', '\n').split('\n')

    mask, (X0, Y0) = _render_text_mask(lines, st, Fs, lead, align, Ntot, tuple(P), st['font'])
    op = _get_layer_opacity(layer)
    if op < 255:
        mask = mask.point(lambda v: v * op // 255)
    color = tuple(st['color']) + (255,)
    base.paste(color, (X0, Y0, X0 + mask.width, Y0 + mask.height), mask)


class WatermarkEngine:
    MAIN_TEXTS = ["ОБРАЗЕЦ", "DEMO", "SAMPLE", "NOT VALID"]
    RU_TEXTS = ["ОБРАЗЕЦ", "ТЕСТ", "НЕДЕЙСТВИТЕЛЕН", "КОПИЯ"]
    MICRO_TEXT = "ОБРАЗЕЦ • DEMO • SAMPLE • NOT VALID • ОБРАЗЕЦ • ТЕСТ • НЕДЕЙСТВИТЕЛЕН • "

    @classmethod
    def _get_font(cls, size: int) -> ImageFont.FreeTypeFont:
        return FontManager._system_fallback(size)

    @classmethod
    def _draw_with_outline(cls, draw, position, text, font, fill, outline, ow=2):
        x, y = position
        for dx in range(-ow, ow + 1):
            for dy in range(-ow, ow + 1):
                if dx == 0 and dy == 0:
                    continue
                draw.text((x + dx, y + dy), text, font=font, fill=outline, anchor="mm")
        draw.text((x, y), text, font=font, fill=fill, anchor="mm")

    @classmethod
    def _diagonal_grid(cls, size):
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        w, h = size
        font = cls._get_font(max(32, int(w * 0.045)))
        texts = cls.MAIN_TEXTS + cls.RU_TEXTS
        step_x = max(180, int(w * 0.22))
        step_y = max(120, int(h * 0.16))
        for y in range(-h, h * 2, step_y):
            for x in range(-w, w * 2, step_x):
                text = random.choice(texts)
                bbox = draw.textbbox((0, 0), text, font=font)
                tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
                tl = Image.new("RGBA", (tw + 80, th + 80), (0, 0, 0, 0))
                td = ImageDraw.Draw(tl)
                op = random.randint(110, 160)
                cls._draw_with_outline(td, (40 + tw // 2, 40 + th // 2), text, font,
                                       (255, 255, 255, op), (0, 0, 0, op // 2), 2)
                tl = tl.rotate(random.randint(-30, -20), expand=1, resample=Image.BICUBIC)
                layer.alpha_composite(tl, (x, y))
        return layer

    @classmethod
    def _center_stamp(cls, size):
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        w, h = size
        font = cls._get_font(int(w * 0.12))
        cls._draw_with_outline(draw, (w // 2, h // 2), "ОБРАЗЕЦ", font,
                               (255, 255, 255, 140), (0, 0, 0, 80), 3)
        font2 = cls._get_font(int(w * 0.045))
        cls._draw_with_outline(draw, (w // 2, h // 2 + int(w * 0.08)), "NOT VALID", font2,
                               (255, 60, 60, 160), (0, 0, 0, 80), 2)
        return layer.rotate(-15, expand=0, resample=Image.BICUBIC, fillcolor=(0, 0, 0, 0))

    @classmethod
    def _microtext(cls, size):
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        w, h = size
        font = cls._get_font(16)
        text = cls.MICRO_TEXT * ((w // 180) + 3)
        draw.text((10, 6), text, font=font, fill=(255, 255, 255, 130))
        draw.text((11, 7), text, font=font, fill=(0, 0, 0, 60))
        draw.text((10, h - 24), text, font=font, fill=(255, 255, 255, 130))
        draw.text((11, h - 23), text, font=font, fill=(0, 0, 0, 60))
        return layer

    @classmethod
    def _add_noise(cls, image):
        rgb = image.convert("RGB")
        px = rgb.load()
        w, h = rgb.size
        for _ in range(w * h // 60):
            x, y = random.randint(0, w - 1), random.randint(0, h - 1)
            r, g, b = px[x, y]
            n = random.randint(-30, 30)
            px[x, y] = (max(0, min(255, r + n)),
                        max(0, min(255, g + n)),
                        max(0, min(255, b + n)))
        return rgb.convert("RGBA")

    @classmethod
    def apply(cls, image: Image.Image) -> Image.Image:
        base = image.copy().convert("RGBA")
        w, h = base.size
        base = Image.alpha_composite(base, cls._diagonal_grid((w, h)))
        base = Image.alpha_composite(base, cls._center_stamp((w, h)))
        base = Image.alpha_composite(base, cls._microtext((w, h)))
        base = cls._add_noise(base)
        return base


# ============ Z-ORDER РЕНДЕР ============

def _smart_needs_render(smart_layer, photo_bytes: Optional[bytes] = None) -> bool:
    inner = _load_embedded_psd(smart_layer)
    if inner is None:
        return False
    for l in _iter_layers(inner):
        if _is_editable(l):
            return True
        if _noed_kind(l) == 'mrz':
            return True
        if photo_bytes and _is_photo_layer(l):
            return True
        if l.kind == 'smartobject':
            if _smart_needs_render(l, photo_bytes):
                return True
    return False


def _render_psd_zorder(psd, merged: Dict[str, str], photo_bytes: Optional[bytes] = None,
                       category: str = '') -> Image.Image:
    canvas = Image.new("RGBA", psd.size, (0, 0, 0, 0))
    segment: List[Any] = []
    photo_layer = _find_photo_layer(psd) if photo_bytes else None

    def flush():
        nonlocal segment
        if segment:
            seg = _composite_segment(psd, segment)
            if seg is not None:
                canvas.alpha_composite(seg)
            segment = []

    for layer in _iter_document_order(psd):
        logger.info(
            f"zorder: '{layer.name}' kind={layer.kind} "
            f"ed={_is_editable(layer)} mrz={_noed_kind(layer) == 'mrz'} "
            f"photo={layer is photo_layer} vis={getattr(layer, 'visible', '?')}"
        )

        # FIX: смарт-объект с редактируемым содержимым — рекурсивный рендер + варп
        # + сохраняем opacity и blend mode самого смарта
        if layer.kind == 'smartobject' and _smart_needs_render(layer, photo_bytes):
            flush()
            inner_psd = _load_embedded_psd(layer)
            if inner_psd is not None:
                inner_img = _render_psd_zorder(
                    inner_psd, merged, photo_bytes, category
                )
                quad = _get_smart_quad(layer)
                warped = _warp_rgba_to_quad(inner_img, quad, canvas.size)
                if warped is not None:
                    wimg, pos = warped
                    op = _get_layer_opacity(layer)
                    blend = _get_layer_blend_mode(layer)
                    if op < 255:
                        wimg = _apply_opacity_to_rgba(wimg, op)
                    _composite_at(canvas, wimg, pos, blend)
                    logger.info(
                        f"✅ Smart '{layer.name}' отрендерен "
                        f"opacity={op} blend={blend}"
                    )
            continue

        if _is_editable(layer):
            flush()
            label = _label_of(layer)
            text = merged.get(label, "")
            if text:
                if _is_passport_field(label):
                    text = _format_passport_number(text)
                try:
                    _draw_layer_text(canvas, layer, text)
                except Exception as e:
                    logger.error(f"Ошибка отрисовки слоя '{layer.name}': {e}", exc_info=True)
            continue

        if _noed_kind(layer) == 'mrz':
            flush()
            mrz_text = _generate_mrz_text(merged, category=category, layer_name=layer.name)
            if mrz_text:
                try:
                    _draw_layer_text(canvas, layer, mrz_text)
                except Exception as e:
                    logger.error(f"Ошибка отрисовки MRZ '{layer.name}': {e}", exc_info=True)
            continue

        if photo_layer is not None and layer is photo_layer and photo_bytes:
            flush()
            _paste_photo_to_layer(canvas, photo_bytes, layer)
            continue

        segment.append(layer)

    flush()
    return canvas


class PSDTemplate:
    def __init__(self, path: str, category: str = ''):
        self.path = path
        self.category = category
        self.psd = PSDImage.open(path)

    @property
    def size(self) -> Tuple[int, int]:
        return self.psd.size

    def classify(self) -> Tuple[List[str], List[str]]:
        return _classify_fields(self.psd)

    def has_photo_layer(self) -> bool:
        return _find_photo_layer(self.psd) is not None

    def _render_smart_object_stock(self, so_layer, inner_psd, photo_bytes: Optional[bytes],
                                   apply_watermark: bool) -> Image.Image:
        saved = []
        for layer in _iter_layers(self.psd):
            if layer is so_layer or _is_photo_layer(layer):
                try:
                    saved.append((layer, layer.visible))
                    layer.visible = False
                except Exception:
                    pass
        try:
            base = self.psd.composite(force=True)
        finally:
            for layer, vis in saved:
                try:
                    layer.visible = vis
                except Exception:
                    pass
        if base is None:
            base = Image.new("RGBA", self.size, (0, 0, 0, 0))
        base = base.convert("RGBA")

        inner_saved = []
        inner_photo = _find_photo_layer(inner_psd)
        if photo_bytes is not None and inner_photo is not None:
            try:
                inner_saved.append((inner_photo, inner_photo.visible))
                inner_photo.visible = False
            except Exception:
                pass
        try:
            inner_base = inner_psd.composite(force=True)
        finally:
            for layer, vis in inner_saved:
                try:
                    layer.visible = vis
                except Exception:
                    pass

        if inner_base is None:
            inner_base = Image.new("RGBA", inner_psd.size, (0, 0, 0, 0))
        inner_base = inner_base.convert("RGBA")

        if photo_bytes is not None and inner_photo is not None:
            _paste_photo_to_layer(inner_base, photo_bytes, inner_photo)

        quad = _get_smart_quad(so_layer)
        warped = _warp_rgba_to_quad(inner_base, quad, base.size)
        if warped is not None:
            wimg, pos = warped
            base.alpha_composite(wimg, pos)

        if apply_watermark:
            base = WatermarkEngine.apply(base)
        return base.convert("RGB")

    def render_pil(self, data_map: Dict[str, str], auto_map: Optional[Dict[str, str]] = None,
                   apply_watermark: bool = False,
                   photo_bytes: Optional[bytes] = None,
                   fill_samples: Optional[bool] = None,
                   keep_alpha: bool = False) -> Image.Image:
        merged = dict(data_map)
        if auto_map:
            merged.update(auto_map)

        if fill_samples is None:
            fill_samples = apply_watermark

        if fill_samples:
            outer_photo = _find_photo_layer(self.psd)
            so_layer = _find_main_smart_object(self.psd)
            inner_psd = _load_embedded_psd(so_layer) if so_layer is not None else None
            inner_photo = _find_photo_layer(inner_psd) if inner_psd is not None else None

            if photo_bytes is not None and outer_photo is None and inner_photo is not None and so_layer is not None:
                img = self._render_smart_object_stock(so_layer, inner_psd, photo_bytes, apply_watermark)
                return img.convert("RGBA") if keep_alpha else img

            saved = []
            if photo_bytes is not None and outer_photo is not None:
                try:
                    saved.append((outer_photo, outer_photo.visible))
                    outer_photo.visible = False
                except Exception:
                    pass
            try:
                base = self.psd.composite(force=True)
            finally:
                for layer, vis in saved:
                    try:
                        layer.visible = vis
                    except Exception:
                        pass

            if base is None:
                base = Image.new("RGBA", self.size, (0, 0, 0, 0))
            base = base.convert("RGBA")

            if photo_bytes is not None and outer_photo is not None:
                _paste_photo_to_layer(base, photo_bytes, outer_photo)

            if apply_watermark:
                base = WatermarkEngine.apply(base)

            return base if keep_alpha else base.convert("RGB")

        base = _render_psd_zorder(self.psd, merged, photo_bytes, self.category)

        if apply_watermark:
            base = WatermarkEngine.apply(base)

        return base if keep_alpha else base.convert("RGB")

    def save(self) -> bytes:
        buf = BytesIO()
        self.psd.save(buf)
        return buf.getvalue()


# ==================== СТРУКТУРА ПАПОК ====================

_FACE_EXTS = ('.jpg', '.jpeg', '.png', '.webp')
_FACE_CACHE: Dict[str, bytes] = {}
_FACE_CUTOUT_CACHE: Dict[str, bytes] = {}
_FACE_BG_TOLERANCE = 45
_FACE_BG_WHITE_THRESHOLD = 235


def _border_is_white(arr, threshold: int = 235) -> bool:
    import numpy as np
    h, w = arr.shape[:2]
    step_x = max(1, w // 40)
    step_y = max(1, h // 40)
    samples = []
    for x in range(0, w, step_x):
        samples.append(arr[0, x, :3])
        samples.append(arr[min(h - 1, 2), x, :3])
    for y in range(0, h, step_y):
        samples.append(arr[y, 0, :3])
        samples.append(arr[y, w - 1, :3])
    if not samples:
        return False
    s = np.array(samples, dtype=np.int32)
    return float(s.mean()) >= threshold


def _remove_white_background(img: Image.Image, tolerance: int = 45) -> Optional[Image.Image]:
    try:
        import numpy as np
        from collections import deque
        arr = np.array(img.convert("RGBA"))
        h, w = arr.shape[:2]
        if h < 8 or w < 8:
            return None
        if arr.shape[2] == 4 and int(arr[:, :, 3].min()) < 250:
            return None
        if not _border_is_white(arr, _FACE_BG_WHITE_THRESHOLD):
            logger.info("  фон по краю не белый — пропускаю flood-fill")
            return None
        samples = []
        step_x = max(1, w // 40)
        step_y = max(1, h // 40)
        for x in range(0, w, step_x):
            samples.append(arr[0, x, :3])
            samples.append(arr[min(h - 1, 2), x, :3])
        for y in range(0, h, step_y):
            samples.append(arr[y, 0, :3])
            samples.append(arr[y, w - 1, :3])
        bg_color = np.median(np.array(samples, dtype=np.int32), axis=0)
        diff = np.abs(arr[:, :, :3].astype(np.int32) - bg_color)
        close_mask = np.all(diff <= tolerance, axis=2)
        visited = np.zeros((h, w), dtype=bool)
        queue = deque()
        for x in range(w):
            if close_mask[0, x] and not visited[0, x]:
                visited[0, x] = True
                queue.append((0, x))
        for y in range(h):
            for x in (0, w - 1):
                if close_mask[y, x] and not visited[y, x]:
                    visited[y, x] = True
                    queue.append((y, x))
        while queue:
            y, x = queue.popleft()
            for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                ny, nx = y + dy, x + dx
                if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and close_mask[ny, nx]:
                    visited[ny, nx] = True
                    queue.append((ny, nx))
        arr[visited, 3] = 0
        return Image.fromarray(arr, "RGBA")
    except Exception as e:
        logger.error(f"_remove_white_background: {e}", exc_info=True)
        return None


def _remove_background_rembg(image_bytes: bytes) -> Optional[bytes]:
    if not REMBG_AVAILABLE:
        return None
    try:
        img = Image.open(BytesIO(image_bytes)).convert("RGB")
        removed = rembg_remove(img)
        if removed is None:
            return None
        if removed.mode != "RGBA":
            removed = removed.convert("RGBA")
        buf = BytesIO()
        removed.save(buf, format="PNG")
        return buf.getvalue()
    except Exception as e:
        logger.warning(f"rembg face error: {e}")
        return None


def _process_face_bg(image_bytes: bytes) -> bytes:
    """FIX: оставлена как утилита на будущее, но по умолчанию НЕ вызывается
    (см. _FACE_BG_REMOVE_ENABLED = False)."""
    if not _FACE_BG_REMOVE_ENABLED:
        return image_bytes
    result = _remove_background_rembg(image_bytes)
    if result is not None:
        logger.info("  фон убран через rembg")
        return result
    try:
        img = Image.open(BytesIO(image_bytes))
        processed = _remove_white_background(img, tolerance=_FACE_BG_TOLERANCE)
        if processed is not None:
            buf = BytesIO()
            processed.save(buf, format="PNG")
            logger.info("  фон убран через flood-fill (белый)")
            return buf.getvalue()
    except Exception as e:
        logger.error(f"flood-fill bg removal: {e}", exc_info=True)
    logger.info("  фон не убран (не белый или уже прозрачный)")
    return image_bytes


def get_countries() -> List[Tuple[str, str]]:
    if not os.path.isdir(TEMPLATES_DIR):
        return []
    res = []
    for entry in sorted(os.listdir(TEMPLATES_DIR)):
        full = os.path.join(TEMPLATES_DIR, entry)
        if os.path.isdir(full) and entry.strip().lower() != 'faces':
            has_psd = any(f.lower().endswith('.psd') for _, _, fs in os.walk(full) for f in fs)
            if has_psd:
                res.append((entry, entry))
    return res


def _dir_has_psds(path: str) -> bool:
    if not os.path.isdir(path):
        return False
    for f in os.listdir(path):
        f_full = os.path.join(path, f)
        if os.path.isfile(f_full) and f.lower().endswith('.psd'):
            return True
    bg_dir = os.path.join(path, 'Backgrounds')
    if os.path.isdir(bg_dir):
        for f in os.listdir(bg_dir):
            if f.lower().endswith('.psd'):
                return True
    return False


def _dir_has_subcategories(path: str) -> bool:
    if not os.path.isdir(path):
        return False
    for entry in os.listdir(path):
        full = os.path.join(path, entry)
        if not os.path.isdir(full):
            continue
        if entry.lower() in ('faces', 'backgrounds'):
            continue
        if _dir_has_psds(full) or _dir_has_subcategories(full):
            return True
    return False


def get_category_children(rel_path: str) -> Tuple[List[Tuple[str, str]], List[Tuple[str, str]]]:
    base = os.path.join(TEMPLATES_DIR, rel_path) if rel_path else TEMPLATES_DIR
    if not os.path.isdir(base):
        return [], []
    subcategories: List[Tuple[str, str]] = []
    templates: List[Tuple[str, str]] = []
    for entry in sorted(os.listdir(base)):
        full = os.path.join(base, entry)
        if not os.path.isdir(full):
            continue
        if entry.lower() in ('faces', 'backgrounds'):
            continue
        rel = f"{rel_path}/{entry}" if rel_path else entry
        has_psds = _dir_has_psds(full)
        has_subs = _dir_has_subcategories(full)
        if has_subs:
            subcategories.append((entry, rel))
        if has_psds:
            templates.append((entry, rel))
    return subcategories, templates


def get_backgrounds(doc_rel: str) -> List[str]:
    base = os.path.join(TEMPLATES_DIR, doc_rel)
    bg_dir = os.path.join(base, 'Backgrounds')
    if os.path.isdir(bg_dir):
        psds = sorted(f for f in os.listdir(bg_dir) if f.lower().endswith('.psd'))
        if psds:
            return [os.path.join(bg_dir, f) for f in psds]
    if os.path.isdir(base):
        psds = sorted(f for f in os.listdir(base) if f.lower().endswith('.psd'))
        return [os.path.join(base, f) for f in psds]
    return []


def get_faces_base(country: str) -> Optional[str]:
    p = os.path.join(TEMPLATES_DIR, country, 'Faces')
    return p if os.path.isdir(p) else None


def get_genders(country: str) -> List[Tuple[str, str]]:
    base = get_faces_base(country)
    if not base:
        return []
    res = []
    for entry in sorted(os.listdir(base)):
        full = os.path.join(base, entry)
        if os.path.isdir(full):
            low = entry.lower()
            if low in ('male', 'm', 'муж', 'мужчины', 'мужской'):
                res.append((f"{Emoji.MALE} Мужчина", full))
            elif low in ('female', 'f', 'жен', 'женщины', 'женский'):
                res.append((f"{Emoji.FEMALE} Женщина", full))
            else:
                res.append((f"👤 {entry}", full))
    return res


def get_ages(gender_dir: str) -> List[Tuple[str, str]]:
    if not os.path.isdir(gender_dir):
        return []
    res = []
    for entry in sorted(os.listdir(gender_dir)):
        full = os.path.join(gender_dir, entry)
        if os.path.isdir(full):
            title = entry if 'лет' in entry.lower() else f"{entry} лет"
            res.append((title, full))
    return res


def get_face_entries(age_dir: str) -> List[str]:
    if not os.path.isdir(age_dir):
        return []
    files = []
    for entry in sorted(os.listdir(age_dir)):
        full = os.path.join(age_dir, entry)
        if os.path.isfile(full) and entry.lower().endswith(_FACE_EXTS):
            files.append(full)
        elif os.path.isdir(full):
            for sub in sorted(os.listdir(full)):
                sub_full = os.path.join(full, sub)
                if os.path.isfile(sub_full) and sub.lower().endswith(_FACE_EXTS):
                    files.append(sub_full)
                    break
    return files


def load_face_file(path: str, remove_bg: bool = True) -> Optional[bytes]:
    """FIX: по умолчанию лица идут "как есть" — фон не режем, кропа нет."""
    if not path or not os.path.isfile(path):
        return None
    if remove_bg and _FACE_BG_REMOVE_ENABLED:
        cached = _FACE_CUTOUT_CACHE.get(path)
        if cached is not None:
            return cached
    cached_raw = _FACE_CACHE.get(path)
    if cached_raw is None:
        try:
            with open(path, 'rb') as f:
                cached_raw = f.read()
            _FACE_CACHE[path] = cached_raw
        except Exception as e:
            logger.error(f"load_face_file {path}: {e}")
            return None
    if remove_bg and _FACE_BG_REMOVE_ENABLED:
        processed = _process_face_bg(cached_raw)
        _FACE_CUTOUT_CACHE[path] = processed
        if processed is not cached_raw:
            logger.info(f"🎭 Фон убран: {os.path.basename(path)}")
        else:
            logger.info(f"🎭 Фон не изменён: {os.path.basename(path)}")
        return processed
    return cached_raw


def make_faces_collage(face_paths: List[str], limit: int = 5) -> Optional[bytes]:
    if not face_paths:
        return None
    paths = face_paths[:limit]
    cell_w, cell_h = 220, 280
    collage = Image.new("RGB", (cell_w * len(paths), cell_h), (255, 255, 255))
    draw = ImageDraw.Draw(collage)
    font = FontManager._system_fallback(30)
    for i, p in enumerate(paths):
        try:
            im = Image.open(p).convert("RGB")
            im = ImageOps.fit(im, (cell_w, cell_h - 34), method=Image.LANCZOS, centering=(0.5, 0.3))
            collage.paste(im, (i * cell_w, 34))
        except Exception:
            pass
        label = f"№{i + 1}"
        for dx, dy in ((-2, -2), (2, -2), (-2, 2), (2, 2), (0, 0)):
            draw.text((i * cell_w + 12 + dx, 2 + dy), label, font=font,
                      fill=(0, 0, 0) if (dx, dy) != (0, 0) else (255, 255, 255))
    buf = BytesIO()
    collage.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def render_preview_bytes(psd_path: str, category: str, photo_bytes: Optional[bytes] = None) -> Optional[bytes]:
    try:
        tpl = PSDTemplate(psd_path, category=category)
        img = tpl.render_pil({}, auto_map=None, apply_watermark=True, photo_bytes=photo_bytes)
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=PREVIEW_QUALITY)
        return buf.getvalue()
    except Exception as e:
        logger.error(f"render_preview_bytes error: {e}", exc_info=True)
        return None


def render_document(psd_path: str, category: str, data_map: Dict[str, str],
                    auto_map: Optional[Dict[str, str]] = None,
                    apply_watermark: bool = False,
                    output_format: str = "JPEG",
                    photo_bytes: Optional[bytes] = None) -> Optional[BytesIO]:
    try:
        tpl = PSDTemplate(psd_path, category=category)
        img = tpl.render_pil(data_map, auto_map=auto_map,
                             apply_watermark=apply_watermark,
                             photo_bytes=photo_bytes)
        buf = BytesIO()
        if output_format == "PNG":
            img.save(buf, format="PNG", compress_level=PNG_COMPRESS_LEVEL)
        else:
            if apply_watermark:
                img.save(buf, format="JPEG", quality=PREVIEW_QUALITY)
            else:
                img.save(buf, format="JPEG", quality=FINAL_JPEG_QUALITY, subsampling=0)
        buf.seek(0)
        return buf
    except Exception as e:
        logger.error(f"Render error: {e}", exc_info=True)
        return None


async def _send_final_document(chat_id: int, image_bytes: bytes, caption: str) -> None:
    ext = FINAL_FILENAME_EXT.get(FINAL_FORMAT.upper(), "png")
    fname = f"document_{uuid.uuid4().hex[:8]}.{ext}"
    await bot.send_document(
        chat_id=chat_id,
        document=BufferedInputFile(image_bytes, filename=fname),
        caption=caption,
        disable_content_type_detection=True,
    )


async def check_subscription(user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(chat_id=REQUIRED_CHANNEL, user_id=user_id)
        return member.status in ('member', 'administrator', 'creator')
    except Exception as e:
        logger.error(f"Ошибка проверки подписки {user_id}: {e}")
        # FIX: было True — падение API пускало без подписки. Теперь False.
        return False


# ==================== КЛАВИАТУРЫ ====================

class Keyboards:
    @staticmethod
    def subscription(channel_link: str) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=UIText.SUBSCRIPTION_BUTTON, url=channel_link)],
            [InlineKeyboardButton(text=UIText.SUBSCRIPTION_CHECK, callback_data="check_subscription")],
        ])

    @staticmethod
    def countries(countries: List[Tuple[str, str]]) -> InlineKeyboardMarkup:
        rows, row = [], []
        for name, rel in countries:
            flag = _flag_for(name)
            sid = _path_sid(rel)
            row.append(InlineKeyboardButton(text=f"{flag} {name}", callback_data=f"c_{sid}"))
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        return InlineKeyboardMarkup(inline_keyboard=rows)

    @staticmethod
    def category_children(subcategories: List[Tuple[str, str]],
                          templates: List[Tuple[str, str]],
                          parent_rel: str) -> InlineKeyboardMarkup:
        rows = []
        for name, rel in subcategories:
            sid = _path_sid(rel)
            rows.append([InlineKeyboardButton(
                text=f"{Emoji.FOLDER} {name}", callback_data=f"cat_{sid}")])
        for name, rel in templates:
            sid = _path_sid(rel)
            rows.append([InlineKeyboardButton(
                text=f"{Emoji.DOCUMENT} {name}", callback_data=f"d_{sid}")])
        if parent_rel:
            sid_p = _path_sid(parent_rel)
            rows.append([InlineKeyboardButton(
                text=f"{Emoji.BACK} Назад", callback_data=f"cat_{sid_p}")])
        else:
            rows.append([InlineKeyboardButton(
                text=f"{Emoji.HOME} В начало", callback_data="go_home")])
        return InlineKeyboardMarkup(inline_keyboard=rows)

    @staticmethod
    def genders(genders: List[Tuple[str, str]], back_path: str) -> InlineKeyboardMarkup:
        rows, row = [], []
        for title, path in genders:
            sid = _path_sid(path)
            row.append(InlineKeyboardButton(text=title, callback_data=f"g_{sid}"))
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        sid_c = _path_sid(back_path)
        rows.append([InlineKeyboardButton(text=f"{Emoji.BACK} Назад", callback_data=f"d_back_{sid_c}")])
        return InlineKeyboardMarkup(inline_keyboard=rows)

    @staticmethod
    def ages(ages: List[Tuple[str, str]], country_rel: str) -> InlineKeyboardMarkup:
        rows = []
        for title, path in ages:
            sid = _path_sid(path)
            rows.append([InlineKeyboardButton(text=title, callback_data=f"a_{sid}")])
        sid_c = _path_sid(country_rel)
        rows.append([InlineKeyboardButton(text=f"{Emoji.BACK} Назад", callback_data=f"g_back_{sid_c}")])
        return InlineKeyboardMarkup(inline_keyboard=rows)

    @staticmethod
    def faces(count: int, selected: int, country_rel: str) -> InlineKeyboardMarkup:
        rows, row = [], []
        for i in range(count):
            label = f"{Emoji.CHECK} {i + 1}" if i == selected else str(i + 1)
            row.append(InlineKeyboardButton(text=label, callback_data=f"f_{i}"))
            if len(row) == 5:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        rows.append([InlineKeyboardButton(text=f"{Emoji.ARROW_RIGHT} Продолжить", callback_data="f_ok")])
        sid_c = _path_sid(country_rel)
        rows.append([InlineKeyboardButton(text=f"{Emoji.BACK} Назад", callback_data=f"a_back_{sid_c}")])
        return InlineKeyboardMarkup(inline_keyboard=rows)

    @staticmethod
    def bg_controls(bg_count: int, back_path: str, show_all: bool = False) -> InlineKeyboardMarkup:
        rows = []
        if show_all and bg_count > 0:
            row = []
            for i in range(bg_count):
                row.append(InlineKeyboardButton(text=str(i + 1), callback_data=f"bg_{i}"))
                if len(row) == 5:
                    rows.append(row)
                    row = []
            if row:
                rows.append(row)
        rows.append([InlineKeyboardButton(text=f"{Emoji.DICE} Случайный", callback_data="bg_rand")])
        rows.append([InlineKeyboardButton(text=f"{Emoji.EYES} Посмотреть все", callback_data="bg_all")])
        rows.append([InlineKeyboardButton(text=f"{Emoji.CHECK} Продолжить", callback_data="bg_ok")])
        sid_c = _path_sid(back_path)
        rows.append([InlineKeyboardButton(text=f"{Emoji.BACK} Назад", callback_data=f"bg_back_{sid_c}")])
        return InlineKeyboardMarkup(inline_keyboard=rows)

    @staticmethod
    def payment(pay_url: str, payment_id: str) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=UIText.PAYMENT_BUTTON_PAY, url=pay_url)],
            [InlineKeyboardButton(text=UIText.PAYMENT_BUTTON_CHECK,
                                  callback_data=f"check_payment_{payment_id}")],
        ])

    @staticmethod
    def cancel_broadcast() -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=UIText.ADMIN_BROADCAST_CANCEL, callback_data="cancel_post")],
        ])


# ==================== UI-ХЕЛПЕРЫ ====================

async def _edit_or_send_banner(cb_or_msg, caption: str, kb: Optional[InlineKeyboardMarkup]):
    if isinstance(cb_or_msg, types.CallbackQuery):
        msg = cb_or_msg.message
        if getattr(msg, 'photo', None):
            try:
                await msg.edit_caption(caption=caption, reply_markup=kb)
                return
            except TelegramBadRequest:
                pass
        try:
            await msg.delete()
        except TelegramBadRequest:
            pass
        if os.path.exists(LABEL_PATH):
            await msg.answer_photo(photo=FSInputFile(LABEL_PATH), caption=caption, reply_markup=kb)
        else:
            await msg.answer(caption, reply_markup=kb)
    else:
        if os.path.exists(LABEL_PATH):
            await cb_or_msg.answer_photo(photo=FSInputFile(LABEL_PATH), caption=caption, reply_markup=kb)
        else:
            await cb_or_msg.answer(caption, reply_markup=kb)


async def _show_photo(cb: types.CallbackQuery, img_bytes: bytes, caption: str, kb: InlineKeyboardMarkup):
    media = BufferedInputFile(img_bytes, filename="preview.jpg")
    if getattr(cb.message, 'photo', None):
        try:
            await cb.message.edit_media(
                media=InputMediaPhoto(media=media, caption=caption),
                reply_markup=kb,
            )
            return
        except TelegramBadRequest:
            pass
    try:
        await cb.message.delete()
    except TelegramBadRequest:
        pass
    await cb.message.answer_photo(photo=media, caption=caption, reply_markup=kb)


async def _indicate_loading(cb: types.CallbackQuery, text: str):
    try:
        if getattr(cb.message, 'photo', None):
            await cb.message.edit_caption(caption=text)
        else:
            await cb.message.edit_text(text)
    except TelegramBadRequest:
        pass


async def _show_countries(cb_or_msg, user_id: Optional[int] = None):
    countries = get_countries()
    if not countries:
        await _edit_or_send_banner(cb_or_msg, UIText.ERROR_NO_TEMPLATES, None)
        return
    price_line = ""
    if user_id is not None:
        if user_id in ADMIN_IDS:
            price_line = f"\n\n{UIText.MAIN_MENU_ADMIN_PRICE}"
        else:
            price_line = f"\n\n{UIText.MAIN_MENU_USER_PRICE.format(price=PRICE_PER_PHOTO)}"
    text = f"{UIText.MAIN_MENU_TITLE}{price_line}\n\n{UIText.MAIN_MENU_CHOOSE}"
    await _edit_or_send_banner(cb_or_msg, text, Keyboards.countries(countries))


def _parent_of(category: str) -> Optional[str]:
    if not category:
        return None
    if '/' not in category:
        return ''
    return category.rsplit('/', 1)[0]


def _read_demo_file(category: str) -> List[str]:
    base = os.path.join(TEMPLATES_DIR, category) if category else TEMPLATES_DIR
    path = os.path.join(base, "demo.txt")
    if not os.path.exists(path):
        return []
    try:
        with open(path, 'r', encoding='utf-8-sig') as f:
            return [line.rstrip('\r\n').strip() for line in f.readlines() if line.strip()]
    except Exception as e:
        logger.warning(f"Не удалось прочитать demo.txt ({path}): {e}")
        return []


def format_input_guide(user_labels: List[str], sample_map: Dict[str, str]) -> str:
    lines = [f"{Emoji.DOCUMENT} <b>Введи {len(user_labels)} строк данных:</b>\n"]
    for i, label in enumerate(user_labels):
        sample = (sample_map.get(label, "") or "").strip()
        if sample:
            lines.append(f"<b>{i + 1}.</b> {label} <i>(пример: {sample})</i>")
        else:
            lines.append(f"<b>{i + 1}.</b> {label}")

    if sample_map:
        example_lines = [sample_map.get(l, "") for l in user_labels if sample_map.get(l, "").strip()]
        if example_lines:
            lines.append(f"\n{Emoji.SPARKLES} <b>Пример заполнения:</b>\n")
            example = "\n".join(example_lines)
            lines.append(f"<blockquote>{example}</blockquote>")
        if any(not sample_map.get(l, "").strip() for l in user_labels):
            lines.append(f"<i>{Emoji.INFO} Для некоторых полей пример не указан — впиши значения сам</i>")

    lines.append(f"\n{Emoji.INFO} <i>Отправь все строки одним сообщением</i>")
    return "\n".join(lines)


def _order_summary_caption(order_info: Dict[str, Any], price: float) -> str:
    country = order_info.get("country") or "-"
    doc = (order_info.get("doc") or "-").split("/")[-1]
    gender = order_info.get("gender_name") or "-"
    age = order_info.get("age_name") or "-"
    face_n = (order_info.get("face_index") or 0) + 1
    bg_n = (order_info.get("bg_index") or 0) + 1
    ts = order_info.get("completed_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    price_str = "Бесплатно (админ)" if price <= 0 else f"{price:.2f} USDT"
    return (
        f"{Emoji.SUCCESS} <b>Заказ выполнен!</b>\n\n"
        f"{Emoji.MONEY} <b>Цена:</b> {price_str}\n"
        f"{_flag_for(country)} <b>Страна:</b> {country}\n"
        f"{Emoji.DOCUMENT} <b>Документ:</b> {doc}\n"
        f"{Emoji.WAVE} <b>Пол:</b> {gender}\n"
        f"{Emoji.CAKE} <b>Возраст:</b> {age}\n"
        f"{Emoji.NUM} <b>Лицо:</b> №{face_n}\n"
        f"{Emoji.IMAGE} <b>Фон:</b> №{bg_n}\n"
        f"{Emoji.TIME} <b>Время покупки:</b> {ts}"
    )


# ==================== ХЕНДЛЕРЫ ====================

@dp.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    user = message.from_user
    db.add_user(user.id, user.username, user.first_name, user.last_name)

    if user.id not in ADMIN_IDS:
        if not await check_subscription(user.id):
            text = f"{UIText.SUBSCRIPTION_TITLE}\n\n{UIText.SUBSCRIPTION_TEXT}"
            await message.answer(text, reply_markup=Keyboards.subscription(REQUIRED_CHANNEL_LINK))
            return

    await _show_countries(message, user_id=user.id)
    await state.set_state(Form.choosing_country)


@dp.callback_query(F.data == "check_subscription")
async def cb_check_subscription(cb: types.CallbackQuery, state: FSMContext):
    user_id = cb.from_user.id
    if not await check_subscription(user_id):
        await cb.answer(UIText.SUBSCRIPTION_FAILED, show_alert=True)
        return
    await cb.answer(UIText.SUBSCRIPTION_SUCCESS)
    await _show_countries(cb, user_id=user_id)
    await state.set_state(Form.choosing_country)


@dp.callback_query(F.data == "go_home")
async def cb_go_home(cb: types.CallbackQuery, state: FSMContext):
    await cb.answer()
    await _show_countries(cb, user_id=cb.from_user.id)
    await state.set_state(Form.choosing_country)


@dp.callback_query(F.data.startswith("c_"))
async def cb_country(cb: types.CallbackQuery, state: FSMContext):
    await cb.answer()
    sid = cb.data[2:]
    country = _sid_path(sid)
    if not country:
        await cb.message.answer("Категория не найдена. /start")
        return
    await state.update_data(country=country)
    subs, temps = get_category_children(country)
    if not subs and not temps:
        await cb.message.answer("В этой категории нет разделов")
        return
    caption = f"{_flag_for(country)} {country}\n\n{UIText.DOC_CHOOSE}"
    await _edit_or_send_banner(cb, caption, Keyboards.category_children(subs, temps, ""))
    await state.set_state(Form.choosing_doc)


@dp.callback_query(F.data.startswith("cat_"))
async def cb_category(cb: types.CallbackQuery, state: FSMContext):
    await cb.answer()
    rel = _sid_path(cb.data[len("cat_"):])
    if rel is None:
        await cb.message.answer("Категория не найдена. /start")
        return
    data = await state.get_data()
    country = data.get("country") or rel.split('/')[0]
    await state.update_data(country=country)
    subs, temps = get_category_children(rel)
    if not subs and not temps:
        await cb.message.answer("Пустая категория")
        return
    parent = _parent_of(rel) if rel.count('/') >= 1 else ""
    caption = f"{_flag_for(country)} {rel}\n\n{UIText.DOC_CHOOSE}"
    await _edit_or_send_banner(cb, caption, Keyboards.category_children(subs, temps, parent or ""))
    await state.set_state(Form.choosing_doc)


@dp.callback_query(F.data.startswith("d_back_"))
async def cb_doc_back(cb: types.CallbackQuery, state: FSMContext):
    await cb.answer()
    back_path = _sid_path(cb.data[len("d_back_"):])
    if back_path is None or back_path == "":
        await _show_countries(cb, user_id=cb.from_user.id)
        await state.set_state(Form.choosing_country)
        return
    subs, temps = get_category_children(back_path)
    if not subs and not temps:
        await _show_countries(cb, user_id=cb.from_user.id)
        await state.set_state(Form.choosing_country)
        return
    parent_of_back = _parent_of(back_path) if back_path.count('/') >= 1 else ""
    data = await state.get_data()
    country = data.get("country") or back_path.split('/')[0]
    caption = f"{_flag_for(country)} {back_path}\n\n{UIText.DOC_CHOOSE}"
    await _edit_or_send_banner(cb, caption,
                               Keyboards.category_children(subs, temps, parent_of_back or ""))
    await state.set_state(Form.choosing_doc)


@dp.callback_query(F.data.startswith("d_"))
async def cb_doc(cb: types.CallbackQuery, state: FSMContext):
    await cb.answer()
    doc_rel = _sid_path(cb.data[2:])
    if not doc_rel:
        await cb.message.answer("Раздел не найден. /start")
        return
    data = await state.get_data()
    country = data.get("country") or doc_rel.split('/')[0]
    doc_parent = _parent_of(doc_rel) or country
    await state.update_data(doc=doc_rel, country=country, doc_parent=doc_parent,
                            face_index=0, bg_index=0,
                            gender_name=None, age_name=None, faces=[])

    genders = get_genders(country)
    if not genders:
        bgs = get_backgrounds(doc_rel)
        if not bgs:
            await cb.message.answer("Нет фонов (PSD) в этом разделе")
            return
        await state.update_data(bg_index=0)
        await _indicate_loading(cb, UIText.RENDERING)
        img = await asyncio.to_thread(render_preview_bytes, bgs[0], doc_rel, None)
        if not img:
            await cb.message.answer("Ошибка рендера")
            return
        cap = UIText.BG_CHOOSE.format(idx=1)
        await _show_photo(cb, img, cap, Keyboards.bg_controls(len(bgs), doc_parent))
        await state.set_state(Form.choosing_bg)
        return

    await _edit_or_send_banner(cb, UIText.GENDER_CHOOSE, Keyboards.genders(genders, doc_parent))
    await state.set_state(Form.choosing_gender)


@dp.callback_query(F.data.startswith("g_back_"))
async def cb_gender_back(cb: types.CallbackQuery, state: FSMContext):
    await cb.answer()
    country = _sid_path(cb.data[len("g_back_"):])
    if not country:
        await cb.message.answer("Сессия истекла, /start")
        return
    data = await state.get_data()
    doc_parent = data.get("doc_parent", country)
    genders = get_genders(country)
    await _edit_or_send_banner(cb, UIText.GENDER_CHOOSE, Keyboards.genders(genders, doc_parent))
    await state.set_state(Form.choosing_gender)


@dp.callback_query(F.data.startswith("g_"))
async def cb_gender(cb: types.CallbackQuery, state: FSMContext):
    await cb.answer()
    gender_dir = _sid_path(cb.data[2:])
    if not gender_dir or not os.path.isdir(gender_dir):
        await cb.message.answer("Папка не найдена")
        return
    await state.update_data(gender_dir=gender_dir, gender_name=os.path.basename(gender_dir))
    ages = get_ages(gender_dir)
    if not ages:
        await cb.message.answer("Нет возрастных папок")
        return
    data = await state.get_data()
    country = data.get("country", "")
    await _edit_or_send_banner(cb, UIText.AGE_CHOOSE, Keyboards.ages(ages, country))
    await state.set_state(Form.choosing_age)


@dp.callback_query(F.data.startswith("a_back_"))
async def cb_age_back(cb: types.CallbackQuery, state: FSMContext):
    await cb.answer()
    country = _sid_path(cb.data[len("a_back_"):])
    if not country:
        await cb.message.answer("Сессия истекла, /start")
        return
    data = await state.get_data()
    doc_parent = data.get("doc_parent", country)
    genders = get_genders(country)
    await _edit_or_send_banner(cb, UIText.GENDER_CHOOSE, Keyboards.genders(genders, doc_parent))
    await state.set_state(Form.choosing_gender)


@dp.callback_query(F.data.startswith("a_"))
async def cb_age(cb: types.CallbackQuery, state: FSMContext):
    await cb.answer()
    age_dir = _sid_path(cb.data[2:])
    if not age_dir or not os.path.isdir(age_dir):
        await cb.message.answer("Папка не найдена")
        return
    faces = get_face_entries(age_dir)
    if not faces:
        await cb.message.answer("В этой возрастной категории нет лиц")
        return
    await state.update_data(age_dir=age_dir, age_name=os.path.basename(age_dir),
                            faces=faces, face_index=0)
    await _indicate_loading(cb, UIText.RENDERING)
    collage = await asyncio.to_thread(make_faces_collage, faces, 5)
    if not collage:
        await cb.message.answer("Ошибка коллажа")
        return
    data = await state.get_data()
    country = data.get("country", "")
    kb = Keyboards.faces(min(len(faces), 5), 0, country)
    await _show_photo(cb, collage, UIText.FACE_CHOOSE, kb)
    await state.set_state(Form.choosing_face)


@dp.callback_query(F.data.startswith("f_"))
async def cb_face(cb: types.CallbackQuery, state: FSMContext):
    action = cb.data[2:]
    if action == "ok":
        await cb.answer()
        data = await state.get_data()
        doc_rel = data.get("doc", "")
        country = data.get("country", "")
        doc_parent = data.get("doc_parent", country)
        face_index = data.get("face_index", 0)
        bgs = get_backgrounds(doc_rel)
        if not bgs:
            await cb.message.answer("Нет PSD-фонов в разделе")
            return
        await state.update_data(bg_index=0)
        await _indicate_loading(cb, UIText.RENDERING)

        face_bytes = None
        faces = data.get("faces") or []
        if 0 <= face_index < len(faces):
            face_bytes = load_face_file(faces[face_index])
        img = await asyncio.to_thread(render_preview_bytes, bgs[0], doc_rel, face_bytes)
        if not img:
            await cb.message.answer("Ошибка рендера")
            return
        cap = UIText.BG_CHOOSE.format(idx=1)
        await _show_photo(cb, img, cap, Keyboards.bg_controls(len(bgs), doc_parent))
        await state.set_state(Form.choosing_bg)
        return

    try:
        idx = int(action)
    except ValueError:
        await cb.answer()
        return
    await cb.answer(f"Лицо {idx + 1}")
    data = await state.get_data()
    faces = data.get("faces") or []
    if not faces:
        return
    idx = max(0, min(idx, len(faces) - 1))
    await state.update_data(face_index=idx)
    country = data.get("country", "")
    kb = Keyboards.faces(min(len(faces), 5), idx, country)
    try:
        await cb.message.edit_reply_markup(reply_markup=kb)
    except TelegramBadRequest:
        pass


@dp.callback_query(F.data.startswith("bg_"))
async def cb_bg(cb: types.CallbackQuery, state: FSMContext):
    action = cb.data[3:]
    data = await state.get_data()
    doc_rel = data.get("doc", "")
    country = data.get("country", "")
    doc_parent = data.get("doc_parent", country)
    face_index = data.get("face_index", 0)
    faces = data.get("faces") or []
    bgs = get_backgrounds(doc_rel)
    if not bgs:
        await cb.answer("Нет фонов", show_alert=True)
        return

    if action.startswith("back_"):
        await cb.answer()
        gender_dir = data.get("gender_dir")
        if gender_dir and faces:
            collage = await asyncio.to_thread(make_faces_collage, faces, 5)
            if collage:
                kb = Keyboards.faces(min(len(faces), 5), face_index, country)
                await _show_photo(cb, collage, UIText.FACE_CHOOSE, kb)
                await state.set_state(Form.choosing_face)
                return
        genders = get_genders(country)
        await _edit_or_send_banner(cb, UIText.GENDER_CHOOSE, Keyboards.genders(genders, doc_parent))
        await state.set_state(Form.choosing_gender)
        return

    if action == "all":
        await cb.answer()
        kb = Keyboards.bg_controls(len(bgs), doc_parent, show_all=True)
        try:
            await cb.message.edit_reply_markup(reply_markup=kb)
        except TelegramBadRequest:
            pass
        return

    if action == "ok":
        await cb.answer()
        await state.set_state(Form.inputting_data)
        bg_index = data.get("bg_index", 0)
        psd_path = bgs[bg_index] if 0 <= bg_index < len(bgs) else bgs[0]
        await _start_data_input(cb.message, state, psd_path, doc_rel)
        return

    if action == "rand":
        bg_index = random.randrange(len(bgs))
        await cb.answer(f"Фон №{bg_index + 1}")
    else:
        try:
            bg_index = int(action)
        except ValueError:
            await cb.answer()
            return
        bg_index = max(0, min(bg_index, len(bgs) - 1))
        await cb.answer(f"Фон №{bg_index + 1}")

    await state.update_data(bg_index=bg_index)
    await _indicate_loading(cb, UIText.RENDERING)
    face_bytes = load_face_file(faces[face_index]) if (0 <= face_index < len(faces)) else None
    img = await asyncio.to_thread(render_preview_bytes, bgs[bg_index], doc_rel, face_bytes)
    if not img:
        await cb.message.answer("Ошибка рендера")
        return
    cap = UIText.BG_CHOOSE.format(idx=bg_index + 1)
    show_all = action != "rand" and getattr(cb.message, 'reply_markup', None) and len(cb.message.reply_markup.inline_keyboard) > 4
    await _show_photo(cb, img, cap, Keyboards.bg_controls(len(bgs), doc_parent, show_all=bool(show_all)))


async def _start_data_input(msg: types.Message, state: FSMContext, psd_path: str, doc_rel: str):
    try:
        psd = PSDImage.open(psd_path)
        user_labels, auto_labels = _classify_fields(psd)
    except Exception as e:
        logger.error(f"classify {psd_path}: {e}")
        await msg.answer("Ошибка открытия PSD")
        return
    if not user_labels:
        await msg.answer("В шаблоне нет редактируемых полей (ED...).")
        return

    sample_map = {}
    demo = _read_demo_file(doc_rel)
    if demo:
        for i, label in enumerate(user_labels):
            if i < len(demo):
                sample_map[label] = demo[i]

    await state.update_data(psd_path=psd_path, user_labels=user_labels,
                            auto_labels=auto_labels, sample_map=sample_map)
    guide = format_input_guide(user_labels, sample_map)
    await msg.answer(guide)


@dp.message(Form.inputting_data, F.text)
async def msg_input_data(message: types.Message, state: FSMContext):
    data = await state.get_data()
    user_labels = data.get("user_labels", [])
    auto_labels = data.get("auto_labels", [])
    psd_path = data.get("psd_path", "")
    doc_rel = data.get("doc", "")
    country = data.get("country", "")
    face_index = data.get("face_index", 0)
    bg_index = data.get("bg_index", 0)
    faces = data.get("faces") or []

    if not user_labels or not psd_path:
        await message.answer(UIText.ERROR_SESSION)
        await state.clear()
        return

    lines = [l.strip() for l in message.text.splitlines() if l.strip()]
    if len(lines) != len(user_labels):
        await message.answer(
            f"{Emoji.WARNING} Нужно ровно {len(user_labels)} строк, получил {len(lines)}.\n"
            f"Проверь и отправь ещё раз."
        )
        return

    data_map = dict(zip(user_labels, lines))
    auto_map = {}
    if auto_labels:
        scode = '\n'.join(_generate_scode_lines(data_map))
        for lbl in auto_labels:
            auto_map[lbl] = scode

    _remember_fields(message.from_user.id, data_map)

    face_bytes = load_face_file(faces[face_index]) if (0 <= face_index < len(faces)) else None
    order_info = {
        "country": country,
        "doc": doc_rel,
        "gender_name": data.get("gender_name"),
        "age_name": data.get("age_name"),
        "face_index": face_index,
        "bg_index": bg_index,
        "completed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    if message.from_user.id in ADMIN_IDS:
        await message.answer(UIText.RENDERING_DOC)
        result = await asyncio.to_thread(
            render_document, psd_path, doc_rel, data_map, auto_map, False, FINAL_FORMAT, face_bytes
        )
        if result is None:
            await message.answer(UIText.ERROR_GENERIC)
            return
        await _send_final_document(
            message.chat.id,
            result.getvalue(),
            _order_summary_caption(order_info, 0.0),
        )
        await state.clear()
        return

    if crypto is None:
        await message.answer(UIText.ERROR_PAYMENT_UNAVAILABLE)
        return

    try:
        inv = await crypto.create_invoice(amount=PRICE_PER_PHOTO,
                                          currency_type="crypto",
                                          asset="USDT")
    except Exception as e:
        logger.error(f"CryptoPay create_invoice: {e}")
        await message.answer(UIText.PAYMENT_ERROR)
        return

    payment_id = uuid.uuid4().hex[:16]
    pay_url = getattr(inv, 'bot_invoice_url', None) or getattr(inv, 'pay_url', None)
    if not pay_url:
        await message.answer(UIText.PAYMENT_ERROR)
        return

    payload = {
        "data_map": data_map,
        "auto_map": auto_map,
        "psd_path": psd_path,
        "doc": doc_rel,
        "country": country,
        "gender_name": data.get("gender_name"),
        "age_name": data.get("age_name"),
        "face_index": face_index,
        "bg_index": bg_index,
        "face_path": faces[face_index] if 0 <= face_index < len(faces) else None,
        "price": PRICE_PER_PHOTO,
    }
    db.create_payment(
        payment_id=payment_id,
        user_id=message.from_user.id,
        invoice_id=str(getattr(inv, 'invoice_id', '')),
        category=country,
        template=os.path.basename(psd_path),
        user_data=json.dumps(payload, ensure_ascii=False),
        labels=json.dumps(user_labels, ensure_ascii=False),
    )

    text = (f"{UIText.PAYMENT_TITLE}\n\n"
            f"{UIText.PAYMENT_AMOUNT.format(amount=PRICE_PER_PHOTO)}\n"
            f"{UIText.PAYMENT_ID.format(id=payment_id)}\n\n"
            f"{UIText.PAYMENT_STEPS}")
    await message.answer(text, reply_markup=Keyboards.payment(pay_url, payment_id))
    await state.set_state(Form.waiting_payment)


@dp.callback_query(F.data.startswith("check_payment_"))
async def cb_check_payment(cb: types.CallbackQuery, state: FSMContext):
    payment_id = cb.data[len("check_payment_"):]
    payment = db.get_payment(payment_id)
    if not payment:
        await cb.answer("Платёж не найден", show_alert=True)
        return
    if payment['status'] == 'completed':
        await cb.answer("Этот платёж уже завершён")
        return
    if crypto is None:
        await cb.answer(UIText.ERROR_PAYMENT_UNAVAILABLE, show_alert=True)
        return

    paid = False
    try:
        inv_id = payment.get('invoice_id')
        if inv_id:
            invs = await crypto.get_invoices(invoice_id=int(inv_id))
            inv = invs[0] if isinstance(invs, list) and invs else invs
            status = getattr(inv, 'status', None) if inv else None
            paid = (status == 'paid')
    except Exception as e:
        logger.error(f"get_invoices: {e}")

    if not paid:
        await cb.answer(UIText.PAYMENT_PENDING, show_alert=True)
        return

    await cb.answer(f"{Emoji.TIME} Обрабатываю...")
    db.update_payment_status(payment_id, 'completed')
    await _indicate_loading(cb, UIText.RENDERING_DOC)

    try:
        payload = json.loads(payment.get('user_data') or '{}')
    except Exception:
        payload = {}
    data_map = payload.get('data_map') or {}
    auto_map = payload.get('auto_map') or {}
    psd_path = payload.get('psd_path') or ''
    doc_rel = payload.get('doc') or payment.get('category') or ''
    face_path = payload.get('face_path')
    face_bytes = load_face_file(face_path) if face_path else None
    order_info = {
        "country": payload.get("country") or payment.get("category"),
        "doc": doc_rel,
        "gender_name": payload.get("gender_name"),
        "age_name": payload.get("age_name"),
        "face_index": payload.get("face_index", 0),
        "bg_index": payload.get("bg_index", 0),
        "completed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    price = float(payload.get("price") or PRICE_PER_PHOTO)

    result = await asyncio.to_thread(
        render_document, psd_path, doc_rel, data_map, auto_map, False, FINAL_FORMAT, face_bytes
    )
    if result is None:
        await cb.message.answer(UIText.ERROR_GENERIC)
        return

    await _send_final_document(
        cb.message.chat.id,
        result.getvalue(),
        _order_summary_caption(order_info, price),
    )
    await state.clear()


# ==================== АДМИНКА ====================

@dp.message(Command("stats"))
async def cmd_stats(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer(UIText.ADMIN_NO_RIGHTS)
        return
    s = db.get_stats()
    await message.answer(
        f"{UIText.STATS_TITLE}\n\n"
        f"{Emoji.USERS} Пользователей: {s['total_users']}\n"
        f"{Emoji.CARD} Платежей: {s['total_payments']}\n"
        f"{Emoji.CHECK} Оплачено: {s['completed_payments']}"
    )


@dp.message(Command("broadcast"))
async def cmd_broadcast(message: types.Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer(UIText.ADMIN_NO_RIGHTS)
        return
    await state.set_state(Form.waiting_post_message)
    await message.answer(
        f"{UIText.ADMIN_BROADCAST_TITLE}\n\n{UIText.ADMIN_BROADCAST_HINT}",
        reply_markup=Keyboards.cancel_broadcast(),
    )


@dp.callback_query(F.data == "cancel_post", Form.waiting_post_message)
async def cb_cancel_post(cb: types.CallbackQuery, state: FSMContext):
    await cb.answer()
    await state.clear()
    try:
        await cb.message.edit_text(UIText.ADMIN_BROADCAST_CANCELLED)
    except TelegramBadRequest:
        await cb.message.answer(UIText.ADMIN_BROADCAST_CANCELLED)


@dp.message(Form.waiting_post_message)
async def msg_broadcast(message: types.Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        await state.clear()
        return
    user_ids = db.get_all_user_ids()
    await state.clear()
    if not user_ids:
        await message.answer(UIText.ADMIN_NO_USERS)
        return

    await message.answer(UIText.ADMIN_BROADCAST_STARTED.format(count=len(user_ids)))
    success = failed = 0
    total = len(user_ids)
    for i, uid in enumerate(user_ids, 1):
        try:
            await message.copy_to(uid)
            success += 1
        except Exception:
            failed += 1
        await asyncio.sleep(BROADCAST_DELAY)
        if i % BROADCAST_UPDATE_INTERVAL == 0:
            try:
                await message.answer(UIText.ADMIN_BROADCAST_PROGRESS.format(
                    success=success, failed=failed, left=total - i))
            except Exception:
                pass

    await message.answer(UIText.ADMIN_BROADCAST_DONE.format(
        success=success, failed=failed, total=total))


async def main():
    logger.info("🚀 Бот запускается...")
    FontManager.scan_fonts()
    _rebuild_registry()

    if os.path.exists(LABEL_PATH):
        logger.info(f"🖼 Баннер найден: {LABEL_PATH}")
    else:
        logger.warning(f"⚠️ Баннер не найден: {LABEL_PATH} — старт будет без картинки")

    total_faces = 0
    found_dirs = []
    for root, _, files in os.walk(TEMPLATES_DIR):
        if os.path.basename(root).lower() == 'faces':
            n = sum(1 for f in files if f.lower().endswith(_FACE_EXTS))
            total_faces += n
            found_dirs.append(f"{os.path.relpath(root, TEMPLATES_DIR)}: {n}")
    if found_dirs:
        logger.info(f"📸 Лиц по категориям ({total_faces}): {', '.join(found_dirs)}")
    else:
        logger.warning("⚠️ Ни одной папки Faces в категориях не найдено")

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("🛑 Бот остановлен")
