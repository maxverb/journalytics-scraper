# Handleiding: Journalytics aanzetten

Je hoeft niets te installeren en geen code aan te raken. Het zijn vijf stappen in de browser,
samen ongeveer een kwartier. Doe ze in deze volgorde.

## Stap 1. Cloudflare: een API-token maken

Hiermee mag GitHub namens jou de Worker en de database neerzetten.

1. Log in op https://dash.cloudflare.com.
2. Open daarna deze link. Hij vult het formulier voor een nieuwe token al voor je in, met precies
   de drie rechten die nodig zijn (Workers Scripts: Edit, D1: Edit, Account Settings: Read):

   https://dash.cloudflare.com/profile/api-tokens?permissionGroupKeys=%5B%7B%22key%22%3A%22workers_scripts%22%2C%22type%22%3A%22edit%22%7D%2C%7B%22key%22%3A%22d1%22%2C%22type%22%3A%22edit%22%7D%2C%7B%22key%22%3A%22account_settings%22%2C%22type%22%3A%22read%22%7D%5D&accountId=*&zoneId=all&name=Journalytics

3. Je hoeft niets aan te passen. Klik onderaan *Continue to summary* en daarna *Create Token*.
4. **Kopieer de token meteen**: Cloudflare laat hem maar één keer zien.

Zoek daarna je **Account ID** op, een reeks van 32 letters en cijfers:

1. Ga naar https://dash.cloudflare.com.
2. Druk op `Ctrl + K` (of klik bovenin op *Search*).
3. Typ `Copy account ID` en kies dat resultaat. Het ID staat nu op je klembord.

Lukt dat niet: het ID staat ook in de adresbalk, direct achter `dash.cloudflare.com/`.

Verder hoef je in Cloudflare niets te doen. De Worker en de database worden automatisch aangemaakt.

## Stap 2. GitHub: twee secrets toevoegen

1. Open https://github.com/maxverb/journalytics-scraper/settings/secrets/actions
   (in de repo: *Settings*, *Secrets and variables*, *Actions*).
2. Klik *New repository secret* en maak er twee aan:

| Name | Secret |
|---|---|
| `CLOUDFLARE_API_TOKEN` | de token uit stap 1 |
| `CLOUDFLARE_ACCOUNT_ID` | het Account ID uit stap 1 |

De namen moeten precies zo geschreven zijn.

## Stap 3. GitHub: de pull request samenvoegen

1. Open het tabblad *Pull requests* en klik op de pull request "Herbouw: concurrenten van West en Rijnmond".
2. Klik *Merge pull request* en bevestig.

Daarna start vanzelf de workflow **Worker uitrollen**. Die maakt de database, zet de tabellen
erin en zet de Worker online.

## Stap 4. Controleren dat de Worker draait

1. Open het tabblad *Actions*. Na een minuut of twee staat er een groen vinkje bij *Worker uitrollen*.
2. Klik op die run. Onder *Summary* staat het adres van je Worker, in de vorm
   `https://journalytics.<jouw-naam>.workers.dev`.
3. Open dat adres. Je ziet een regel tekst met de naam Journalytics. De gegevens zelf zijn
   alleen na inloggen op de site te zien.

Is het vinkje rood, klik dan op de run en lees de rode regel. De melding zegt in gewoon Nederlands
wat er ontbreekt, meestal de D1-permissie uit stap 1 of een typfout in de naam van een secret.

## Stap 5. Eén testrun met alle bronnen

1. Ga in *Actions* links naar **Scrapen** en klik rechts op *Run workflow*.
2. Zet het vinkje **Alle bronnen in één keer ophalen** aan en klik *Run workflow*.
3. Wacht tot de run klaar is (reken op 5 tot 12 minuten) en open hem. Onder *Summary* staat per
   bron hoeveel artikelen er zijn gevonden en hoeveel seconden het kostte.

Stuur mij die samenvatting, of een schermafbeelding ervan. Dan weet ik hoe snel het echt gaat,
of het binnen de gratis minuten past en welke bronnen een aangepaste scraper nodig hebben.

Vanaf nu loopt het vanzelf, mits je ook de stap *Rondes laten starten door Cloudflare* hieronder doet: GitHubs eigen schema (elke 2 uur, 17 minuten over het uur) slaat te veel over om op te vertrouwen.

