"""Koppelt verhalen van concurrenten aan onze eigen artikelen, voor "wat wij missen".

Er komt geen taalmodel aan te pas: twee koppen horen bij elkaar als ze genoeg bijzondere
woorden delen. Bijzonder betekent zeldzaam in alle koppen van de afgelopen dagen. Een woord
als "Den Haag" staat overal en telt dus nauwelijks, een achternaam of straatnaam telt zwaar.
Naast de kop tellen ook de woorden uit het webadres mee: daarin staat vaak de oorspronkelijke
kop, ook als de redactie hem later heeft aangepast.

Twee dingen bepalen de uitkomst. De gelijkenis: welk deel van het gewicht van de koppen wordt
gedeeld. En het bewijs: hoeveel de gedeelde woorden zelf waard zijn, los van de lengte van de
koppen. Twee koppen die verder niets gemeen hebben maar wel "Klaas Wels" of "Hubertustunnel"
delen gaan over hetzelfde; twee koppen die alleen "brand", "woning" en "gewond" delen meestal
niet. Alledaagse nieuwswoorden tellen daarom licht, namen zwaar. Afgesteld op de echte koppen
van 9 december 2026 (zie README.md, "Wat wij missen").

Van onze eigen artikelen telt ook de intro mee, en de trefwoorden van de redactie, als de
scraper die heeft (eigen.py). Een concurrent kopt hetzelfde nieuws vaak anders dan wij: "Man (34)
overleden na botsing op A12" tegenover "Dodelijk ongeluk op snelweg". In onze intro staan de
leeftijd, de weg en de plaats wel. De intro is alleen extra bewijs: wat op de koppen alleen al
"hebben wij ook" was blijft dat, en de intro kan een oordeel alleen verhogen. Daarbij geldt een
strengere lat dan voor koppen, want in dertig woorden intro staat al snel een gewoon woord dat
de concurrent ook gebruikt (zie Koppelaar._oordeel_intro).

De uitkomst per verhaal van een concurrent is een score tussen 0 en 1 met het best passende
eigen artikel:
  score >= GEHAD     wij hebben het ook
  score >= TWIJFEL   mogelijk hetzelfde verhaal, een mens moet kijken
  daaronder          waarschijnlijk niet bij ons

Dit bestand heeft geen afhankelijkheden buiten Python zelf, zodat het los te testen is.
"""
import math
import os
import re
import unicodedata
from datetime import datetime, timedelta, timezone

GEHAD = 0.50
TWIJFEL = 0.30

# JL_INTRO=uit zet het meetellen van de intro uit, zonder de code te veranderen (een variabele in
# de repo, zoals JL_UIT). De vergelijking gaat dan weer alleen op de koppen.
INTRO_UIT = os.environ.get('JL_INTRO', '').strip().lower() in ('uit', '0', 'nee', 'false')

# Een eigen artikel telt alleen als het rond dezelfde tijd speelt als het verhaal van de concurrent.
DAGEN_ERVOOR = 5
DAGEN_ERNA = 3
BEGIN_GELIJK = 70       # zoveel tekens aan het begin gelijk: dan is het artikel overgenomen

STOPWOORDEN = frozenset('''
aan aangezien achter af al alle alleen als altijd ander andere anders ben bent bij bijna binnen
blijft blijkt blijven dan dat de den der des deze die dit doen doet door dus een eens eerder eerst
eerste elk elke en er erg even gaan gaat geen geeft gehad geweest geworden gewoon goed had hadden
heb hebben hebt heeft hem hen het hier hij hoe hun iets ik in is ja je jij jou jouw juist kan kon
komen komt krijgen krijgt kunnen laat later liet maar maakt maken me meer men met mij mijn mocht
moet moeten mogelijk na naar nadat net niet niets nieuw nieuwe nog nooit nou nu of om omdat ons
onder ons onze ooit ook op over per pas reeds rond sinds snel staat steeds te tegen ten ter tijdens
toch toe toen tot tussen twee uit van vanaf vanuit veel via vol volgens voor vooral waar waarom
wanneer want waren was wat we weer wel welke werd werden wie wij wil willen wilt word worden wordt
zal ze zei zelf zich zie zien ziet zij zijn zit zo zoals zodat zonder zou zouden zulke zullen
jarige jaar jaren uur dag dagen week weken maand maanden vandaag gisteren morgen vanavond vannacht
video foto fotos live update liveblog premium nieuws regio
haar elkaar ruim bijna ongeveer zeker eigen heel hele echt samen mee erbij daar
kwam kwamen bleef bleven ging gingen kreeg kregen stond
stonden zat zaten lag lagen deed deden wilde wilden moest moesten kon konden zag zagen wist
januari februari maart april mei juni juli augustus september oktober november december
maandag dinsdag woensdag donderdag vrijdag zaterdag zondag
'''.split())

# Woorden die in nieuwskoppen hetzelfde betekenen. Ze worden naar één vorm omgezet.
_SYNONIEMEN = {
    'dood': 'dode doden dood doodgereden doodgestoken doodgeschoten overleden overlijdt overlijden omgekomen sterft gestorven',
    'gewond': 'gewond gewonde gewonden verwond zwaargewond lichtgewond',
    'dicht': 'dicht gesloten sluit sluiten sluiting afgesloten gestremd stremming',
    'aangehouden': 'opgepakt aangehouden gearresteerd arrestatie arrestaties aanhouding aanhoudingen verdachte verdachten',
    'ongeluk': 'ongeluk ongeval aanrijding botsing crash gebotst aangereden botst gecrasht',
    'auto': 'auto autos wagen automobilist automobiliste bestuurder',
    'woning': 'huis huizen woning woningen flatwoning appartement appartementen',
    'verlies': 'verliest verloor verliezen onderuit nederlaag nederlagen',
    'winst': 'wint won winnen zege overwinning',
    'brand': 'brand uitgebrand afgebrand brandt vuurzee uitslaande',
    'vertrek': 'opgestapt stapt vertrekt vertrek treedt aftreden afgetreden weg ontslagen ontslaat ontslag',
    'schiet': 'schietpartij beschoten geschoten schietincident neergeschoten',
    'steek': 'steekpartij gestoken neergestoken steekincident steken stekende stak messteek',
    'explosie': 'explosie explosies ontploffing ontploffingen explosief explosieven',
    'vermist': 'vermist vermiste vermissing',
    '1000': 'duizend',
    'strandtent': 'strandtent strandpaviljoen strandclub',
    'tram': 'tram tramlijn',
    'trein': 'trein treinen treinverkeer',
    'gemeenteraad': 'gemeenteraad raad raadsleden',
}

# Alledaagse nieuwswoorden. In de koppen van een paar dagen komen ze elk maar een paar keer voor
# en lijken daardoor zeldzaam, maar ze zeggen weinig over welk verhaal het is: "hogere straf",
# "weinig geld", "brand in woning". Ze tellen voor een derde. De lijst hoeft niet volledig te
# zijn; wat erin staat weegt minder, wat er niet in staat telt naar zeldzaamheid.
_ALLEDAAGS = '''
politie brandweer ambulance hulpdiensten hulpdienst agent agenten slachtoffer slachtoffers dader daders
man mannen vrouw vrouwen kind kinderen jongen jongens meisje meisjes jongeren ouderen ouders moeder
vader dochter zoon familie gezin mensen inwoners bewoner bewoners buurt buren buurtbewoners
bezoekers klanten collega collegas eigenaar ondernemer ondernemers
straat weg wegen fietser fietsers fiets scooter scooterrijder motorrijder voetganger vrachtwagen bus
bestelbus file files verkeer verkeershinder hinder afslag tunnel brug viaduct snelweg
rechter rechtbank rechtszaak zaak straf straffen celstraf cel gevangenis eis geeist veroordeeld
vrijspraak beroep justitie officier advocaat onderzoek onderzoekt onderzocht
gemeente burgemeester wethouder wethouders college provincie politiek partij partijen kabinet
plan plannen besluit maatregel maatregelen regels verbod vergunning
geld euro miljoen miljoenen kosten prijs prijzen duur duurder goedkoop subsidie schuld schulden
hoger hogere hoog hoge lager lagere laag lage groot grote grootste klein kleine kleiner zwaar zware
zwaarder zwaardere licht lichte oud oude ouder jong jonge laatste beste slechte goede lange korte
vol volle leeg lege extra minder meerdere veel weinig enkele genoeg
open opent opende geopend opening heropend start startte begint begonnen stopt gestopt einde eind
komend komende afgelopen volgend volgende vorig vorige tijdelijk definitief voorlopig mogelijk
vraag vragen zorg zorgen probleem problemen overlast schade vertraging storing werkzaamheden
ruzie kritiek woede boos blij trots spijt angst schrik hoop
afscheid feest opening jubileum bezoek actie acties protest
school scholen leerlingen student studenten winkel winkels bedrijf bedrijven kantoor ziekenhuis
kerk supermarkt restaurant cafe horeca station centrum stad dorp wijk plein park
kerst kerstboom kerstmarkt jaarwisseling oudjaar nieuwjaar vuurwerk sinterklaas pasen zomer winter
herfst lente weekend vakantie
water lucht grond vuur rook lichtjes plek plekken plaats ruimte gebouw pand flat schuur deur deuren
raam ramen dak tuin kelder
kilo kilos meter kilometer procent honderd honderden duizenden tientallen tiental
drie vier vijf zes zeven acht negen tien elf twaalf twintig dertig vijftig
rijdt rijden reed gereden loopt lopen liep valt vallen viel gevallen zit zitten ligt liggen
zegt zeggen ziet neemt nemen nam genomen geeft geven gaf gegeven houdt houden hield gehouden
haalt halen gehaald zet zetten gezet brengt brengen gebracht vindt vinden vond gevonden zoekt
zoeken gezocht koopt kopen gekocht verkoopt verkopen verkocht huren huurt bouw bouwen bouwt
gebouwd sloop slopen krijgt kreeg gekregen wacht wachten helpt helpen hulp werkt werken
slaat slaan gooit vlucht gevlucht vluchten rent beslag inval vangt vangen ving gevangen opvang
verlaat verlaten verliet schrikt schrikken geschrokken stapt stappen trekt trekken raakt raken
meldt melden gemeld toont laat laten liet wijst blijkt lijkt dreigt wint speelt
boek boeken schrijft schrijven schreef geschreven verhaal verhalen vertelt vertellen verteld
noord zuid oost west holland hollandse ijssel maas rijn hoek binnenstad buitengebied
ervaring ervaringen deel delen deelt kracht krachten behoud petitie aantal fractie naam
tip tips lijst overzicht terug lees kijk bekijk hier alles dit zo waarom
'''
_ALLEDAAGS_FACTOR = 0.35

