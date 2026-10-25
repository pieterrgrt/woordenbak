"""Opzoeken en vertalen via de Claude API."""
import anthropic

from .config import Config

TOOL = {
    "name": "kaart",
    "description": "Lever de woordenboekinformatie voor één Anki-kaart.",
    "input_schema": {
        "type": "object",
        "properties": {
            "taal": {"type": "string", "description": "ISO-639-1-code van de doeltaal van het woord (de, fr, it, ...)."},
            "woord": {"type": "string", "description": "Het woord in de doeltaal in woordenboekvorm. Zelfstandige naamwoorden met lidwoord (die Kündigung, la grève, il recesso)."},
            "woordsoort": {"type": "string", "description": "Kort: zn, ww, bn, bw, uitdr, ..."},
            "grammatica": {"type": "string", "description": "Kort en compact: meervoud/geslacht bij zn (\"-en\"), stamtijden of hulpwerkwoord bij ww (\"kündigte, hat gekündigt\"), vaste voorzetsels. Leeg als niets zinnigs."},
            "vertaling": {"type": "string", "description": "Nederlandse vertaling(en), de gangbaarste eerst, gescheiden door puntkomma's. Hooguit drie."},
            "voorbeeld": {"type": "string", "description": "Eén natuurlijke voorbeeldzin in de doeltaal. Gebruik de context van de gebruiker als die gegeven is."},
            "voorbeeld_vertaling": {"type": "string", "description": "Nederlandse vertaling van de voorbeeldzin."},
            "brug": {"type": "string", "description": "Optioneel: een echte etymologische of cognaatbrug naar het Nederlands (of een andere taal die de gebruiker kent) die helpt onthouden. Leeg laten als er geen goede is — nooit verzinnen."},
            "notitie": {"type": "string", "description": "Optioneel: register, valse vriend, juridische betekenis of verschil met een verwant woord. Eén zin. Leeg als niets belangrijks."},
        },
        "required": ["taal", "woord", "woordsoort", "grammatica", "vertaling", "voorbeeld", "voorbeeld_vertaling", "brug", "notitie"],
    },
}

SYSTEM = """Je bent een nauwkeurig meertalig woordenboek voor een Nederlandstalige jurist die Duits, Frans, Italiaans, Spaans en Engels leert.
Je maakt de inhoud voor een Anki-kaart.

Regels:
- Is de invoer een woord of uitdrukking in een vreemde taal: geef de woordenboekvorm (lemma) en vertaal naar het Nederlands.
- Is de invoer Nederlands en is er een doeltaal opgegeven: geef het gangbaarste equivalent in die doeltaal als `woord` (de gebruiker wil weten hoe je het zegt).
- Juridische termen: kies de juridische betekenis als de context daarop wijst.
- Wees beknopt: dit komt op een flitskaart, geen uitleg nodig."""


def zoek_op(cfg: Config, invoer: str, taal: str | None = None, context: str | None = None) -> dict:
    talen = ", ".join(f"{t.code} ({t.naam})" for t in cfg.talen.values())
    regels = [f"Invoer: {invoer}"]
    if taal:
        regels.append(f"Doeltaal: {taal}")
    else:
        regels.append(f"Doeltaal: bepaal zelf (meestal een van: {talen}).")
    if context:
        regels.append(f"Context waarin de gebruiker het tegenkwam: {context}")

    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=cfg.model,
        max_tokens=800,
        system=SYSTEM,
        tools=[TOOL],
        tool_choice={"type": "tool", "name": "kaart"},
        messages=[{"role": "user", "content": "\n".join(regels)}],
    )
    for block in msg.content:
        if block.type == "tool_use":
            kaart = {k: (v or "").strip() for k, v in block.input.items()}
            kaart["taal"] = kaart.get("taal", "").lower()[:2] or (taal or "")
            return kaart
    raise RuntimeError("Geen kaart ontvangen van het model")
