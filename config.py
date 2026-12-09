import os
from dotenv import load_dotenv
from aiogram.fsm.state import StatesGroup, State

load_dotenv()


class SettingsStates(StatesGroup):
    waiting_for_words_per_day = State()
    waiting_for_new_words_per_day = State()
    waiting_for_tenses_per_day = State()
    waiting_for_split = State()
    waiting_for_specific_weight = State()
    waiting_for_all_weights_step = State()
    waiting_for_word_delete = State()
    waiting_for_min_gap = State()
    waiting_for_active_hours = State()
    waiting_for_tense_usage_per_day = State()
    waiting_for_tense_usage_split = State()


ENGLISH_BOT_TOKEN = os.getenv("ENGLISH_BOT_TOKEN", "ENGLISH_BOT_TOKEN")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

admin_env = os.getenv("ADMIN_ID", "0").strip()
ADMIN_ID = int(admin_env) if admin_env.isdigit() else 0

ACTIVE_HOURS = (9, 20)

WORDS_PER_DAY = 10

NEW_WORDS_PER_DAY = 3

TENSES_PER_DAY = 5

TENSE_USAGE_ENABLED = False

TENSE_USAGE_PER_DAY = 3

TENSE_USAGE_NAME_TO_DESC_PCT = 50

MIN_GAP_MINUTES = 20

QUEUE_BUFFER_SECONDS = 7

STORY_HOUR = 19

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "english_bot.db")
DATABASE_URL = f"sqlite+aiosqlite:///{DB_PATH}"

SRS_INTERVALS = {
    0: 1,
    1: 3,
    2: 7,
    3: 14,
    4: 30,
    5: 60,
    6: 120,
}

TENSE_WEIGHTS = {
    "Present Simple": 0.20,
    "Present Continuous": 0.15,
    "Present Perfect": 0.10,
    "Present Perfect Continuous": 0.05,
    "Past Simple": 0.15,
    "Past Continuous": 0.10,
    "Past Perfect": 0.05,
    "Past Perfect Continuous": 0.03,
    "Future Simple": 0.10,
    "Future Continuous": 0.04,
    "Future Perfect": 0.02,
    "Future Perfect Continuous": 0.01,
}
