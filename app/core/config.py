from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DB_PATH = BASE_DIR / "tos.sqlite"
STATIC_DIR = BASE_DIR / "static"

JWT_SECRET = "TOS_VESSEL_SYSTEM_SECRET_KEY_2026"
JWT_EXPIRE_HOURS = 12
