"""Wekelijkse verwerking: woordenlijst → Anki-kaarten → sync → lijst leeg.

Gebruik:
    python -m app.anki_job          # verwerken
    python -m app.anki_job --decks  # decknamen in je collectie tonen
"""
import fcntl
import html
import json
import re
import sys
from datetime import date

from anki.collection import Collection, SearchNode
from anki.sync_pb2 import SyncCollectionResponse as SyncResp

from . import db
from .config import DATA_DIR, Config, load
from .lookup import zoek_op

COL_PATH = DATA_DIR / "anki" / "collection.anki2"
LOCK_PATH = DATA_DIR / "anki.lock"

VOOR = """<div class="wb-woord">{{Woord}}</div>
{{#Grammatica}}<div class="wb-gram">{{Grammatica}}</div>{{/Grammatica}}"""

ACHTER = """{{FrontSide}}
<hr id="answer">
<div class="wb-vert">{{Vertaling}}</div>
{{#Voorbeeld}}<div class="wb-vb">{{Voorbeeld}}</div><div class="wb-vbv">{{Voorbeeldvertaling}}</div>{{/Voorbeeld}}
{{#Brug}}<div class="wb-brug">↔ {{Brug}}</div>{{/Brug}}
{{#Notitie}}<div class="wb-noot">{{Notitie}}</div>{{/Notitie}}"""

OMGEKEERD_VOOR = """{{#Omgekeerd}}<div class="wb-taal">{{Taal}}</div><div class="wb-vert">{{Vertaling}}</div>{{/Omgekeerd}}"""

OMGEKEERD_ACHTER = """{{FrontSide}}
<hr id="answer">
<div class="wb-woord">{{Woord}}</div>
{{#Grammatica}}<div class="wb-gram">{{Grammatica}}</div>{{/Grammatica}}
{{#Voorbeeld}}<div class="wb-vb">{{Voorbeeld}}</div>{{/Voorbeeld}}
{{#Brug}}<div class="wb-brug">↔ {{Brug}}</div>{{/Brug}}"""

CSS = """.card { font-family: Georgia, "Literata", serif; font-size: 22px; text-align: center; line-height: 1.45; padding: 0 12px; }
.wb-woord { font-size: 1.6em; font-weight: 600; }
.wb-gram { font-style: italic; opacity: .65; font-size: .8em; margin-top: .2em; }
.wb-taal { font-size: .7em; opacity: .55; margin-bottom: .3em; }
.wb-vert { font-size: 1.15em; margin: .4em 0; }
.wb-vb { font-style: italic; margin-top: .8em; }
.wb-vbv { opacity: .65; font-size: .85em; }
.wb-brug, .wb-noot { font-size: .75em; opacity: .7; margin-top: .8em; }"""

VELDEN = ["Woord", "Grammatica", "Vertaling", "Voorbeeld", "Voorbeeldvertaling",
          "Brug", "Notitie", "Taal", "Omgekeerd"]


class SyncFout(RuntimeError):
    pass


# ---------- Anki ----------

def open_collectie() -> Collection:
    COL_PATH.parent.mkdir(parents=True, exist_ok=True)
    return Collection(str(COL_PATH))


