"""De kansenlijst: welke verhalen van concurrenten verdienen nu de aandacht van de redactie?

"Wat wij missen" geeft honderden verhalen. Een redacteur heeft een korte lijst nodig, op
volgorde. Die lijst wordt hier gemaakt, per regio, aan het eind van elke ronde.

Twee stappen:

1. Bundelen. Hetzelfde nieuws staat vaak bij meer titels (AD, indebuurt, een weekblad), elk met
   een eigen kop. Koppen die genoeg bijzondere woorden delen worden één onderwerp. Daarvoor
   dient dezelfde woordvergelijking als bij "wat wij missen" (koppelen.py), zonder taalmodel.

2. Punten. Per lijst waarin een verhaal nu staat:

       wortel(bereik van de bron)  x  1 / wortel(plek)

   en dat opgeteld over alle lijsten en alle verhalen van het onderwerp. De pagina's van één
   uitgever tellen daarbij samen als één titel (zie tel_op): een verhaal van het AD op negen
   gemeentepagina's is één keer nieuws dat breed gelezen wordt, geen negen keer nieuws. Daarna:

       x tijdfactor   volle punten tot 36 uur na de eerste keer gezien, daarna 0,8, na 48 uur
                      0,6 en na 60 uur 0,4
       x 0,5          als het twijfel is of wij het hebben; hebben wij het zeker, dan valt
                      het onderwerp van de lijst
       x 0,4          voor winkels, horeca, wonen en uittips (zie is_licht)

   Een serie telt als één tip: maakt een uitgever hetzelfde verhaal voor elke gemeente apart
   ("Stroomnet in Epe is rond etenstijd 62 procent drukker"), dan tellen niet alle lijsten bij
   elkaar op, maar alleen de lijst waarin het verhaal het zwaarst weegt (zie SERIE_GEMEENTEN).

   Waarom zo:
   - Wortel van het bereik: een grote bron weegt zwaarder, maar met het kale bereik zouden
     alleen Den Haag en Rotterdam ooit bovenaan komen. De wortel houdt kleine gemeenten in beeld.
   - 1 / wortel(plek): bovenaan wordt meer gelezen, maar echte cijfers zijn er niet. Dit is een
     milde daling: nummer 1 telt dubbel zo zwaar als nummer 4.
   - Optellen over lijsten: een verhaal dat in drie gemeenten in de lijst staat leeft breder in
     de regio. Het sterkste signaal is een tweede uitgever: die koos er zelf voor.
   - Licht en series: in de week van 14 tot en met 21 december 2026 gingen 39 van de 160 zwaarste
     onderwerpen over winkels, horeca, wonen en uitgaan, en stond één serie in 136 lijsten. Ze
     verdwijnen niet, maar drukken het nieuws niet meer van de lijst.
   - Tijdfactor: langer is niet beter. Een dag in de lijst bewijst dat het leeft; daarna raakt
     het moment om er iets mee te doen voorbij.

Het bereik per bron is een schatting (bronnen.py). De duur is grof: een bron die eens per 8 of
24 uur wordt opgehaald kan een verhaal pas uren later voor het eerst zien.

Dit bestand heeft geen afhankelijkheden buiten koppelen.py, zodat het los te testen is.
"""
import math
import re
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
# Een lijst ververst als hij ten minste zoveel verhalen heeft en de helft jonger is dan LEVEND_UREN
LEVEND_UREN = 48
LEVEND_MIN = 3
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


# Winkels, horeca, wonen en uittips. Geen keuze over goed of slecht: een redactie zoekt in deze
# lijst eerst nieuws. Het onderwerp blijft staan, alleen lager.
LICHT_FACTOR = 0.4
# Koppen van dit soort verhalen in de gewone rubriek van een dagblad
_LICHTE_KOP = re.compile(
    r"fundaparel|binnenkijken bij|te koop staan|staan te koop|favorieten van|favoriete plekken|"
    r"bucketlist|uittips|hotspots?\b|hier scoor je|hier vind je|koopjes scoren|"
    r"\b\d+ ?x\b|"
    r"\bnieuwe (?:\w+ )?(?:kleding|woon|schoenen)?(?:winkel|zaak|zaken|kledingzaak|espressobar|restaurant)\b|"
    r"kerstmarkten|vintagemarkt|oliebollenkraam|horecazaken|terrassen in\b", re.IGNORECASE)
