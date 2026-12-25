"""De kansenlijst: welke verhalen van concurrenten verdienen nu de aandacht van de redactie?

"Wat wij missen" geeft honderden verhalen. Een redacteur heeft een korte lijst nodig, op
volgorde. Die lijst wordt hier gemaakt, per regio, aan het eind van elke ronde.

Twee stappen:

1. Bundelen. Hetzelfde nieuws staat vaak bij meer titels (AD, indebuurt, een weekblad), elk met
   een eigen kop. Koppen die genoeg bijzondere woorden delen worden één onderwerp. Daarvoor
   dient dezelfde woordvergelijking als bij "wat wij missen" (koppelen.py), zonder taalmodel.

2. Punten. Per lijst waarin een verhaal nu staat:

       wortel(bereik van de bron)  x  1 / wortel(plek)

   en dat opgeteld over alle lijsten en alle verhalen van het onderwerp. Daarna:

       x tijdfactor   volle punten tot 36 uur na de eerste keer gezien, daarna 0,8, na 48 uur
                      0,6 en na 60 uur 0,4
       x 0,5          als het twijfel is of wij het hebben; hebben wij het zeker, dan valt
                      het onderwerp van de lijst

   Waarom zo:
   - Wortel van het bereik: een grote bron weegt zwaarder, maar met het kale bereik zouden
     alleen Den Haag en Rotterdam ooit bovenaan komen. De wortel houdt kleine gemeenten in beeld.
   - 1 / wortel(plek): bovenaan wordt meer gelezen, maar echte cijfers zijn er niet. Dit is een
     milde daling: nummer 1 telt dubbel zo zwaar als nummer 4.
   - Optellen over lijsten: een verhaal dat in drie gemeenten in de lijst staat leeft breed in
     de regio, voor een regionale omroep het sterkste signaal.
   - Tijdfactor: langer is niet beter. Een dag in de lijst bewijst dat het leeft; daarna raakt
     het moment om er iets mee te doen voorbij.

Het bereik per bron is een schatting (bronnen.py). De duur is grof: een bron die eens per 8 of
24 uur wordt opgehaald kan een verhaal pas uren later voor het eerst zien.

Dit bestand heeft geen afhankelijkheden buiten koppelen.py, zodat het los te testen is.
"""
import math
from datetime import datetime, timezone

import koppelen

# Twee koppen zijn hetzelfde onderwerp vanaf deze gelijkenis (zelfde schaal als GEHAD in
# koppelen.py). Liever een onderwerp te weinig gebundeld dan twee verschillende op één hoop.
BUNDEL_DREMPEL = 0.50
# Verhalen die meer dan zoveel uur na elkaar voor het eerst gezien zijn horen niet bij elkaar
BUNDEL_UREN = 72
# Een lijst die langer dan dit niet is gemeten zegt niets meer over nu (de traagste bronnen
# komen één keer per dag langs)
LIJST_MAX_UREN = 30
AANTAL = 30                 # zoveel onderwerpen gaan naar de Worker; de site toont er tien
TWIJFEL_FACTOR = 0.5
# Alle onderwerpen van een regio, ook die wij al hebben: voor het Nu-scherm ("wat de regio nu
# leest") en het bord per verhaal. Meer dan dit gaat niet naar de Worker; een regio met zestig
# bronnen heeft er rond de tweehonderd.
ALLE_MAX = 400

# Rubrieken van het AD die over het hele land gaan. Een verhaal daaruit is voor een regionale
# omroep geen kans. Het is de lijst van "Wat wij missen" in de site (LANDELIJK in app.js) zonder
# sport en voetbal: daar staat ook het nieuws over de clubs uit de regio in, en de kansenlijst
# heeft geen knop om het terug te halen.
LANDELIJK = frozenset((
    'binnenland', 'buitenland', 'politiek', 'economie', 'geld', 'show', 'sterren', 'royalty',
    'formule-1', 'olympische-spelen', 'auto', 'koken-en-eten', 'wonen', 'gezond', 'psychologie',
    'familie', 'werk', 'tech', 'wetenschap', 'bizar', 'reizen', 'dieren', 'video', 'podcasts',
    'opinie', 'cultuur', 'film', 'tv', 'muziek', 'boeken', 'games', 'klimaat', 'weer', 'mezza'))


def is_landelijk(artikel):
    """Landelijk nieuws, te zien aan de rubriek in het webadres. De sites van Digitaal Dagblad
    delen landelijke kopij in de rubriek 'landelijk'."""
    rubriek = artikel.get('sectie')
    return rubriek == 'landelijk' or (artikel.get('uitgever') == 'ad_nl' and rubriek in LANDELIJK)


