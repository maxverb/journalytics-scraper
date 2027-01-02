# Journalytics

Volgt de meest-gelezen-lijsten van de directe concurrenten van de regionale omroepen. Nu zijn dat
Omroep West, Rijnmond, RTV Utrecht, Omroep Gelderland, Omroep Flevoland, RTV Oost en sinds
25 december 2026 Omroep Zeeland, RTV Noord, RTV Drenthe, L1, Omroep Brabant, Omrop Fryslân en NH Nieuws (met AT5):
gemeentepagina's van het AD, De Gelderlander, de Stentor, Tubantia, de PZC, het Eindhovens Dagblad,
het Brabants Dagblad en BN DeStem, Het Parool, indebuurt, titels van Mediahuis, lokale omroepen,
huis-aan-huisbladen, weekkranten en alleen-online titels, plus de eigen sites als referentie.
Samen 702 bronnen in dertien regio's (west 66, rijnmond 65, utrecht 59, gelderland 94, flevoland 15,
oost 48, nh 101, brabant 121, zeeland 23, fryslan 29, noord 19, drenthe 19, l1 43). Omrop Fryslân heeft zelf
geen meest-gelezen-lijst: zijn artikelen doen alleen mee in "wat wij missen".

Alles draait op gratis diensten. **Aanzetten: zie [HANDLEIDING.md](HANDLEIDING.md).**

## Hoe het in elkaar zit

| Onderdeel | Waar | Wat het doet |
|---|---|---|
| Scraper | GitHub Actions, elk uur een ronde | Haalt de pagina's op (zonder browser waar dat kan) en leest de lijsten |
| Worker | Cloudflare | Ontvangt de lijsten, levert ze aan de site, cachet de antwoorden |
| Database | Cloudflare D1 | Bewaart 30 dagen, wordt elke nacht opgeschoond |
| Site | Vercel, journalytics.nl | Staat in de repo `journalytics-frontend`; leest uit de Worker na inloggen |

**Ritme: drie niveaus.** De scraper draait elk uur, dag en nacht. Tussen de ronde van
middernacht en 06:00, Nederlandse tijd, is het nachtpauze: een ronde haalt dan alleen de snelle
bronnen op en slaat onze eigen artikelen, het koppelen, de kansen en het taalmodel over. Elke andere ronde neemt de snelle bronnen en vult de rest van zijn tijd met de andere, te
beginnen bij wat het langst wacht:

| Niveau | Bronnen | Hoe vaak |
|---|---|---|
| `2u` snel | 81: de veertien eigen sites, 29 dagbladpagina's waarvan de lijst het vaakst verandert (onder andere Rotterdam, Den Haag, Utrecht, Nijmegen, Zwolle, Enschede, Eindhoven, Tilburg, Breda, Haarlem en Amsterdam van Het Parool; zie `SNEL`) en de WOS, en van West en Rijnmond ook de 37 bronnen die elders op midden zouden staan (`VAAKST`) | elke ronde |
| `8u` midden | 163: de meeste andere gemeentepagina's van de dagbladen van DPG, lokale omroepen, vijf kranten van Mediahuis (Noordhollands Dagblad, Leidsch Dagblad, Dagblad van het Noorden, De Limburger, Leeuwarder Courant) en tien titels met een lijst die steeds anders is (`WISSELEND`) en vijf van West en Rijnmond die vaker iets nieuws hebben dan twee keer per dag (`OM_DE_RONDE`) | om de ronde, vijf keer per dag; bij krappe tijd minstens drie keer |
| `24u` langzaam | 458: huis-aan-huisbladen, weekkranten, de meeste alleen-online titels, indebuurt, Sikkom en 137 gemeentepagina's waarvan de lijst zelden verandert, heel kort is of meestal ontbreekt (`TRAAG`) | ongeveer twee keer per dag |

De niveaus zijn een ondergrens. Na de snelle bronnen komt de rij van alle andere bronnen, op
volgorde van wachttijd in verhouding tot hun niveau: een AD-pagina die 6 uur wacht (driekwart van
zijn 8 uur) gaat voor een weekblad dat 12 uur wacht (de helft van zijn 24). De ronde werkt die rij
af tot zijn tijd op is. Zo raakt geen niveau achterop als de tijd krap is, en gaat er vanzelf meer
mee naarmate de bronnen sneller gaan. De Worker houdt bij wanneer elke bron voor het laatst is
geprobeerd (`/ingest/rooster`). Slaat GitHub een ronde over, dan loopt er niets scheef. Kan de
Worker het niet zeggen, dan valt de scraper terug op een vaste indeling op de klok. Welke bron op
welk niveau staat regel je in `bronnen.py` (`SNEL`, `TRAAG`, `_ritme` en `MIN_WACHT`).

Het middelste niveau gaat hooguit om de vier uur mee (`MIN_WACHT`), ook als er tijd over is, met
één uitzondering: om 08:00 gaat het altijd mee, zodat de lijsten vers zijn voor de
ochtendvergadering (`OCHTEND_UUR`). Dat is om 6, 8, 12, 16, 20 en 0 uur. Voor de kranten van
Mediahuis blijft het hooguit eens per vijfenhalf uur. Een extra ronde op een oneven uur bestaat dus
vooral uit de snelle bronnen, en koppelen en kansen lopen dan alleen voor de omroepen van de pilot (zie
"Gelezen en geschreven rijen"): op 28 december 2026, met 44 snelle bronnen, kostte zo'n ronde 650 tot
1.200 geschreven rijen en ongeveer 96.000 gelezen rijen, bijna allemaal voor het koppelen. De vuistregel is: vier of meer nieuwe verhalen per dag is
snel, anderhalf tot vier is midden, minder is langzaam. Zes pagina's (Alphen, Westland, Veenendaal,
Woerden, Almelo en Deventer) en WOS gingen naar snel, AD Leiden naar midden, tien online titels
(`WISSELEND`) van langzaam naar midden, drie lokale omroepen naar langzaam, en Den Haag Centraal
gaat één keer per dag mee (`DAGELIJKS`).

**Het ritme stelt zichzelf bij** (`ritme.py`). Elke nacht telt de scraper in het archief hoeveel nieuwe
verhalen elke bron de afgelopen week per dag kreeg, en schuift hem hooguit één niveau op of terug ten
opzichte van `bronnen.py`. Dat kost geen rijen in de database. Alleen metingen vanaf 4 januari 2027 tellen,
met minstens vijf dagen, dus de eerste bijstelling is op 9 januari. Onze eigen sites, Mediahuis, `DAGELIJKS` en
de bronnen van de pilot die door `VAAKST` elke ronde meegaan blijven zoals ze zijn. De uitkomst staat in het
archief (`ritme/ritme.json`). Uitzetten: de variabele `JL_RITME` op `uit`.

**Extra ronde bij groot nieuws.** Staat een onderwerp van hooguit zes uur oud in minstens drie lijsten van
minstens twee uitgevers (`is_groot` in `kansen.py`), dan start de Worker om half een extra ronde voor
alleen die regio (`extraRonde` in `worker/src/klok.js`): de snelle en middelste bronnen, onze eigen artikelen,
koppelen en kansen. Geen Mediahuis, geen taalmodel. Overdag, hooguit zes per dag, drie regio's tegelijk, en niet
als de rem aan staat.

