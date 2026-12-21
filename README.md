# Journalytics

Volgt de meest-gelezen-lijsten van de directe concurrenten van Omroep West, Rijnmond, RTV
Utrecht, Omroep Gelderland, Omroep Flevoland en RTV Oost: de 74 AD-gemeentepagina's in Zuid-Holland
en Utrecht, 38 gemeentepagina's van De Gelderlander, 32 van de Stentor en 14 van Tubantia, 23
indebuurt-steden, Leidsch Dagblad, zes lokale omroepen, 78 sites van huis-aan-huisbladen en
weekkranten en 11 alleen-online titels, plus Omroep West, Den Haag FM, Rijnmond, RTV Utrecht,
Omroep Gelderland, Omroep Flevoland en RTV Oost als eigen referentie. Samen 284 bronnen in zes
regio's (west 61, rijnmond 57, utrecht 53, gelderland 68, flevoland 10, oost 35).

Alles draait op gratis diensten. **Aanzetten: zie [HANDLEIDING.md](HANDLEIDING.md).**

## Hoe het in elkaar zit

| Onderdeel | Waar | Wat het doet |
|---|---|---|
| Scraper | GitHub Actions, elke 2 uur | Haalt de pagina's op (zonder browser waar dat kan) en leest de lijsten |
| Worker | Cloudflare | Ontvangt de lijsten, levert ze aan de site, cachet de antwoorden |
| Database | Cloudflare D1 | Bewaart 30 dagen, wordt elke nacht opgeschoond |
| Site | Vercel, journalytics.nl | Staat in de repo `journalytics-frontend`; leest uit de Worker na inloggen |

**Ritme: drie niveaus.** De scraper draait elke 2 uur. Elke ronde neemt de snelle bronnen en
vult de rest van zijn tijd met de andere, te beginnen bij wat het langst wacht:

| Niveau | Bronnen | Hoe vaak |
|---|---|---|
| `2u` snel | 24: de zeven eigen sites, negen AD-pagina's (Rotterdam, Den Haag, Zoetermeer, Leiden, Dordrecht, Delft, Gouda, Utrecht en Amersfoort), Nijmegen en Arnhem van De Gelderlander, Apeldoorn, Almere en Zwolle van de Stentor, Enschede van Tubantia, indebuurt Rotterdam en Den Haag | elke ronde |
| `8u` midden | 162: de andere gemeentepagina's van het AD, De Gelderlander, de Stentor en Tubantia, de andere indebuurt-steden, de lokale omroepen, Leidsch Dagblad | minstens drie keer per dag, vaker als er tijd over is (niet vaker dan eens per anderhalf uur; het Leidsch Dagblad hooguit om de vijfenhalf uur, zie `MIN_WACHT_BRON`) |
| `24u` langzaam | 98: huis-aan-huisbladen, weekkranten en alleen-online titels, en negen gemeentepagina's waarvan de lijst vrijwel nooit verandert of meestal ontbreekt (`TRAAG`) | minstens één keer per dag, hooguit twee keer |

De niveaus zijn een ondergrens. Na de snelle bronnen komt de rij van alle andere bronnen, op
volgorde van wachttijd in verhouding tot hun niveau: een AD-pagina die 6 uur wacht (driekwart van
zijn 8 uur) gaat voor een weekblad dat 12 uur wacht (de helft van zijn 24). De ronde werkt die rij
af tot zijn tijd op is. Zo raakt geen niveau achterop als de tijd krap is, en gaat er vanzelf meer
mee naarmate de bronnen sneller gaan. De Worker houdt bij wanneer elke bron voor het laatst is
geprobeerd (`/ingest/rooster`). Slaat GitHub een ronde over, dan loopt er niets scheef. Kan de
Worker het niet zeggen, dan valt de scraper terug op een vaste indeling op de klok. Welke bron op
welk niveau staat regel je in `bronnen.py` (`SNEL`, `TRAAG`, `_ritme` en `MIN_WACHT`).

Welke AD-pagina's snel of traag zijn volgt uit het archief van 10 en 11 december 2026: Delft en
Gouda kregen ruim acht nieuwe verhalen per dag in de lijst, evenveel als Den Haag en Rotterdam;
Noordwijk, Hillegom, Teylingen, Oegstgeest en Voorschoten hooguit één per twee dagen. Geen twee
gemeenten toonden dezelfde lijst, dus elke pagina moet apart worden opgehaald.

