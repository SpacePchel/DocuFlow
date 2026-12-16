import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
DB = os.getenv("DF_DB", "docuflow")
if not re.fullmatch(r"docuflow(?:_[a-z0-9_]{1,48})?", DB):
    raise ValueError("Invalid database name")
DATA = LOCAL / DB
PGPORT = int(os.getenv("DF_PGPORT", "54892"))
PORT = int(os.getenv("DF_PORT", "8531"))
PASSWORD = LOCAL / "postgres.key"


def url(database: str = DB) -> str:
    return f"postgresql+psycopg://flow:{PASSWORD.read_text().strip()}@127.0.0.1:{PGPORT}/{database}"