# Hoeveel bewijs er nodig is. Het bewijs is de som van de gewichten van de gedeelde woorden
# (alledaagse woorden licht, samenstellingen half), plus iets voor een gedeelde naam en voor
# dezelfde gemeente.
VRIJWEL_GELIJK = 0.80   # gelijkenis waarboven twee koppen zonder meer hetzelfde verhaal zijn
BEWIJS_KERN = 0.95      # genoeg als er twee ankers gedeeld worden, of (iets hoger) één kernwoord en nog iets
BEWIJS_GOED = 0.90      # genoeg, mits de koppen ook redelijk op elkaar lijken
BEWIJS_TWIJFEL = 0.60   # vanaf hier moet een mens kijken, ook als de koppen weinig op elkaar lijken
BEWIJS_MIN = 0.55       # daaronder nooit "hebben wij ook": dan delen ze alleen alledaagse woorden
BEWIJS_NIETS = 0.35     # daaronder ook geen twijfel, hoe veel alledaagse woorden er ook gedeeld worden
NAAM_BONUS = 0.35
PLAATS_BONUS = 0.25
KERN_LENGTE = 8         # een woordstam van zoveel letters is bijna altijd een samenstelling over één onderwerp
KERN_GEWICHT = 0.55
ANKER_GEWICHT = 0.40    # een gedeeld woord telt als anker als het minstens zo zeldzaam is en niet alledaags
WEGNUMMER_FACTOR = 0.5  # A16 en N207 zeggen waar, niet wat: twee files op de A16 zijn twee verhalen

# De intro van een eigen artikel als extra bewijs
INTRO_FACTOR = 0.7      # een woord dat alleen in onze intro staat telt lichter dan een woord uit onze kop
INTRO_DEKKING = 0.5     # welk deel van de kop van de concurrent in onze kop en intro moet terugkomen
INTRO_DEKKING_RUIM = 0.7  # idem, als er maar één anker is: dan moet bijna de hele kop terugkomen
INTRO_DEKKING_TWIJFEL = 0.30  # daaronder ook geen twijfel
INTRO_MARGE = 0.10      # zoveel meer bewijs dan bij koppen alleen

