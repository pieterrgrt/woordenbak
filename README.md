# Woordenbak

Nieuwe woorden noteren op je telefoon, direct vertaald; elke zondagavond worden ze Anki-kaarten in het juiste deck en is de lijst weer leeg.

```
iPhone (beginschermapp of deelmenu)
        │  woord + optionele zin
        ▼
woorden.alduslab.eu  ── Claude Haiku: lemma, vertaling, grammatica, voorbeeld, cognaatbrug
        │  SQLite-lijst
        ▼  zondag 20:00 (of "Nu naar Anki")
eigen Anki-kopie op de server ⇄ anki.alduslab.eu ⇄ AnkiMobile / Mac
```

De server houdt een eigen kopie van je collectie bij en synchroniseert die als een gewoon Anki-apparaat met je sync-server. Anki op je Mac hoeft dus niet aan te staan.

## Wat er per woord gebeurt

- Notitietype **Woordenbak** (wordt de eerste keer aangemaakt) met velden Woord, Grammatica, Vertaling, Voorbeeld, Voorbeeldvertaling, Brug, Notitie, Taal.
- Kaart *Herkennen* (doeltaal → NL) altijd; kaart *Produceren* (NL → doeltaal) alleen voor talen met `omgekeerd = true` (standaard Duits en Italiaans).
- Tags: `woordenbak`, `woordenbak::2026-W43`, `taal::de`.
- Staat het woord al als eerste veld in dat deck (ook op je eigen bestaande kaarten, met of zonder lidwoord), dan komt er geen dubbele kaart.
- Pas na een geslaagde sync gaat het woord van de lijst (naar de tabel `archief`). Bij een fout blijft het staan, met de reden zichtbaar in de app.
- De server uploadt **nooit** een volledige collectie. Vraagt Anki om een volledige sync, dan haalt hij de versie van de sync-server op en probeert het daarna opnieuw.

## Installeren op de Hetzner-server

```bash
scp -r woordenbak root@<server>:/root/
ssh root@<server>
cd /root/woordenbak
cp .env.example .env && nano .env          # token, API-sleutel, sync-gegevens
docker compose up -d --build

# Eén keer: collectie binnenhalen en decknamen controleren
docker compose exec woordenbak python -m app.anki_job --decks
# Kloppen de namen in config.toml niet? Aanpassen en: docker compose restart
```

DNS-record `woorden.alduslab.eu` naar de server, dan:

```bash
certbot certonly --nginx -d woorden.alduslab.eu
cp nginx-woorden.conf /etc/nginx/sites-available/woorden && ln -s ../sites-available/woorden /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx
```

Wekelijkse verwerking (zondag 20:00 Berlijnse tijd, ook als de server in UTC draait):

```bash
cp systemd/woordenbak.* /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now woordenbak.timer
systemctl list-timers woordenbak.timer      # controle
journalctl -u woordenbak.service            # uitvoer van de laatste run
```

## Op je iPhone

1. Open `https://woorden.alduslab.eu/?t=<WOORDENBAK_TOKEN>` in Safari.
2. Deel → **Zet op beginscherm**. Vraagt de app daarna om de toegangscode (de beginschermapp heeft eigen opslag), plak hem één keer.
3. Typ een woord → **Opzoeken** (of Enter) → vertaling aanpassen als je wilt → **Bewaren** (of nog eens Enter).
   - Taal op *Automatisch* laten werkt voor vreemde woorden. Kies je een taal en typ je Nederlands, dan krijg je het woord in die taal.
   - Geen tijd? **Bewaren zonder opzoeken**; het opzoeken gebeurt dan zondag.

### Snelkoppeling in het deelmenu (woord selecteren in elke app)

In Opdrachten een nieuwe opdracht **Naar Woordenbak**:

1. Details → *Toon in deelmenu* aan, invoer: *Tekst*.
2. Actie **Haal inhoud van URL op**
   - URL: `https://woorden.alduslab.eu/api/woorden`
   - Methode: POST · Kopteksten: `Authorization` = `Bearer <WOORDENBAK_TOKEN>`
   - Hoofdtekst (JSON): `invoer` = *Invoer opdracht*, `opzoeken` = *Booleaanse waarde: Waar*
3. Actie **Haal woordenboekwaarde op**: `samenvatting` uit *Inhoud van URL*.
4. Actie **Toon melding** met die waarde.

Woord selecteren → Deel → Naar Woordenbak → je ziet meteen bijvoorbeeld *die Frist — termijn*.

## Aanpassen

- `config.toml`: decks per taal, omgekeerde kaarten, model. Pools staat klaar maar uitgeschakeld.
- Kaartopmaak: in Anki onder *Notitietypen → Woordenbak → Kaarten*; Woordenbak overschrijft die daarna niet meer.
- Verwerking nu draaien: knop **Nu naar Anki** in de app, of `docker compose exec woordenbak python -m app.anki_job`.