## Stap 6. De site aanzetten: een wachtwoord kiezen

De site op journalytics.nl is alleen te bekijken met één gedeeld wachtwoord. Dat kies je zelf.

1. Open https://github.com/maxverb/journalytics-scraper/settings/secrets/actions en klik
   *New repository secret*.
2. Naam: `JOURNALYTICS_WACHTWOORD`. Waarde: het wachtwoord dat de redacties gaan gebruiken,
   minstens 10 tekens. Neem er geen dat je ook ergens anders gebruikt.
3. Ga naar *Actions*, *Worker uitrollen*, *Run workflow*. Na een minuut staat in de *Summary*
   "Het wachtwoord voor de site is ingesteld."

Het wachtwoord veranderen gaat op dezelfde manier: pas het secret aan en start *Worker uitrollen*
opnieuw. Iedereen die ingelogd was moet daarna opnieuw inloggen. Inloggen blijft 30 dagen geldig.

De site zelf staat in de repo `journalytics-frontend` en wordt door Vercel uitgerold zodra je daar
de pull request samenvoegt.

## Rondes laten starten door Cloudflare (eenmalig, ongeveer vier minuten)

GitHub kan een workflow zelf op een schema starten, maar slaat geplande runs geregeld over. Op
9 december 2026 startte er van de tien geplande rondes één. Daarom start de Worker bij Cloudflare
de rondes: elke tien minuten kijkt hij hoe lang de laatste ronde geleden is, en na twee uur start
hij de workflow *Scrapen*. Daarvoor heeft hij één sleutel nodig.

1. **Maak een sleutel die alleen in deze repo Actions mag starten.** Klik op GitHub rechtsboven
   op je profielfoto, dan **Settings**, links onderaan **Developer settings**, **Personal access
   tokens**, **Fine-grained tokens**, **Generate new token**.
   - *Token name*: `journalytics-start`
   - *Expiration*: **No expiration**
   - *Repository access*: **Only select repositories** en kies `journalytics-scraper`
   - *Permissions*, onder de repository-rechten: zet **Actions** op **Read and write**

   Klik op **Generate token** en kopieer de sleutel. Je ziet hem maar één keer.
2. **Zet de sleutel in de repo.** Ga naar `journalytics-scraper`, **Settings**, **Secrets and
   variables**, **Actions**, **New repository secret**. Naam: `START_TOKEN`, waarde: de sleutel.
3. **Rol de Worker uit**, zodat hij de sleutel krijgt: tabblad **Actions**, links **Worker
   uitrollen**, **Run workflow**. (Zet je het secret vóórdat je een wijziging aan de Worker
   merget, dan gaat dit vanzelf mee.)

Binnen tien minuten start de eerste ronde. Op het statusscherm van de site staat onder *Rondes*
wie de rondes start en of de laatste start lukte. Weigert GitHub de sleutel ooit, dan staat dat
daar; maak dan een nieuwe sleutel en herhaal stap 2 en 3.

Het schema van GitHub zelf blijft als reserve aan staan. Een run daaruit doet alleen iets als
Cloudflare een ronde gemist heeft: de laatste ronde is dan meer dan 135 minuten geleden. Anders
slaat hij zichzelf over (dat kost een enkele minuut). Er komen dus nooit meer dan twaalf rondes
per dag.

## Het archief

De database bewaart metingen 30 dagen. Om later te kunnen terugkijken zet de scraper elke
afgeronde dag als CSV op de branch `archief-data`. Dat gaat vanzelf, aan het eind van elke ronde,
en kost geen extra minuten. Zonder instelling staat die branch in deze repo zelf. Is deze repo
openbaar, dan staat het archief in een eigen, besloten repo; zie "De scraper openbaar zetten"
hieronder.

**Waar je het vindt.** Open de repo waar het archief staat op GitHub, klik linksboven op de knop
waar `main` op staat en kies `archief-data`. Alles in één keer downloaden kan met de groene knop **Code**, **Download
ZIP**; dat zip-bestand kun je zo aan een AI geven.

Wat erin staat, per dag (Nederlandse tijd):

- `posities/2026/2026-12-09.csv`: elke meting, dus welke kop wanneer op welke plek stond bij
  welke bron, met de vraag of wij het verhaal ook hadden