# Plaatsen in het gebied van alle regio's, met de gemeente waar ze bij horen. Noemen twee
# koppen elk een plaats en is dat niet dezelfde gemeente, dan is het vrijwel zeker ander nieuws.
_PLAATSEN = {
    'den-haag': 'haag haags haagse scheveningen scheveningse loosduinen ypenburg leidschenveen',
    'rotterdam': 'rotterdam rotterdams rotterdamse hoogvliet pernis rozenburg overschie ijsselmonde charlois',
    'zoetermeer': 'zoetermeer', 'leiden': 'leiden leids leidse', 'delft': 'delft delfts delftse',
    'westland': 'westland westlandse naaldwijk wateringen gravenzande poeldijk honselersdijk',
    'alphen-aan-den-rijn': 'alphen alphense boskoop hazerswoude',
    'leidschendam-voorburg': 'leidschendam voorburg stompwijk',
    'gouda': 'gouda goudse', 'katwijk': 'katwijk katwijkse rijnsburg valkenburg',
    'lansingerland': 'lansingerland berkel bergschenhoek bleiswijk',
    'pijnacker-nootdorp': 'pijnacker nootdorp', 'rijswijk': 'rijswijk rijswijkse',
    'zuidplas': 'zuidplas nieuwerkerk zevenhuizen moordrecht moerkapelle',
    'noordwijk': 'noordwijk noordwijkerhout', 'teylingen': 'teylingen sassenheim voorhout warmond',
    'bodegraven-reeuwijk': 'bodegraven reeuwijk', 'waddinxveen': 'waddinxveen',
    'nieuwkoop': 'nieuwkoop nieuwveen', 'kaag-en-braassem': 'kaag braassem roelofarendsveen',
    'leiderdorp': 'leiderdorp', 'wassenaar': 'wassenaar', 'oegstgeest': 'oegstgeest',
    'voorschoten': 'voorschoten', 'hillegom': 'hillegom', 'lisse': 'lisse',
    'midden-delfland': 'delfland maasland schipluiden',
    'dordrecht': 'dordrecht dordt dordtse', 'hoeksche-waard': 'hoeksche beijerland strijen numansdorp',
    'nissewaard': 'nissewaard spijkenisse', 'schiedam': 'schiedam schiedamse',
    'vlaardingen': 'vlaardingen vlaardingse', 'capelle-aan-den-ijssel': 'capelle',
    'voorne-aan-zee': 'voorne hellevoetsluis brielle westvoorne rockanje oostvoorne',
    'krimpenerwaard': 'krimpenerwaard schoonhoven bergambacht lekkerkerk',
    'goeree-overflakkee': 'goeree overflakkee middelharnis ouddorp sommelsdijk',
    'barendrecht': 'barendrecht', 'ridderkerk': 'ridderkerk', 'zwijndrecht': 'zwijndrecht',
    'molenlanden': 'molenlanden', 'gorinchem': 'gorinchem gorcum', 'maassluis': 'maassluis',
    'papendrecht': 'papendrecht', 'hendrik-ido-ambacht': 'ambacht', 'krimpen-aan-den-ijssel': 'krimpen',
    'sliedrecht': 'sliedrecht', 'alblasserdam': 'alblasserdam', 'hardinxveld-giessendam': 'hardinxveld giessendam',
    'albrandswaard': 'albrandswaard rhoon poortugaal',
    # Provincie Utrecht. De stad zelf staat er alleen met wijken in: 'Utrecht' en 'Utrechtse'
    # betekenen in een kop net zo vaak de provincie, en dan zou een verhaal uit Zeist als "andere
    # plaats" gelden.
    'utrecht': 'vleuten meern overvecht kanaleneiland hoograven lunetten vleuterweide',
    'amersfoort': 'amersfoort amersfoorts amersfoortse vathorst hooglanderveen',
    'veenendaal': 'veenendaal veenendaalse', 'zeist': 'zeist zeister dolder austerlitz',
    'nieuwegein': 'nieuwegein nieuwegeinse vreeswijk jutphaas',
    # Maarssen ontbreekt: de stam ervan valt samen met 'mars' (een stille mars)
    'stichtse-vecht': 'maarssenbroek breukelen loenen kockengen nieuwersluis',
    'vijfheerenlanden': 'vijfheerenlanden vianen leerdam meerkerk ameide lexmond',
    'woerden': 'woerden woerdense harmelen kamerik zegveld',
    # Houten staat er niet in: 'houten' is ook gewoon een woord (een houten brug)
    'utrechtse-heuvelrug': 'heuvelrug driebergen leersum amerongen maarn maarsbergen',
    'soest': 'soest soester soesterberg',
    'de-ronde-venen': 'mijdrecht vinkeveen abcoude wilnis baambrugge',
    'de-bilt': 'bilt bilthoven maartensdijk groenekan', 'ijsselstein': 'ijsselstein ijsselsteinse',
    'leusden': 'leusden achterveld', 'baarn': 'baarn baarnse',
    'wijk-bij-duurstede': 'duurstede cothen langbroek',
    'bunschoten-spakenburg': 'bunschoten spakenburg', 'rhenen': 'rhenen',
    'bunnik': 'bunnik odijk werkhoven', 'woudenberg': 'woudenberg', 'lopik': 'lopik',
    'montfoort': 'montfoort linschoten', 'oudewater': 'oudewater', 'eemnes': 'eemnes',
    'renswoude': 'renswoude',
    # Gelderland. Niet opgenomen omdat het ook gewone woorden zijn: Buren, Duiven, Putten, Dieren,
    # Beek en Lent, en plaatsen waarvan de stam met een gewoon woord samenvalt (Huissen, Neede,
    # Vaassen, Heteren). Elst, Loenen en Hengelo liggen ook in een andere provincie.
    'nijmegen': 'nijmegen nijmeegs nijmeegse dukenburg lindenholt',
    'arnhem': 'arnhem arnhems arnhemse presikhaaf schuytgraaf',
    'apeldoorn': 'apeldoorn apeldoorns apeldoornse ugchelen beekbergen hoenderloo',
    'ede': 'edese bennekom lunteren otterlo', 'barneveld': 'barneveld barneveldse voorthuizen kootwijkerbroek',
    'doetinchem': 'doetinchem doetinchemse gaanderen wehl', 'zutphen': 'zutphen zutphense warnsveld',
    'harderwijk': 'harderwijk harderwijkse hierden', 'nijkerk': 'nijkerk nijkerkse hoevelaken',
    'wageningen': 'wageningen wageningse', 'culemborg': 'culemborg culemborgse',
    'tiel': 'tiel tielse', 'zaltbommel': 'zaltbommel', 'maasdriel': 'maasdriel kerkdriel ammerzoden hedel',
    'west-betuwe': 'geldermalsen beesd haaften', 'neder-betuwe': 'kesteren ochten opheusden dodewaard',
    'overbetuwe': 'overbetuwe', 'lingewaard': 'lingewaard bemmel gendt',
    'zevenaar': 'zevenaar zevenaarse pannerden', 'westervoort': 'westervoort',
    'montferland': 'montferland didam heerenberg',
    'oude-ijsselstreek': 'ulft terborg gendringen varsseveld silvolde',
    'aalten': 'aalten dinxperlo', 'winterswijk': 'winterswijk winterswijkse',
    'oost-gelre': 'groenlo lichtenvoorde', 'berkelland': 'berkelland borculo eibergen ruurlo',
    'bronckhorst': 'bronckhorst vorden zelhem steenderen', 'lochem': 'lochem gorssel',
    'brummen': 'brummen eerbeek', 'voorst': 'twello', 'heerde': 'heerde wapenveld',
    'hattem': 'hattem', 'oldebroek': 'oldebroek wezep', 'elburg': 'elburg', 'nunspeet': 'nunspeet elspeet',
    'ermelo': 'ermelo', 'doesburg': 'doesburg', 'scherpenzeel': 'scherpenzeel',
    'wijchen': 'wijchen', 'druten': 'druten', 'west-maas-en-waal': 'dreumel wamel',
    'heumen': 'heumen malden', 'beuningen': 'beuningen', 'berg-en-dal': 'groesbeek millingen',
    'renkum': 'renkum oosterbeek doorwerth heelsum', 'rheden': 'rheden velp',
    # Flevoland en Overijssel. Niet opgenomen omdat het ook gewone woorden zijn of hun stam
    # daarmee samenvalt: Kampen, Losser, Enter, Ommen, Goor, Rijssen en Holten.
    'almere': 'almere almeerse almeerder', 'lelystad': 'lelystad lelystadse',
    'noordoostpolder': 'noordoostpolder emmeloord marknesse', 'dronten': 'dronten biddinghuizen swifterbant',
    'zeewolde': 'zeewolde', 'urk': 'urker',
    'enschede': 'enschede enschedese glanerbrug', 'zwolle': 'zwolle zwolse stadshagen',
    'deventer': 'deventer bathmen', 'hengelo': 'hengelose', 'almelo': 'almelo almelose',
    'hardenberg': 'hardenberg dedemsvaart', 'kampen': 'ijsselmuiden',
    'steenwijkerland': 'steenwijk steenwijkerland giethoorn vollenhove',
    'raalte': 'raalte heino', 'hellendoorn': 'hellendoorn nijverdal',
    'hof-van-twente': 'delden markelo', 'twenterand': 'twenterand vriezenveen vroomshoop',
    'oldenzaal': 'oldenzaal', 'dalfsen': 'dalfsen nieuwleusen', 'dinkelland': 'dinkelland denekamp ootmarsum',
    'wierden': 'wierden', 'haaksbergen': 'haaksbergen', 'losser': 'overdinkel',
    'zwartewaterland': 'zwartsluis genemuiden', 'tubbergen': 'tubbergen', 'olst-wijhe': 'olst wijhe',
    'staphorst': 'staphorst rouveen',
    # Zeeland, Groningen, Drenthe en Limburg (23 december 2026). Elke naam is getoetst aan twaalf
    # dagen koppen uit de andere regio's. Niet opgenomen omdat het ook gewone woorden of
    # achternamen zijn, of omdat hun stam daarmee samenvalt: Sluis, Veere (veer), Kapelle (kapel),
    # Hoek, Axel, Leek (lek), Haren, Roden (rode), Gieten, Rolde, Annen, Dalen, Sleen, Vries,
    # Borger, Diever (dief), Ruinen, Ter Apel (appel), Erica, Echt, Weert, Horst, Helden, Heel,
    # Herten, Tegelen (tegel), Klimmen, Stein, Vaals (val) en Mook (mok). Koudekerke, Afferden,
    # Mechelen en Sint-Maartensdijk liggen ook ergens anders; Valkenburg stond al bij Katwijk.
    # De stad Groningen staat er net als Utrecht alleen met wijken in: 'Groningen' en 'Groningse'
    # betekenen in een kop net zo vaak de provincie.
    'terneuzen': 'terneuzen terneuzense zaamslag sluiskil koewacht',
    'middelburg': 'middelburg middelburgs middelburgse arnemuiden',
    'vlissingen': 'vlissingen vlissings vlissingse souburg ritthem',
    'goes': 'goes goese kloetinge wolphaartsdijk',
    'schouwen-duiveland': 'duiveland zierikzee renesse haamstede bruinisse brouwershaven',
    'hulst': 'hulst hulster kloosterzande',
    'tholen': 'tholen thoolse annaland poortvliet scherpenisse stavenisse',
    'borsele': 'borsele borssele heinkenszand',
    'reimerswaal': 'reimerswaal yerseke kruiningen krabbendijke rilland',
    'sluis': 'oostburg breskens cadzand aardenburg',
    'veere': 'domburg westkapelle zoutelande oostkapelle', 'kapelle': 'wemeldinge biezelinge',
    'noord-beveland': 'kamperland kortgene colijnsplaat wissenkerke',
    'groningen': 'paddepoel vinkhuizen beijum lewenborg zernike',
    'westerkwartier': 'westerkwartier zuidhorn marum grootegast aduard',
    'midden-groningen': 'hoogezand sappemeer slochteren muntendam',
    'het-hogeland': 'winsum uithuizen bedum warffum',
    'eemsdelta': 'eemsdelta delfzijl appingedam loppersum eemshaven',
    'oldambt': 'oldambt winschoten scheemda finsterwolde',
    'stadskanaal': 'stadskanaal musselkanaal', 'veendam': 'veendam wildervank',
    'westerwolde': 'westerwolde vlagtwedde bellingwolde', 'pekela': 'pekela',
    'emmen': 'emmen klazienaveen', 'assen': 'assen asser',
    'hoogeveen': 'hoogeveen hoogeveense hollandscheveld', 'meppel': 'meppel meppeler nijeveen',
    'coevorden': 'coevorden schoonebeek', 'tynaarlo': 'tynaarlo eelde paterswolde zuidlaren',
    'midden-drenthe': 'beilen westerbork smilde', 'noordenveld': 'noordenveld norg peize',
    'aa-en-hunze': 'hunze gasselte', 'borger-odoorn': 'odoorn exloo valthermond',
    'de-wolden': 'wolden zuidwolde ruinerwold', 'westerveld': 'westerveld havelte dwingeloo vledder',
    'maastricht': 'maastricht maastrichts maastrichtse', 'venlo': 'venlo venlose blerick belfeld',
    'sittard-geleen': 'sittard sittardse geleen', 'heerlen': 'heerlen heerlense hoensbroek',
    'roermond': 'roermond roermondse swalmen', 'weert': 'weerter stramproy',
    'kerkrade': 'kerkrade kerkraadse eygelshoven',
    'peel-en-maas': 'panningen maasbree baarlo meijel kessel',
    'horst-aan-de-maas': 'sevenum grubbenvorst', 'venray': 'venray venrayse oostrum ysselsteyn',
    'landgraaf': 'landgraaf schaesberg nieuwenhagen', 'beekdaelen': 'beekdaelen schinnen nuth schinveld',
    'leudal': 'leudal heythuysen haelen roggel', 'echt-susteren': 'susteren',
    'brunssum': 'brunssum', 'eijsden-margraten': 'eijsden margraten', 'stein-l': 'elsloo urmond',
    'maasgouw': 'maasgouw maasbracht thorn', 'roerdalen': 'roerdalen melick posterholt herkenbosch',
    'gennep': 'gennep ottersum', 'meerssen': 'meerssen bunde', 'nederweert': 'nederweert ospel',
    'beek-l': 'spaubeek', 'valkenburg-aan-de-geul': 'houthem', 'beesel': 'beesel reuver',
    'gulpen-wittem': 'gulpen wittem', 'bergen-l': 'siebengewald', 'voerendaal': 'voerendaal',
    'simpelveld': 'simpelveld bocholtz', 'vaals': 'vijlen', 'mook-en-middelaar': 'molenhoek',
    # Brabant en Fryslân (25 december 2026), op dezelfde manier getoetst. Niet opgenomen omdat het
    # ook gewone woorden of achternamen zijn, of omdat hun stam daarmee samenvalt: Best, Son, Oss,
    # Asten, Made, Rijen, Leur, Grave, Mill, Lith, Riel, Beek, Engelen, Haaren, Lemmer, Balk, Nes,
    # Oosterwolde, Bosch, Nispen, Gestel, Schaijk en Ravenstein. Berkel (Tilburg) en Zeeland
    # (Maashorst) liggen ook ergens anders.
    'eindhoven': 'eindhoven eindhovens eindhovense woensel',
    'tilburg': 'tilburg tilburgs tilburgse tilburger udenhout reeshof enschot',
    'breda': 'breda bredase bredaas prinsenbeek ulvenhout',
    'den-bosch': 'bossche rosmalen hertogenbosch nuland',
    'helmond': 'helmond helmonds helmondse brandevoort', 'oss': 'berghem megen',
    'land-van-cuijk': 'cuijk cuijkse boxmeer',
    'meierijstad': 'meierijstad veghel veghelse schijndel oedenrode',
    'roosendaal': 'roosendaal roosendaalse wouw', 'bergen-op-zoom': 'halsteren lepelstraat',
    'maashorst': 'maashorst uden udense volkel',
    'altena': 'werkendam woudrichem nieuwendijk almkerk', 'oosterhout': 'oosterhout oosterhoutse',
    'waalwijk': 'waalwijk waalwijkse waspik', 'veldhoven': 'veldhoven veldhovense',
    'heusden': 'heusden vlijmen drunen', 'etten-leur': 'ettenleur',
    'geldrop-mierlo': 'geldrop mierlo', 'moerdijk': 'moerdijk zevenbergen klundert fijnaart',
    'boxtel': 'boxtel boxtelse liempde', 'deurne': 'deurne liessel neerkant',
    'bernheze': 'bernheze heesch dinther heeswijk nistelrode',
    'oisterwijk': 'oisterwijk moergestel', 'vught': 'vught vughtse helvoirt',
    'gemert-bakel': 'gemert bakel', 'valkenswaard': 'valkenswaard valkenswaardse',
    'halderberge': 'halderberge gastel oudenbosch',
    'sint-michielsgestel': 'michielsgestel dungen berlicum', 'dongen': 'dongen dongense',
    'drimmelen': 'drimmelen terheijden', 'gilze-en-rijen': 'gilze', 'goirle': 'goirle goirlese',
    'steenbergen': 'steenbergen dinteloord', 'laarbeek': 'laarbeek aarle rixtel lieshout',
    'loon-op-zand': 'kaatsheuvel', 'nuenen-gerwen-en-nederwetten': 'nuenen',
    'rucphen': 'rucphen rucphense sprundel', 'zundert': 'zundert zundertse rijsbergen',
    'geertruidenberg': 'geertruidenberg raamsdonksveer raamsdonk',
    'woensdrecht': 'woensdrecht hoogerheide ossendrecht huijbergen', 'bladel': 'bladel hapert',
    'cranendonck': 'cranendonck budel maarheeze', 'eersel': 'eersel eerselse',
    'oirschot': 'oirschot oirschotse middelbeers', 'someren': 'someren', 'bergeijk': 'bergeijk',
    'son-en-breugel': 'breugel', 'waalre': 'waalre', 'heeze-leende': 'heeze leende',
    'hilvarenbeek': 'hilvarenbeek', 'reusel-de-mierden': 'reusel mierden', 'boekel': 'boekel',
    'alphen-chaam': 'chaam', 'baarle-nassau': 'baarle',
    'leeuwarden': 'leeuwarden leeuwarder leeuwarders grou stiens',
    'sudwest-fryslan': 'sneek sneker bolsward workum makkum',
    'smallingerland': 'smallingerland drachten drachtster', 'de-fryske-marren': 'joure',
    'heerenveen': 'heerenveen heerenveense akkrum jubbega',
    'waadhoeke': 'waadhoeke franeker berltsum',
    'noardeast-fryslan': 'noardeast dokkum dokkumer kollum holwerd',
    'tytsjerksteradiel': 'tytsjerksteradiel burgum hurdegaryp',
    'opsterland': 'opsterland gorredijk beetsterzwaag ureterp',
    'achtkarspelen': 'achtkarspelen buitenpost surhuisterveen',
    'weststellingwerf': 'weststellingwerf wolvega',
    'ooststellingwerf': 'ooststellingwerf appelscha haulerwijk',
    'dantumadiel': 'dantumadiel damwald', 'harlingen': 'harlingen harlinger',
    'terschelling': 'terschelling', 'ameland': 'ameland', 'schiermonnikoog': 'schiermonnikoog',
    'vlieland': 'vlieland',
    # Noord-Holland (25 december 2026). Niet opgenomen als gewoon woord of achternaam: Helder, Zwaag,
    # Blokker, Petten, Marken, Broek, De Rijp, Koog, Velsen (Van Velzen), Zaanse (Van Zanen) en
    # Schalkwijk. Hoorn (Den Hoorn) en Ouderkerk liggen ook in Zuid-Holland; Schiphol is landelijk.
    'amsterdam': 'amsterdam amsterdams amsterdamse amsterdammer weesp',
    'haarlem': 'haarlem haarlems haarlemse haarlemmer',
    'haarlemmermeer': 'haarlemmermeer hoofddorp vennep badhoevedorp zwanenburg',
    'zaanstad': 'zaanstad zaandam krommenie wormerveer assendelft',
    'alkmaar': 'alkmaar alkmaars alkmaarse', 'amstelveen': 'amstelveen amstelveense',
    'purmerend': 'purmerend purmerendse beemster', 'hilversum': 'hilversum hilversums hilversumse',
    'dijk-en-waard': 'heerhugowaard langedijk',
    'velsen': 'velserbroek ijmuiden santpoort driehuis',
    'gooise-meren': 'bussum naarden muiden muiderberg', 'den-helder': 'denhelder julianadorp',
    'hollands-kroon': 'wieringen wieringermeer wieringerwerf',
    'schagen': 'schagen schager warmenhuizen callantsoog',
    'medemblik': 'medemblik wognum andijk wervershoof', 'beverwijk': 'beverwijk beverwijkse',
    'heemskerk': 'heemskerk heemskerkse', 'castricum': 'castricum castricumse akersloot limmen',
    'edam-volendam': 'edam volendam volendamse volendammer',
    'aalsmeer': 'aalsmeer aalsmeerse kudelstaart', 'diemen': 'diemen diemense',
    'uithoorn': 'uithoorn uithoornse kwakel', 'bergen-nh': 'egmond schoorl',
    'heemstede': 'heemstede heemsteedse', 'heiloo': 'heiloo heilooer',
    'bloemendaal': 'bloemendaal bloemendaalse overveen bennebroek',
    'koggenland': 'koggenland obdam avenhorn', 'stede-broec': 'bovenkarspel grootebroek',
    'drechterland': 'drechterland hoogkarspel venhuizen', 'enkhuizen': 'enkhuizen enkhuizer',
    'waterland': 'monnickendam', 'zandvoort': 'zandvoort zandvoortse',
    'wormerland': 'wormerland jisp', 'ouder-amstel': 'duivendrecht',
    'texel': 'texel texels texelse', 'blaricum': 'blaricum blaricumse',
    'opmeer': 'opmeer spanbroek', 'uitgeest': 'uitgeest', 'landsmeer': 'landsmeer',
    'laren-nh': 'larense', 'oostzaan': 'oostzaan',
}

