import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path(os.environ.get("WOORDENBAK_DATA", "/data"))
CONFIG_PATH = Path(os.environ.get("WOORDENBAK_CONFIG", "/app/config.toml"))


@dataclass
class Taal:
    code: str
    naam: str
    deck: str
    omgekeerd: bool


@dataclass
class Config:
    moedertaal: str
    model: str
    notitietype: str
    talen: dict[str, Taal]
    token: str
    anki_user: str
    anki_pass: str
    anki_endpoint: str


def load() -> Config:
    raw = tomllib.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    talen = {
        code: Taal(code, t.get("naam", code), t["deck"], bool(t.get("omgekeerd", False)))
        for code, t in raw.get("talen", {}).items()
    }
    endpoint = os.environ.get("ANKI_SYNC_ENDPOINT", "")
    if endpoint and not endpoint.endswith("/"):
        endpoint += "/"
    return Config(
        moedertaal=raw.get("moedertaal", "nl"),
        model=os.environ.get("WOORDENBAK_MODEL", raw.get("model", "claude-haiku-5-5")),
        notitietype=raw.get("notitietype", "Woordenbak"),
        talen=talen,
        token=os.environ.get("WOORDENBAK_TOKEN", ""),
        anki_user=os.environ.get("ANKI_SYNC_USER", ""),
        anki_pass=os.environ.get("ANKI_SYNC_PASSWORD", ""),
        anki_endpoint=endpoint,
    )