- `eigen/2026/2026-12-09.csv`: de artikelen die die dag op de eigen sites verschenen
- `LEESMIJ.md`: uitleg van de kolommen

**In de gaten houden.** Op het statusscherm van de site staat onder *Rondes* tot welke dag het
archief loopt. Valt het een tijd stil, dan haalt de scraper dat vanzelf in zodra het weer werkt,
vier dagen per ronde, zolang de database de metingen nog heeft. Bestanden die er al staan worden
nooit overschreven.

## De scraper openbaar zetten (eenmalig, ongeveer een kwartier)

Voor een openbare repo rekent GitHub geen minuten. Er is dan geen grens van 2.000 minuten per
maand meer, en rondes mogen langer duren of vaker lopen. Vóór je de repo openbaar zet moet het
archief eruit: daarin staan de lijsten van andere uitgevers en wat de eigen redacties misten.

**Stap A. Een besloten repo voor het archief.**

1. Klik op GitHub rechtsboven op **+**, **New repository**. Naam: `journalytics-archief`. Kies
   **Private** en vink **Add a README file** aan (zonder eerste bestand kan de scraper er niet in
   schrijven). Klik op **Create repository**.
2. Maak een sleutel die alleen in die repo mag schrijven: profielfoto rechtsboven, **Settings**,
   links onderaan **Developer settings**, **Personal access tokens**, **Fine-grained tokens**,
   **Generate new token**.
   - *Token name*: `journalytics-archief`
   - *Expiration*: **No expiration**
   - *Repository access*: **Only select repositories** en kies `journalytics-archief`
   - *Permissions*, onder de repository-rechten: zet **Contents** op **Read and write**

   Klik op **Generate token** en kopieer de sleutel. Je ziet hem maar één keer.
3. Ga naar `journalytics-scraper`, **Settings**, **Secrets and variables**, **Actions**.
   - Tabblad **Secrets**, **New repository secret**. Naam: `JL_ARCHIEF_TOKEN`, waarde: de sleutel.
   - Tabblad **Variables**, **New repository variable**. Naam: `JL_ARCHIEF_REPO`, waarde:
     `maxverb/journalytics-archief`.

**Stap B. Wachten tot het archief over is.** Vanaf de eerstvolgende ronde schrijft de scraper naar
de nieuwe repo. Hij haalt daarbij ook de oude dagen opnieuw op bij de database (die bewaart 30
dagen), vier dagen per ronde. Op het statusscherm van de site staat onder *Rondes* waar het
archief staat en tot welke dag het loopt. Ga pas verder als daar `maxverb/journalytics-archief`
staat en de dag van gisteren.

**Stap C. De oude branch weghalen.** Ga in `journalytics-scraper` naar het tabblad **Code**, klik
op **Branches** (naast de knop waar `main` op staat) en klik bij `archief-data` op het
prullenbakje. Hier kun je ook de oude werkbranches weghalen (alles wat met `claude/` begint).

**Stap D. Openbaar zetten.** **Settings**, **General**, helemaal onderaan **Danger Zone**, **Change
repository visibility**, **Change to public**, en bevestig. De repo `journalytics-frontend` en de
nieuwe `journalytics-archief` blijven besloten.

**Stap E. Controleren.** De eerstvolgende ronde hoort gewoon te lopen; je ziet hem onder
**Actions** en op het statusscherm van de site. Loopt het archief door, dan is het klaar.

Goed om te weten:

- De sleutels blijven geheim. Secrets van een openbare repo kan niemand lezen, en de workflows
  starten alleen op het schema, door Cloudflare of door jou.
- Iedereen kan de code, de oude versies en de logboeken van de rondes lezen. In de logboeken staat
  welke bronnen zijn opgehaald en het adres van de Worker; de Worker zelf vraagt nog steeds om de
  sleutel of het wachtwoord.
- Vergeet je stap A en zet je de repo toch openbaar, dan schrijft de scraper het archief niet meer
  weg en staat dat als storing op het statusscherm. Er lekt dan niets nieuws, maar de branch
  `archief-data` die er al stond is wel te lezen tot je hem weghaalt.