# Staat een van deze woorden in een kop, dan is het nieuws, ook als het over een winkel gaat
_TOCH_NIEUWS = re.compile(
    r"failli|overval|overle[de]|\bdood|gedood|brand\b|explosie|politie|gewond|steek|schiet|rechter|"
    r"rechtbank|gemeente|wethouder|burgemeester|ontruim|gesloten|\bsluit|aangehouden|opgepakt|inbra",
    re.IGNORECASE)

# Zoveel gemeenten met dezelfde kop, op de plaatsnaam en de cijfers na, is een serie
SERIE_GEMEENTEN = 3
SERIE_WOORDEN = 4           # zoveel woorden aan het begin van de kop moeten gelijk zijn


def _is_dpg(url):
    """indebuurt en de dagbladen van DPG: dezelfde verhalen, over en weer geplaatst."""
    return bool(re.match(r'https?://(?:www\.)?(?:indebuurt|ad|gelderlander|destentor|tubantia|bd|ed|'
                         r'bndestem|pzc)\.nl/', url or ''))


def is_licht(artikelen):
    """Gaat dit onderwerp over winkels, horeca, wonen of uitgaan? Te zien aan indebuurt (dat maakt
    bijna alleen zulke verhalen, en de dagbladen nemen ze over), aan de rubriek of aan de kop.
    Brengt een andere uitgever het ook, of staat er een nieuwswoord in een kop, dan is het nieuws."""
    if any(_TOCH_NIEUWS.search(a['titel']) for a in artikelen):
        return False
    if any(not _is_dpg(a['url']) for a in artikelen):
        return False
    return any('//indebuurt.nl/' in a['url'].replace('www.', '')
               or (a.get('sectie') or '').startswith('eten-en-drinken')
               or _LICHTE_KOP.search(a['titel']) for a in artikelen)


def _gemeente(artikel):
    """De gemeente uit het webadres van een dagblad van DPG of indebuurt: /epe/kop~a1b2/"""
    if not _is_dpg(artikel['url']):
        return None
    stukken = [s for s in artikel['url'].split('/')[3:] if s]
    return stukken[0] if len(stukken) > 1 else None


def _seriekop(artikel):
    """Het begin van de kop zonder plaatsnaam en cijfers; None als er te weinig overblijft."""
    plaats = _gemeente(artikel)
    if not plaats:
        return None
    kaal = koppelen._zonder_accenten(artikel['titel']).lower()
    kaal = re.sub(r'[^a-z0-9]+', ' ', kaal).replace(plaats.replace('-', ' '), ' ')
    kern = [w for w in kaal.split() if not w.isdigit()]
    return ' '.join(kern[:SERIE_WOORDEN]) if len(kern) >= SERIE_WOORDEN else None


def series(artikelen):
    """De series onder deze artikelen: een lijst van verzamelingen ids."""
    groepen = {}
    for a in artikelen:
        kop = _seriekop(a)
        if kop:
            groepen.setdefault(kop, []).append(a)
    return [{a['id'] for a in g} for g in groepen.values()
            if len({_gemeente(a) for a in g}) >= SERIE_GEMEENTEN]


def voeg_series_samen(onderwerpen, reeksen):
    """Zet de delen van één serie bij elkaar, ook als de bundeling ze over onderwerpen verdeelde."""
    for reeks in reeksen:
        raak = [o for o in onderwerpen if reeks & set(o)]
        if len(raak) > 1:
            onderwerpen = [o for o in onderwerpen if not reeks & set(o)] + [sum(raak, [])]
    return onderwerpen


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


def tel_op(lijsten):
    """De punten van een onderwerp, uit (uitgever, punten) per lijst.

    De pagina's van één uitgever tellen samen als één titel met het bereik van die pagina's bij
    elkaar: wortel(som van de kwadraten). Negen gelijke lijsten van het AD zijn zo drie keer één
    lijst waard, geen negen keer. Verschillende uitgevers tellen gewoon bij elkaar op."""
    per_uitgever = {}
    for uitgever, punten in lijsten:
        per_uitgever[uitgever] = per_uitgever.get(uitgever, 0.0) + punten ** 2
    return sum(math.sqrt(p) for p in per_uitgever.values())


