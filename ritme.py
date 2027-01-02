"""Het ritme per bron, bijgesteld op wat het archief laat zien.

In bronnen.py staat op welk niveau een bron begint: elke ronde, om de ronde of twee keer per dag. Dit
bestand telt hoeveel nieuwe verhalen een bron per dag in zijn lijst kreeg en schuift hem hooguit één
niveau op of terug. Zo gaat een lijst die vaak verandert vaker mee en een stille lijst minder vaak.

  - Eén keer per dag, zodra de vorige dag in het archief staat, telt `werk_bij` de afgelopen week en zet
    de uitkomst in het archief (ritme/ritme.json). Dat leest niets uit de database.
  - Elke ronde haalt `pas_toe` die uitkomst op en past de niveaus aan. Lukt dat niet, dan gelden de
    niveaus uit bronnen.py.

Nieuw is een verhaal dat die dag in de lijst stond en in de dagen daarvoor niet. Er telt alleen mee wat
vanaf VANAF gemeten is: de feestdagen zijn geen goede maat. Een bron met minder dan DAGEN_MIN gemeten
dagen houdt zijn eigen niveau.

Wat nooit verandert: onze eigen sites, de kranten van Mediahuis en wat maar één keer per dag mag
(MIN_WACHT_BRON). De bronnen van de pilot die door VAAKST elke ronde meegaan blijven dat doen.
Uitzetten: de variabele JL_RITME op `uit`.
"""
import csv
import io
import json
import os
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import dagarchief
from bronnen import BRONNEN, MIN_WACHT_BRON, SNEL, VAAKST

VANAF = date(2027, 1, 4)
DAGEN = 7               # over zoveel dagen wordt geteld
DAGEN_MIN = 5
DAGEN_ERVOOR = 4        # en zoveel dagen daarvoor bepalen of een verhaal nieuw is
PAD = 'ritme/ritme.json'
NIVEAUS = ('2u', '8u', '24u')
# Een bron schuift op bij meer dan het eerste getal en terug bij minder dan het tweede, in nieuwe verhalen
# per dag. De twee liggen uit elkaar, zodat een bron op de grens niet elke dag wisselt.
GRENZEN = {'2u': (None, 3.0), '8u': (4.5, 1.2), '24u': (2.0, None)}
SNELLER_MAX = 20        # hooguit zoveel bronnen erbij die elke ronde meegaan, de drukste eerst

_BEGIN = {b['site_id']: b['ritme'] for b in BRONNEN}


def _staat_vast(b):
    return (b['soort'] == 'eigen' or b['site_id'] in MIN_WACHT_BRON
            or (b['regio'] in VAAKST and _BEGIN[b['site_id']] == '2u' and b['site_id'] not in SNEL))


def tel(per_dag, tot):
    """{site_id: nieuwe verhalen per dag}. `per_dag` is {dag: {site_id: set van artikelnummers}}."""
    dagen = [tot - timedelta(days=n) for n in range(DAGEN - 1, -1, -1)]
    som = defaultdict(list)
    for dag in dagen:
        if dag < VANAF:
            continue
        for site_id, nu in per_dag.get(dag, {}).items():
            eerder = [d for d in per_dag if d < dag and site_id in per_dag[d]]
            if eerder:
                som[site_id].append(len(nu - set().union(*(per_dag[d][site_id] for d in eerder))))
    return {s: round(sum(n) / len(n), 2) for s, n in som.items() if len(n) >= DAGEN_MIN}


def kies(gemiddeld):
    """{site_id: niveau} voor de bronnen die een ander niveau krijgen dan in bronnen.py."""
    uit = {}
    for b in BRONNEN:
        n, begin = gemiddeld.get(b['site_id']), _BEGIN[b['site_id']]
        if n is None or _staat_vast(b):
            continue
        op, terug = GRENZEN[begin]
        stap = -1 if op is not None and n >= op else 1 if terug is not None and n < terug else 0
        if stap:
            uit[b['site_id']] = NIVEAUS[NIVEAUS.index(begin) + stap]
    sneller = sorted((s for s, r in uit.items() if r == '2u'), key=lambda s: -gemiddeld[s])
    for s in sneller[SNELLER_MAX:]:
        del uit[s]
    return uit


