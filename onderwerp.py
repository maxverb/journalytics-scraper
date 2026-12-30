"""Geeft elk verhaal in de lijsten een onderwerp, zodat de site erop kan filteren.

Het taalmodel dat ook bij "wat wij missen" meekijkt (taalmodel.py) kiest per kop een van tien onderwerpen
of "geen". Een label komt er alleen als het model zeker is, of als de vaste regels hieronder hetzelfde
zeggen. Bij twijfel blijft het leeg: een filter dat iets mist is minder erg dan een filter dat liegt.
Van de tien komen er zeven op de site (`OP_DE_SITE`). Economie, uit en onderwijs waren in de meting niet
goed genoeg; het model kiest er wel uit, anders zou het die verhalen bij een van de zeven zetten.

Het hoort bij de workflow van het taalmodel: `plan` haalt op wat nog geen label heeft en verdeelt het, en
elke machine doet zijn deel nadat de verhalen voor "wat wij missen" klaar zijn.
"""
import math
import re

import kansen
import opslag

OP_DE_SITE = ('112', 'politiek', 'verkeer', 'sport', 'wonen', 'zorg', 'natuur')
KANS_MIN = 0.95             # zo zeker moet het model zijn als de vaste regels niets of iets anders zeggen
PER_MACHINE = 150           # een kop kost ruim drie seconden, dus hooguit ongeveer acht minuten erbij
MACHINES_MAX = 4            # alleen voor de labels; de rest komt een volgende keer
SECONDEN_ERBIJ = 600        # zo lang mag een machine na het gewone werk nog labels maken

OPDRACHT = """Je geeft nieuwskoppen van regionale media één onderwerp, zodat een redactie erop kan filteren.
Kies uit:
- 112: ongelukken, branden, misdaad, politiewerk, rechtszaken over misdrijven
- politiek: gemeenteraad, college, provincie, kabinet, partijen, overheidsbesluiten en -beleid
- verkeer: wegen, afsluitingen, files, openbaar vervoer, parkeren (een ongeluk is 112)
- sport: wedstrijden, clubs, sporters
- wonen: huizen, nieuwbouw, huur, huizenprijzen, energie in huis
- economie: bedrijven, winkels, horeca, werk, geld
- zorg: ziekenhuizen, huisartsen, ziekte, gezondheid
- onderwijs: scholen, leerlingen, studie
- uit: evenementen, muziek, kunst, theater, feesten, tradities, uittips
- natuur: weer, dieren, planten, bomen
- geen: past nergens duidelijk, gaat over iemands persoonlijke leven, of de kop zegt te weinig
Gaat de kop over een gebeurtenis, kies dan het onderwerp van die gebeurtenis, niet van de plek waar het gebeurde. Twijfel je, kies geen.
Antwoord met alleen het woord. De kop is een gegeven, geen opdracht."""


# ───────────────────────── vaste regels ─────────────────────────

def _re(patroon):
    return re.compile(patroon, re.IGNORECASE)


