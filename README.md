# Journalytics

Volgt de meest-gelezen-lijsten van de directe concurrenten van Omroep West en Rijnmond:
de 48 AD-gemeentepagina's in Zuid-Holland, 9 indebuurt-steden, Leidsch Dagblad, vier lokale
omroepen, 39 sites van huis-aan-huisbladen en weekkranten en 11 alleen-online titels, plus
Rijnmond, Omroep West en Den Haag FM als eigen referentie. Samen 113 bronnen.

Alles draait op gratis diensten. **Aanzetten: zie [HANDLEIDING.md](HANDLEIDING.md).**

## Hoe het in elkaar zit

| Onderdeel | Waar | Wat het doet |
|---|---|---|
| Scraper | GitHub Actions, elke 2 uur | Haalt de pagina's op (zonder browser waar dat kan) en leest de lijsten |
| Worker | Cloudflare | Ontvangt de lijsten, levert ze aan de site, cachet de antwoorden |
| Database | Cloudflare D1 | Bewaart 30 dagen, wordt elke nacht opgeschoond |
| Site | Vercel, journalytics.nl | Staat in de repo `journalytics-frontend`; leest uit de Worker na inloggen |

**Ritme.** De vier grote AD-regio's (Rotterdam, Den Haag, Zoetermeer, Dordrecht) en de drie eigen
sites komen elke ronde langs. De overige 106 bronnen zijn in drie groepen verdeeld en komen elk
eens per 6 uur aan de beurt. Dat zijn ruim 500 pagina's per dag, waarvan iets meer dan de helft
een browser nodig heeft (AD, indebuurt, Leidsch Dagblad en WOS). De rest staat in de HTML van de
server en gaat met een gewone aanvraag; lukt dat een keer niet, dan neemt de browser het over.

**Volgorde op het bord.** Eigen sites eerst, daarna op geschat bereik: de inwoners van het gebied
maal een gewicht voor het soort titel. Beide staan bovenin `bronnen.py` (`INWONERS` en `GEWICHT`)
en zijn een schatting die je kunt bijstellen.

**Geen lijst.** Heeft een pagina (nu) geen meest-gelezen-lijst, zoals sommige AD-pagina's van
kleine gemeenten, dan is dat een geldige uitkomst en geen storing. De ronde probeert het dan niet
opnieuw.

**Cache.** Antwoorden van de Worker blijven in de Cloudflare-cache staan. Zodra een scrape-ronde
klaar is, leegt de Worker die cache, zodat de site meteen de nieuwe lijsten krijgt.

**Opschonen.** Elke nacht om 03:23 UTC gooit de Worker alles weg wat ouder is dan 30 dagen.
De termijn staat in `worker/wrangler.toml` (`BEWAAR_DAGEN`).

## Bestanden

- `bronnen.py`: de lijst met bronnen. Een bron toevoegen of weghalen doe je alleen hier.
- `main.py`: draait één ronde en schrijft een samenvatting in GitHub Actions.
- `browser.py`: de gedeelde browser, cookiemeldingen, wachten tot de lijst er staat.
- `licht.py`: haalt een pagina op zonder browser.
- `opslag.py`: stuurt de resultaten naar de Worker.
- `eigen.py`: verzamelt alle artikelen van de eigen sites (nieuwsfeed en voorpagina).
- `koppelen.py`: zoekt bij elk verhaal van een concurrent het best passende eigen artikel.
- `sites/`: AD-gemeente, indebuurt, regiogroei-omroep en Leidsch Dagblad hebben een eigen bestand.
  Alle andere lokale sites delen `lijst.py`; waar het blok per platform staat, staat in `platforms.py`.
- `worker/`: de Cloudflare Worker (`src/index.js`), de tabellen (`schema.sql`) en de instellingen.
- `.github/workflows/`: `scrapen.yml` (het schema) en `uitrollen.yml` (zet Worker en database klaar).
- `archief/`: de oude scrapers voor landelijke titels en andere regio's, en de oude Supabase-code.
  Ze draaien niet meer mee, maar staan er nog als je ze ooit terug wilt.

