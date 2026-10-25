import hmac
import json
import threading
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import anki_job, db
from .config import load
from .lookup import zoek_op

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="Woordenbak", docs_url=None, redoc_url=None)
db.init()


def auth(authorization: str = Header(default=""), t: str = Query(default="")):
    cfg = load()
    gegeven = authorization.removeprefix("Bearer ").strip() or t
    if not cfg.token or not hmac.compare_digest(gegeven, cfg.token):
        raise HTTPException(401, "Ongeldige of ontbrekende toegangscode")
    return cfg


class Opzoeken(BaseModel):
    invoer: str
    taal: str | None = None
    context: str | None = None


class Woord(BaseModel):
    invoer: str
    taal: str | None = None
    context: str | None = None
    kaart: dict | None = None
    opzoeken: bool = False  # True = direct opzoeken (handig voor de iOS-opdracht)


class Kaartwijziging(BaseModel):
    kaart: dict


# ---------- pagina ----------

@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/icon.svg")
def icon():
    return FileResponse(STATIC / "icon.svg", media_type="image/svg+xml")


@app.get("/icon.png")
def icon_png():
    return FileResponse(STATIC / "icon.png", media_type="image/png")


# ---------- API ----------

@app.get("/api/config")
def config(cfg=Depends(auth)):
    return {"talen": [{"code": t.code, "naam": t.naam, "deck": t.deck} for t in cfg.talen.values()]}


@app.post("/api/opzoeken")
def opzoeken(body: Opzoeken, cfg=Depends(auth)):
    if not body.invoer.strip():
        raise HTTPException(400, "Typ eerst een woord")
    try:
        return zoek_op(cfg, body.invoer.strip(), body.taal or None, body.context or None)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Opzoeken mislukt: {e}")


@app.get("/api/woorden")
def woorden(cfg=Depends(auth)):
    with db.conn() as c:
        rijen = [db.rij(r) for r in c.execute("SELECT * FROM woorden ORDER BY id DESC")]
        run = c.execute("SELECT * FROM runs WHERE einde IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
    return {"woorden": rijen, "laatste_run": dict(run) if run else None}


@app.post("/api/woorden")
def toevoegen(body: Woord, cfg=Depends(auth)):
    invoer = body.invoer.strip()
    if not invoer:
        raise HTTPException(400, "Typ eerst een woord")
    kaart = body.kaart
    if kaart is None and body.opzoeken:
        try:
            kaart = zoek_op(cfg, invoer, body.taal or None, body.context or None)
        except Exception:  # noqa: BLE001  — dan zoekt de weekjob het later op
            kaart = None
    with db.conn() as c:
        wid = c.execute(
            "INSERT INTO woorden(invoer, context, taal, kaart, aangemaakt) VALUES (?,?,?,?,?)",
            (invoer, body.context or None, body.taal or (kaart or {}).get("taal"),
             json.dumps(kaart, ensure_ascii=False) if kaart else None, db.nu()),
        ).lastrowid
        r = c.execute("SELECT * FROM woorden WHERE id=?", (wid,)).fetchone()
    w = db.rij(r)
    # Kort antwoord voor de iOS-opdracht
    w["samenvatting"] = (f"{kaart['woord']} — {kaart['vertaling']}" if kaart else f"{invoer} opgeslagen")
    return w


@app.patch("/api/woorden/{wid}")
def wijzigen(wid: int, body: Kaartwijziging, cfg=Depends(auth)):
    with db.conn() as c:
        n = c.execute("UPDATE woorden SET kaart=?, taal=?, fout=NULL WHERE id=?",
                      (json.dumps(body.kaart, ensure_ascii=False), body.kaart.get("taal"), wid)).rowcount
    if not n:
        raise HTTPException(404, "Woord niet gevonden")
    return {"ok": True}


@app.delete("/api/woorden/{wid}")
def verwijderen(wid: int, cfg=Depends(auth)):
    with db.conn() as c:
        c.execute("DELETE FROM woorden WHERE id=?", (wid,))
    return {"ok": True}


@app.post("/api/verwerken")
def verwerken(cfg=Depends(auth)):
    threading.Thread(target=anki_job.verwerk, daemon=True).start()
    return {"ok": True}