def tijdfactor(uren):
    """Volle punten tot 36 uur, daarna aflopend."""
    if uren is None or uren < 36:
        return 1.0
    if uren < 48:
        return 0.8
    if uren < 60:
        return 0.6
    return 0.4


def lijstpunten(bereik, plek):
    """Wat één plek in één lijst waard is."""
    return math.sqrt(max(0.0, bereik)) / math.sqrt(max(1, plek))


def _tijd(tekst):
    try:
        return datetime.strptime(tekst, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _uren(sinds, nu):
    return None if sinds is None else max(0.0, (nu - sinds).total_seconds() / 3600)


def bundel(artikelen, gewichten_uit=None):
    """Verdeelt artikelen (dicts met id, titel, url, sectie, eerste_gezien) in onderwerpen.
    Geeft een lijst van lijsten met ids terug.

    gewichten_uit: een ruimere verzameling recente verhalen om te bepalen welke woorden
    bijzonder zijn. Hoe meer koppen, hoe beter dat lukt.
    """
    if not artikelen:
        return []
    k = koppelen.Koppelaar(list(gewichten_uit or artikelen), [])
    klaar = [k._bereid(a, _tijd(a.get('eerste_gezien'))) for a in artikelen]

    # Alleen paren vergelijken die een woord delen dat niet in bijna elke kop staat
    index = {}
    for i, a in enumerate(klaar):
        for w in a['_w']:
            if k.gewicht(w, zeldzaam=True) >= 0.15:
                index.setdefault(w, []).append(i)

    ouder = list(range(len(klaar)))

    def wortel(i):
        while ouder[i] != i:
            ouder[i] = ouder[ouder[i]]
            i = ouder[i]
        return i

    gezien = set()
    for groep in index.values():
        if len(groep) > 60:         # te algemeen woord om op te zoeken
            continue
        for x in range(len(groep)):
            for y in range(x + 1, len(groep)):
                i, j = groep[x], groep[y]
                if (i, j) in gezien or wortel(i) == wortel(j):
                    continue
                gezien.add((i, j))
                a, b = klaar[i], klaar[j]
                if a['_t'] and b['_t'] and abs((a['_t'] - b['_t']).total_seconds()) > BUNDEL_UREN * 3600:
                    continue
                # Beide kanten op: een korte kop die in een lange past telt anders dan andersom
                s1, t1 = k.score(a, b)
                s2, t2 = k.score(b, a)
                if min(s1, s2) >= BUNDEL_DREMPEL and min(t1, t2) >= 2:
                    ouder[wortel(i)] = wortel(j)

    groepen = {}
    for i, a in enumerate(klaar):
        groepen.setdefault(wortel(i), []).append(a['id'])
    return list(groepen.values())


def bereken(stof, bereik, nu=None, gewichten_uit=None, aantal=AANTAL):
    """Maakt van de grondstof van de Worker (/ingest/kansstof) de kansenlijst van één regio.

    stof    {'bronnen': [...], 'rijen': [...]}
    bereik  per site_id het geschatte bereik (bronnen.py)
    Geeft (lijst van kansen, aantal onderwerpen in de lijsten) terug.
    """
    uit = bereken_alles(stof, bereik, nu=nu, gewichten_uit=gewichten_uit, aantal=aantal)
    return uit['kansen'], uit['onderwerpen']


def bereken_alles(stof, bereik, nu=None, gewichten_uit=None, aantal=AANTAL):
    """Als bereken, met daarnaast álle onderwerpen die nu in de lijsten staan.

    Geeft een dict terug:
      kansen       de kansenlijst (wat wij niet of misschien hebben), op kanspunten
      onderwerpen  het aantal onderwerpen in de lijsten
      alle         elk onderwerp één keer, ook wat wij al hebben, op volgorde van hoe breed het
                   nu gelezen wordt. Zelfde velden als een kans; `oordeel` is hier 'gehad',
                   'twijfel' of 'gemist' en `eigen` is ons eigen verhaal als wij het (misschien)
                   hebben. De punten zijn hier zonder tijdfactor en zonder korting bij twijfel:
                   het gaat om wat de regio nu leest, niet om of er nog iets mee te doen valt.
    """
    nu = nu or datetime.now(timezone.utc)

    # Welke bronnen tellen mee: niet de sites die nu geen lijst tonen, en geen verouderde lijsten
    bronnen = {}
    for b in stof.get('bronnen', []):
        if str(b.get('laatste_fout') or '').lower().startswith('niets gevonden'):
            continue
        gemeten = _tijd(b.get('laatste_tijdstip'))
        if gemeten is None or _uren(gemeten, nu) > LIJST_MAX_UREN:
            continue
        bronnen[b['site_id']] = b

    artikelen = {}
    for r in stof.get('rijen', []):
        if r.get('site_id') not in bronnen or not r.get('titel') or not r.get('url'):
            continue
        a = artikelen.setdefault(r['artikel_id'], {
            'id': r['artikel_id'], 'titel': r['titel'], 'url': r['url'], 'sectie': r.get('sectie'),
            'uitgever': r.get('uitgever'),
            'premium': bool(r.get('premium')), 'eerste_gezien': r.get('eerste_gezien'),
            'oordeel': r.get('oordeel') or 'gemist', 'score': r.get('score') or 0.0,
            'eigen_titel': r.get('eigen_titel'), 'eigen_url': r.get('eigen_url'),
            'lijsten': [],
        })
        a['lijsten'].append({
            'site_id': r['site_id'], 'naam': bronnen[r['site_id']].get('naam') or r['site_id'],
            'plek': int(r.get('positie') or 99),
            'punten': lijstpunten(bereik.get(r['site_id'], 1.0), int(r.get('positie') or 99)),
        })

    for a in artikelen.values():
        a['factor'] = tijdfactor(_uren(_tijd(a['eerste_gezien']), nu))
        a['ruw'] = sum(l['punten'] for l in a['lijsten'])
        a['punten'] = a['ruw'] * a['factor']

    kansen = []
    alle = []
    onderwerpen = bundel(list(artikelen.values()), gewichten_uit)
    for ids in onderwerpen:
        leden = sorted((artikelen[i] for i in ids), key=lambda a: -a['punten'])
        gehad = max((a for a in leden if a['oordeel'] == 'gehad' and a['eigen_url']),
                    key=lambda a: a['score'], default=None)
        hebben_wij = any(a['oordeel'] == 'gehad' for a in leden)
        twijfel = max((a for a in leden if a['oordeel'] == 'twijfel' and a['eigen_url']),
                      key=lambda a: a['score'], default=None)
        kop = leden[0]
        lijsten = sorted((l for a in leden for l in a['lijsten']), key=lambda l: -l['punten'])
        sinds = min((a['eerste_gezien'] for a in leden if a['eerste_gezien']), default=None)
        vast = {
            'titel': kop['titel'], 'url': kop['url'], 'premium': kop['premium'],
            'bron': max(kop['lijsten'], key=lambda l: l['punten'])['naam'],
            'sinds': sinds,
            'titels': len({l['site_id'] for l in lijsten}),
            'ids': [a['id'] for a in leden][:20],
        }
        eigen_van = gehad if hebben_wij else twijfel
        alle.append({
            'punten': round(sum(a['ruw'] for a in leden), 1),
            **vast,
            'oordeel': 'gehad' if hebben_wij else ('twijfel' if twijfel else 'gemist'),
            'eigen': ({'titel': eigen_van['eigen_titel'], 'url': eigen_van['eigen_url']}
                      if eigen_van and eigen_van.get('eigen_titel') else None),
            # Korter dan bij een kans: deze lijst is lang en gaat elke ronde over de lijn
            'lijsten': [{'site_id': l['site_id'], 'naam': l['naam'], 'plek': l['plek']} for l in lijsten[:8]],
            'ook': [{'titel': a['titel'], 'url': a['url'],
                     'bron': max(a['lijsten'], key=lambda l: l['punten'])['naam']} for a in leden[1:4]],
        })
        if hebben_wij:
            continue                                    # dit onderwerp hebben wij: geen kans
        # Alleen als elke titel het landelijk brengt: staat het ook in een regionale rubriek of
        # bij een lokale titel, dan speelt het hier
        if all(is_landelijk(a) for a in leden):
            continue
        punten = sum(a['punten'] for a in leden) * (TWIJFEL_FACTOR if twijfel else 1.0)
        kansen.append({
            'punten': round(punten, 1),
            **vast,
            'oordeel': 'twijfel' if twijfel else 'gemist',
            'eigen': {'titel': twijfel['eigen_titel'], 'url': twijfel['eigen_url']} if twijfel else None,
            'lijsten': [{'site_id': l['site_id'], 'naam': l['naam'], 'plek': l['plek']} for l in lijsten[:12]],
            'ook': [{'titel': a['titel'], 'url': a['url'],
                     'bron': max(a['lijsten'], key=lambda l: l['punten'])['naam']} for a in leden[1:6]],
        })
    # Op punten; bij gelijke punten het nieuwste eerst en dan op titel, zodat de volgorde vaststaat
    for lijst in (kansen, alle):
        lijst.sort(key=lambda k: k['titel'])
        lijst.sort(key=lambda k: k['sinds'] or '', reverse=True)
        lijst.sort(key=lambda k: -k['punten'])
    return {'kansen': kansen[:aantal], 'onderwerpen': len(onderwerpen), 'alle': alle[:ALLE_MAX]}