Welke AD-pagina's snel of traag zijn volgt uit het archief. Op 10 en 11 december 2026 kregen
Delft en Gouda ruim acht nieuwe verhalen per dag in de lijst, evenveel als Den Haag en Rotterdam;
Noordwijk, Hillegom, Teylingen, Oegstgeest en Voorschoten hooguit één per twee dagen. In de week
van 14 tot en met 20 december toonde indebuurt in vier van de vijf metingen dezelfde verhalen en
kregen 48 gemeentepagina's minder dan anderhalf nieuw verhaal per dag; die staan sinds 22 december
op langzaam. Nagespeeld op die week had dat 14 van de 782 verhalen in die lijsten gekost. Geen
twee gemeenten toonden dezelfde lijst, dus elke pagina moet apart worden opgehaald.

**Wie de rondes start.** Niet GitHubs eigen schema (dat slaat geplande runs geregeld over) maar
de Worker: elke tien minuten kijkt `bewaakRondes` of het tijd is, en zo ja start hij de workflow
via de GitHub-API. Wanneer het tijd is staat in `worker/src/klok.js`: op de uren van `RONDE_UREN`,
later in dat uur als de ronde gemist is, en altijd buiten de nachtpauze als de vorige ronde 130
minuten of langer geleden is. Daarvoor is het secret `START_TOKEN` nodig; zie `HANDLEIDING.md`. Het schema in
`scrapen.yml` blijft als reserve staan; een run daaruit slaat over zolang de laatste ronde minder
dan 135 minuten geleden is (`JL_RESERVE_MINUTEN`) en in de nachtpauze (`klok.py`). 's Nachts wordt een gemiste ronde niet later ingehaald dan in de eerste veertig
minuten van hetzelfde uur.

**Uitzetten per uitgever.** Elke bron heeft een `concern` (DPG Media, Mediahuis, de keten van een
weekblad, of de bron zelf). De variabele `JL_UIT` van de repo zet alle bronnen van een concern in
één keer uit: de scraper haalt ze niet meer op en meldt de lijst elke ronde aan de Worker
(`POST /ingest/uit`), die ze uit `sites` haalt. Daarmee zijn ze weg van het bord en uit alles wat
daarvan is afgeleid. Zie `uitgezet` in `bronnen.py` en `HANDLEIDING.md`.

**Tijdsdoel.** Een ronde begint na `JL_DOEL_SECONDEN` (standaard 450) niet meer aan nieuwe
bronnen, op de snelle na. De variabele stel je in bij de repo, zonder de code aan te raken. Tot
25 december 2026 was het 180: dat kwam uit de tijd dat de repo besloten was en GitHub elke
begonnen minuut rekende. In een openbare repo zijn de minuten gratis. Voor 359 bronnen was
300 genoeg: met tien rondes komt het middelste niveau dan nagerekend ongeveer zes keer per dag langs en
het langzame 1,7 keer; met 180 seconden zou het middelste niveau op drie keer blijven steken en
bleven er elke dag bronnen liggen (zie `HANDLEIDING.md`). Brabant en Fryslân vragen volgens de
proefronde samen ongeveer 60 seconden per ronde extra; daarom werd het 400. Met de 52 bronnen uit de zoekronde van 25 december 2026 en die van NH Nieuws erbij komt een gewone ronde nagerekend op ongeveer 384 seconden; om lucht te houden voor een site die traag antwoordt is het doel nu 450. De 55 bronnen van 26 december 2026 kosten nagerekend ongeveer 25 seconden per ronde extra. Een bron die aan de beurt was (zijn 8 of 24 uur zijn om) en blijft liggen telt
als overgeslagen en staat de volgende ronde vooraan; een bron die nog kon wachten telt nergens
mee. Een testrun met alle bronnen heeft dat doel niet.

**Drie uitgevers tegelijk.** Een ronde haalt drie uitgevers naast elkaar op (`tegelijk.py`,
variabele `JL_TEGELIJK`; 1 = een voor een). Elke uitgever krijgt nog altijd één verzoek tegelijk: al
zijn pagina's lopen deze ronde door dezelfde browser, met de pauzes die er al waren. NH Nieuws en AT5 tellen
daarbij als één uitgever. De lijsten gaan intussen naar de Worker, zodat het ophalen daar niet op
wacht. DPG is de grootste met ruim de helft van de bronnen en bepaalt hoe kort een ronde kan: met de
tijden uit de rondes van 25 december 2026 nagerekend is het ophalen in de zwaarste rondes na 180 tot
235 seconden klaar. In een proef op GitHub (75 bronnen, 26 december) duurde een pagina van het AD 1,7
seconde, iets langer dan alleen; reken dus op ongeveer 280. Meer dan drie tegelijk scheelt niets meer.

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
opnieuw. Nieuws.nl laat het blok weg als een editie twee dagen niets nieuws plaatste (`te_oud` in
`sites/lijst.py`). Staat er wel een recent artikel en is het blok er niet, dan blijft het een storing.