_NIET_WOORD = re.compile(r'[^a-z0-9]+')
_ADRES_ID = re.compile(r'~[a-z0-9]+$', re.IGNORECASE)
_DUIZENDTAL = re.compile(r'(\d)\.(\d{3})(?!\d)')
_TOKEN = re.compile(r"[^\W_][\w]*", re.UNICODE)
_WEGNUMMER = re.compile(r'^[an]\d{1,3}$')
# Woorden in hoofdletters die een etiket zijn en geen naam
_ETIKETTEN = frozenset('update live lees terug video foto fotos premium net binnen column opinie'.split())


# Dagoverzichten ("Brand in villa, kerstman gestolen en vrijspraak voor agent op 22 december",
# "Nieuwsoverzicht 23/12 | ..."). Ze noemen elk nieuwtje van die dag en wonnen het zo van het
# artikel zelf, of van een heel ander verhaal.
_OVERZICHT = re.compile(
    r"^(het )?(nieuws|week)overzicht\b"
    r"|(, | en ).* op ((maan|dins|woens|donder|vrij|zater|zon)dag )?\d{1,2} (januari|februari|maart|april|mei|juni"
    r"|juli|augustus|september|oktober|november|december)$", re.IGNORECASE)


def is_overzicht(titel):
    return bool(_OVERZICHT.search((titel or '').strip()))


