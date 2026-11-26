"""Settings, read from environment variables (all optional)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "processed"
GAT_DIR = ROOT / "models" / "gat"
MARL_DIR = ROOT / "models" / "marl"

# own database, separate from the first prototype's "relief" DB
DB_URL = os.environ.get("RESPONDA_DB", "postgresql+psycopg://responda:responda@localhost:5432/responda2")
PORT = int(os.environ.get("RESPONDA_PORT", "8100"))
# one-time passphrases: valid for this many minutes, this many wrong tries
OTP_MINUTES = int(os.environ.get("RESPONDA_OTP_MINUTES", "10"))
OTP_TRIES = int(os.environ.get("RESPONDA_OTP_TRIES", "3"))
# demo: also show pending passphrases at GET /approver/inbox (in real use they
# would go to the approving officer by SMS; they are always printed in the server log)
DEMO_INBOX = os.environ.get("RESPONDA_DEMO_INBOX", "1") == "1"
CORS = os.environ.get("RESPONDA_CORS", "http://localhost:5174,http://127.0.0.1:5174").split(",")
