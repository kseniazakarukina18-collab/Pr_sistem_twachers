import os

APP_NAME = os.getenv("APP_NAME", "Педагогический профиль класса")
SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-this-secret")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./pedprofile.db")
AI_MODE = os.getenv("AI_MODE", "mock").lower()
AI_BASE_URL = os.getenv("AI_BASE_URL", "").rstrip("/")
AI_API_KEY = os.getenv("AI_API_KEY", "")
AI_MODEL = os.getenv("AI_MODEL", "")