def _zonder_accenten(tekst):
    return ''.join(c for c in unicodedata.normalize('NFKD', tekst) if not unicodedata.combining(c))


def _ruwe_stam(woord):
    if woord.isdigit():
        return woord
    w = woord
    for uitgang, minimaal in (('sche', 7), ('ers', 6), ('en', 5), ('se', 6), ('er', 6), ('e', 5), ('s', 5)):
        if w.endswith(uitgang) and len(w) - len(uitgang) >= minimaal - 2:
            w = w[:-len(uitgang)]
            break
    if w.endswith('z'):
        w = w[:-1] + 's'
    elif w.endswith('v'):
        w = w[:-1] + 'f'
    return re.sub(r'(.)\1', r'\1', w)          # dubbele letters samen: 'boom' en 'bom(en)'


_ZELFDE = {w: vorm for vorm, rij in _SYNONIEMEN.items() for w in rij.split()}
# Plaatsnamen waarvan de ruwe stam te kort wordt om mee te tellen (Emmen wordt 'em', Assen 'as'):
# die houden hun eigen vorm, anders verdwijnen ze uit elke kop.
_ZELFDE.update({'emmen': 'emmen', 'assen': 'assen'})
_GEMEENTE = {(_ZELFDE.get(w) or _ruwe_stam(w)): gemeente
             for gemeente, rij in _PLAATSEN.items() for w in rij.split()}

# Een gemeentenaam uit meer woorden (Hendrik-Ido-Ambacht, De Ronde Venen, Stichtse Vecht) wordt
# als één woord gelezen. Anders tellen de losse delen als zeldzame woorden en als namen: twee
# verhalen uit Hendrik-Ido-Ambacht delen dan "Hendrik" en "Ido" en lijken daardoor hetzelfde
# verhaal. Dat speelt vooral bij intro's, waar de plaats bijna altijd voluit staat.
_SAMENGESTELD = {}
for _g in _PLAATSEN:
    _delen = _g.split('-')
    if len(_delen) >= 2 and sum(1 for d in _delen if len(d) >= 3) >= 2:
        _SAMENGESTELD[''.join(_delen)] = (_g, r'[\s-]+'.join(re.escape(d) for d in _delen))
for _woord, (_g, _) in _SAMENGESTELD.items():
    _GEMEENTE.setdefault(_ruwe_stam(_woord), _g)
_PLAATSNAAM = re.compile(r'(?<![a-z0-9])(?:' + '|'.join(
    f'(?P<p{i}>{patroon})' for i, (_, (_, patroon)) in enumerate(sorted(_SAMENGESTELD.items(), key=lambda x: -len(x[0])))
) + r')(?![a-z0-9])', re.IGNORECASE) if _SAMENGESTELD else None
_PLAATSWOORD = [w for w, _ in sorted(_SAMENGESTELD.items(), key=lambda x: -len(x[0]))]


def _plaatsnamen_samen(tekst, hoofdletter=False):
    """Zet 'Hendrik-Ido-Ambacht' om in één woord. De tekst mag accenten en hoofdletters hebben;
    gezocht wordt zonder accenten (de gemeentenamen in de lijst hebben er geen)."""
    if not _PLAATSNAAM or not tekst:
        return tekst
    def een_woord(m):
        woord = next(_PLAATSWOORD[int(k[1:])] for k, v in m.groupdict().items() if v)
        return woord.capitalize() if hoofdletter else woord
    return _PLAATSNAAM.sub(een_woord, tekst)
# De gewone woorden waar synoniemen naartoe gaan (dood, brand, ongeluk) zijn ook alledaags
ALLEDAAGS = (frozenset(_ZELFDE.get(w) or _ruwe_stam(w) for w in _ALLEDAAGS.split())
             | frozenset(v for v in _SYNONIEMEN if not v.isdigit()))


def stam(woord):
    """Een ruwe Nederlandse woordstam. Niet taalkundig juist, wel aan beide kanten gelijk:
    'branden' en 'brand', 'Schiedamse' en 'Schiedam', 'huizen' en 'woning' komen op hetzelfde uit."""
    return _ZELFDE.get(woord) or _ruwe_stam(woord)


def plaatsen(woordstammen, sectie=None):
    """De gemeenten die in een kop (of in de rubriek van het webadres) genoemd worden."""
    gevonden = {_GEMEENTE[w] for w in woordstammen if w in _GEMEENTE}
    if sectie and sectie in _PLAATSEN:
        gevonden.add(sectie)
    return gevonden


# Wie op één gemeente gericht is, herken je aan het begin van het webadres: ijmuidensdagblad.nl,
# haarlem.nieuws.nl, rodi.nl/dijkenwaard
_BRONNAAM = {re.sub('[^a-z]', '', naam): gemeente for gemeente, namen_ in _PLAATSEN.items()
             for naam in [gemeente, *namen_.split()] if len(naam) >= 5}
_BRONBEGIN = re.compile('|'.join(sorted(_BRONNAAM, key=len, reverse=True)))
# Eigen sites van één stad. Noemt een artikel daar geen plaats, dan speelt het in die stad.
_THUIS = {'at5_nl': 'amsterdam', 'denhaagfm_nl': 'den-haag'}


def bronplaats(url):
    """De gemeente waar de bron van een verhaal over gaat, als verzameling; leeg als die breder is."""
    m = re.match(r'^https?://(?:www\.)?([^/.]+)[^/]*/([^/]*)', (url or '').lower())
    if not m:
        return set()
    begin = _BRONBEGIN.match(m.group(1).replace('-', ''))
    gemeente = _BRONNAAM.get(begin.group(0)) if begin else _BRONNAAM.get(m.group(2).replace('-', ''))
    return {gemeente} if gemeente else set()


def _adreswoorden(url):
    """De leesbare woorden uit het laatste stuk van een webadres."""
    if not url:
        return ''
    pad = re.sub(r'^https?://[^/]+', '', url).split('?')[0].split('#')[0]
    stukken = [s for s in pad.split('/') if s]
    if not stukken:
        return ''
    laatste = _ADRES_ID.sub('', re.sub(r'\.html?$', '', stukken[-1]))
    return laatste.replace('-', ' ') if '-' in laatste else ''


def woorden(titel, url=None):
    """De betekenisvolle woordstammen van een kop (en zijn webadres), als verzameling."""
    tekst = _plaatsnamen_samen(_zonder_accenten(f'{titel or ""} {_adreswoorden(url)}').lower())
    tekst = _DUIZENDTAL.sub(r'\1\2', tekst)       # 7.500 en 20.000 als 7500 en 20000, zoals in een webadres
    uit = set()
    for w in _NIET_WOORD.split(tekst):
        if not w or w in STOPWOORDEN:
            continue
        if w.isdigit():
            if len(w) >= 2:
                uit.add(w)
            continue
        if len(w) < 3:
            continue
        s = stam(w)
        if len(s) >= 3 and s not in STOPWOORDEN:
            uit.add(s)
    return uit


def _gelijkenis(a, b):
    """Hoe sterk twee woordstammen op elkaar lijken: 1 gelijk, 0,6 samenstelling, 0 niets."""
    if a == b:
        return 1.0
    kort, lang = (a, b) if len(a) <= len(b) else (b, a)
    if len(kort) >= 5 and not kort.isdigit() and (lang.startswith(kort) or lang.endswith(kort)):
        # Een samenstelling voegt een heel woord toe: 'flatbrand' en 'flat', 'bakkerij' en 'bakker'.
        # Scheelt het maar een of twee letters, dan is het een ander woord ('gewon' en 'gewond',
        # 'politie' en 'politiek') of een vervoeging die de woordstam had moeten vangen.
        if len(lang) - len(kort) >= 3 and len(kort) >= 5:
            return 0.6
    return 0.0


