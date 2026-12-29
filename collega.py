"""Heeft een collega-omroep het verhaal dat wij missen al?

Draait in elke ronde, vlak voor de kansenlijst wordt opgeslagen. Bij elk onderwerp dat wij niet of
misschien hebben zoekt dit bestand in de eigen artikelen van de andere twaalf omroepen. Die heeft de
ronde dan al in handen (main.py, _koppel), dus dit leest niets extra uit de database. De uitkomst
gaat mee met de kansen en de onderwerpen, als `collega`: hooguit COLLEGA_MAX artikelen, een per omroep.

De vergelijking is die van koppelen.py, zonder taalmodel, maar de lat ligt hoger. Binnen één regio is
"Automobilist belandt in sloot" waarschijnlijk hetzelfde ongeluk; in dertien regio's samen is er elke
dag wel ergens zo'n ongeluk. Een artikel telt daarom alleen als:

  - de kop letterlijk dezelfde is, of
  - koppelen.py "hebben wij ook" zegt, de koppen beide kanten op op elkaar lijken (KOPPEN_LIJKEN), en
    ze bovendien dezelfde gemeente noemen of heel sterk bewijs delen (STERK).

En het moet binnen DAGEN dagen van het verhaal van de concurrent verschenen zijn.

Afgesteld op de lijsten van 17 tot en met 27 december 2026; zie README.md voor de cijfers.
Dit mist liever een verhaal dan dat het er een verkeerd aanwijst: staat er niets, dan zegt dat niets.
"""
import koppelen

DAGEN = 3
OUDSTE_DAGEN = 4            # een verhaal dat langer in beeld is dan dit wordt overgeslagen: dat is geen tip meer
KOPPEN_LIJKEN = 0.42        # als ze dezelfde gemeente noemen
KOPPEN_LIJKEN_STERK = 0.46  # en anders, samen met STERK
STERK = 0.81
COLLEGA_MAX = 3


def _past(k, a, b):
    """Hoe zeker is het dat b hetzelfde nieuws is als a? 0 als het niet zeker genoeg is."""
    score = k.oordeelscore(a, b)[0]
    if score < koppelen.GEHAD:
        return 0.0
    lijken = min(k.score(a, b)[0], k.score(b, a)[0])
    if a['_p'] & (b['_p'] | b['_pi']):
        return score if lijken >= KOPPEN_LIJKEN else 0.0
    return score if score >= STERK and lijken >= KOPPEN_LIJKEN_STERK else 0.0


def zoek(verhalen, eigen_van, gewichten_uit=None):
    """Zoekt bij elk verhaal de collega-omroepen die het ook hebben.

    verhalen       artikelen van concurrenten (id, titel, url, sectie, eerste_gezien)
    eigen_van      regio → de eigen artikelen van die omroep, zonder de regio waar het om gaat
    gewichten_uit  een ruimere verzameling waar de verhalen in zitten, om te bepalen welke woorden
                   bijzonder zijn
    Geeft {artikel_id: [(score, regio, eigen artikel)]} terug, het beste eerst.
    """
    momenten = {v['id']: m.timestamp() for v in verhalen if (m := koppelen._tijd(v.get('eerste_gezien')))}
    if not momenten:
        return {}
    oudste = max(momenten.values()) - OUDSTE_DAGEN * 86400
    gevraagd = {i for i, m in momenten.items() if m >= oudste}
    vroegst = min(momenten[i] for i in gevraagd) - DAGEN * 86400

    # De nummers van eigen artikelen zijn uniek over alle regio's: het is één tabel
    regio_van, eigen = {}, []
    for regio, artikelen in eigen_van.items():
        for e in artikelen:
            tijd = koppelen._tijd(e.get('publicatie_tijd') or e.get('eerste_gezien'))
            if tijd and tijd.timestamp() >= vroegst and not koppelen.is_overzicht(e.get('titel') or ''):
                regio_van[e['id']] = regio
                eigen.append(e)
    k = koppelen.Koppelaar(list(gewichten_uit or verhalen), eigen)
    uit = {}
    for a in k.concurrent:
        if a['id'] not in gevraagd:
            continue
        beste = {}
        letterlijk = k._letterlijk(a)
        kandidaten = [(k.eigen[i], None) for i in k._kandidaten(a)] + ([(letterlijk, 1.0)] if letterlijk else [])
        for b, vast in kandidaten:
            if not b['_t'] or abs((a['_t'] - b['_t']).total_seconds()) > DAGEN * 86400:
                continue
            score = vast or _past(k, a, b)
            regio = regio_van[b['id']]
            if score and score > beste.get(regio, (0,))[0]:
                beste[regio] = (score, regio, b)
        if beste:
            uit[a['id']] = sorted(beste.values(), key=lambda t: (-t[0], t[1]))
    return uit


def voeg_toe(regio, uit, recent, eigen_van):
    """Zet `collega` bij de onderwerpen en kansen van een regio die de omroep niet zeker heeft.

    uit     de uitkomst van kansen.bereken_alles; wordt aangevuld
    recent  de recente verhalen van concurrenten in deze regio (koppelstof)
    Geeft het aantal onderwerpen terug waarbij een collega gevonden is.
    """
    per_id = {a['id']: a for a in recent}
    open_ = [o for o in uit['alle'] if o['oordeel'] != 'gehad' and not o.get('landelijk')]
    verhalen = [per_id[i] for o in open_ for i in o['ids'] if i in per_id]
    anderen = {r: e for r, e in eigen_van.items() if r != regio}
    if not verhalen or not anderen:
        return 0
    gevonden = zoek(verhalen, anderen, gewichten_uit=recent)
    for o in open_ + uit['kansen']:
        beste = {}
        for i in o['ids']:
            for score, r, e in gevonden.get(i, ()):
                if score > beste.get(r, (0,))[0]:
                    beste[r] = (score, e)
        if beste:
            rij = sorted(beste.items(), key=lambda t: (-t[1][0], t[0]))[:COLLEGA_MAX]
            o['collega'] = [{'regio': r, 'titel': e['titel'], 'url': e['url']} for r, (_, e) in rij]
    return sum(1 for o in open_ if o.get('collega'))
