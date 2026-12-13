import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

APP_NAME = "Педагогический профиль класса"
APP_ENV = os.getenv("APP_ENV", "local")
if APP_ENV not in {"local", "demo", "production"}:
    raise RuntimeError("APP_ENV: local, demo или production")
DEMO = APP_ENV == "demo"
PRODUCTION = APP_ENV == "production"
SECRET_KEY = os.getenv("SECRET_KEY") or ("" if PRODUCTION else secrets.token_urlsafe(48))
if PRODUCTION and len(SECRET_KEY) < 40:
    raise RuntimeError("Для production задайте случайный SECRET_KEY длиной от 40 символов")
DEFAULT_DB = ROOT / ("pedprofile-demo.db" if DEMO else "pedprofile.db")
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DEFAULT_DB}")
TRUSTED_HOSTS = [h.strip() for h in os.getenv("APP_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1],testserver").split(",") if h.strip()]
if not TRUSTED_HOSTS or "*" in TRUSTED_HOSTS:
    raise RuntimeError("Укажите допустимые хосты в APP_ALLOWED_HOSTS")
AI_MODE = os.getenv("AI_MODE", "mock")
AI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.orcarouter.ai/v1").rstrip("/")
AI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
AI_MODEL = os.getenv("OPENAI_MODEL", "orcarouter/auto").strip()
if AI_MODE not in {"mock", "live"}:
    raise RuntimeError("AI_MODE: mock или live")
if AI_MODE == "live":
    if AI_BASE_URL != "https://api.orcarouter.ai/v1" or not AI_MODEL:
        raise RuntimeError("Укажите адрес OrcaRouter и модель OPENAI_MODEL")
    if len(AI_API_KEY) < 20 or "*" in AI_API_KEY or any(c.isspace() for c in AI_API_KEY):
        raise RuntimeError("Для режима live нужен действующий OPENAI_API_KEY в окружении сервера")