def namen(titel):
    """De namen in een kop: woorden met een hoofdletter die niet aan het begin van een zin staan,
    afkortingen in hoofdletters (HTM, ADO) en codes met een cijfer (A12). Het eerste woord van een
    zin telt alleen mee als het woord erna ook een naam is ("Klaas Wels keert terug"). Geeft
    (namen, eerste_woorden): de tweede verzameling zijn de zinsbeginnen waarvan nog niet vaststaat
    of ze een naam zijn; de Koppelaar kijkt of ze elders midden in een zin met hoofdletter staan."""
    zeker, begin = set(), set()
    if not titel:
        return zeker, begin
    titel = _plaatsnamen_samen(_zonder_accenten(titel), hoofdletter=True)
    stukken = [(m.group(0), m.start()) for m in _TOKEN.finditer(titel)]
    vorige_eind = 0
    eerste = True
    kandidaten = []
    for woord, start in stukken:
        tussen = titel[vorige_eind:start]
        if any(c in tussen for c in ':.?!|;‘“"(') or (tussen.strip() in ("'", '’') and vorige_eind == 0):
            eerste = True
        vorige_eind = start + len(woord)
        laag = _zonder_accenten(woord).lower()
        hoofdletters = sum(1 for c in woord if c.isupper())
        cijfer = any(c.isdigit() for c in woord) and any(c.isalpha() for c in woord)
        afkorting = hoofdletters >= 2 and woord.isupper() and len(woord) <= 6
        naamvorm = woord[0].isupper() or cijfer
        if laag in _ETIKETTEN and woord.isupper():
            eerste = True                   # na "UPDATE" of "LIVE" begint de zin pas
            continue
        if laag in STOPWOORDEN or len(laag) < 2 or woord.isdigit():
            kandidaten.append((laag, False, eerste, False))
        else:
            kandidaten.append((laag, naamvorm, eerste, afkorting or cijfer))
        eerste = False
    for i, (laag, naamvorm, eerst, hard) in enumerate(kandidaten):
        if not naamvorm:
            continue
        if hard or not eerst:
            zeker.add(laag)
        elif i + 1 < len(kandidaten) and kandidaten[i + 1][1] and not kandidaten[i + 1][2]:
            zeker.add(laag)                 # zinsbegin gevolgd door een naam: "Klaas Wels", "Den Haag"
        else:
            begin.add(laag)
    return zeker, begin


def _tijd(iso):
    if not iso:
        return None
    try:
        t = datetime.fromisoformat(str(iso).replace('Z', '+00:00'))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _factor(w):
    """Hoeveel een woord meetelt naast zijn zeldzaamheid."""
    if w in ALLEDAAGS:
        return _ALLEDAAGS_FACTOR
    if _WEGNUMMER.match(w):
        return WEGNUMMER_FACTOR
    return 1.0