**Wie de rondes start.** Niet GitHubs eigen schema (dat slaat geplande runs geregeld over) maar
de Worker: elke tien minuten kijkt `bewaakRondes` hoe lang de laatste ronde geleden is, en na
twee uur start hij de workflow via de GitHub-API. Daarvoor is het secret `START_TOKEN` nodig; zie
`HANDLEIDING.md`. Het schema in `scrapen.yml` blijft als reserve staan; een run daaruit slaat
over zolang de laatste ronde minder dan 135 minuten geleden is (`JL_RESERVE_MINUTEN`). Cloudflare
start 118 tot 128 minuten na de vorige ronde, dus de reserve doet alleen iets als Cloudflare een
ronde gemist heeft.

**Tijdsdoel.** GitHub rekent per run in hele minuten, en een ronde mag er 4 kosten. Opstarten
duurt ongeveer 15 seconden en het werk na de bronnen (eigen artikelen, vergelijken, kansenlijst,
archief) ongeveer 20 tot 35. Daarom begint de ronde na 180 seconden niet meer aan nieuwe bronnen,
op de snelle na (`JL_DOEL_SECONDEN`; in te stellen als variabele van de repo, zonder de code aan
te raken). Tot 13 december 2026 was dat 120 seconden en 3 minuten; met Utrecht erbij (163 bronnen
in plaats van 113) hield 180 seconden het middelste niveau op ongeveer tien keer per dag. Met
Gelderland erbij (234 bronnen) is dat bij hetzelfde doel ruim zes keer per dag. Met Flevoland
en Oost erbij (284 bronnen) is het bij 180 seconden ongeveer 4,5 keer per dag, met in een slechte
week tot tien uur tussen twee metingen; met 220 seconden is het weer ruim zes keer per dag en
hooguit ruim acht uur, maar dan rekent GitHub 5 minuten per ronde (ongeveer 1.860 van de 2.000
gratis minuten in een maand van 31 dagen). In een
openbare repo zijn de minuten gratis en mag het doel hoger. Een bron die aan de beurt was (zijn 8 of 24 uur zijn om) en zo
blijft liggen telt als overgeslagen en staat de volgende ronde vooraan; een bron die nog kon
wachten telt nergens mee. Een testrun met alle bronnen heeft dat doel niet.

**Zo licht mogelijk ophalen.** Een pagina wordt opgehaald op de lichtste manier die werkt:

1. Met een gewone aanvraag, zonder browser. Dat werkt bij de meeste lokale sites; de lijst staat
   daar in de HTML van de server.
2. Alleen de HTML, via de browser van de ronde. Het AD weigert een aanvraag zonder browser (code
   403), maar de lijst staat wel in de HTML. Is er in de ronde één AD-pagina volledig geladen, dan
   vraagt dezelfde browser van de volgende AD-pagina's alleen het document op en laat de rest
   (scripts, stijlen, advertenties) weg. Tussen twee aanvragen zit minstens een halve seconde
   (`JL_KAAL_PAUZE`). Lukt het niet, dan gaat het AD die ronde verder zoals bij 3.
3. De volledige pagina in de browser (indebuurt, WOS, Leidsch Dagblad, de eerste AD-pagina). De
   browser wacht op de lijst, niet tot de pagina is uitgeladen. Staat de lijst er meteen, dan
   wordt er ook niet naar een cookieknop gezocht.

De browser zelf komt uit de cache van GitHub. De workflow kijkt of hij start (`python browser.py`)
en installeert alleen als dat niet lukt de systeempakketten erbij; dat scheelt ongeveer twintig
seconden per ronde.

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

**Archief.** Wat de database weggooit blijft bewaard als CSV op de branch `archief-data`: per
afgeronde dag (Nederlandse tijd) een bestand met elke meting en een bestand met de eigen
artikelen. De scraper doet dat aan het eind van elke ronde (`dagarchief.py`): hij kijkt welke
dagen nog ontbreken, haalt die per ronde op bij de Worker en zet ze via de GitHub-API op de
branch. Het kost geen extra run. De branch deelt geen geschiedenis met `main` en wordt de eerste
keer vanzelf aangemaakt.