def _per_uitgever_eerst(lijsten):
    """De zwaarste lijst van elke uitgever eerst, daarna de rest. Zo blijft een tweede uitgever in
    beeld, ook als de site maar een paar lijsten toont."""
    eerst, rest, gehad = [], [], set()
    for l in sorted(lijsten, key=lambda l: -l['punten']):
        (rest if l['uitgever'] in gehad else eerst).append(l)
        gehad.add(l['uitgever'])
    return eerst + rest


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


def bereken(stof, bereik, nu=None, gewichten_uit=None, aantal=AANTAL, uitgever_van=None):
    """Maakt van de grondstof van de Worker (/ingest/kansstof) de kansenlijst van één regio.

    stof    {'bronnen': [...], 'rijen': [...]}
    bereik  per site_id het geschatte bereik (bronnen.py)
    uitgever_van  per site_id het concern (bronnen.py); een bron die er niet in staat
            telt als zijn eigen uitgever
    Geeft (lijst van kansen, aantal onderwerpen in de lijsten) terug.
    """
    uit = bereken_alles(stof, bereik, nu=nu, gewichten_uit=gewichten_uit, aantal=aantal,
                         uitgever_van=uitgever_van)
    return uit['kansen'], uit['onderwerpen']


# Groot nieuws (main.py, _groot_nieuws): een vers onderwerp dat bij meer dan één uitgever in de lijst staat.
# Op aantal lijsten alleen kan niet: DPG zet dezelfde kop per gemeente ("Gemiddeld 243.000 euro overwaarde in
# Best") soms in dertig lijsten tegelijk. Nagespeeld op 24 december 2026 tot en met 1 januari 2027 was dit
# elf rondes waar, op vier van de negen dagen.
GROOT_UREN = 6
GROOT_LIJSTEN = 3
GROOT_UITGEVERS = 2


def is_groot(onderwerp, nu=None):
    uren = _uren(_tijd(onderwerp.get('sinds')), nu or datetime.now(timezone.utc))
    return (uren is not None and uren <= GROOT_UREN and onderwerp['titels'] >= GROOT_LIJSTEN
            and onderwerp['uitgevers'] >= GROOT_UITGEVERS
            and not onderwerp['licht'] and not onderwerp['landelijk'])


