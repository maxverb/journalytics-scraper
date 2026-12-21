"""Koppelt verhalen van concurrenten aan onze eigen artikelen, voor "wat wij missen".

Er komt geen taalmodel aan te pas: twee koppen horen bij elkaar als ze genoeg bijzondere
woorden delen. Bijzonder betekent zeldzaam in alle koppen van de afgelopen dagen. Een woord
als "Den Haag" staat overal en telt dus nauwelijks, een achternaam of straatnaam telt zwaar.
Naast de kop tellen ook de woorden uit het webadres mee: daarin staat vaak de oorspronkelijke
kop, ook als de redactie hem later heeft aangepast.

De uitkomst per verhaal van een concurrent is een score tussen 0 en 1 met het best passende
eigen artikel:
  score >= GEHAD     wij hebben het ook
  score >= TWIJFEL   mogelijk hetzelfde verhaal, een mens moet kijken
  daaronder          waarschijnlijk niet bij ons

Dit bestand heeft geen afhankelijkheden buiten Python zelf, zodat het los te testen is.
"""
import math
import re
import unicodedata
from datetime import datetime, timedelta, timezone

GEHAD = 0.50
TWIJFEL = 0.30

# Een eigen artikel telt alleen als het rond dezelfde tijd speelt als het verhaal van de concurrent.
DAGEN_ERVOOR = 5
DAGEN_ERNA = 3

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
    'steek': 'steekpartij gestoken neergestoken steekincident',
    'explosie': 'explosie explosies ontploffing ontploffingen explosief explosieven',
    'vermist': 'vermist vermiste vermissing',
    '1000': 'duizend',
    'strandtent': 'strandtent strandpaviljoen strandclub',
    'tram': 'tram tramlijn',
    'trein': 'trein treinen treinverkeer',
    'gemeenteraad': 'gemeenteraad raad raadsleden',
}

# Plaatsen in het gebied van West en Rijnmond, met de gemeente waar ze bij horen. Noemen twee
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
}

_NIET_WOORD = re.compile(r'[^a-z0-9]+')
_ADRES_ID = re.compile(r'~[a-z0-9]+$', re.IGNORECASE)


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
_GEMEENTE = {_ruwe_stam(w): gemeente for gemeente, rij in _PLAATSEN.items() for w in rij.split()}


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


def _adreswoorden(url):
    """De leesbare woorden uit het laatste stuk van een webadres."""
    if not url:
        return ''
    pad = re.sub(r'^https?://[^/]+', '', url).split('?')[0].split('#')[0]
    stukken = [s for s in pad.split('/') if s]
    if not stukken:
        return ''
    laatste = _ADRES_ID.sub('', stukken[-1])
    return laatste.replace('-', ' ') if '-' in laatste else ''


def woorden(titel, url=None):
    """De betekenisvolle woordstammen van een kop (en zijn webadres), als verzameling."""
    tekst = _zonder_accenten(f'{titel or ""} {_adreswoorden(url)}').lower()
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
    if len(kort) >= 4 and not kort.isdigit() and (lang.startswith(kort) or lang.endswith(kort)):
        return 0.6 if len(kort) >= 5 else 0.4      # 'bakkerij' en 'bakker', 'flatbrand' en 'flat'
    return 0.0


def _tijd(iso):
    if not iso:
        return None
    try:
        t = datetime.fromisoformat(str(iso).replace('Z', '+00:00'))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


class Koppelaar:
    """Vergelijkt verhalen van concurrenten met de eigen artikelen van één regio."""

    def __init__(self, concurrent, eigen):
        """Beide lijsten bevatten dicts met ten minste id, titel en url. Voor de tijd wordt
        'eerste_gezien' gebruikt (en bij eigen artikelen liever 'publicatie_tijd')."""
        self.concurrent = [self._bereid(a, _tijd(a.get('eerste_gezien'))) for a in concurrent]
        self.eigen = [self._bereid(a, _tijd(a.get('publicatie_tijd')) or _tijd(a.get('eerste_gezien')))
                      for a in eigen]

        # Hoe zeldzaam is elk woord in alle koppen samen? Zeldzaam telt kwadratisch zwaarder:
        # een gedeelde achternaam zegt veel meer dan twee keer een gedeeld alledaags woord.
        alle = self.concurrent + self.eigen
        telling = {}
        for a in alle:
            for w in a['_w']:
                telling[w] = telling.get(w, 0) + 1
        n = max(1, len(alle))
        hoogste = math.log((n + 1) / 1.5)
        self._gewicht = {w: max(0.05, math.log((n + 1) / (df + 0.5)) / hoogste) ** 2
                         for w, df in telling.items()}

        # Per woordstam: welke eigen artikelen hebben hem (voor de snelheid)
        self._index = {}
        for i, a in enumerate(self.eigen):
            for w in a['_w']:
                self._index.setdefault(w, set()).add(i)
        self._lange_woorden = [w for w in self._index if len(w) >= 4 and not w.isdigit()]

    @staticmethod
    def _bereid(a, tijd):
        w = woorden(a.get('titel'), a.get('url'))
        return dict(a, _w=w, _t=tijd, _p=plaatsen(w, a.get('sectie')))

    def gewicht(self, w):
        return self._gewicht.get(w, 1.0)

    def score(self, a, b):
        """Geeft (score tussen 0 en 1, aantal gedeelde woorden) voor twee artikelen."""
        wa, wb = a['_w'], b['_w']
        if not wa or not wb:
            return 0.0, 0
        gedeeld = 0.0
        treffers = 0
        for w in wa:
            beste = max((_gelijkenis(w, v) for v in wb), default=0.0)
            if beste:
                gedeeld += self.gewicht(w) * beste
                treffers += 1
        if not treffers:
            return 0.0, 0
        totaal_a = sum(self.gewicht(w) for w in wa)
        totaal_b = sum(self.gewicht(w) for w in wb)
        # Gedeeld gewicht ten opzichte van de kortste kop, gedempt door de langste: een korte kop
        # die helemaal in een lange zit telt hoog, maar niet zo hoog als twee gelijke koppen.
        s = gedeeld / (0.65 * min(totaal_a, totaal_b) + 0.35 * max(totaal_a, totaal_b))
        if treffers < 2:
            s *= 0.5          # één gedeeld woord is te mager, hoe zeldzaam ook
        if a['_p'] and b['_p'] and not (a['_p'] & b['_p']):
            s *= 0.55         # allebei een plaats, maar niet dezelfde gemeente
        return min(1.0, s), treffers

    def _kandidaten(self, a):
        gevonden = set()
        for w in a['_w']:
            gevonden |= self._index.get(w, set())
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
            s, treffers = self.score(a, b)
            if s > 0 and (top is None or s > top[0]):
                top = (s, treffers, b)
        return top

    def koppel(self):
        """Per verhaal van een concurrent: {'artikel_id', 'eigen_id', 'score', 'oordeel'}."""
        uit = []
        for a in self.concurrent:
            top = self.beste(a)
            if top is None or top[0] < 0.12:
                uit.append({'artikel_id': a['id'], 'eigen_id': None, 'score': 0.0, 'oordeel': 'gemist'})
                continue
            s = round(top[0], 3)
            oordeel = 'gehad' if s >= GEHAD else 'twijfel' if s >= TWIJFEL else 'gemist'
            uit.append({'artikel_id': a['id'], 'eigen_id': top[2]['id'], 'score': s, 'oordeel': oordeel})
        return uit


def koppel(concurrent, eigen):
    return Koppelaar(concurrent, eigen).koppel()