def sync(col: Collection, cfg: Config, auth=None):
    """Normale sync met je eigen sync-server. Uploadt nooit een volledige collectie."""
    if auth is None:
        if not (cfg.anki_user and cfg.anki_pass and cfg.anki_endpoint):
            raise SyncFout("ANKI_SYNC_USER, ANKI_SYNC_PASSWORD en ANKI_SYNC_ENDPOINT zijn niet ingesteld")
        auth = col.sync_login(cfg.anki_user, cfg.anki_pass, cfg.anki_endpoint)
    out = col.sync_collection(auth, False)
    if out.new_endpoint:
        auth.endpoint = out.new_endpoint
    if out.required in (SyncResp.NO_CHANGES, SyncResp.NORMAL_SYNC):
        return auth
    if out.required in (SyncResp.FULL_DOWNLOAD, SyncResp.FULL_SYNC):
        # Deze kopie op de server is wegwerp: bij twijfel altijd de versie van de
        # sync-server ophalen, nooit overschrijven. Woorden die hierdoor nog niet
        # zijn aangekomen blijven in de lijst en gaan volgende keer mee.
        col.full_upload_or_download(auth=auth, server_usn=None, upload=False)
        return auth
    if out.required == SyncResp.FULL_UPLOAD:
        raise SyncFout("De sync-server is leeg. Synchroniseer eerst vanaf je telefoon of Mac; "
                       "Woordenbak uploadt nooit een volledige collectie.")
    raise SyncFout(f"Onbekende sync-status {out.required}: {out.server_message}")


def notitietype(col: Collection, naam: str):
    nt = col.models.by_name(naam)
    if nt:
        return nt
    mm = col.models
    nt = mm.new(naam)
    for v in VELDEN:
        mm.add_field(nt, mm.new_field(v))
    t1 = mm.new_template("Herkennen")
    t1["qfmt"], t1["afmt"] = VOOR, ACHTER
    mm.add_template(nt, t1)
    t2 = mm.new_template("Produceren")
    t2["qfmt"], t2["afmt"] = OMGEKEERD_VOOR, OMGEKEERD_ACHTER
    mm.add_template(nt, t2)
    nt["css"] = CSS
    mm.add(nt)
    return mm.by_name(naam)


def kaal(tekst: str) -> str:
    tekst = re.sub(r"<[^>]+>", " ", html.unescape(tekst or ""))
    return re.sub(r"\s+", " ", tekst).strip().lower()


LIDWOORDEN = re.compile(r"^(der|die|das|le|la|les|l'|il|lo|gli|i|el|los|las|un|une|una|uno|ein|eine|the|to)\s+", re.I)


def bestaat_al(col: Collection, deck: str, woord: str) -> bool:
    """Staat dit woord al als eerste veld van een notitie in dit deck (ook je eigen kaarten)?"""
    vol = kaal(woord)
    zonder = LIDWOORDEN.sub("", vol).replace("l'", "")
    if not zonder:
        return False
    zoek = col.build_search_string(SearchNode(deck=deck), SearchNode(literal_text=zonder))
    for nid in col.find_notes(zoek):
        eerste = kaal(col.get_note(nid).fields[0])
        if eerste in (vol, zonder) or LIDWOORDEN.sub("", eerste) == zonder:
            return True
    return False


# ---------- verwerking ----------