# ─────────────────────────── het archief ───────────────────────────

def _lees(pad):
    """De tekst van een bestand in het archief, of None als het er niet is."""
    r = dagarchief.lees(pad)
    return None if r is None else r.decode('utf-8-sig')


def _per_bron(tekst):
    uit = defaultdict(set)
    for rij in csv.DictReader(io.StringIO(tekst)):
        uit[rij['bron_id']].add(rij['artikel_id'] or rij['url'])
    return uit


def _bewaard():
    tekst = _lees(PAD)
    try:
        return json.loads(tekst) if tekst else {}
    except ValueError:
        return {}           # kapot: de volgende telling schrijft eroverheen


def _uit():
    return os.environ.get('JL_RITME', '').strip() == 'uit' or not dagarchief.ACTIEF


def pas_toe():
    """Zet de bijgestelde niveaus op de bronnen. Geeft de bewaarde stand terug, of None als die er niet is."""
    if _uit():
        return None
    try:
        stand = _bewaard()
        niveaus = stand.get('niveaus') or {}
        telling = defaultdict(int)
        for b in BRONNEN:
            # Alleen één stap vanaf bronnen.py: wat daar intussen veranderde gaat voor
            nieuw, begin = niveaus.get(b['site_id']), _BEGIN[b['site_id']]
            goed = (nieuw in NIVEAUS and not _staat_vast(b)
                    and abs(NIVEAUS.index(nieuw) - NIVEAUS.index(begin)) == 1)
            b['ritme'] = nieuw if goed else begin
            if goed:
                telling['vaker' if NIVEAUS.index(nieuw) < NIVEAUS.index(begin) else 'minder vaak'] += 1
        if telling:
            print(f"Ritme bijgesteld op het archief tot en met {stand.get('tot')}: {telling['vaker']} bronnen "
                  f"vaker, {telling['minder vaak']} minder vaak")
        return stand
    except Exception as e:          # mag de ronde nooit breken
        for b in BRONNEN:
            b['ritme'] = _BEGIN[b['site_id']]
        print(f'Het bijgestelde ritme is niet te lezen ({type(e).__name__}); de niveaus uit bronnen.py gelden.')
        return None


def werk_bij(stand, nu=None):
    """Telt opnieuw als er een dag bij kwam in het archief. Geeft een regel voor het verslag, of None."""
    if _uit() or stand is None:
        return None
    try:
        gisteren = (nu or datetime.now(timezone.utc)).astimezone(dagarchief.NL).date() - timedelta(days=1)
        if stand.get('tot') == gisteren.isoformat() or gisteren < VANAF + timedelta(days=DAGEN_MIN - 1):
            return None
        per_dag = {}
        for n in range(DAGEN + DAGEN_ERVOOR):
            dag = gisteren - timedelta(days=n)
            tekst = _lees(f'posities/{dag.year}/{dag.isoformat()}.csv')
            if tekst is None and n == 0:
                return None             # gisteren staat er nog niet; een volgende ronde kijkt weer
            if tekst:
                per_dag[dag] = _per_bron(tekst)
        gemiddeld = tel(per_dag, gisteren)
        niveaus = kies(gemiddeld)
        dagarchief.vervang(PAD, json.dumps(
            {'tot': gisteren.isoformat(), 'niveaus': niveaus, 'nieuw_per_dag': gemiddeld}, indent=1, sort_keys=True),
            f'Ritme per bron, geteld tot en met {gisteren.isoformat()}')
        return (f'{len(gemiddeld)} bronnen geteld tot en met {gisteren.isoformat()}, '
                f'{len(niveaus)} krijgen een ander ritme')
    except Exception as e:              # mag de ronde nooit breken
        return f'bijstellen mislukt: {type(e).__name__}'