## Wat de Worker teruggeeft

Lezen kan alleen met een inlog. De site stuurt het gedeelde wachtwoord naar `POST /api/login` en
krijgt een sessie terug die 30 dagen geldig is. Na tien verkeerde pogingen vanaf één adres is
inloggen tien minuten geblokkeerd.

| Pad | Inhoud |
|---|---|
| `/api/nu?regio=west` | De actuele lijst van elke bron in de regio, plus de vorige meting per bron |
| `/api/missen?regio=west` | Verhalen van concurrenten uit de afgelopen 24 uur met het best passende eigen artikel en het oordeel |
| `/api/patronen?regio=west` | Patronen over de bewaartermijn; wordt elke nacht berekend |
| `/api/status` | Laatste rondes, bronnen met een fout, grootte van de database |
| `/api/sites` | Alle bronnen met hun laatste resultaat en hoe vaak het de afgelopen 7 dagen lukte |
| `/api/posities?site_id=ad_rotterdam&sinds=2026-12-01T00:00:00Z` | Het verloop van één bron |
| `/api/artikelen?id=1,2,3` | Artikelgegevens op id |

Schrijven kan alleen de scraper, met zijn eigen wachtwoord: `POST /ingest`, `POST /ingest/klaar`,
`POST /ingest/eigen`, `GET /ingest/koppelstof` en `POST /ingest/koppelingen`.

De cache zit achter de inlog: de buitenkant van de Worker controleert wachtwoorden en wordt nooit
gecachet, de antwoorden komen uit een aparte ingang (`Data`) die alleen van binnenuit bereikbaar is.

## Wat wij missen

Elke ronde verzamelt de scraper ook alle artikelen van Omroep West, Den Haag FM en Rijnmond: uit
de nieuwsfeed als die er is, en uit de artikellinks op de voorpagina (die pagina is voor de
meest-gelezen-lijst meestal al opgehaald). Daarna haalt hij bij de Worker de koppen van de
afgelopen 48 uur op, zoekt per verhaal van een concurrent het best passende eigen artikel en
stuurt de uitkomst terug. Het rekenwerk draait dus op GitHub en niet in de Worker, die op het
gratis abonnement maar heel kort mag rekenen.

De vergelijking (`koppelen.py`) gebruikt geen taalmodel. Twee koppen horen bij elkaar als ze
genoeg bijzondere woorden delen; een woord telt zwaarder naarmate het zeldzamer is in alle koppen
van de afgelopen dagen. De woorden uit het webadres tellen mee, veelgebruikte nieuwswoorden met
dezelfde betekenis (overleden en dode, gesloten en dicht) worden gelijkgetrokken, en noemen beide
koppen een plaats in een andere gemeente, dan gaat de score omlaag. De uitkomst is een score van
0 tot 1: vanaf 0,50 "hebben wij ook", vanaf 0,30 "twijfel", daaronder "niet bij ons". Die grenzen
staan bovenin `koppelen.py`, net als de lijsten met plaatsen en synoniemen.

Mislukt het verzamelen of het koppelen, dan gaat de ronde gewoon door; de meest-gelezen-lijsten
gaan voor. Met `JL_ZONDER_MISSEN=1` sla je dit onderdeel helemaal over.

## Lokaal een scraper testen

    pip install -r requirements.txt
    python -m playwright install chromium
    JL_ALLEEN=ad_delft,dehavenloods_nl python main.py

Zonder `JL_WORKER_URL` en `JL_INGEST_TOKEN` is dat een droogloop: de lijsten worden opgehaald
en geprint, maar er wordt niets opgeslagen.

## Grenzen van de gratis diensten

- GitHub Actions: 2.000 minuten per maand voor privé-repo's. Een ronde heeft een harde bovengrens
  van 15 minuten en stopt zelf na 10 minuten met nieuwe bronnen.
- Cloudflare D1: 500 MB per database en 100.000 geschreven rijen per dag. Met 30 dagen bewaren
  blijft de database naar schatting onder de 30 MB.
- Cloudflare Workers: 100.000 aanvragen per dag.
