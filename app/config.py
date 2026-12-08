from pathlib import Path
import os
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')


def project_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


STATEMENT_PATH = project_path(os.getenv('STATEMENT_PATH', 'Operations Sat Aug 01 2026-Sun Dec 06 2026.csv'))
DATABASE_PATH = project_path(os.getenv('DATABASE_PATH', 'data/doshirak.sqlite3'))
TIMEZONE = ZoneInfo(os.getenv('APP_TIMEZONE', 'Asia/Irkutsk'))
