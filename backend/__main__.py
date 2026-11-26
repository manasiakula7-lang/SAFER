"""python -m backend  ->  serves the API on RESPONDA_PORT (default 8100)."""
import uvicorn

from backend import config

uvicorn.run("backend.main:app", host="127.0.0.1", port=config.PORT)