**Wachtpagina.** Zet een site een wachtpagina of een controle voor de echte pagina ("Even
geduld...", "Just a moment..."), dan heeft die site zijn lijst wel, maar kreeg de scraper hem niet
te zien. Dat is een mislukte poging en geen "geen lijst": de melding begint dan met `NietBinnen`
en niet met `Niets gevonden`, zodat de site het blok laat staan met de laatst bekende lijst en
niet meldt dat de krant zelf geen lijst toont. De scraper omzeilt zo'n pagina niet. Hij geeft hem
zes seconden om vanzelf door te gaan (`JL_WACHTPAGINA_MS`) en stopt dan; een volgende
ronde probeert het opnieuw. Alleen de kranten van Mediahuis krijgen aan het eind van dezelfde ronde
nog één gewone tweede aanvraag. Van 22 tot en met 24 december 2026 kwam het Leidsch Dagblad vier van
de vijf keer pas daarbij door, op 25 december geen enkele keer. Van 26 tot en met 29 december was die
tweede aanvraag uitgezet om tijd te sparen. De herkenning zit in `browser.py`
(`is_wachtpagina`), voor de kranten van Mediahuis ook in `sites/mediahuis.py`.

**Cache.** Antwoorden van de Worker blijven in de Cloudflare-cache staan. Zodra een scrape-ronde
klaar is, leegt de Worker die cache, zodat de site meteen de nieuwe lijsten krijgt.

**Opschonen.** Elke nacht om 03:23 UTC gooit de Worker alles weg wat ouder is dan 30 dagen.
De termijn staat in `worker/wrangler.toml` (`BEWAAR_DAGEN`).

**Archief.** Wat de database weggooit blijft bewaard als CSV op de branch `archief-data`: per
afgeronde dag (Nederlandse tijd) een bestand met elke meting, een met de eigen artikelen, een met
hun intro's, een met wat de dagbladen als nieuw toonden (Net binnen) en een met de metingen die
niets opleverden, met de reden (`mislukt/`). De scraper doet dat aan het eind van elke ronde (`dagarchief.py`): hij kijkt welke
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

In dezelfde stap gaan ook **alle onderwerpen** mee die nu in de lijsten van de regio staan, dus ook
wat wij al hebben (`/api/onderwerpen`). Elk verhaal staat daar één keer in, met de lijsten waarin
het staat, of wij het hebben en zo ja welk verhaal van ons. De site maakt er het Nu-scherm ("wat
de regio nu leest") en het bord per verhaal van. De volgorde is hoe breed het nu gelezen wordt: de
punten van hieronder, maar zonder tijdfactor en zonder korting bij twijfel. Het zijn er per regio
hooguit 400; een regio met zestig bronnen heeft er rond de tweehonderd.

- *Bundelen.* Hetzelfde nieuws bij verschillende titels wordt één onderwerp, met dezelfde
  woordvergelijking als bij "wat wij missen". De drempel is streng: liever een onderwerp te
  weinig gebundeld dan twee verschillende op één hoop.
- *Punten.* Per lijst waarin een verhaal nu staat: wortel van het geschatte bereik van de bron,
  gedeeld door de wortel van de plek. Dat opgeteld over alle lijsten en alle verhalen van het
  onderwerp, waarbij de lijsten van één uitgever samen tellen als één titel (zie *Uitgevers*). Tot 36 uur na de eerste keer gezien tellen de punten vol, daarna 0,8, na 48 uur
  0,6 en na 60 uur 0,4. Bij twijfel of wij het hebben tellen ze half; hebben wij het zeker, dan
  valt het onderwerp van de lijst.
- *Uitgevers.* Eén verhaal van het AD staat vaak op veel gemeentepagina's. Dat is één keer nieuws
  dat breed gelezen wordt, geen negen keer nieuws. Lijsten van hetzelfde concern (`concern` in
  `bronnen.py`; alles van DPG is er één) tellen daarom als één titel met het bereik van die lijsten
  bij elkaar: negen gelijke lijsten zijn drie keer één lijst waard. Brengt een andere uitgever het
  onderwerp ook, dan tellen die punten er vol bij. Bij elk onderwerp staat `uitgevers` (het aantal
  uitgevers) naast `titels` (het aantal lijsten). Het verloop bij Experimenteel gebruikt de kale
  optelsum, zodat lopende lijnen geen knik krijgen.

- *Landelijk nieuws.* Een onderwerp dat elke titel in een landelijke rubriek heeft staan
  (binnenland, politiek, show) is geen kans. Sport en voetbal blijven wel staan, want daar zit ook
  het nieuws over de clubs uit de regio bij. Op het bord en in Nu ("wat de regio nu leest") blijft
  landelijk nieuws gewoon meetellen.

- *Winkels, horeca, wonen en uittips* tellen voor 0,4 mee: ze blijven staan, maar onder het
  nieuws. Te zien aan indebuurt, de rubriek of de kop; brengt een andere uitgever het ook, of staat
  er een nieuwswoord in de kop ("failliet", "politie"), dan telt het onderwerp gewoon vol.
- *Series.* Maakt een uitgever hetzelfde verhaal voor drie of meer gemeenten apart ("Stroomnet in
  Epe is rond etenstijd 62 procent drukker"), dan is dat samen één onderwerp met de punten van de
  zwaarste lijst, niet van alle lijsten bij elkaar. "Hebben we" geldt pas als dat bij minstens de
  helft van de koppen zo is. In Nu en op de tv ("wat de regio nu leest") telt een serie sinds
  29 december 2026 op dezelfde manier.

De redenen achter die keuzes staan bovenaan `kansen.py`. Het bereik per bron is een schatting
(`INWONERS` en `GEWICHT` in `bronnen.py`); wie betere cijfers heeft, past ze daar aan.

**Eén bron op twee borden.** De WOS schrijft over het Westland en over Maassluis en Hoek van
Holland en staat daarom bij West én bij Rijnmond. Hij wordt één keer opgehaald en onder een
tweede `site_id` (`wos_nl_rijnmond`) nog eens opgeslagen; zie `ook` in `bronnen.py`. Het oordeel
bij "wat wij missen" is daarom per artikel én per regio (tabel `oordelen`).

## Bestanden

- `bronnen.py`: de lijst met bronnen. Een bron toevoegen of weghalen doe je alleen hier.
- `regios.py`: de regio's, één per omroep. De lijst zelf staat in `worker/src/regios.json`.
- `klok.py`: de nachtpauze, voor de reserve van GitHub. De Worker heeft dezelfde regel in `klok.js`.
- `main.py`: draait één ronde en schrijft een samenvatting in GitHub Actions.
- `proefronde.py`: leest een stel bronnen één keer zonder iets op te slaan, voor nieuwe bronnen.
- `browser.py`: de gedeelde browser, cookiemeldingen, wachten tot de lijst er staat. De browser
  zegt wie hij is (`Journalytics/1.0` in de user-agent) en verbergt niet dat hij geautomatiseerd is.
- `licht.py`: haalt een pagina op zonder browser.
- `tegelijk.py`: verdeelt de uitgevers over de draden van een ronde en houdt het logboek leesbaar.
- `opslag.py`: stuurt de resultaten naar de Worker.
- `eigen.py`: verzamelt alle artikelen van de eigen sites (nieuwsfeed en voorpagina), met hun intro en
  trefwoorden voor de vergelijking.
- `netbinnen.py`: leest het blok "Net binnen" van de gemeentepagina's van de dagbladen.
- `koppelen.py`: zoekt bij elk verhaal van een concurrent het best passende eigen artikel.
- `taalmodel.py`: laat na een ronde een taalmodel meekijken met `koppelen.py`.
- `onderwerp.py`: geeft elk verhaal een onderwerp om op te filteren, met hetzelfde taalmodel.
- `universeel.py`: kiest uit de meest-gelezen-lijsten van alle omroepen de verhalen die elke regio zelf kan maken, met hetzelfde taalmodel.
- `snel.py`: zet tussen twee rondes door "Hebben we" bij verhalen, een paar minuten na publicatie.
- `dagarchief.py`: schrijft elke afgeronde dag als CSV naar de archief-repo.
- `kansen.py`: bundelt hetzelfde nieuws bij verschillende titels en rekent de kansenlijst uit, en de lijst van alle onderwerpen (elk verhaal één keer) voor het Nu-scherm en het bord per verhaal.
- `collega.py`: zoekt bij wat wij missen of een andere regionale omroep het al heeft.
- `experiment.py`: voor het onderdeel Experimenteel op de site: het verloop van elk onderwerp, de blijvers en wat er bij de buren speelt.
- `sites/`: AD-gemeente (ook De Gelderlander, de Stentor, Tubantia en de PZC), indebuurt,
  regiogroei-omroep en de titels van Mediahuis (Leidsch Dagblad, Dagblad van het Noorden,
  De Limburger, Sikkom) hebben een eigen bestand.
  Alle andere lokale sites delen `lijst.py`; waar het blok per platform staat, staat in `platforms.py`.
- `worker/`: de Cloudflare Worker (`src/index.js`), de klok van de rondes (`src/klok.js`), het
  alarm (`src/alarm.js`), de regio's (`src/regios.json`), de tabellen (`schema.sql`) en de
  instellingen.
- `.github/actions/model/`: haalt het taalmodel op en start het, voor `taalmodel.yml` en `snel.yml`.
- `.github/workflows/`: `scrapen.yml` (het schema), `taalmodel.yml` (het taalmodel, na elke ronde), `snel.yml` (elke vijf minuten, zie *Hebben we binnen een paar minuten*), `uitrollen.yml` (zet Worker en database klaar),
  `bewaking.yml` (het alarm: mislukt met opzet als er iets te melden is, zodat GitHub mailt) en
  `proefronde.yml` (probeert nieuwe bronnen bij een pull request, zonder iets op te slaan).

## Wat de Worker teruggeeft

Lezen kan alleen met een inlog. De site stuurt het gedeelde wachtwoord naar `POST /api/login` en
krijgt een sessie terug die 30 dagen geldig is. Na tien verkeerde pogingen vanaf één adres is
inloggen tien minuten geblokkeerd.

| Pad | Inhoud |
|---|---|
| `/api/nu?regio=west` | De actuele lijst van elke bron in de regio, plus de vorige meting per bron |
| `/api/missen?regio=west` | Verhalen van concurrenten uit de afgelopen 24 uur met het best passende eigen artikel en het oordeel, en in `onze_lijst` wat er de afgelopen 48 uur in de eigen meest-gelezen-lijst stond |
| `/api/kansen?regio=west` | De kansenlijst: hooguit 30 onderwerpen die zwaar in de lijsten staan en die wij niet of misschien hebben |
| `/api/onderwerpen?regio=west` | Elk onderwerp dat nu in de lijsten staat, één keer, ook wat wij al hebben; op volgorde van hoe breed het gelezen wordt |
| `/api/experiment?regio=west` | Voor het onderdeel Experimenteel: per onderwerp het verloop over hooguit vier dagen en of het een blijver is, en wat er in minstens twee andere regio's speelt. `collega`: goed gelezen verhalen van andere omroepen die elke regio kan maken. Alleen `hier` (ons artikel erover) zegt iets over wat een omroep zelf heeft; met het wachtwoord van een andere omroep is dat leeg |
| `/api/gebruikscijfers` | Wat er gebruikt wordt: per omroep en voor alles samen, over 7 en 30 dagen, per telling het aantal apparaten en hoe vaak |
| `/api/patronen?regio=west` | Patronen over de bewaartermijn. Wordt uitgerekend als iemand het scherm opent en de vorige uitkomst ouder is dan 26 uur; tot 23 december 2026 gebeurde dat elke nacht voor elke regio |
| `/api/ritme` | Of het verversen stilligt (`reden`: `ruimte` als de rem rondes overslaat, `storing` als er rondes uitblijven, anders leeg) en wanneer de volgende ronde hoort te starten. De site vraagt dit alleen als zijn lijsten ouder zijn dan 75 minuten; vijf minuten in de cache, ongeveer twaalf gelezen rijen per keer |
| `/api/status` | Laatste rondes, bronnen met een fout, grootte van de database, hoeveel rijen er per dag gelezen en geschreven zijn (`rijen`), wat het alarm open heeft staan, wie de rondes start en wanneer de volgende hoort te komen, welke bronnen uit staan, en hoeveel apparaten de site gebruikten (vandaag, 7 dagen, 30 dagen) |
| `/api/regios` | De regio's uit `regios.json` met het aantal bronnen; de site toont alleen regio's met bronnen |
| `/api/sites` | Alle bronnen met hun laatste resultaat en hoe vaak het de afgelopen 7 dagen lukte, en apart de bronnen die uit staan |
| `/api/posities?site_id=ad_rotterdam&sinds=2026-12-01T00:00:00Z` | Het verloop van één bron |
| `/api/artikelen?id=1,2,3` | Artikelgegevens op id |
| `/api/verloop?id=123` | Het verloop van één verhaal: per lijst elke meting met de plek, tot en met de meting waarin het eruit was |
| `/api/gepubliceerd?regio=west` | Net binnen: wat de dagbladen in de regio de afgelopen twee dagen als nieuw toonden, en of het daarna in een lijst kwam |
| `/api/week?regio=west` | Elk verhaal dat de laatste zeven dagen in een lijst van de regio stond, met de lijsten en de hoogste plek. De site zoekt er zelf in (het zoekwoord gaat niet naar de Worker). Wordt hooguit eens per zes uur uitgerekend |
| `/api/sinds?regio=west&sinds=2026-12-27T17:00:00Z` | Elk verhaal dat sinds dat moment (een heel uur, hooguit vier dagen terug) bij een concurrent in de lijst stond, ook als het er alweer uit is, met per lijst de hoogste plek, de plek nu en de plek toen, en of wij het hebben. Voor "Sinds je vorige dienst" in de popup Nu |

**Wie ziet wat.** Er zijn drie soorten inlog: de beheerder (`JOURNALYTICS_BEHEER`), het gedeelde
wachtwoord (`JOURNALYTICS_WACHTWOORD`) en een wachtwoord per omroep. De eerste twee zien alles. Met
het wachtwoord van een omroep zijn de lijsten van alle regio's te lezen, maar `/api/missen`,
`/api/kansen` en `/api/sinds` geven voor een andere regio 403, en bij `/api/onderwerpen` ontbreekt daar of die
omroep het verhaal heeft. `/api/wie` zegt welke inlog het is. Via `/api/beheer` maakt de beheerder
wachtwoorden, trekt ze in en zet het gedeelde uit. In de database staat van elk wachtwoord alleen
een gezouten afdruk, in de tabel `meta` onder `toegang`. Zie *Wie mag wat* in `worker/src/index.js`.

Schrijven kan alleen de scraper, met zijn eigen wachtwoord: `POST /ingest`, `POST /ingest/klaar`,
`POST /ingest/eigen`, `POST /ingest/snelstof`, `GET` en `POST /ingest/snel`, `GET /ingest/koppelstof`, `POST /ingest/koppelingen`, `POST /ingest/uit` en,
voor het archief, `GET` en `POST /ingest/archief`.

**Gebruik van de site.** De site meldt één keer per dag per apparaat dat hij gebruikt is
(`POST /api/gebruik`, alleen met een inlog). De browser maakt daarvoor zelf een willekeurig nummer
aan dat alleen op dat apparaat staat. De Worker bewaart er een versleutelde afdruk van met de dag
en de gekozen omroep, en verder niets: geen naam, geen adres, geen pagina's. Het statusscherm
toont hoeveel apparaten er vandaag, in zeven dagen en in dertig dagen waren. De rijen worden na
400 dagen weggegooid. Wie de site op twee apparaten gebruikt telt twee keer; wie zijn browser
leegmaakt telt daarna als een nieuw apparaat.

**Wat er gebruikt wordt.** Sinds 24 december 2026 telt de site ook welke schermen geopend worden,
welke knoppen gebruikt worden, hoe vaak er wordt doorgeklikt naar een verhaal en hoe vaak een
apparaat op een dag terugkomt. De site stuurt daarvoor af en toe de stand van de dag mee met
`POST /api/gebruik`, als een lijstje van korte vaste namen met een getal (`scherm:start` 3,
`knop:zoek` 1, `klik:concurrent:start` 2, `bezoek:ochtend` 1). De Worker neemt alleen zulke namen
en hele getallen aan en bewaart ze in de tabel `gebruik_tel`: één rij per apparaat per dag per
omroep, die bij elke melding wordt vervangen. Er komt dus nooit een kop, een zoekwoord of een
adres in, en het apparaat is dezelfde versleutelde afdruk als hierboven. `/api/gebruikscijfers`
telt het op per omroep en voor alle omroepen samen; iedereen die kan inloggen ziet dat op het
statusscherm. De rijen worden na 100 dagen weggegooid.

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
Mediahuis hebben dezelfde opbouw; het Dagblad van het Noorden en De Limburger worden zo gelezen,
de Leeuwarder Courant en het Noordhollands Dagblad nog niet. Sikkom heeft op hetzelfde platform
maar één lijst en levert dus geen "net binnen".

## Wat wij missen

Elke ronde verzamelt de scraper ook alle artikelen van de eigen sites: uit
de nieuwsfeed, en uit alle artikellinks op de hele voorpagina. De meest-gelezen-lijst is er niet
de basis van. Omroep Flevoland heeft geen RSS; daar komen de nieuwste vijftig artikelen uit de
sitemap van de site. Daarna haalt hij bij de Worker de koppen van de
afgelopen 48 uur op, zoekt per verhaal van een concurrent het best passende eigen artikel en
stuurt de uitkomst terug. Het rekenwerk draait dus op GitHub en niet in de Worker, die op het
gratis abonnement maar heel kort mag rekenen.

De vergelijking in de ronde (`koppelen.py`) gebruikt geen taalmodel; daarna
kijkt er wel een mee (zie hieronder). `koppelen.py` kijkt naar twee dingen:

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

### De intro van onze eigen artikelen telt mee

Een concurrent kopt hetzelfde nieuws vaak anders dan wij. In onze intro staan de naam, de plaats
en het onderwerp meestal wel. Daarom leest de scraper van elk eigen artikel ook de intro en de
rubrieken of trefwoorden van de redactie, en telt de vergelijking die mee als extra bewijs.

Waar ze vandaan komen, in deze volgorde:

1. **De feed van de omroep** (RSS of Atom): de beschrijving van elk artikel en de rubrieken. Kost
   geen extra aanvraag. De feed wordt gezocht op de bekende adressen (`/rss/index.xml`, `/rss`,
   `/feed`) en anders via de verwijzing op de voorpagina. Staat hij ergens anders, zet het adres
   dan bij de site in `regios.json` als `"feed"`. Dat mag ook een nieuws-sitemap zijn; daar staan
   geen intro's in.
2. **De artikelpagina zelf**, voor artikelen waar de feed niets over zegt of als de omroep geen
   feed heeft: de beschrijving die elke nieuwssite voor zoekmachines en sociale media in de pagina
   zet. De Worker zegt welke artikelen nog geen intro hebben; de scraper leest er per site hooguit
   twaalf per ronde (acht als de site om een pauze vraagt), alleen bij de eigen sites, en elk artikel maar één keer. Weigert de site twee
   aanvragen achter elkaar, dan stopt het voor die ronde. Bij NH en AT5 zijn
   de eerste twee alinea's de intro: de beschrijving is daar soms alleen de kop, of een aantekening. Ook artikelen
   van de afgelopen vijf dagen die al uit de feed zijn komen zo nog aan de beurt.

Dat is voor elk platform hetzelfde, dus een omroep die erbij komt heeft hier niets voor nodig. De
proefronde laat per omroep zien wat er gevonden wordt.

Komt een intro pas binnen nadat het taalmodel het artikel al bekeek, dan mag het model nog eens kijken.

De Worker bewaart de intro (hooguit 320 tekens) en de trefwoorden in de tabel `eigen_tekst` en
schrijft alleen wat nieuw of anders is. Het statusscherm toont per omroep hoeveel eigen artikelen
een intro hebben.

In de vergelijking is de intro alleen extra bewijs. Wat op de koppen alleen al "hebben wij ook"
was blijft dat, en de intro kan een oordeel alleen verhogen. De lat ligt hoger dan bij koppen,
want in dertig woorden intro staat sneller toevallig een woord dat de concurrent ook gebruikt:

- **Hebben wij ook**: twee bijzondere woorden of namen uit de kop van de concurrent staan in onze
  kop of intro, waarvan er één sterk is (een naam of een lang zeldzaam woord), en minstens de
  helft van zijn kop komt bij ons terug. Of één bijzonder woord, dezelfde gemeente, en bijna zijn
  hele kop komt terug.
- **Twijfel**: er is ten minste één bijzonder woord en een deel van de kop komt terug. Alleen
  alledaagse woorden delen met een intro levert niets op.
- Noemt de concurrent een gemeente en noemen wij in kop en intro alleen andere, dan is het ander
  nieuws.

Gemeentenamen uit meer woorden (Hendrik-Ido-Ambacht, De Ronde Venen) worden als één plaats
gelezen. Voorheen telden de losse delen als namen, en leken twee verhalen uit dezelfde gemeente
daardoor hetzelfde verhaal.

Nagemeten op de echte koppen van 9 december 2026: krijgen onze artikelen een intro die níet bij
het verhaal hoort (drie willekeurige koppen van concurrenten uit dezelfde regio), dan geeft de
intro in 4.440 vergelijkingen geen enkele keer ten onrechte "hebben wij ook" en 27 keer een
twijfel erbij. Wat niet te meten was: hoeveel van de 15 twijfels en 4 missers hierboven de intro
goedmaakt, want van die dag zijn onze intro's niet bewaard. Elke ronde telt daarom in zijn verslag
hoe vaak de intro de doorslag gaf.

Met de variabele `JL_INTRO=uit` van de repo telt de intro niet mee en gaat de vergelijking weer
alleen op de koppen.

Mislukt het verzamelen of het koppelen, dan gaat de ronde gewoon door; de meest-gelezen-lijsten
gaan voor. Met `JL_ZONDER_MISSEN=1` sla je dit onderdeel helemaal over.

Een kop die woord voor woord gelijk is aan een van onze eigen koppen (vijf woorden of meer) is een
overgenomen verhaal: altijd "hebben wij ook", ook zonder taalmodel.

**Een tweede eigen site.** Den Haag FM hoort bij Omroep West en AT5 bij NH Nieuws. Hun verhalen tellen niet
als concurrent en dus nooit als gemist. Wel vergelijkt elke ronde de verhalen in hun lijst met de
artikelen van de hoofdsite (`koppelen.groepen`), zodat het bord er "Hebben we" bij kan zetten. Begint
ons artikel met dezelfde zeventig tekens, dan is het ook overgenomen, met een andere kop.

### Een taalmodel kijkt mee

De vergelijking op woorden mist verhalen die wij onder een heel andere kop hebben, en zet soms twee
verschillende verhalen bij elkaar. Daarom kijkt er een taalmodel mee, voor alle omroepen: Gemma 4, een
open model van Google. Het draait op de machines van GitHub Actions zelf, na elke ronde, in een eigen
workflow (`taalmodel.yml`, `taalmodel.py`), zodat een ronde er niet langer door duurt. Tot die klaar is
geldt voor een nieuw verhaal het oordeel van `koppelen.py`.

Per verhaal kiest `taalmodel.py` de eigen artikelen van de afgelopen tien dagen die er het meest op
lijken, op letters, op bijzondere woorden en op de intro. Het model krijgt dan hooguit drie vragen:

1. welk van die artikelen past het best, of geen;
2. gaan die twee over precies dezelfde gebeurtenis (het ziet de kop van de concurrent, en van ons de
   kop en het begin van het artikel);
3. bij een ja of misschien: schrijf van beide op wat er gebeurt en wat verschilt, en antwoord opnieuw.

Alleen twee keer ja is "hebben wij ook", en dan moet het model bij de eerste ja ook nog zeker genoeg
zijn: 90 procent, of 99,5 procent als het begin van ons artikel niet bekend is. Het oordeel blijft
bewaard (tabel `modeloordelen`); er komt pas een nieuwe vraag als er een nieuw eigen artikel
verschijnt dat erop lijkt. Landelijk nieuws in een regionale lijst gaat niet naar het model.

Zegt het model ja terwijl de woorden zelf niet op hetzelfde verhaal wijzen, dan is er extra houvast nodig.
Kennen we het begin van ons artikel niet, of noemt de concurrent een gemeente die wij niet noemen, dan
wordt het "twijfel" (`Koppelaar.mager`). In een steekproef van 110 labels van 26 december 2026 ging het
zo van 102 goed en 5 fout naar 99 goed en 2 fout op 103 labels; de rest was onduidelijk.
Ook "mogelijk" wordt het als de twee in verschillende gemeenten spelen. Noemt de kop van de concurrent er
geen, dan telt de gemeente waar de bron over gaat (IJmuidens Dagblad, Rodi Dijk en Waard).

Gemeten op 413 koppen van concurrenten van 25 december 2026, van twaalf omroepen (NH Nieuws ontbrak die dag).
De goede antwoorden lagen vast voordat het model ze zag:

| | vaste regels | met het taalmodel |
|---|---|---|
| "hebben wij ook", goed / fout / onduidelijk | 28 / 1 / 2 | 51 / 0 / 4 |
| "missen wij", goed / fout / onduidelijk | 324 / 13 / 14 | 331 / 2 / 7 |
| van de 57 die wij echt hadden: zeker / twijfel / gemist | 28 / 16 / 13 | 51 / 4 / 2 |

Bij twee van de 28 goede van de vaste regels stond er een verkeerd eigen artikel bij, bij een van de 51
van het model een ander artikel over dezelfde zaak.

De goede antwoorden zijn door Claude bepaald, niet door een redacteur.

**Wat de redactie zegt gaat voor.** Op de site zegt een redacteur of een verhaal en een artikel van ons
hetzelfde nieuws zijn. Dat antwoord (tabel `redactieoordelen`) gaat boven de regels en boven het model, en
is meteen te zien: de Worker legt het over de bewaarde lijsten heen (`metRedactie`). Wees de redactie het
artikel af dat het model koos, dan kijkt het model nog eens naar de andere kandidaten.

**Leren van die antwoorden.** Het model wordt niet getraind. Zijn er veertig bruikbare antwoorden, van alle
omroepen samen, dan meet `python taalmodel.py leer` hoe vaak het model het goed heeft op beoordeelde paren,
zonder en met zes ervan als voorbeeld in de opdracht. Die zes doen niet mee in de test. Alleen als er met
voorbeelden niet meer fouten zijn en het ook echt beter gaat, gaan ze voortaan mee. Dat gebeurt hooguit eens per week,
op een eigen machine in dezelfde workflow, en kan de voorbeelden er ook weer uit halen. De test bestaat
vooral uit twijfelgevallen, dus de uitkomst zegt niet hoe goed "hebben wij ook" in het algemeen is. De koppen
blijven in de database en komen niet in deze repo of in het logboek.

De eerste stap van de workflow (`plan`) leest de koppen van alle omroepen, kiest de kandidaten en
bewaart per machine een kant-en-klare lijst in de Worker (`modelwerk_N` in de tabel `meta`). De machines
lezen alleen die. Tot 26 december 2026 las elke machine alles zelf: tien keer zoveel rijen, bij tien
rondes per dag geschat ruim 4 miljoen van de 5 miljoen die gratis zijn.

**Het mag niets kosten.** Voor een openbare repo zijn de standaardmachines van GitHub gratis en is er
geen daglimiet. Een verhaal kost ongeveer een halve minuut. Het werk wordt verdeeld over hooguit
acht machines tegelijk (`DELEN_MAX`); elke machine haalt eerst het model op (14 GB, anderhalve
minuut). Wordt de repo besloten, dan kost dit wel geld of tegoed: zet `JL_TAALMODEL` dan eerst op
`uit`. Tot 26 december 2026 draaide het model bij Cloudflare (Workers AI). Dat weigerde een etmaal
lang met fout 4006 ("dagtegoed op"), en het gratis tegoed was te klein voor dertien omroepen.

Het model en het programma dat het draait (llama.cpp) staan in de workflow op een vaste versie met een
controlegetal. Dat programma start vóór de sleutels van de Worker in beeld komen.

Antwoordt het model niet, dan gelden de regels en probeert de volgende ronde het opnieuw. Duurt dat een
halve dag, dan komt er een melding van het alarm.

Het model volgt alleen op de rondes van de even uren (`_overslaan` in `taalmodel.py`), niet op de andere
rondes; na elke ronde zou het aantal gelezen rijen te dicht bij de vijf miljoen komen. Wat het vooraf
moet weten staat in wat de ronde bewaarde (`uit_ronde` in `snel.py`), één rij per regio; alleen als dat
ontbreekt leest het de tabellen. Op de oneven uren gelden de regels en wat het model al beoordeelde.

`JL_TAALMODEL` is een variabele van de repo: leeg is alle omroepen, `uit` zet het model uit en laat de
eerdere oordelen van het model bij de eerstvolgende ronde vervallen. In het archief staat bij een
oordeel van het model een vaste gelijkenis (0,9 of 0,4).

### Onderwerpen om op te filteren

Elk verhaal in de lijsten krijgt één keer een onderwerp: 112, politiek, verkeer, sport, wonen, zorg of
natuur (`onderwerp.py`, tabel `onderwerplabels`). Het gebeurt in dezelfde workflow als hierboven, op
dezelfde machines, na de verhalen voor "wat wij missen". Het model kiest uit tien onderwerpen of "geen";
een label komt er alleen als het minstens 95 procent zeker is, of als vaste woorden in de kop of de rubriek
hetzelfde zeggen. Anders blijft het leeg. Landelijk nieuws in een regionale lijst krijgt geen label.

Gemeten op 300 koppen van 20 tot en met 28 december 2026, met de goede antwoorden (van Claude, niet van een
redacteur) vastgelegd voordat de regels en het model ze zagen. Series met steeds dezelfde kop deden niet mee.

| | goed / gegeven |
|---|---|
| de zeven onderwerpen op de site | 118 / 123 |
| economie, uit en onderwijs (niet op de site) | 80 / 94 |

Van de verhalen met 112 als onderwerp vond het filter er 46 van de 52, van die met politiek 20 van de 37. Een filter
is dus niet volledig. Een kop kost ruim drie seconden; er komen er ongeveer 700 tot 1.200 per dag bij.

### Hebben we binnen een paar minuten

Tussen twee rondes zit een uur of twee, dus zonder meer staat "Hebben we" er pas lang nadat wij een verhaal
publiceren. Daarom start de klok van Cloudflare elke vijf minuten, behalve in de nachtpauze, de workflow
`snel.yml`. Die haalt de feeds van onze eigen sites op (`snel.py`). Staat er iets nieuws in, dan
vergelijkt hij dat met de verhalen op het bord die wij nog niet hadden, met de regels van `koppelen.py`.

- **Alleen een zekere match** wordt doorgegeven. Twijfel en "niet bij ons" volgen bij de volgende ronde.
- **Het taalmodel tussendoor.** Lijkt een open verhaal op een nieuw artikel van ons, maar zijn de regels niet
  zeker, dan start een machine met het taalmodel (`python snel.py model`). Zegt dat ja, dan komt het vinkje er
  ook. Het oordeel wordt gewoon bewaard in `modeloordelen`. De vragen wachten in de rij `snelwerk` in `meta`,
  want de koppen horen niet in het openbare logboek. Na de laatste vraag kijkt de machine nog tien minuten of
  er meer komt, want een nieuwe start betekent weer 14 GB ophalen. Nagespeeld met het archief van zaterdag
  26 december 2026 gaat het om ongeveer 400 vragen en 50 tot 60 starts per dag.
- **Weinig rijen.** Een ronde en het taalmodel bewaren per regio de grondstof voor de koppelaar ingepakt
  in één rij (`snelstof_<regio>` in `meta`). Is er niets nieuws, dan leest een run ongeveer 26 rijen en
  schrijft hij niets.
- **De cache blijft staan.** De vinkjes staan in `snel_<regio>` en de Worker legt ze over de bewaarde
  lijsten heen (`metSnel`), net als de antwoorden van de redactie, die er weer boven gaan. Een vinkje
  vervalt zodra een latere ronde of het taalmodel over het verhaal geoordeeld heeft.
- De lijsten van de concurrenten worden hierdoor niet vaker opgehaald.

Gaat er iets mis, dan blijft de run groen (GitHub zou anders elke vijf minuten mailen) en staat er een
waarschuwing in het logboek; bij de volgende ronde komt het vinkje er alsnog. Uitzetten: maak de variabele
`JL_SNEL` met de waarde `uit`. Met `JL_TAALMODEL` op `uit` kijken alleen de regels.

## Heeft een collega-omroep het al?

Bij elk onderwerp dat wij niet of misschien hebben zoekt `collega.py` in de eigen artikelen van de andere
omroepen. Die heeft de ronde dan al opgehaald, dus het kost geen extra rijen. De uitkomst gaat als `collega` mee
met `/api/kansen` en `/api/onderwerpen`. Wie een andere omroep bekijkt met een eigen wachtwoord krijgt hem niet,
want hij verraadt wat die omroep mist.

De lat ligt hoger dan bij "hebben wij ook", want in dertien regio's samen is er elke dag wel ergens een auto in
de sloot. Nagespeeld met de lijsten van 17 tot en met 27 december 2026 (22 december dun): 17 verschillende verhalen kregen een
collega-omroep, waarvan 13 terecht, 2 fout en 2 onduidelijk. De grenzen zijn op dezelfde dagen gekozen, dus dat
is iets te gunstig. Met de gewone regels was het grootste deel fout. Dit mist er ook: staat er niets, dan zegt
dat niets. Rekentijd: hooguit 18 seconden per ronde voor alle regio's samen.

## Experimenteel: buren, verloop en blijvers

Na de kansenlijst werkt `experiment.py` per regio één rij bij (`experiment_<regio>` in de tabel `meta`).
Hij rekent met de onderwerpen die dan al gebundeld zijn en leest de tabel met plekken niet. Gemeten op een
kopie met twaalf regio's: 24 gelezen en 14 geschreven rijen per ronde. De grootste rij was 199 kB, van de 2 MB
die mag. Mislukt deze stap, dan gaat de ronde gewoon door.

De redenen achter de grenzen staan bovenaan het bestand. Ze zijn gekozen door de lijsten van 14 tot en met 25 december
2026 na te spelen en de uitkomst door te lezen; er is niet geteld hoe vaak het goed gaat.

## Experimenteel: goed gelezen bij collega-omroepen

`universeel.py` draait mee in de workflow van het taalmodel. De stap `plan` haalt de verhalen op die het
afgelopen etmaal voor het eerst in de lijst van een eigen site stonden. De eerste machine stelt daarna per
verhaal twee vragen: kan elke regio dit zelf maken, en blijft het overeind zonder die ene gebeurtenis of plek?
Alleen twee keer ja, de eerste met meer dan 90 procent zekerheid, komt op de site. Bij die verhalen kiest
het model uit hooguit zestien artikelen van andere omroepen (van de laatste week) welke hetzelfde verhaal
zijn, en controleert het elke keuze nog eens apart. Zo staan twee omroepen bij elkaar, en staat er "Hebben we".

De stand is één rij, `collega` in de tabel `meta`. Alleen de eerste machine schrijft hem. Een dag nadat een
verhaal voor het eerst in een lijst kwam valt het eruit. Gaat er iets mis, dan gaat de rest van het werk door.

Gemeten op 769 verhalen van 8 tot en met 28 december 2026, met de oordelen (van Claude, niet van een
redacteur) vooraf vastgelegd. De grens is op de eerste 434 gekozen.

| | gekozen | universeel | twijfel | lokaal | universele gemist |
|---|---|---|---|---|---|
| eerste 434 | 30 | 12 | 11 | 7 | 0 van 12 |
| de rest | 32 | 21 | 8 | 3 | 6 van 27 |

Hetzelfde verhaal herkennen is gemeten op de 32 gekozen verhalen van "de rest", met 462 kandidaten. Van de 40
paren die het model gaf waren er 25 goed, 13 op het randje en 2 fout. Het vond 25 van de 43 paren die er waren:
"Hebben we" ontbreekt dus vaker dan dat het er ten onrechte staat. Het was kerst, en veel paren gingen over
supermarkten; op gewone dagen kan het anders uitvallen.

## Gelezen en geschreven rijen: de krapste grens

Cloudflare rekent bij D1 in rijen. Gratis zijn er per dag 5 miljoen gelezen en 100.000 geschreven
rijen, en de dag loopt van 00:00 tot 00:00 UTC. Is een van de twee op, dan weigert D1 de rest van
die dag alle opdrachten: de site is leeg en elke ronde mislukt, tot 01:00 Nederlandse tijd (in de
zomer 02:00). Gelezen telt elke rij die een opdracht langsloopt, ook als hij niet in het antwoord
komt. Geschreven telt elke INSERT, UPDATE en DELETE, met een extra rij per index. Bron:
developers.cloudflare.com/d1/platform/pricing, nagelezen op 23 december 2026.

**29 december 2026.** Met een ronde per uur waren er om 22:10 al 4.116.214 rijen gelezen, 82 procent.
De rondes lazen die dag samen 2,5 miljoen, het taalmodel ongeveer 1,3 miljoen. Een bron die elk uur gemeten
wordt heeft vooral ongewijzigde lijsten, en het koppelen las die allemaal opnieuw. Sinds 30 december leest
het zo'n lijst één keer (`VERHALEN_IN` en `METINGEN_KORT` in `worker/src/index.js`), met dezelfde uitkomst.

Dat scheelde minder dan verwacht: op 31 december las een ronde nog 120.000 rijen (was 131.000) en het
taalmodel vooraf 88.000 (was 101.000). Daarom twee dingen erbij. Op de oneven uren lopen koppelen, kansen en
Experimenteel niet voor alle dertien regio's: koppelen en kansen alleen voor de pilot (`VAAKST`),
Experimenteel niet. De lijsten zelf en onze eigen artikelen komen wel elk uur binnen, en `snel.py` zet
"Hebben we" ook daar binnen minuten. En het taalmodel begint met wat de ronde al las. Geschat scheelt
dat samen ruim 1,5 miljoen gelezen rijen per dag.

**Wat er op 23 december 2026 gebeurde.** Om 18:00 waren de 5 miljoen gelezen rijen op. Twee
opdrachten lazen bijna alles:

- het bord (`/api/nu`) liep voor elke regio alle metingen van de hele bewaartermijn langs om de
  laatste lijsten te vinden: 134.000 rijen per keer, voor elke regio opnieuw na elke ronde;
- de patronen werden elke nacht voor alle dertien regio's uit de lijst vooruit berekend, ook voor
  regio's zonder bronnen: 240.000 tot 338.000 rijen per regio, samen ruim 3 miljoen per nacht.

Het was de eerste dag waarop alle tien de rondes liepen. Nu begint elke opdracht bij de bronnen
van de regio en leest hij alleen hun eigen metingen (`CROSS JOIN` legt die volgorde vast); het
bord kost ruim 2.000 rijen. De patronen worden pas uitgerekend als iemand het scherm opent. Het
alarm loopt niet meer elke tien minuten alles na, maar alleen als er iets veranderd kan zijn. De
antwoorden zijn dezelfde gebleven: op een database met twaalf dagen echte metingen gaven de oude
en de nieuwe Worker op 53 adressen hetzelfde antwoord.

**De telling.** D1 meldt bij elke opdracht hoeveel rijen hij las en schreef. In de Worker loopt
elke opdracht via een omhulsel dat dat optelt (`telDb`), en elk antwoord zegt het in de koppen
`X-Gelezen` en `X-Geschreven`. Per dag staat het in één rij van de tabel `meta`, uitgesplitst naar
wie het deed: de scraper (hij telt de koppen van een ronde op en geeft het totaal mee met
`/ingest/klaar`), de site (wat het uitrekenen van een antwoord kostte; daarna komt het uit de
cache), de bewaker en het nachtelijke opschonen. Het statusscherm toont de laatste hele dag en de
stand van vandaag (*Rondes*, *Gelezen rijen* en *Geschreven rijen*) en het alarm waarschuwt vanaf
80 procent. Niet meegeteld: een ronde die halverwege afbreekt en verzoeken die bijna niets
kosten. Het getal van Cloudflare zelf staat in het dashboard, bij de database onder *Metrics*.

Wat een verzoek kost, gemeten op de lokale Worker met twaalf dagen echte metingen (58.000
plekken) op 23 december 2026:

| Verzoek | Gelezen | Geschreven |
|---|---|---|
| een bron opslaan (gemiddeld 4,7 verhalen) | 21 | 24 |
| de eigen artikelen van één site opslaan (60 stuks, waarvan 2 nieuw en 1 veranderd) | ongeveer 400 | ongeveer 30 (was 129) |
| grondstof voor de koppelaar, per regio | 1.200 tot 5.200 | 0 |
| grondstof voor de kansenlijst, per regio | 700 tot 1.300 | 0 |
| de kansenlijst en alle onderwerpen van één regio opslaan | 0 | 2 |
| alle onderwerpen van één regio (`/api/onderwerpen`) | 1 | 0 |
| sinds een gekozen moment (`/api/sinds`), uit de cache tot de volgende ronde | geschat 2.000 (een dienst) tot 10.000 (vier dagen) | 0 |
| een melding van wat er gebruikt is (`/api/gebruik` met tellingen) | 0 | 1 |
| wat er gebruikt wordt (`/api/gebruikscijfers`) | 1 per apparaat per dag per omroep, over 30 dagen | 0 |
| het bord van één regio (`/api/nu`) | 1.100 tot 2.100 (was 134.000) | 0 |
| wat wij missen, per regio | 1.600 tot 6.300 | 0 |
| patronen van één regio, als iemand het scherm opent | 12.000 tot 131.000 (was 240.000 tot 338.000) | 2 |
| het statusscherm (`/api/status` en `/api/sites`) | 26.000 | 0 |
| de rondes van één dag opzoeken voor het archief | 39 (was 6.100) | 0 |
| het alarm, een volledige controle | 680 | 3 |

Een gewone dag met zes omroepen komt daarmee naar schatting op 0,7 tot 1,2 miljoen gelezen en
35.000 tot 40.000 geschreven rijen.
Dat was de schatting vooraf. Gemeten op 24 december 2026, met zes omroepen: de negen rondes van
06:00 tot en met 22:00 lazen samen 252.144 rijen en schreven er 33.649. De site zelf en het
nachtwerk zitten daar niet in; het dagtotaal staat op het statusscherm. Voor tien omroepen is de
schatting 50.000 tot 60.000 geschreven rijen per dag, dus de laatste drie passen er niet zomaar
bij. Omroep Brabant (12.500) en Omrop Fryslân (3.500) komen daar volgens de proefronde van 25
december 2026 bij, samen dus ongeveer 66.000 tot 76.000.
NH Nieuws vraagt er zonder de besparingen hieronder ongeveer 10.000. Wat er sinds 25 december 2026 aan
gedaan is staat hieronder.

**Ongewijzigde lijsten.** Van 18 tot en met 20 december 2026 was 39 procent van de lijsten gelijk aan
de vorige meting. Zo'n meting wordt één rij in de tabel `gelijk` (bron, ronde en de ronde waar de
plekken al staan) in plaats van alle plekken opnieuw in `posities`. Er gaat niets verloren: het
bord, het verloop, de patronen en het archief tonen elke meting, ook als er niets veranderd was. In
het archief staat zo'n meting gewoon met alle plekken. Na 72 uur (`ANKER_UREN`) wordt een lijst weer
helemaal geschreven. Een artikel uit een lijst wordt alleen nog bijgewerkt als er iets aan veranderd
is of als `laatste_gezien` ouder is dan 20 uur. Nagespeeld met 60 echte rondes van zes omroepen: van
143.287 naar 94.345 geschreven rijen, en op de laatste dag van 28.096 naar 17.021. Wie een nieuwe
opdracht op de database schrijft leest dus niet alleen `posities`, maar gebruikt `METINGEN` of
`STAAT_ONDER` uit `worker/src/index.js`.

**Geen index op tijdstip.** Sinds 26 december 2026 heeft `posities` geen index meer op alleen het
tijdstip. Elke plek kost daardoor twee geschreven rijen in plaats van drie (gemeten op een lokale D1;
opschonen kost met of zonder index één rij per plek). Een nieuwe opdracht op `posities` begint dus bij `site_id` (de
primaire sleutel) of bij `artikel_id`; op alleen het tijdstip zoeken leest de hele tabel.

**Eigen artikelen.** Sinds 25 december 2026 schrijft de Worker een eigen artikel alleen als het
nieuw is, als de kop, het adres, de rubriek of het tijdstip veranderd is, of als `laatste_gezien`
ouder is dan 20 uur (`EIGEN_VERS_UREN`). Daarvoor werd elk artikel elke ronde opnieuw geschreven.
Nagespeeld met 21 rondes van één site ging het van 2.705 naar 579 rijen; voor dertien eigen sites
en tien rondes per dag is dat ongeveer 13.000 rijen per dag minder. `laatste_gezien` van één artikel
kan daardoor bijna een dag achterlopen; per site klopt het op de ronde nauwkeurig, want het eerste
artikel van de lijst wordt altijd geschreven.

## Lokaal een scraper testen

    pip install -r requirements.txt
    python -m playwright install chromium
    JL_ALLEEN=ad_delft,dehavenloods_nl python main.py

Zonder `JL_WORKER_URL` en `JL_INGEST_TOKEN` is dat een droogloop: de lijsten worden opgehaald
en geprint, maar er wordt niets opgeslagen.

Voor een hele regio of voor alles wat nieuw is tegenover een andere map met de code is er de
proefronde, die ook uitrekent wat de bronnen een gewone ronde kosten:

    JL_PROEF_REGIO=flevoland python proefronde.py

## Grenzen van de gratis diensten

- GitHub Actions: voor een openbare repo zijn de minuten gratis en onbeperkt. Voor een besloten
  repo zijn het er 2.000 per maand; tien rondes per dag van 4 minuten is ongeveer 1.300. Een ronde
  heeft een harde bovengrens van 15 minuten en stopt zelf na 10 minuten met nieuwe bronnen.
- Cloudflare D1: 500 MB per database, en per dag 5 miljoen gelezen en 100.000 geschreven rijen.
  Met 30 dagen bewaren blijft de database naar schatting onder de 30 MB. De rijen per dag zijn de
  krapste grens: zie het hoofdstuk hieronder.
- Cloudflare Workers: 100.000 aanvragen per dag.
