import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import DATA_DIR

DB_PATH = DATA_DIR / "woordenbak.sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS woorden (
    id INTEGER PRIMARY KEY,
    invoer TEXT NOT NULL,          -- wat je intypte
    context TEXT,                  -- optionele zin waarin je het tegenkwam
    taal TEXT,                     -- taalcode, of NULL = automatisch
    kaart TEXT,                    -- JSON met opzoekresultaat (NULL = nog niet opgezocht)
    fout TEXT,                     -- laatste foutmelding van de wekelijkse verwerking
    aangemaakt TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS archief (
    id INTEGER PRIMARY KEY,
    invoer TEXT, taal TEXT, kaart TEXT, deck TEXT,
    resultaat TEXT,                -- 'toegevoegd' of 'dubbel'
    verwerkt TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    start TEXT NOT NULL, einde TEXT,
    toegevoegd INTEGER DEFAULT 0, dubbel INTEGER DEFAULT 0, fouten INTEGER DEFAULT 0,
    melding TEXT
);
"""


def nu() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def conn():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init():
    with conn() as c:
        c.executescript(SCHEMA)


def rij(r: sqlite3.Row) -> dict:
    d = dict(r)
    if d.get("kaart"):
        d["kaart"] = json.loads(d["kaart"])
    return d