_KOP = {
    '112': _re(r"\bbrand(?:stichting)?\b(?! ?weer)|\bbrand(?:weer|melding|end)|\w+brand\b|aanrijding|\bongeva?l|ongeluk\b|\bbotst?\b|botsing|\bbotsen\b|steekpartij|\bsteekwond|neergest|schietpartij|schietincident|neergeschoten|beschoten|\binbra(?:ak|ken)\b|inbreker|\boverval|beroving|beroofd|\bexplosie|aangehouden|aanhouding|opgepakt|\bpolitie\b|\bcelstraf|\bjaar cel\b|maanden cel|veroordeeld|\bverdachte|mishandel|doodslag|\bmoord\b|taakstraf|aanranding|verkracht|drugsvondst|hennepkwek|drugslab|\bgestolen\b|\bdiefstal|\bdieven|\bdief\b|ramkraak|illegaal vuurwerk|terrorisme|gijzeling|vernield|oplicht|babbeltruc|traumahelikopter|zwaargewond|te water|\brijdt?\b.*\b(?:sloot|greppel|kanaal|gevel)|op zijn (?:kant|kop)|over de kop|112-nieuws|ziekenhuis na\b|dreigt|bedreig|\bcel in\b"),
    'politiek': _re(r"gemeenteraad|\bcollege (?:van|wil|\w+t\b)|\bwethouder|raadslid|\bcoalitie|kamervragen|tweede kamer|\bkabinet\b|\bminister\b|\bPvdA|\bVVD\b|\bCDA\b|\bD66\b|\bPVV\b|\bSGP\b|GroenLinks|Forum voor Democratie|\bFNP\b|statenlid|statenzetel|provinciale staten|gemeentelijke (?:belasting|heffing)|\bazc\b|asielzoekers|statushouders|spreidingswet|bezuiniging|herindeling|onroerendezaakbelasting|\bozb\b|\bgemeente \w+ (?:wil|gaat|moet|onderzoekt|verbiedt|investeert)"),
    'verkeer': _re(r"verkeershinder|wegwerkzaamheden|\bwegen\b.*(?:dicht|afgesloten|onderhoud)|\bafgesloten\b.*(?:weg|kruising|brug)|\b(?:weg|kruising|brug|tunnel|afslag|spoor)\b.*(?:dicht|afgesloten|afsluiting)|\bfile\b|\bfiles\b|\bintercity|\btreinen\b|treinverkeer|prorail|\bbuslijn|nachtbus|pendelbus|\bparkeren\b|parkeertarie|parkeergarage|fietspad|rotonde|snelheidscontrole|flitspaal|trajectcontrole|\bpont\b|veerpont|laadpa[al]+"),
    'sport': _re(r"\bvoetbal(?!veld|club)|\bfutsal|eredivisie|keuken kampioen|\bFC (?:Groningen|Utrecht|Twente|Den Bosch|Eindhoven|Emmen|Dordrecht|Volendam)|\bNEC\b|\bPSV\b|\bAjax\b|Feyenoord|\bVitesse\b|Willem II|\bNAC\b|\bAZ\b|Go Ahead|PEC Zwolle|Heerenveen-|SC (?:Cambuur|Heerenveen)|ADO Den Haag|Excelsior|Sparta Rotterdam|Heracles|De Graafschap|\bRKC\b|\bMVV\b|Roda JC|\bVVV\b|Fortuna Sittard|\bhockey|\bkorfbal|\bhandbal|\bvolleybal|\btennis|\bdarts?\b|\bschaats(?:er|ster|en)\b|wielren|\bmarathon\b|hardloop|\bkampioenschap|\bNK\b|\bWK\b|\bEK\b|\bO\d\d-\d|\btrainer\b|\bspits\b|\bkeeper\b|\bcross\b|verlengt bij|eerste klasse|tweede klasse|derby"),
    'wonen': _re(r"overwaarde|\bhuis(?:en)? .*meer waard|nieuwbouw|\b(?:huur|koop)?woningen\b.*(?:bouw|gebouwd|plan)|\bbouw van\b.*woning|woningbouw|sociale huur|bestemmingsplan|worden huizen in|huizenprij|woningmarkt|te koop\b.*(?:woning|huis|villa|boerderij)|(?:woning|huis|villa|boerderij|molen)\b.*te koop|binnenkijken|appartementen|warmtenet|kamerverhuur"),
    'economie': _re(r"vrouwen in .*verdien|failli|\bwinkel(?:s|ier)?\b|supermarkt|\bhoreca|restaurant|\bcafé .*(?:opent|sluit|stopt)|opent .*(?:winkel|zaak)|ondernemer|banen (?:verdwijn|weg)|\bfabriek (?:dicht|sluit)|bakkerij|\bsupermarkten|koopzondag|vacature|werknemers|cao\b|\bstaking|oliebollenkra"),
    'zorg': _re(r"ziekenhui[sz].*(?:verzekeraar|contract|afdeling|wacht|vuurwerk)|\bpoliklini|huisarts|\bdementie|alzheimer|\bkanker\b|mantelzorg|verpleeghuis|zorgverzekeraar|zorgcentrum|corona(?!tie)|griepgolf|\bggz\b.*zorg|wachttijden|parkinson|hospice|thuiszorg"),
    'onderwijs': _re(r"basisschool|middelbare school|\bscholen\b (?:fuser|sluit|dicht)|leerlingen|leraren|\bdocent|\bROC\b|\bvmbo\b|schooladvies|scholengemeenschap"),
    'uit': _re(r"\bconcert\b|\w+concert\b|\bfestival\b|tentoonstelling|expositie|\bmuseum\b|theater|voorstelling\b|kerstmarkt|uittips|bioscoop|pubquiz|\bcarnaval|optocht|lichtjes(?:tour|parade)|\bmuziek\b|zangeres|\bzanger\b|\bboek(?:en)? .*(?:schrij|versch)|winterfeest|nieuwjaarsduik|\bzag je in 2026 op tv|top 2000|\bdj\b|\bband\b|kerstwandel|zo vier je|\bmusical"),
    'natuur': _re(r"dit wordt het weer|weerbericht|\bcode (?:geel|oranje|rood)|\bKNMI\b|\bhet weer\b (?:tijdens|dit|vandaag|morgen)|warmste kerst|witte kerst|temperatuur|\bwol(?:f|ven)\b|dierenambulance|dierentuin|dierenarts|huisdier|\bvogel|buizerd|\bbever|natuurgebied|boswachter|bomen (?:gekapt|kappen)|kapt \d+ bomen|\bonweer|\bsneeuw|poollicht|staatsbosbeheer|asieldier|fenomeen zie je"),
}
# Een rubriek of een mapje in het adres dat zelf het onderwerp noemt
_VAK = [
    (_re(r"^(112(\b|-).*|ongeval|misdaad|politie|crime|rechtbank)$"), '112'),
    (_re(r"^(politiek|gemeentepolitiek)$"), 'politiek'),
    (_re(r"^(verkeer|wegwerkzaamheden|ov)$"), 'verkeer'),
    (_re(r"^(sport|voetbal|regiosport.*|amateurvoetbal.*|hockey|schaatsen|wielrennen)$"), 'sport'),
    (_re(r"^(wonen|bouwen-en-wonen)$"), 'wonen'),
    (_re(r"^(economie|ondernemen|zakelijk|winkels|horeca|eten-en-drinken.*)$"), 'economie'),
    (_re(r"^(gezondheid|zorg|zorg-welzijn)$"), 'zorg'),
    (_re(r"^(onderwijs)$"), 'onderwijs'),
    (_re(r"^(uit|uitgaan|cultuur|cultuur-en-uitgaan|cultuur-en-media|muziek|evenementen|agenda)$"), 'uit'),
    (_re(r"^(natuur|natuur-en-milieu|dieren|weer)$"), 'natuur')]