class Koppelaar:
    """Vergelijkt verhalen van concurrenten met de eigen artikelen van één regio."""

    def __init__(self, concurrent, eigen):
        """Beide lijsten bevatten dicts met ten minste id, titel en url. Voor de tijd wordt
        'eerste_gezien' gebruikt (en bij eigen artikelen liever 'publicatie_tijd'). Eigen
        dagoverzichten doen niet mee."""
        self.concurrent = [self._bereid(a, _tijd(a.get('eerste_gezien'))) for a in concurrent]
        self.eigen = [self._bereid(a, _tijd(a.get('publicatie_tijd')) or _tijd(a.get('eerste_gezien')))
                      for a in eigen if not is_overzicht(a.get('titel'))]

        # Hoe zeldzaam is elk woord in alle koppen samen? Zeldzaam telt kwadratisch zwaarder:
        # een gedeelde achternaam zegt veel meer dan twee keer een gedeeld alledaags woord.
        alle = self.concurrent + self.eigen
        telling = {}
        for a in alle:
            for w in a['_w']:
                telling[w] = telling.get(w, 0) + 1
        n = max(1, len(alle))
        hoogste = math.log((n + 1) / 1.5)
        # Twee gewichten per woord: alleen naar zeldzaamheid (voor de gelijkenis van twee koppen,
        # ook gebruikt om onderwerpen te bundelen), en met alledaagse woorden licht geteld (voor
        # het oordeel of wij een verhaal hebben).
        self._zeldzaam = {w: max(0.05, math.log((n + 1) / (df + 0.5)) / hoogste) ** 2
                          for w, df in telling.items()}
        self._gewicht = {w: g * _factor(w) for w, g in self._zeldzaam.items()}

        # Een woord aan het begin van een zin is een naam als het ergens anders midden in een
        # zin met een hoofdletter staat ("Feyenoord verliest" naast "Fans van Feyenoord").
        zeker = set()
        for a in alle:
            zeker |= a['_n']
        for a in alle:
            a['_n'] = a['_n'] | (a.pop('_n0') & zeker)
            # Namen uit de intro. Ze tellen niet mee voor wat elders een naam is: zonder intro's
            # moet de uitkomst precies dezelfde zijn als voorheen.
            if a['_wi']:
                a['_ni'] = (a['_ni'] | (a.pop('_ni0') & (zeker | a['_ni']))) - a['_n']

        self._per_id = {a.get('id'): a for a in self.eigen}
        self._per_kop = {}
        for a in self.eigen:
            self._per_kop.setdefault(_kale_kop(a.get('titel')), []).append(a)

        # Per woordstam: welke eigen artikelen hebben hem (voor de snelheid)
        self._index = {}
        for i, a in enumerate(self.eigen):
            for w in a['_w']:
                self._index.setdefault(w, set()).add(i)
        self._lange_woorden = [w for w in self._index if len(w) >= 4 and not w.isdigit()]
        # En welke hebben hem in hun intro. Alleen woorden die naar één verhaal kunnen wijzen:
        # op "gemeente" of "brand" in een intro lijkt bijna elk artikel.
        self._index_intro = {}
        for i, a in enumerate(self.eigen):
            for w in a['_wi']:
                if w not in ALLEDAAGS and w not in _GEMEENTE and (len(w) >= 4 or (w.isdigit() and len(w) >= 3)):
                    self._index_intro.setdefault(w, set()).add(i)

    @staticmethod
    def _bereid(a, tijd):
        w = woorden(a.get('titel'), a.get('url'))
        zeker, begin = namen(a.get('titel'))
        uit = dict(a, _w=w, _t=tijd, _p=plaatsen(w, a.get('sectie')), _n=zeker, _n0=begin,
                   _wi=frozenset(), _pi=frozenset(), _ni=set(), _ni0=set())
        if INTRO_UIT:
            return uit
        # De intro en de trefwoorden (alleen eigen artikelen hebben ze): de woorden die niet al in
        # de kop staan, de plaatsen en de namen.
        intro = a.get('intro') or ''
        trefwoorden = a.get('trefwoorden') or ''
        if isinstance(trefwoorden, (list, tuple)):
            trefwoorden = ' | '.join(str(t) for t in trefwoorden)
        if intro or trefwoorden:
            alle = woorden(f'{intro} {trefwoorden}')
            ni, ni0 = namen(intro)
            for t in trefwoorden.split('|'):
                n1, n0 = namen(t.strip())
                ni |= n1
                ni0 |= n0
            uit.update(_wi=frozenset(alle - w), _pi=frozenset(plaatsen(alle)), _ni=ni, _ni0=ni0)
        return uit

    def gewicht(self, w, zeldzaam=False):
        """Het gewicht van een woord. Met zeldzaam=True alleen naar zeldzaamheid."""
        if zeldzaam:
            return self._zeldzaam.get(w, 1.0)
        return self._gewicht.get(w, _factor(w))

    def _gedeeld(self, a, b, zeldzaam=False):
        """De woorden van a die ook in b staan: [(woord, gewicht van wat gedeeld is)]. Bij een
        samenstelling telt het gewicht van het gewoonste van de twee woorden, en maar voor een
        deel: 'schoorsteenbrand' en 'brand' delen 'brand', niet het zeldzame geheel."""
        wb = b['_w']
        uit = []
        for w in a['_w']:
            if w in wb:
                uit.append((w, self.gewicht(w, zeldzaam)))
                continue
            beste = 0.0
            for v in wb:
                g = _gelijkenis(w, v)
                if g:
                    beste = max(beste, g * min(self.gewicht(w, zeldzaam), self.gewicht(v, zeldzaam)))
            if beste:
                uit.append((w, beste))
        return uit

    def score(self, a, b):
        """Geeft (gelijkenis tussen 0 en 1, aantal gedeelde woorden) voor twee artikelen: welk
        deel van het gewicht van de koppen gedeeld wordt, alleen naar zeldzaamheid gewogen.
        De kansenlijst bundelt hiermee verhalen van verschillende concurrenten tot één onderwerp."""
        wa, wb = a['_w'], b['_w']
        if not wa or not wb:
            return 0.0, 0
        gedeeld = self._gedeeld(a, b, zeldzaam=True)
        if not gedeeld:
            return 0.0, 0
        return self._gelijkenis(a, b, gedeeld, zeldzaam=True), len(gedeeld)

    def _gelijkenis(self, a, b, gedeeld, zeldzaam=False):
        totaal_a = sum(self.gewicht(w, zeldzaam) for w in a['_w'])
        totaal_b = sum(self.gewicht(w, zeldzaam) for w in b['_w'])
        # Gedeeld gewicht ten opzichte van de kortste kop, gedempt door de langste: een korte kop
        # die helemaal in een lange zit telt hoog, maar niet zo hoog als twee gelijke koppen.
        s = sum(g for _, g in gedeeld) / (0.65 * min(totaal_a, totaal_b) + 0.35 * max(totaal_a, totaal_b))
        if len(gedeeld) < 2:
            s *= 0.5          # één gedeeld woord is te mager, hoe zeldzaam ook
        if a['_p'] and b['_p'] and not (a['_p'] & b['_p']):
            s *= 0.55         # allebei een plaats, maar niet dezelfde gemeente
        return min(1.0, s)

    def _zelfde_namen(self, a, b):
        """Namen die in beide koppen staan. Plaatsnamen, wegnummers en alledaagse woorden met een
        hoofdletter ("Festival") tellen niet als naam."""
        return {n for n in a['_n'] & b['_n']
                if _ruwe_stam(n) not in _GEMEENTE and not _WEGNUMMER.match(n) and stam(n) not in ALLEDAAGS}

    def bewijs(self, a, b, gedeeld=None):
        """Hoeveel de gedeelde woorden zelf waard zijn, los van de lengte van de koppen: de som
        van hun gewichten, plus iets voor elke gedeelde naam (hooguit twee) en voor dezelfde
        gemeente. Plaatsnamen zelf tellen niet mee als woord; die zitten in de gemeente."""
        if gedeeld is None:
            gedeeld = self._gedeeld(a, b)
        som = sum(g for w, g in gedeeld if w not in _GEMEENTE)
        som += NAAM_BONUS * min(2, len(self._zelfde_namen(a, b)))
        if a['_p'] & b['_p']:
            som += PLAATS_BONUS
        elif a['_p'] and b['_p']:
            som *= 0.6
        return som

    def _ankers(self, a, b, gedeeld):
        """De gedeelde woorden die naar één verhaal wijzen. Geeft (aantal ankers, kern): ankers
        zijn gedeelde niet-alledaagse woorden en gedeelde namen. Kern is waar als er een lang,
        zeldzaam woord gedeeld wordt ("hubertustunnel", "boksschool") of twee namen ("Klaas
        Wels"). Eén gedeelde naam is geen kern: Jade, Noord en Pro zijn ook gewoon woorden."""
        wb = b['_w']
        namen_ = self._zelfde_namen(a, b)
        naamstammen = {stam(n) for n in namen_} | {_ruwe_stam(n) for n in namen_}
        ankers = set()
        kern = len(namen_) >= 2
        for w, g in gedeeld:
            if w not in wb or w in _GEMEENTE or w in ALLEDAAGS or _WEGNUMMER.match(w):
                continue            # samenstellingen tellen wel als bewijs, niet als anker
            if g >= ANKER_GEWICHT or w in naamstammen:
                ankers.add(w)
                if g >= KERN_GEWICHT and len(w) >= KERN_LENGTE:
                    kern = True
        # een naam waarvan de woordstam is weggevallen ("Wels" wordt "wel") telt ook
        los = [n for n in namen_ if stam(n) not in ankers and _ruwe_stam(n) not in ankers]
        return len(ankers) + len(los), kern

    def oordeelscore(self, a, b):
        """De score waarop het oordeel valt. Eerst op de koppen. Is dat geen "hebben wij ook" en
        heeft ons artikel een intro, dan telt die mee als extra bewijs; de intro kan de score
        alleen verhogen. Geeft (score, aantal gedeelde woorden, via): via is 'intro' als de intro
        de doorslag gaf."""
        s, treffers = self._oordeel_kop(a, b)
        if s >= GEHAD or not b['_wi']:
            return s, treffers, None
        si, ti = self._oordeel_intro(a, b)
        if si > s and (si >= TWIJFEL):
            return si, ti, 'intro'
        return s, treffers, None

    def _oordeel_intro(self, a, b):
        """Het oordeel als ook de intro en de trefwoorden van ons artikel (b) meetellen.

        Een woord uit de kop van de concurrent dat niet in onze kop staat maar wel in onze intro
        telt als gedeeld, voor INTRO_FACTOR van zijn gewicht. De lat ligt hoger dan bij koppen:

        Hebben wij ook: twee ankers (zeldzame woorden of namen, alledaagse woorden tellen niet)
        waarvan er één sterk is (een naam of een lang zeldzaam woord), ruim bewijs, en de helft
        van de kop van de concurrent komt bij ons terug. Of één anker,
        dezelfde gemeente, en bijna de hele kop komt terug ("Man (34) overleden na botsing op A12
        bij Zoetermeer" tegenover onze intro met 34-jarige, Zoetermeer, A12 en botsing).
        Twijfel: er is ten minste één anker en een deel van de kop komt terug. Alleen alledaagse
        woorden delen met een intro zegt niets en levert dus ook geen twijfel op: anders moest een
        mens naar alles kijken. Noemt de concurrent een gemeente en noemen wij alleen andere, dan
        is het ander nieuws, ook al is het dezelfde soort gebeurtenis (een inzamelactie voor de
        voedselbank in Ridderkerk en een in Maassluis)."""
        gedeeld = self._gedeeld(a, b)
        al = {w for w, _ in gedeeld}
        via_intro = [(w, self.gewicht(w) * INTRO_FACTOR) for w in a['_w'] if w not in al and w in b['_wi']]
        if not via_intro:
            return 0.0, 0
        alles = gedeeld + via_intro

        # Noemt onze kop of onze intro de gemeente uit de kop van de concurrent, dan is het
        # dezelfde plaats (de rechtbank in Den Haag in onze kop, de verdachte uit Zoetermeer in
        # onze intro). Noemen wij wel plaatsen maar niet die, dan is het ander nieuws.
        plaatsen_b = b['_p'] | b['_pi']
        zelfde_plaats = bool(a['_p'] & plaatsen_b)
        andere_plaats = bool(a['_p'] and plaatsen_b and not zelfde_plaats)

        namen_ = {n for n in a['_n'] & (b['_n'] | b['_ni'])
                  if _ruwe_stam(n) not in _GEMEENTE and not _WEGNUMMER.match(n) and stam(n) not in ALLEDAAGS}
        naamstammen = {stam(n) for n in namen_} | {_ruwe_stam(n) for n in namen_}

        bewijs = sum(g for w, g in alles if w not in _GEMEENTE) + NAAM_BONUS * min(2, len(namen_))
        if zelfde_plaats:
            bewijs += PLAATS_BONUS
        elif andere_plaats:
            bewijs *= 0.6

        ankers = set()
        kern = len(namen_) >= 2
        # Sterk: een gedeelde naam of een lang zeldzaam woord. Zonder zo'n woord delen twee
        # koppen alleen een zegswijze ("bereikt het hoogste punt") en gaat het om iets anders.
        sterk = bool(namen_)
        for w, g in alles:
            if w in _GEMEENTE or w in ALLEDAAGS or _WEGNUMMER.match(w):
                continue
            if w not in b['_w'] and w not in b['_wi']:
                continue            # een samenstelling: wel bewijs, geen anker
            if g >= ANKER_GEWICHT or w in naamstammen:
                ankers.add(w)
                if self.gewicht(w) >= KERN_GEWICHT and len(w) >= KERN_LENGTE and not w.isdigit():
                    sterk = True
                if g >= KERN_GEWICHT and len(w) >= KERN_LENGTE:
                    kern = True
        aantal_ankers = len(ankers) + len([n for n in namen_ if stam(n) not in ankers and _ruwe_stam(n) not in ankers])
        aantal = sum(1 for w, _ in alles if w not in _GEMEENTE)
        # Welk deel van de kop van de concurrent komt bij ons terug, in onze kop of onze intro?
        # Hier telt een woord uit de intro voluit: het gaat om wat er terugkomt, niet om hoe
        # sterk het bewijs is.
        totaal = sum(self.gewicht(w) for w in a['_w'])
        terug = sum(g for _, g in gedeeld) + sum(self.gewicht(w) for w, _ in via_intro)
        dekking = min(1.0, terug / totaal) if totaal else 0.0

        # Een lang zeldzaam woord ("kern") is hier geen vrijbrief zoals bij koppen: in een intro van
        # dertig woorden staat sneller toevallig een woord als "verkrachting" of "dienstregeling".
        # Daarom moet altijd een flink deel van de kop van de concurrent bij ons terugkomen.
        gehad = not andere_plaats and (
            (aantal_ankers >= 2 and sterk and bewijs >= BEWIJS_KERN + INTRO_MARGE and dekking >= INTRO_DEKKING)
            or (aantal_ankers >= 1 and zelfde_plaats and aantal >= 4 and dekking >= INTRO_DEKKING_RUIM
                and bewijs >= BEWIJS_KERN + 3 * INTRO_MARGE))
        twijfel = not andere_plaats and (
            (aantal_ankers >= 2 and bewijs >= BEWIJS_TWIJFEL + INTRO_MARGE and (kern or dekking >= INTRO_DEKKING_TWIJFEL))
            or (aantal_ankers >= 1 and aantal >= 2 and bewijs >= BEWIJS_TWIJFEL + 2 * INTRO_MARGE
                and ((zelfde_plaats and dekking >= INTRO_DEKKING_TWIJFEL) or dekking >= INTRO_DEKKING)))
        if gehad:
            s = GEHAD + 0.02 + min(0.25, max(0.0, bewijs - BEWIJS_GOED) * 0.2)
        elif twijfel:
            s = min(GEHAD - 0.01, TWIJFEL + min(0.19, max(0.0, bewijs - BEWIJS_NIETS) * 0.15))
        else:
            s = 0.0
        return min(1.0, s), len(alles)

    def _oordeel_kop(self, a, b):
        """Het oordeel op de koppen alleen: de gelijkenis, bijgesteld door het bewijs.

        Hebben wij ook: de koppen delen twee dingen die naar één verhaal wijzen (twee zeldzame
        woorden, twee namen, of een lang zeldzaam woord en nog iets) en lijken ook verder
        genoeg op elkaar. Twijfel: er is een aanwijzing, maar niet genoeg. Delen de koppen
        alleen alledaagse woorden ("brand", "woning", "gewond"), dan is het hooguit twijfel."""
        gedeeld = self._gedeeld(a, b)
        if not gedeeld or not a['_w'] or not b['_w']:
            return 0.0, 0
        s = self._gelijkenis(a, b, gedeeld)
        bewijs = self.bewijs(a, b, gedeeld)
        aantal = sum(1 for w, _ in gedeeld if w not in _GEMEENTE)
        ankers, kern = self._ankers(a, b, gedeeld)
        zelfde_plaats = bool(a['_p'] & b['_p'])
        andere_plaats = bool(a['_p'] and b['_p'] and not zelfde_plaats)

        gehad = not andere_plaats and (
            (ankers >= 2 and bewijs >= BEWIJS_KERN and (kern or s >= TWIJFEL))
            or (kern and aantal >= 2 and bewijs >= BEWIJS_KERN + 0.1)
            or (ankers >= 1 and aantal >= 2 and bewijs >= BEWIJS_KERN and s >= TWIJFEL + 0.05)
            or (ankers >= 1 and aantal >= 3 and s >= GEHAD and bewijs >= BEWIJS_MIN)
            or (len(gedeeld) >= 2 and s >= VRIJWEL_GELIJK))     # vrijwel dezelfde kop, woord voor woord
        twijfel = (
            (ankers >= 2 and bewijs >= BEWIJS_TWIJFEL)
            or (not andere_plaats and ankers >= 1 and aantal >= 2 and bewijs >= BEWIJS_TWIJFEL + 0.10)
            or (not andere_plaats and aantal >= 3 and bewijs >= BEWIJS_MIN)
            or (not andere_plaats and aantal >= 2 and s >= TWIJFEL and bewijs >= BEWIJS_NIETS + 0.1)
            or (zelfde_plaats and aantal >= 2 and bewijs >= BEWIJS_NIETS + 0.05))
        if gehad:
            s = max(s, GEHAD + 0.02 + min(0.3, max(0.0, bewijs - BEWIJS_GOED) * 0.25))
        elif twijfel:
            s = min(GEHAD - 0.01, max(s, TWIJFEL + min(0.19, max(0.0, bewijs - BEWIJS_NIETS) * 0.2)))
        else:
            s = min(s, TWIJFEL - 0.01)
        return min(1.0, s), len(gedeeld)

    def _kandidaten(self, a):
        gevonden = set()
        for w in a['_w']:
            gevonden |= self._index.get(w, set())
            gevonden |= self._index_intro.get(w, set())
            if len(w) >= 4 and not w.isdigit():
                for v in self._lange_woorden:
                    if v != w and (v.startswith(w) or v.endswith(w) or w.startswith(v) or w.endswith(v)):
                        gevonden |= self._index[v]
        return gevonden

    def beste(self, a):
        """Het best passende eigen artikel bij een verhaal van een concurrent, of None."""
        vroegst = a['_t'] - timedelta(days=DAGEN_ERVOOR) if a['_t'] else None
        laatst = a['_t'] + timedelta(days=DAGEN_ERNA) if a['_t'] else None
        top = None
        for i in self._kandidaten(a):
            b = self.eigen[i]
            if a['_t'] and b['_t'] and not (vroegst <= b['_t'] <= laatst):
                continue
            s, treffers, via = self.oordeelscore(a, b)
            if s > 0 and (top is None or s > top[0]):
                top = (s, treffers, b, via)
        return top

    def _letterlijk(self, a):
        """Het eigen artikel met woord voor woord dezelfde kop of hetzelfde begin, of None: een
        overgenomen verhaal. Koppen van minder dan vijf woorden tellen niet ("Brand in woning Gouda"
        kan twee keer). Het begin kennen we alleen van een verhaal van een tweede eigen site."""
        kop, begin = _kale_kop(a.get('titel')), _kale_kop(a.get('begin'))[:BEGIN_GELIJK]
        zelfde = self._per_kop.get(kop, []) if len(kop.split()) >= 5 else []
        if len(begin) == BEGIN_GELIJK:
            zelfde = zelfde + [b for b in self.eigen if _kale_kop(b.get('intro')).startswith(begin)]
        for b in zelfde:
            if not a['_t'] or not b['_t'] or (a['_t'] - timedelta(days=DAGEN_ERVOOR) <= b['_t']
                                              <= a['_t'] + timedelta(days=DAGEN_ERNA)):
                return b
        return None

    def mager(self, a, eigen_id):
        """Is er te weinig houvast om een ja van het taalmodel te geloven? Dat is zo als de woorden zelf niet
        op hetzelfde verhaal wijzen, en we bovendien het begin van ons artikel niet kennen of wij de
        gemeente uit de kop van de concurrent niet noemen. Het is ook zo als de een duidelijk in een andere
        gemeente speelt dan de ander. Noemt de kop er geen, dan telt waar de bron over gaat: een huisarts
        in De Castricummer is niet die uit Alkmaar."""
        b = self._per_id.get(eigen_id)
        if b is None:
            return False
        score = self.oordeelscore(a, b)[0]
        hun = a['_p'] or bronplaats(a.get('url'))
        ons = b['_p'] | b['_pi']
        if not ons and b.get('site_id') in _THUIS:
            ons = {_THUIS[b['site_id']]}
        if score < GEHAD and hun and ons and not hun & ons:
            return True
        if score >= TWIJFEL:
            return False
        return not b.get('intro') or bool(a['_p'] and not a['_p'] & (b['_p'] | b['_pi']))

    def koppel(self):
        """Per verhaal van een concurrent: {'artikel_id', 'eigen_id', 'score', 'oordeel'}, en
        'via': 'intro' als de intro van ons artikel de doorslag gaf (alleen om te tellen). 'mager' staat
        erbij als het taalmodel ja zei zonder genoeg houvast (zie taalmodel.py)."""
        uit = []
        for a in self.concurrent:
            zelfde = self._letterlijk(a)
            if zelfde:
                uit.append({'artikel_id': a['id'], 'eigen_id': zelfde['id'], 'score': 1.0, 'oordeel': 'gehad',
                            'letterlijk': True})
                continue
            top = self.beste(a)
            if top is None or top[0] < 0.12:
                uit.append({'artikel_id': a['id'], 'eigen_id': None, 'score': 0.0, 'oordeel': 'gemist'})
                self._merk_mager(a, uit[-1])
                continue
            s = round(top[0], 3)
            oordeel = 'gehad' if s >= GEHAD else 'twijfel' if s >= TWIJFEL else 'gemist'
            rij = {'artikel_id': a['id'], 'eigen_id': top[2]['id'], 'score': s, 'oordeel': oordeel}
            if top[3] and oordeel != 'gemist':
                rij['via'] = top[3]
            self._merk_mager(a, rij)
            uit.append(rij)
        return uit

    def _merk_mager(self, a, rij):
        if a.get('model_oordeel') == 'gehad' and self.mager(a, a.get('model_eigen_id')):
            rij['mager'] = True


def _kale_kop(titel):
    return ' '.join(w for w in _NIET_WOORD.split(_zonder_accenten(titel or '').lower()) if w)


def koppel(concurrent, eigen):
    return Koppelaar(concurrent, eigen).koppel()


def groepen(stof):
    """Wat er in een regio met wat vergeleken wordt: [(verhalen, eigen artikelen)]. Eerst de
    concurrenten met alles van ons. Heeft de omroep een tweede eigen site (Den Haag FM, AT5), dan
    daarna de verhalen in de lijst van die site met de artikelen van de hoofdsite."""
    eigen = stof.get('eigen', [])
    uit = [(stof.get('concurrent', []), eigen)]
    if stof.get('neven'):
        apart = set(stof.get('nevensites') or [])
        intro = {e['url']: e.get('intro') for e in eigen}
        # Van een eigen verhaal kennen we het begin: het taalmodel krijgt dat erbij
        uit.append(([dict(a, begin=intro.get(a['url'])) for a in stof['neven']],
                    [e for e in eigen if e.get('site_id') not in apart]))
    return uit