Zonder instelling staat het archief in deze repo zelf, met de toegang van de run. Het bevat de
lijsten van andere uitgevers en wat de eigen redacties misten, en hoort daarom niet op een plek
die iedereen kan lezen. Is deze repo openbaar, dan gaat het archief naar een eigen, besloten repo:
de variabele `JL_ARCHIEF_REPO` (bijvoorbeeld `maxverb/journalytics-scraper-oud`) en het geheim
`JL_ARCHIEF_TOKEN` (een sleutel die daar mag schrijven). De scraper kijkt elke ronde of de
archiefrepo besloten is en schrijft anders niets; dat staat dan als storing op het statusscherm.
Zie `HANDLEIDING.md`.

**Kansenlijst.** De korte lijst voor de redactie: per regio de onderwerpen die nu het zwaarst in
de lijsten van concurrenten staan en die wij nog niet hebben. De scraper rekent hem aan het eind
van elke ronde uit (`kansen.py`) en stuurt hem naar de Worker (`/api/kansen`).

- *Bundelen.* Hetzelfde nieuws bij verschillende titels wordt één onderwerp, met dezelfde
  woordvergelijking als bij "wat wij missen". De drempel is streng: liever een onderwerp te
  weinig gebundeld dan twee verschillende op één hoop.
- *Punten.* Per lijst waarin een verhaal nu staat: wortel van het geschatte bereik van de bron,
  gedeeld door de wortel van de plek. Dat opgeteld over alle lijsten en alle verhalen van het
  onderwerp. Tot 36 uur na de eerste keer gezien tellen de punten vol, daarna 0,8, na 48 uur
  0,6 en na 60 uur 0,4. Bij twijfel of wij het hebben tellen ze half; hebben wij het zeker, dan
  valt het onderwerp van de lijst.

De redenen achter die keuzes staan bovenaan `kansen.py`. Het bereik per bron is een schatting
(`INWONERS` en `GEWICHT` in `bronnen.py`); wie betere cijfers heeft, past ze daar aan.

**Eén bron op twee borden.** De WOS schrijft over het Westland en over Maassluis en Hoek van
Holland en staat daarom bij West én bij Rijnmond. Hij wordt één keer opgehaald en onder een
tweede `site_id` (`wos_nl_rijnmond`) nog eens opgeslagen; zie `ook` in `bronnen.py`. Het oordeel
bij "wat wij missen" is daarom per artikel én per regio (tabel `oordelen`).

## Bestanden

- `bronnen.py`: de lijst met bronnen. Een bron toevoegen of weghalen doe je alleen hier.
- `main.py`: draait één ronde en schrijft een samenvatting in GitHub Actions.
- `browser.py`: de gedeelde browser, cookiemeldingen, wachten tot de lijst er staat. De browser
  zegt wie hij is (`Journalytics/1.0` in de user-agent) en verbergt niet dat hij geautomatiseerd is.
- `licht.py`: haalt een pagina op zonder browser.
- `opslag.py`: stuurt de resultaten naar de Worker.
- `eigen.py`: verzamelt alle artikelen van de eigen sites (nieuwsfeed en voorpagina).
- `netbinnen.py`: leest het blok "Net binnen" van de gemeentepagina's van de dagbladen.
- `koppelen.py`: zoekt bij elk verhaal van een concurrent het best passende eigen artikel.
- `dagarchief.py`: schrijft elke afgeronde dag als CSV naar de archief-repo.
- `kansen.py`: bundelt hetzelfde nieuws bij verschillende titels en rekent de kansenlijst uit.
- `sites/`: AD-gemeente, indebuurt, regiogroei-omroep en Leidsch Dagblad hebben een eigen bestand.
  Alle andere lokale sites delen `lijst.py`; waar het blok per platform staat, staat in `platforms.py`.
- `worker/`: de Cloudflare Worker (`src/index.js`), de tabellen (`schema.sql`) en de instellingen.
- `.github/workflows/`: `scrapen.yml` (het schema) en `uitrollen.yml` (zet Worker en database klaar).

## Wat de Worker teruggeeft

