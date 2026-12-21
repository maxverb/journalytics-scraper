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

## Daarna opruimen (hoeft niet vandaag)

- **Railway**: verwijder het oude project en zeg het abonnement op, anders blijf je betalen.
- **Supabase**: verwijder het oude Journalytics-project. De sleutel daarvan staat nog in de
  git-geschiedenis van `journalytics-frontend`, dus het project weggooien is de veiligste oplossing.
- **Vercel**: niets. De oude site blijft staan tot de nieuwe klaar is.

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

## Het archief (je hoeft er niets voor te doen)

De database bewaart metingen 30 dagen. Om later te kunnen terugkijken zet de scraper elke
afgeronde dag als CSV op een eigen branch van deze repo, `archief-data`. Dat gaat vanzelf, aan
het eind van elke ronde, met de toegang die GitHub de run zelf meegeeft. Er is geen sleutel en
geen aparte repo voor nodig en het kost geen extra minuten.

**Waar je het vindt.** Open de repo op GitHub, klik linksboven op de knop waar `main` op staat en
kies `archief-data`. Alles in één keer downloaden kan met de groene knop **Code**, **Download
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