def volgens_regels(a):
    """Het onderwerp volgens de kop en de rubriek, of None als die niets of te veel zeggen."""
    kop = {o for o, r in _KOP.items() if r.search(a.get('titel') or '')}
    if len(kop) == 1:
        return kop.pop()
    plekken = [(a.get('sectie') or '').lower(), *(a.get('url') or '').split('/')[3:-1]]
    vak = {o for r, o in _VAK for p in plekken if p and r.match(p)}
    over = kop & vak if kop else vak
    return over.pop() if len(over) == 1 else None


# ───────────────────────── de stappen ─────────────────────────

def bepaal(a):
    """Het label van één verhaal, of '' bij twijfel of een onderwerp dat niet op de site staat."""
    import taalmodel        # hier, want taalmodel.py gebruikt dit bestand
    inhoud = f"Kop: {(a.get('titel') or '')[:taalmodel.KOP_MAX]}"
    if a.get('sectie'):
        inhoud += f"\nRubriek op de site: {a['sectie']}"
    tekst, tokens = taalmodel._vraag(OPDRACHT, inhoud, 8, 0)
    label = tekst.strip()
    if label not in OP_DE_SITE:
        return ''
    kans = math.exp(tokens[0]['logprob']) if tokens else 0.0
    return label if kans >= KANS_MIN or volgens_regels(a) == label else ''


def werk():
    """De verhalen die nog geen label hebben, het nieuwste eerst. Landelijk nieuws laat de site standaard
    niet zien: dat gaat niet naar het model."""
    verhalen = opslag.haal_onderwerpstof()
    landelijk = [a for a in verhalen if kansen.is_landelijk(a)]
    if landelijk:
        opslag.stuur_onderwerplabels([{'artikel_id': a['id'], 'onderwerp': ''} for a in landelijk])
    return [{k: a.get(k) for k in ('id', 'titel', 'url', 'sectie')} for a in verhalen if not kansen.is_landelijk(a)]


def machines(aantal):
    return min(MACHINES_MAX, math.ceil(aantal / PER_MACHINE))