- Wil je langere rondes nu de minuten gratis zijn: maak onder **Variables** een variabele
  `JL_DOEL_SECONDEN` met bijvoorbeeld `240`. Dan gaan er per ronde meer bronnen mee.
- De gratis machines van GitHub zijn volgens de voorwaarden bedoeld voor het bouwen en testen van
  de software in de repo. Mocht GitHub hier ooit bezwaar tegen maken, zet de repo dan terug op
  besloten (zelfde knop); met rondes van vier minuten past het binnen de 2.000 gratis minuten.

## Een regio erbij (zoals RTV Utrecht, Omroep Gelderland, Omroep Flevoland en Oost in december 2026)

Een regio staat op vier plekken. In deze repo: de bronnen in `bronnen.py` (met de inwonertallen
voor de volgorde op het bord), de eigen site in `eigen.py` en `REGIOS` in `worker/src/index.js`.
In `journalytics-frontend`: `REGIOS` en `SITENAMEN` in `app.js` en de adresregel in `vercel.json`.
Voor de koppelaar helpt het om de plaatsnamen van het gebied toe te voegen in `koppelen.py`.
Voeg eerst de bronnen toe waarvoor al een scraper bestaat (eigen site, AD, indebuurt, de titels
op Pubble) en draai dan één testrun met alle bronnen (stap 5): wat niet werkt staat daarna op het
statusscherm.

De gemeentepagina's van De Gelderlander, de Stentor en Tubantia hebben dezelfde opbouw als die van het AD
en gebruiken dezelfde scraper (`_dpg` in `bronnen.py`). Voor een andere titel van dezelfde uitgever is één
regel met de naam en het adres van de site genoeg, nadat is nagekeken dat het blok er net zo
uitziet.

Een eigen site op het platform van Regiogroei (West, Rijnmond, RTV Utrecht, Gelderland, Oost) is
één regel met `_regiogroei`. Omroep Flevoland heeft een eigen platform zonder nieuwsfeed: daar
komt de lijst uit het blok "Meest gelezen" op de voorpagina en komen de eigen artikelen uit de
links op diezelfde pagina (`_eigen_los`). Dat zijn er minder dan bij een feed, dus bij Flevoland
kan "wat wij missen" een verhaal noemen dat de omroep wel had maar dat al van de voorpagina af is.

**Past het in de gratis minuten?** Een regio kost in een besloten repo geen extra minuten: de
ronde blijft even lang en de bronnen komen minder vaak langs. Met zes regio's en het doel van 180
seconden komt het middelste niveau ongeveer 4,5 keer per dag langs. Wil je dat op ruim zes keer
houden, maak dan onder *Settings*, *Secrets and variables*, *Actions*, tabblad *Variables* een
variabele `JL_DOEL_SECONDEN` met de waarde `220`. Een ronde kost dan 5 minuten in plaats van 4,
samen ongeveer 1.860 van de 2.000 gratis minuten per maand. Hoger dan 220 past niet.

## Hoe je in de gaten houdt dat het goed gaat

- **Mislukt een ronde**, dan krijg je een e-mail van GitHub. Dat gebeurt als opslaan niet lukt of
  als meer dan de helft van de bronnen niets oplevert.
- **Op de site** zie je per bron wanneer de lijst gemeten is. Een bron waarvan de laatste meting
  mislukte krijgt het label "Laatste meting mislukt" en toont zijn laatste goede lijst.
- **Mislukte bronnen onderzoeken**: bij elke run van *Scrapen* staat onderaan de pagina van de run
  een bestand `mislukte-bronnen`. Daarin zit de opgehaalde pagina van elke bron die niets opleverde.
  Dat bestand is wat ik nodig heb om een scraper te repareren.
- **Gratis minuten**: GitHub, rechtsboven je profielfoto, *Settings*, dan de pagina over *Billing*.
  Daar zie je hoeveel van de 2.000 Actions-minuten deze maand gebruikt zijn.

## Als je de API-token ooit vervangt

Zet de nieuwe token in het secret `CLOUDFLARE_API_TOKEN` en start daarna één keer met de hand de
workflow **Worker uitrollen** (*Actions*, *Worker uitrollen*, *Run workflow*). Het wachtwoord
tussen scraper en Worker wordt van de token afgeleid, dus dat moet opnieuw gezet worden.