def verwerk() -> dict:
    cfg = load()
    db.init()
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock = open(LOCK_PATH, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return {"melding": "Er loopt al een verwerking."}

    with db.conn() as c:
        run_id = c.execute("INSERT INTO runs(start) VALUES (?)", (db.nu(),)).lastrowid
        woorden = [db.rij(r) for r in c.execute("SELECT * FROM woorden ORDER BY id")]

    stats = {"toegevoegd": 0, "dubbel": 0, "fouten": 0, "melding": ""}

    def sluit_run():
        with db.conn() as c:
            c.execute("UPDATE runs SET einde=?, toegevoegd=?, dubbel=?, fouten=?, melding=? WHERE id=?",
                      (db.nu(), stats["toegevoegd"], stats["dubbel"], stats["fouten"], stats["melding"], run_id))
        lock.close()
        return stats

    if not woorden:
        stats["melding"] = "Lijst was leeg."
        return sluit_run()

    # 1. Woorden die nog niet zijn opgezocht (bijv. via de iOS-opdracht) eerst opzoeken.
    for w in woorden:
        if w["kaart"]:
            continue
        try:
            w["kaart"] = zoek_op(cfg, w["invoer"], w["taal"], w["context"])
            with db.conn() as c:
                c.execute("UPDATE woorden SET kaart=?, fout=NULL WHERE id=?",
                          (json.dumps(w["kaart"], ensure_ascii=False), w["id"]))
        except Exception as e:  # noqa: BLE001
            w["fout"] = f"Opzoeken mislukt: {e}"

    col = open_collectie()
    verwerkt: list[tuple[dict, str, str]] = []  # (woord, deck, resultaat)
    fouten: dict[int, str] = {w["id"]: w["fout"] for w in woorden if w.get("fout") and not w["kaart"]}
    try:
        auth = sync(col, cfg)
        nt = notitietype(col, cfg.notitietype)
        week = date.today().strftime("%G-W%V")

        for w in woorden:
            if w["id"] in fouten:
                continue
            k = w["kaart"]
            taal = cfg.talen.get(k.get("taal") or w.get("taal") or "")
            if not taal:
                fouten[w["id"]] = f"Geen deck ingesteld voor taal '{k.get('taal')}' in config.toml"
                continue
            did = col.decks.id_for_name(taal.deck)
            if not did:
                fouten[w["id"]] = f"Deck '{taal.deck}' bestaat niet in je Anki-collectie"
                continue
            if bestaat_al(col, taal.deck, k["woord"]):
                verwerkt.append((w, taal.deck, "dubbel"))
                continue
            note = col.new_note(nt)
            note["Woord"] = html.escape(k["woord"])
            note["Grammatica"] = html.escape(k.get("grammatica", ""))
            note["Vertaling"] = html.escape(k.get("vertaling", ""))
            note["Voorbeeld"] = html.escape(k.get("voorbeeld", ""))
            note["Voorbeeldvertaling"] = html.escape(k.get("voorbeeld_vertaling", ""))
            note["Brug"] = html.escape(k.get("brug", ""))
            note["Notitie"] = html.escape(k.get("notitie", ""))
            note["Taal"] = taal.naam
            note["Omgekeerd"] = "y" if taal.omgekeerd else ""
            note.tags = ["woordenbak", f"woordenbak::{week}", f"taal::{taal.code}"]
            col.add_note(note, did)
            verwerkt.append((w, taal.deck, "toegevoegd"))

        if verwerkt:
            sync(col, cfg, auth)
    except Exception as e:  # noqa: BLE001
        stats["melding"] = f"Verwerking afgebroken: {e}"
        verwerkt = []  # niets uit de lijst halen; volgende keer opnieuw (dubbelen worden herkend)
    finally:
        col.close()

    # 2. Pas na een geslaagde sync de lijst legen.
    with db.conn() as c:
        for w, deck, resultaat in verwerkt:
            c.execute("INSERT INTO archief(invoer, taal, kaart, deck, resultaat, verwerkt) VALUES (?,?,?,?,?,?)",
                      (w["invoer"], (w["kaart"] or {}).get("taal"), json.dumps(w["kaart"], ensure_ascii=False),
                       deck, resultaat, db.nu()))
            c.execute("DELETE FROM woorden WHERE id=?", (w["id"],))
            stats[resultaat if resultaat == "dubbel" else "toegevoegd"] += 1
        for wid, fout in fouten.items():
            c.execute("UPDATE woorden SET fout=? WHERE id=?", (fout, wid))
    stats["fouten"] = len(fouten)
    if not stats["melding"]:
        stats["melding"] = f"{stats['toegevoegd']} toegevoegd, {stats['dubbel']} al aanwezig, {stats['fouten']} met fout."
    return sluit_run()


def toon_decks():
    cfg = load()
    col = open_collectie()
    try:
        sync(col, cfg)
        for d in sorted(col.decks.all_names_and_ids(), key=lambda d: d.name):
            print(d.name)
    finally:
        col.close()


if __name__ == "__main__":
    if "--decks" in sys.argv:
        toon_decks()
    else:
        print(json.dumps(verwerk(), ensure_ascii=False))