def bereken_alles(stof, bereik, nu=None, gewichten_uit=None, aantal=AANTAL, uitgever_van=None):
    """Als bereken, met daarnaast álle onderwerpen die nu in de lijsten staan.

    Geeft een dict terug:
      kansen       de kansenlijst (wat wij niet of misschien hebben), op kanspunten
      onderwerpen  het aantal onderwerpen in de lijsten
      alle         elk onderwerp één keer, ook wat wij al hebben, op volgorde van hoe breed het
                   nu gelezen wordt. Zelfde velden als een kans; `oordeel` is hier 'gehad',
                   'twijfel' of 'gemist' en `eigen` is ons eigen verhaal als wij het (misschien)
                   hebben. De punten zijn hier zonder tijdfactor en zonder korting bij twijfel:
                   het gaat om wat de regio nu leest, niet om of er nog iets mee te doen valt.

    In beide staat `titels` voor het aantal lijsten en `uitgevers` voor het aantal uitgevers.
    """
    uitgever_van = uitgever_van or {}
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
            'uitgever': uitgever_van.get(r['site_id'], r['site_id']),
            'plek': int(r.get('positie') or 99),
            'punten': lijstpunten(bereik.get(r['site_id'], 1.0), int(r.get('positie') or 99)),
        })

    for a in artikelen.values():
        a['factor'] = tijdfactor(_uren(_tijd(a['eerste_gezien']), nu))
        a['ruw'] = sum(l['punten'] for l in a['lijsten'])
        a['punten'] = a['ruw'] * a['factor']

    # Lijsten die zelf verversen: alleen daarin zegt het iets als een verhaal blijft staan
    leeftijden = {}
    for a in artikelen.values():
        for l in a['lijsten']:
            leeftijden.setdefault(l['site_id'], []).append(_uren(_tijd(a['eerste_gezien']), nu) or 0.0)
    levend = {s for s, uren in leeftijden.items()
              if len(uren) >= LEVEND_MIN and 2 * sum(u < LEVEND_UREN for u in uren) >= len(uren)}

    kansen = []
    alle = []
    reeksen = series(artikelen.values())
    in_serie = set().union(*reeksen)
    onderwerpen = voeg_series_samen(bundel(list(artikelen.values()), gewichten_uit), reeksen)
    for ids in onderwerpen:
        leden = sorted((artikelen[i] for i in ids), key=lambda a: -a['punten'])
        gehad = max((a for a in leden if a['oordeel'] == 'gehad' and a['eigen_url']),
                    key=lambda a: a['score'], default=None)
        hebben_wij = any(a['oordeel'] == 'gehad' for a in leden)
        serie = sum(a['id'] in in_serie for a in leden) >= SERIE_GEMEENTEN
        if serie and 2 * sum(a['oordeel'] == 'gehad' for a in leden) < len(leden):
            # Van tientallen bijna gelijke koppen wordt er altijd wel een toevallig gekoppeld.
            # Bij een serie moet daarom minstens de helft "gehad" zijn.
            hebben_wij, gehad = False, None
        twijfel = max((a for a in leden if a['oordeel'] == 'twijfel' and a['eigen_url']),
                      key=lambda a: a['score'], default=None)
        kop = leden[0]
        lijsten = _per_uitgever_eerst(l for a in leden for l in a['lijsten'])
        sinds = min((a['eerste_gezien'] for a in leden if a['eerste_gezien']), default=None)
        vast = {
            'titel': kop['titel'], 'url': kop['url'], 'premium': kop['premium'],
            'bron': max(kop['lijsten'], key=lambda l: l['punten'])['naam'],
            'sinds': sinds,
            'titels': len({l['site_id'] for l in lijsten}),
            'uitgevers': len({l['uitgever'] for l in lijsten}),
            'ids': [a['id'] for a in leden][:20],
        }
        eigen_van = gehad if hebben_wij else twijfel
        licht = is_licht(leden)
        landelijk = all(is_landelijk(a) for a in leden)
        alle.append({
            # Een serie is in elke gemeente een ander verhaal: dan telt alleen de zwaarste lijst
            'punten': round(max(l['punten'] for l in lijsten) if serie
                            else tel_op((l['uitgever'], l['punten']) for l in lijsten), 1),
            **vast,
            'oordeel': 'gehad' if hebben_wij else ('twijfel' if twijfel else 'gemist'),
            'eigen': ({'titel': eigen_van['eigen_titel'], 'url': eigen_van['eigen_url']}
                      if eigen_van and eigen_van.get('eigen_titel') else None),
            # Korter dan bij een kans: deze lijst is lang en gaat elke ronde over de lijn
            'lijsten': [{'site_id': l['site_id'], 'naam': l['naam'], 'plek': l['plek']} for l in lijsten[:8]],
            'ook': [{'titel': a['titel'], 'url': a['url'],
                     'bron': max(a['lijsten'], key=lambda l: l['punten'])['naam']} for a in leden[1:4]],
            # Voor experiment.py; bij de onderwerpen bewaart de Worker alleen `licht` en `landelijk`,
            # voor "Sinds je vorige dienst" op de site. `som` is de
            # kale optelsum over alle lijsten: het verloop vergelijkt een verhaal met zichzelf, en
            # met een andere telling zou elke lopende lijn een knik krijgen.
            'som': round(sum(a['ruw'] for a in leden), 1),
            'licht': licht,
            'landelijk': landelijk,
            'levend': any(l['site_id'] in levend for l in lijsten),
        })
        if hebben_wij:
            continue                                    # dit onderwerp hebben wij: geen kans
        # Alleen als elke titel het landelijk brengt: staat het ook in een regionale rubriek of
        # bij een lokale titel, dan speelt het hier
        if landelijk:
            continue
        punten = (tel_op((l['uitgever'], l['punten'] * a['factor']) for a in leden for l in a['lijsten'])
                  * (TWIJFEL_FACTOR if twijfel else 1.0))
        if serie:
            punten = (max(l['punten'] * a['factor'] for a in leden for l in a['lijsten'])
                      * (TWIJFEL_FACTOR if twijfel else 1.0))
        if licht:
            punten *= LICHT_FACTOR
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
