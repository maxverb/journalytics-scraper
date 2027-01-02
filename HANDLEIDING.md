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

## Een wachtwoord per omroep

Elke omroep kan een eigen wachtwoord krijgen. Daarmee ziet een redactie de lijsten van alle
omroepen, maar kansen en "wat wij missen" alleen van zichzelf. Jij maakt de wachtwoorden als
beheerder.

1. Maak bij de [secrets](https://github.com/maxverb/journalytics-scraper/settings/secrets/actions)
   het secret `JOURNALYTICS_BEHEER`: een nieuw wachtwoord van minstens 14 tekens, alleen voor jou.
   Het moet een ander zijn dan `JOURNALYTICS_WACHTWOORD`.
2. Start *Actions*, *Worker uitrollen*, *Run workflow* en wacht op het groene vinkje.
3. Log op journalytics.nl uit (onderaan bij de instellingen) en weer in met dat nieuwe wachtwoord.
   Bij de instellingen staat nu het onderdeel **Beheer**.
4. Klik bij een omroep op **Kies wachtwoord**, typ er een van minstens 10 tekens, sla het op en stuur
   het naar die redactie. Neem niet de naam van de omroep: dat raadt een ander zo. Het is daarna
   nergens terug te lezen. Kwijt? Dan kies je een nieuw. Meer omroepen mogen hetzelfde
   wachtwoord hebben: wie ermee inlogt kiest dan zijn omroep, en kan dus ook een van de andere kiezen.
5. Heeft elke omroep er een, zet dan bij Beheer het gedeelde wachtwoord uit. Tot dat moment blijft
   het voor iedereen werken, en ziet wie daarmee inlogt nog alles van iedereen.

Een nieuw wachtwoord of **Trek in** logt binnen een minuut of twee iedereen van die ene omroep uit;
de andere merken niets. Verander je `JOURNALYTICS_BEHEER` en rol je opnieuw uit, dan moet alleen de
beheerder opnieuw inloggen. Vervang je de API-token van Cloudflare, dan moet iedereen opnieuw
inloggen en kies je bij Beheer voor elke omroep opnieuw een wachtwoord (dat mag hetzelfde zijn).

## Rondes laten starten door Cloudflare (eenmalig, ongeveer vier minuten)

GitHub kan een workflow zelf op een schema starten, maar slaat geplande runs geregeld over. Op
9 december 2026 startte er van de tien geplande rondes één. Daarom start de Worker bij Cloudflare
de rondes: elke tien minuten kijkt hij of het tijd is, en zo ja start hij de workflow *Scrapen*.
Daarvoor heeft hij één sleutel nodig.

Er start elk uur een ronde, dag en nacht. Tussen de ronde van middernacht en 06:00, Nederlandse tijd,
is het **nachtpauze**: een ronde haalt dan alleen de snelle bronnen op en vergelijkt niets met onze
eigen artikelen, en de reserve van GitHub springt niet in. Met de hand een ronde starten kan altijd;
met *Alle bronnen in één keer* is dat ook 's nachts een volledige ronde.

**Wordt het te veel voor de gratis database?** De scraper remt vanzelf
(`remStand` in `worker/src/klok.js`). Vanaf 70 procent van wat er per dag gratis is, of eerder als het
overdag te hard gaat, vallen de rondes van 10:00 en 14:00 weg (twee zware, zodat de
avond heel blijft), vanaf 78 procent loopt er een ronde om de twee uur, en vanaf
85 procent stopt hij tot de telling om 01:00 opnieuw begint (in de zomer 02:00). Na een dag boven
de 80 procent blijven 10:00 en 14:00 de hele volgende dag weg. De site blijft dan werken met de laatste
lijsten en zegt erbij dat het verversen stilligt en tot wanneer (`stilstand` in `worker/src/klok.js`). Boven de 80 procent komt er een melding. Gebeurt het vaker, haal dan in `bronnen.py`
bij `VAAKST` een omroep weg. Een ronde die je zelf start wordt niet geremd.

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

Op het eerstvolgende uur waarop er een ronde hoort te zijn start de eerste ronde. Op het statusscherm van de site staat onder
*Rondes* wie de rondes start en of de laatste start lukte. Weigert GitHub de sleutel ooit, dan
staat dat daar; maak dan een nieuwe sleutel en herhaal stap 2 en 3.

**Staat er "GitHub geeft 403"?** Dan mag de sleutel de workflow wel lezen maar niet starten: het
recht *Actions* staat op *Read-only*. Open de sleutel onder *Developer settings*, zet *Actions* op
**Read and write** en sla op. De sleutel zelf verandert daar niet van. De workflow *Worker
uitrollen* controleert dit sinds 22 december 2026 ook zelf.

Het schema van GitHub zelf blijft als reserve aan staan. Een run daaruit doet alleen iets als
Cloudflare een ronde gemist heeft: de laatste ronde is dan meer dan 135 minuten geleden en het is
geen nachtpauze. Anders slaat hij zichzelf over (dat kost een enkele minuut).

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
- `mislukt/2026/2026-12-09.csv`: welke bron wanneer geen lijst gaf, en waarom
- `LEESMIJ.md`: uitleg van de kolommen

**In de gaten houden.** Op het statusscherm van de site staat onder *Rondes* tot welke dag het
archief loopt. Valt het een tijd stil, dan haalt de scraper dat vanzelf in zodra het weer werkt,
vier dagen per ronde, zolang de database de metingen nog heeft. Bestanden die er al staan worden
nooit overschreven.

## De scraper openbaar zetten (eenmalig, ongeveer een half uur)

Voor een openbare repo rekent GitHub geen minuten. Er is dan geen grens van 2.000 minuten per
maand meer, en rondes mogen langer duren of vaker lopen.

**Zet deze repo niet zelf om naar openbaar.** In de oude versies van de code staan dingen die niet
naar buiten horen (een oud cookiebestand, oude scrapers), en die blijven leesbaar via oude commits
en pull requests, ook als je de branches weghaalt. In plaats daarvan maak je een nieuwe, openbare
repo met alleen de code van nu en zonder geschiedenis. De oude repo blijft besloten en wordt het
archief: daar staat de branch `archief-data` al, met alles wat tot nu toe bewaard is.

Na afloop heb je drie repo's:

| Repo | Zichtbaar | Wat erin staat |
|---|---|---|
| `journalytics-scraper` (nieuw) | openbaar | de code, hier lopen de rondes |
| `journalytics-scraper-oud` (de huidige) | besloten | de oude geschiedenis en het archief |
| `journalytics-frontend` | besloten | de site |

**Stap A. De oude repo opzij zetten.**

1. Ga naar `journalytics-scraper`, **Settings**, **General**. Verander bovenaan bij *Repository
   name* de naam in `journalytics-scraper-oud` en klik op **Rename**.
2. Vink op dezelfde pagina, direct onder de naam, **Template repository** aan.
3. Zet de rondes hier stil: **Settings**, **Actions**, **General**, kies **Disable actions** en
   klik op **Save**. Anders lopen er straks twee scrapers tegelijk.

**Stap B. De nieuwe repo maken.**

1. Ga naar de voorpagina van `journalytics-scraper-oud` en klik rechtsboven op de groene knop
   **Use this template**, **Create a new repository**.
2. *Repository name*: `journalytics-scraper`. Laat **Include all branches** uit staan. Kies
   **Public** en klik op **Create repository**.

De nieuwe repo heeft nu één commit met de code van vandaag. Geen oude versies, geen branches,
geen pull requests. Probeert GitHub al een ronde te starten voordat de sleutels er staan, dan
mislukt die met de melding dat de secrets ontbreken. Die e-mail kun je negeren.

**Stap C. De sleutels opnieuw zetten.** Sleutels gaan niet mee naar een nieuwe repo. Ga in de
nieuwe `journalytics-scraper` naar **Settings**, **Secrets and variables**, **Actions**.

| Secret | Waar je de waarde vandaan haalt |
|---|---|
| `CLOUDFLARE_ACCOUNT_ID` | hetzelfde Account ID als eerst (stap 1 van deze handleiding) |
| `CLOUDFLARE_API_TOKEN` | de token uit stap 1 als je die bewaard hebt; anders een nieuwe, op dezelfde manier gemaakt, waarna je de oude in Cloudflare weggooit |
| `JOURNALYTICS_WACHTWOORD` | het wachtwoord waarmee de redacties inloggen |
| `JOURNALYTICS_BEHEER` | het wachtwoord van de beheerder, als je wachtwoorden per omroep gebruikt |
| `START_TOKEN` | een nieuwe sleutel, zie hieronder |
| `JL_ARCHIEF_TOKEN` | een nieuwe sleutel, zie hieronder |

De twee GitHub-sleutels maak je onder je profielfoto, **Settings**, **Developer settings**,
**Personal access tokens**, **Fine-grained tokens**, **Generate new token**. Kies bij allebei
*Expiration*: **No expiration** en *Repository access*: **Only select repositories**.

- `START_TOKEN` (hiermee start Cloudflare de rondes): kies de repo `journalytics-scraper` en zet
  onder de repository-rechten **Actions** op **Read and write**.
- `JL_ARCHIEF_TOKEN` (hiermee schrijft de scraper het archief): kies de repo
  `journalytics-scraper-oud` en zet **Contents** op **Read and write**.

Kopieer elke sleutel meteen naar het secret; je ziet hem maar één keer. De oude sleutels met
dezelfde namen kun je daarna op dezelfde pagina weggooien.

Maak tot slot op het tabblad **Variables** de variabele `JL_ARCHIEF_REPO` met de waarde
`maxverb/journalytics-scraper-oud`. Had je in de oude repo `JL_DOEL_SECONDEN` gezet, zet die
hier dan ook.

**Stap D. Uitrollen en controleren.**

1. Ga naar **Actions**, **Worker uitrollen**, **Run workflow**. Dat zet het wachtwoord tussen
   scraper en Worker opnieuw en vertelt Cloudflare dat de rondes voortaan in deze repo starten.
   De Worker en de database blijven dezelfde, dus de site merkt hier niets van.
2. Start daarna één ronde met de hand: **Actions**, **Scrapen**, **Run workflow**.
3. Kijk op het statusscherm van de site onder *Rondes*: de ronde hoort er te staan, bij
   *Rondes starten* geen storing, en bij *Archief* de repo `maxverb/journalytics-scraper-oud`.

Tot stap D klaar is komen er geen nieuwe metingen binnen. De site blijft werken en toont de
laatste lijsten.

Goed om te weten:

- De sleutels blijven geheim. Secrets van een openbare repo kan niemand lezen, en de workflows
  starten alleen op het schema, door Cloudflare of door jou.
- Iedereen kan de code en de logboeken van de rondes lezen. In de logboeken staat welke bronnen
  zijn opgehaald, hoeveel verhalen er gevonden zijn en het adres van de Worker. Koppen van
  verhalen die een redactie mist staan er niet in. De Worker zelf vraagt nog steeds om de
  sleutel of het wachtwoord.
- Het bestand `mislukte-bronnen` bij een run (de opgehaalde pagina van een bron die niets
  opleverde) kan iedereen met een GitHub-account vijf dagen lang downloaden.
- Zoekmachines en AI-crawlers kunnen een openbare repo lezen. De site zelf blijft achter het
  wachtwoord en buiten de zoekmachines; de bronnenlijst en deze handleiding niet.
- Het archief wordt nooit naar een openbare repo geschreven. Vergeet je `JL_ARCHIEF_REPO`, dan
  schrijft de scraper niets weg en staat dat als storing op het statusscherm. De database bewaart
  30 dagen, dus er is ruim tijd om het te herstellen zonder een dag te missen.
- Een ronde mag sinds 25 december 2026 bijna zeven minuten bronnen toevoegen (`JL_DOEL_SECONDEN`, zonder
  variabele 450). Heb je de variabele zelf ooit op een lager getal gezet, haal hem dan weg.
- Een pull request van een onbekende start hier geen workflows met sleutels: `Scrapen` en
  `Worker uitrollen` lopen alleen op het schema, na een wijziging op `main` of met de hand.
- De gratis machines van GitHub zijn volgens de voorwaarden bedoeld voor het bouwen en testen van
  de software in de repo. Mocht GitHub hier ooit bezwaar tegen maken, zet de nieuwe repo dan op
  besloten (**Settings**, **General**, **Danger Zone**); met rondes van vier of vijf minuten past
  het binnen de 2.000 gratis minuten.

## Bronnen van één uitgever uitzetten

Elke bron heeft een *concern*: wie hem uitgeeft. Alle bronnen van één concern zet je in één keer
uit, zonder code of pull request:

1. Ga naar `journalytics-scraper`, **Settings**, **Secrets and variables**, **Actions**, tabblad
   **Variables**.
2. Maak de variabele `JL_UIT` (of pas hem aan) met als waarde wat uit moet, gescheiden door
   komma's. Bijvoorbeeld `dpg`, of `dpg, mediahuis`, of een losse bron zoals `ad_delft`.

Vanaf de eerstvolgende ronde worden die bronnen niet meer opgehaald, verdwijnen hun blokken van
de site en staan ze op het statusscherm als uitgezet. Maak de variabele leeg en ze komen bij de
eerstvolgende ronde terug. Wil je niet op de ronde wachten, start er dan een met de hand.

| Waarde | Wat er uit gaat |
|---|---|
| `dpg` | alle gemeentepagina's van het AD, De Gelderlander, de Stentor, Tubantia en de PZC, en indebuurt |
| `mediahuis` | het Leidsch Dagblad, het Dagblad van het Noorden, De Limburger en Sikkom |
| `rodi`, `bdu`, `hetkontakt`, `digitaaldagblad`, `lokaal24` | de titels van die keten |
| een `site_id`, zoals `wos_nl` | die ene bron |

De naam van het concern mag ook (`DPG Media`). Staat er iets in dat geen uitgever of bron is, dan
meldt het statusscherm dat. De `site_id` van een bron staat in `bronnen.py`.

Wat al opgeslagen was blijft in de database tot de bewaartermijn van 30 dagen het opruimt, maar is
op de site niet meer te zien. Het archief in de besloten repo bewaart wat er tot dan toe in stond.

## Het taalmodel bij "wat wij missen" uit- of aanzetten

Een taalmodel kijkt mee of wij een verhaal ook hebben (zie `README.md`). Uitzetten
gaat met een variabele, op dezelfde plek als `JL_UIT` hierboven: maak `JL_TAALMODEL` met de waarde
`uit`. Vanaf de eerstvolgende ronde geldt weer alleen de vergelijking op woorden. Haal de variabele weg
en het model doet weer mee bij alle omroepen. Alleen een paar omroepen: noem ze, bijvoorbeeld
`west,rijnmond`.

Het model draait op de gratis machines van GitHub, zonder daglimiet. Dat is gratis zolang de repo
openbaar is; maak je hem besloten, zet het model dan eerst uit. Hoeveel verhalen het beoordeelde en
hoeveel er nog wachten staat in het verslag van de workflow *Taalmodel* onder *Actions*.

## Snel "Hebben we" uit- of aanzetten

Elke vijf minuten kijkt de workflow *Snel hebben we* of er op onze eigen sites iets nieuws staat, en zet
hij het vinkje bij een verhaal dat wij nu ook hebben (zie `README.md`). Hij gebruikt dezelfde sleutel als
het starten van de rondes, dus zonder die sleutel doet hij niets. Uitzetten: maak op dezelfde plek de
variabele `JL_SNEL` met de waarde `uit`. Onder *Actions* staan per dag ruim tweehonderd korte runs; dat hoort zo.

## Een regio erbij

De regio's staan op één plek: `worker/src/regios.json`. De scraper leest dat bestand (`regios.py`),
de Worker ook, en de site vraagt de Worker welke regio's er zijn. Alle dertien regionale omroepen
staan er al in. Een regio krijgt een bord zodra er bronnen voor zijn; tot dan toont de site hem
niet.

Een omroep aansluiten gaat zo:

1. **De eigen site.** Vul in `regios.json` bij de regio onder `eigen` de `site_id`, de naam en het
   adres in. Een eigen site op het platform van Regiogroei (West, Rijnmond, RTV Utrecht,
   Gelderland, Oost, Zeeland, Noord, Drenthe, L1) is daarna één regel met `_regiogroei` in
   `bronnen.py`. Staat de lijst "Meest gelezen" niet op de voorpagina, geef dan met `scrape_url`
   de pagina mee waar hij wel staat (bij Zeeland, Noord en Drenthe is dat `/net-binnen`). Geef
   een nieuwe omroep ook een eigen `uitgever`, zoals `regiogroei_zeeland`: elke omroep nummert
   zijn eigen artikelen, en zo valt een nummer nooit samen met dat van een andere omroep. Een site met een eigen
   platform, zoals Omroep Flevoland en Omroep Brabant, krijgt een regel met `_eigen_los` en een functie in
   `sites/platforms.py` die het blok "Meest gelezen" vindt. Heeft zo'n
   site geen RSS, kijk dan in `robots.txt` of er een nieuws-sitemap is en zet die als `"feed"` in
   `regios.json` (zoals bij Omroep Flevoland). Is er ook geen sitemap, dan komen de eigen artikelen
   alleen van de voorpagina, en kan "wat wij missen" een verhaal noemen dat de omroep wel had.

   Voor de vergelijking leest de scraper van elk eigen artikel ook de intro en de trefwoorden: uit
   de feed, en anders van de artikelpagina. Daar hoef je niets voor te doen. Heeft de omroep wel
   een feed maar op een ander adres dan `/rss/index.xml`, `/rss` of `/feed`, zet dat adres dan
   bij de site als `"feed": "https://..."`. De proefronde laat bij "Eigen artikelen" zien wat er
   gevonden is: waar de feed staat en hoeveel artikelen een intro hebben.

   Toont de omroep zelf nergens een lijst (Omrop Fryslân), vul dan alleen `regios.json` in en maak
   geen bron. "Wat wij missen" werkt dan gewoon, er is alleen geen blok van de eigen site. Met
   `"paginas": ["https://..."]` geef je pagina's op die naast de feed altijd gelezen worden. Met `"pauze": 7` wacht de scraper
   zeven seconden tussen twee artikelpagina's van die site (NH Nieuws en AT5), en leest hij er per ronde
   hooguit acht.
2. **De bronnen** in `bronnen.py`, in `_bouw` onder de regio:
   - gemeentepagina's van een dagblad van DPG Media: een lijst met `(slug, naam)` en één regel met
     `_dpg`. De titels staan in `DPG_TITELS`. Bestaat een gemeentenaam twee keer in het land
     (Bergen), geef dan een derde veld mee: `('bergen', 'Bergen', 'bergen-nh')`;
   - de voorpagina van een krant van Mediahuis: één regel met `_mediahuis`. Bedient de krant twee
     provincies (het Dagblad van het Noorden), dan wordt hij één keer opgehaald en met `_ook_in`
     ook op het tweede bord gezet;
   - indebuurt: `_indebuurt`; titels op Pubble: `_pubble`, `_rodi`, `_bdu` of `_kontakt`.
3. **De inwonertallen** van de gemeenten in `INWONERS`, in duizendtallen. Die bepalen de volgorde
   op het bord.
4. **Een proefronde**, vóór de bronnen op het bord komen. Zie het hoofdstuk hieronder.

Voor de koppelaar helpt het om de plaatsnamen van het gebied toe te voegen in `koppelen.py`. In
`journalytics-frontend` hoeft niets te gebeuren, behalve als je de omroep een eigen kleur of
beeldmerk wilt geven.

**Hoe lang mag een ronde duren?** Sinds de repo openbaar is rekent GitHub geen minuten. Een
ronde blijft bronnen toevoegen tot `JL_DOEL_SECONDEN` (standaard 450, genoeg voor alle dertien
omroepen) en stopt hoe dan ook na tien minuten. Heb je
de variabele zelf ooit op een lager getal gezet, haal hem dan weg onder *Settings*, *Secrets and
variables*, *Actions*, tabblad *Variables*. Op het statusscherm staat onder *Rondes* hoe lang een ronde duurt en of er bronnen
blijven liggen; duurt een ronde langer dan negen minuten, dan krijg je een melding.

**Hoeveel mag er geschreven worden?** Dat is de krapste grens. Cloudflare geeft gratis 100.000
geschreven rijen per dag en weigert daarboven de rest van de dag alles, ook het lezen. Op het
statusscherm staat onder *Rondes* bij *Geschreven rijen* hoeveel het er per dag zijn. Kijk daar
een dag na het aansluiten van een omroep naar; vanaf 80.000 krijg je een melding. Zie het
hoofdstuk over geschreven rijen in `README.md` voor wat een bron kost.

## Proefronde: nieuwe bronnen proberen zonder iets op te slaan

Een proefronde leest een stel bronnen één keer en slaat niets op. Je ziet per bron of de lijst
gevonden wordt, hoeveel verhalen erin staan en hoe lang het duurde. Onderaan staat wat de bronnen
een gewone ronde kosten, in seconden en in rijen per dag. De uitkomst staat op de pagina van de
run, onder *Summary*.

- **Vanzelf bij een pull request.** Komt een pull request aan `bronnen.py`, `regios.json` of de
  scrapers, dan start de workflow *Proefronde* en leest hij de nieuwe en veranderde bronnen. Is
  er aan de scrapers zelf gewerkt, dan gaat er een steekproef van bestaande bronnen mee. Een rood
  kruis bij het pull request betekent dat een nieuwe bron een storing geeft: nog niet samenvoegen.
  "Geen lijst op de pagina" is geen storing.
- **Met de hand.** *Actions*, *Proefronde*, *Run workflow*. Kies bij *Use workflow from* de branch
  waarop de bronnen staan en vul een regio in (`brabant`) of losse bronnen (`ad_delft,wos_nl`).
  Bij een regio worden ook de eigen artikelen van de omroep geprobeerd.

Een proefronde gebruikt geen sleutels en kost niets. Hij leest hooguit 250 bronnen per keer.

## Alarm: een e-mail als er iets stilvalt

De Worker bij Cloudflare kijkt elke tien minuten of er iets mis is. Is dat zo, dan krijg je een
e-mail van GitHub: de workflow *Bewaking* mislukt dan met opzet, en GitHub mailt een mislukte run
naar de eigenaar van de repo. De melding staat in de mail als de naam van de mislukte stap.

Je krijgt een melding als:

- er overdag ruim drie en een half uur geen ronde is binnengekomen (de nachtpauze telt niet mee);
- GitHub de sleutel weigert waarmee Cloudflare rondes start;
- in één ronde tien of meer bronnen een storing geven en dat een vijfde of meer van de ronde is;
- één site twee rondes achter elkaar bijna niets meer levert (de opmaak is veranderd of de site
  weigert de scraper);
- een eigen site of de pagina van een grote stad al een dag geen lijst geeft;
- het archief twee dagen of langer niet is weggeschreven;
- een ronde langer dan negen minuten duurt, of de database voor 80 procent vol is;
- er op één dag 80 procent of meer is gebruikt van wat Cloudflare gratis laat lezen (5 miljoen
  rijen per dag) of schrijven (100.000 per dag). Boven de grens is de site de rest van de dag
  leeg en mislukt elke ronde, tot 01:00;
- het taalmodel al een halve dag niet antwoordt;
- een eigen site van een omroep drie rondes achter elkaar niets oplevert, of een etmaal niets nieuws
  (Den Haag FM: twee etmalen);
- het snelle vinkje "Hebben we" overdag een uur stilstaat, of bij een omroep anderhalf uur
  achter elkaar mislukt;
- het taalmodel tussen twee rondes drie keer of vaker startte en in twee uur nooit zijn werk
  afmaakte.

Een probleem dat blijft wordt herhaald: stilstand elke zes uur, de rest één of twee keer per dag.
Op het statusscherm van de site staat onder *Rondes* wat er open staat en wanneer het gemeld is.

De workflow start op twee manieren. De Worker start hem zodra er iets te melden is. Daarnaast
start GitHub hem elk uur zelf: dat is de tweede weg, voor als GitHub de sleutel van Cloudflare
weigert. GitHub slaat geplande runs geregeld over, dus langs die weg kan een melding een paar uur
later komen. Liggen Cloudflare en GitHub Actions er allebei uit, dan komt er geen mail.

**Eenmalig controleren dat de mail aankomt.**

1. Kijk bij GitHub onder je profielfoto, *Settings*, *Notifications*, helemaal onderaan bij
   *System*, *Actions*: daar moet *Email* aan staan. *Only notify for failed workflows* mag aan
   blijven.
2. Ga in de repo naar *Actions*, *Bewaking*, *Run workflow*, zet het vinkje *Proefmelding* aan en
   klik op *Run workflow*. De run wordt rood en binnen een paar minuten hoor je een e-mail te
   krijgen met de regel "Proefmelding: het alarm van Journalytics werkt".

## Hoe je in de gaten houdt dat het goed gaat

- **Valt er iets stil**, dan krijg je een e-mail. Zie het hoofdstuk Alarm hierboven.
- **Mislukt een ronde**, dan krijg je ook een e-mail van GitHub. Dat gebeurt als opslaan niet lukt
  of als meer dan de helft van de bronnen niets oplevert.
- **Op de site** zie je per bron wanneer de lijst gemeten is. Een bron waarvan de laatste meting
  mislukte krijgt het label "Laatste meting mislukt" en toont zijn laatste goede lijst.
- **Mislukte bronnen onderzoeken**: bij elke run van *Scrapen* staat onderaan de pagina van de run
  een bestand `mislukte-bronnen`. Daarin zit de opgehaalde pagina van elke bron die niets opleverde.
  Dat bestand is wat ik nodig heb om een scraper te repareren.
- **Minuten bij GitHub**: een openbare repo kost geen Actions-minuten. Staat de scraper ooit weer
  in een besloten repo, dan zie je het verbruik onder je profielfoto, *Settings*, *Billing*.

## Als je de API-token ooit vervangt

Zet de nieuwe token in het secret `CLOUDFLARE_API_TOKEN` en start daarna één keer met de hand de
workflow **Worker uitrollen** (*Actions*, *Worker uitrollen*, *Run workflow*). Het wachtwoord
tussen scraper en Worker wordt van de token afgeleid, dus dat moet opnieuw gezet worden.