Lezen kan alleen met een inlog. De site stuurt het gedeelde wachtwoord naar `POST /api/login` en
krijgt een sessie terug die 30 dagen geldig is. Na tien verkeerde pogingen vanaf één adres is
inloggen tien minuten geblokkeerd.

| Pad | Inhoud |
|---|---|
| `/api/nu?regio=west` | De actuele lijst van elke bron in de regio, plus de vorige meting per bron |
| `/api/missen?regio=west` | Verhalen van concurrenten uit de afgelopen 24 uur met het best passende eigen artikel en het oordeel |
| `/api/patronen?regio=west` | Patronen over de bewaartermijn; wordt elke nacht berekend |
| `/api/status` | Laatste rondes, bronnen met een fout, grootte van de database, en hoeveel apparaten de site gebruikten (vandaag, 7 dagen, 30 dagen) |
| `/api/sites` | Alle bronnen met hun laatste resultaat en hoe vaak het de afgelopen 7 dagen lukte |
| `/api/posities?site_id=ad_rotterdam&sinds=2026-12-01T00:00:00Z` | Het verloop van één bron |
| `/api/artikelen?id=1,2,3` | Artikelgegevens op id |
| `/api/verloop?id=123` | Het verloop van één verhaal: per lijst elke meting met de plek, tot en met de meting waarin het eruit was |
| `/api/gepubliceerd?regio=west` | Net binnen: wat de dagbladen in de regio de afgelopen twee dagen als nieuw toonden, en of het daarna in een lijst kwam |

Schrijven kan alleen de scraper, met zijn eigen wachtwoord: `POST /ingest`, `POST /ingest/klaar`,
`POST /ingest/eigen`, `GET /ingest/koppelstof`, `POST /ingest/koppelingen` en, voor het archief,
`GET` en `POST /ingest/archief`.

**Gebruik van de site.** De site meldt één keer per dag per apparaat dat hij gebruikt is
(`POST /api/gebruik`, alleen met een inlog). De browser maakt daarvoor zelf een willekeurig nummer
aan dat alleen op dat apparaat staat. De Worker bewaart er een versleutelde afdruk van met de dag
en de gekozen omroep, en verder niets: geen naam, geen adres, geen pagina's. Het statusscherm
toont hoeveel apparaten er vandaag, in zeven dagen en in dertig dagen waren. De rijen worden na
400 dagen weggegooid. Wie de site op twee apparaten gebruikt telt twee keer; wie zijn browser
leegmaakt telt daarna als een nieuw apparaat.

De cache zit achter de inlog: de buitenkant van de Worker controleert wachtwoorden en wordt nooit
gecachet, de antwoorden komen uit een aparte ingang (`Data`) die alleen van binnenuit bereikbaar is.

## Net binnen

De gemeentepagina's van het AD, De Gelderlander, de Stentor en Tubantia hebben naast "Meest
gelezen" een blok "Net binnen": de vijf nieuwste verhalen voor die gemeente, met het tijdstip
erbij. Het staat in dezelfde HTML als de lijst, dus het uitlezen kost geen extra aanvraag en geen
extra tijd in de ronde. De scraper stuurt het mee met de lijst; de Worker bewaart elk verhaal per
regio één keer (tabel `gepubliceerd`), met het tijdstip van de uitgever en het moment waarop het
voor het eerst gezien is. Een verhaal dat er al staat kost geen schrijfactie.

Komt een verhaal later in een meest-gelezen-lijst, dan heeft het dezelfde sleutel als in
`artikelen`. Zo is te zien wat een concurrent publiceert voordat het in een lijst staat en hoe
lang dat duurde. Twee beperkingen: het zijn hooguit vijf verhalen per pagina per meting, dus bij
een drukke gemeente kan er tussen twee metingen iets wegvallen; en de andere bronnen (indebuurt,
huis-aan-huisbladen, lokale omroepen) hebben zo'n blok niet en doen hier niet aan mee. De uitgever
toont op de dag zelf een tijd en daarna alleen de datum.

De voorpagina van het Leidsch Dagblad heeft twee genummerde lijsten met dezelfde opbouw: eerst
"Net binnen" en daarna "Meest gelezen". De scraper leest ze elk onder hun eigen kopje; "Net
binnen" gaat ook naar deze tabel, zonder tijdstip van de uitgever. De andere regionale titels van
Mediahuis (Leeuwarder Courant, Dagblad van het Noorden, Noordhollands Dagblad, De Limburger)
hebben dezelfde opbouw.

## Wat wij missen

Elke ronde verzamelt de scraper ook alle artikelen van de eigen sites: uit
de nieuwsfeed als die er is, en uit de artikellinks op de voorpagina (die pagina is voor de
meest-gelezen-lijst meestal al opgehaald). Daarna haalt hij bij de Worker de koppen van de
afgelopen 48 uur op, zoekt per verhaal van een concurrent het best passende eigen artikel en
stuurt de uitkomst terug. Het rekenwerk draait dus op GitHub en niet in de Worker, die op het
gratis abonnement maar heel kort mag rekenen.

De vergelijking (`koppelen.py`) gebruikt geen taalmodel. Ze kijkt naar twee dingen:

- **Gelijkenis:** welk deel van de koppen (en de woorden in het webadres) gedeeld wordt. Zeldzame
  woorden tellen zwaar, woorden die in veel koppen staan nauwelijks.
- **Bewijs:** wat de gedeelde woorden zelf waard zijn, los van de lengte van de koppen. Namen
  ("Klaas Wels", "ADO" en "NEC") en lange, zeldzame woorden ("hubertustunnel", "boksschool")
  wijzen naar één verhaal. Alledaagse nieuwswoorden ("brand", "woning", "gewond", "hogere straf")
  tellen voor een derde: twee koppen die alleen zulke woorden delen gaan meestal over iets anders.

"Hebben wij ook" (score vanaf 0,50) vraagt twee ankers: twee zeldzame woorden, twee namen, of een
lang zeldzaam woord met nog iets erbij. Is er een aanwijzing maar niet genoeg, dan wordt het
"twijfel" (vanaf 0,30) en moet een mens kijken. Alleen alledaagse woorden gedeeld is hooguit
twijfel, en alleen als de koppen over dezelfde gemeente gaan. Noemen beide koppen een andere
gemeente, dan is het vrijwel nooit hetzelfde verhaal. De grenzen en de lijsten (plaatsen,
synoniemen, alledaagse woorden) staan bovenin `koppelen.py`.

Afgesteld op de echte koppen van 9 december 2026 uit het archief. Van 40 verhalen die wij
aantoonbaar ook hadden herkende de oude vergelijking er 8, de nieuwe 21; nog eens 15 komen bij
twijfel en 4 worden gemist. Van 45 verhalen die er alleen op leken zette de oude er 2 ten onrechte
bij "hebben wij ook" en 16 bij twijfel, de nieuwe 0 en 5. Wat niet lukt zonder meer tekst dan de
kop: verhalen waar de twee koppen geen enkel bijzonder woord delen ("Softwarestoring houdt
Blankenburgverbinding dicht" tegenover "Tunnel dicht geweest door storing"), en twee keer
hetzelfde soort nieuws in verschillende plaatsen als onze kop de plaats niet noemt.

Mislukt het verzamelen of het koppelen, dan gaat de ronde gewoon door; de meest-gelezen-lijsten
gaan voor. Met `JL_ZONDER_MISSEN=1` sla je dit onderdeel helemaal over.

## Lokaal een scraper testen

    pip install -r requirements.txt
    python -m playwright install chromium
    JL_ALLEEN=ad_delft,dehavenloods_nl python main.py

Zonder `JL_WORKER_URL` en `JL_INGEST_TOKEN` is dat een droogloop: de lijsten worden opgehaald
en geprint, maar er wordt niets opgeslagen.

## Grenzen van de gratis diensten

- GitHub Actions: 2.000 minuten per maand voor privé-repo's. Met 12 rondes per dag van 4 minuten
  is dat ongeveer 1.500 minuten per maand. Voor een openbare repo zijn de minuten gratis en
  onbeperkt. Een ronde heeft een harde bovengrens van 15 minuten en stopt zelf na 10 minuten met
  nieuwe bronnen.
- Cloudflare D1: 500 MB per database en 100.000 geschreven rijen per dag. Met 30 dagen bewaren
  blijft de database naar schatting onder de 30 MB.
- Cloudflare Workers: 100.000 aanvragen per dag.
