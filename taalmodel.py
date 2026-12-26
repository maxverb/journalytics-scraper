"""Laat een taalmodel meekijken bij "wat wij missen", voor alle regio's of die in JL_TAALMODEL.

De vergelijking op woorden (koppelen.py) mist verhalen die wij onder een heel andere kop hebben, en
zet soms twee verschillende verhalen bij elkaar. Een taalmodel begrijpt de koppen. Het draait bij
Cloudflare (Workers AI) en wordt gevraagd via de Worker; daar staan ook de opdracht en de harde
stop onder het gratis dagtegoed (worker/src/index.js, "het taalmodel").

Dit bestand draait na elke ronde in een eigen workflow (taalmodel.yml), zodat een ronde er niet
langer door duurt. Per verhaal dat het model nog niet zag:
  1. kiest `kandidaten` de eigen artikelen die er het meest op lijken, met twee maten;
  2. geeft de Worker het oordeel van het model en bewaart dat;
  3. voegt `voeg_samen` dat oordeel samen met dat van koppelen.py.
Komt er later een nieuw eigen artikel bij dat erop lijkt, dan kijkt het model nog eens, alleen naar
dat nieuwe artikel. Een verhaal dat "gehad" is wordt niet opnieuw bekeken. Landelijk nieuws in een
regionale lijst gaat niet naar het model: de site laat het standaard niet zien.

Het tegoed is krap voor alle regio's samen. Nieuwe verhalen gaan daarom altijd voor. Oudere verhalen
en verhalen die nog eens bekeken worden krijgen alleen wat er op dat uur van de dag over is (`_tempo`),
zodat er 's avonds nog tegoed is voor nieuws.

Is het tegoed op, geeft het model een fout of staat JL_TAALMODEL op 'uit', dan geldt gewoon het
oordeel van koppelen.py.

Het logboek is openbaar: hier worden alleen aantallen geprint, nooit koppen.
"""
import json
import math
import os
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import kansen
import koppelen
import opslag
from bronnen import BRONNEN, REGIOS, plekken

_INSTELLING = (os.environ.get('JL_TAALMODEL') or '').strip().lower()
MODELREGIOS = [r for r in REGIOS if not _INSTELLING or r in {w.strip() for w in _INSTELLING.split(',')}]

PER_MAAT = 5            # zoveel kandidaten per maat
# Eronder lijkt een eigen artikel nergens op. In de proef viel hiermee twee derde van de paren af en
# één van de 52 juiste.
LETTERS_MIN = 0.07
BEWIJS_MIN = 0.40
# Een later verschenen eigen artikel is pas een nieuwe vraag waard als het er meer op lijkt. Dat
# halveert het aantal nieuwe vragen; van de juiste paren uit de proef haalden 48 van de 52 dit.
LETTERS_LATER = 0.10
BEWIJS_LATER = 0.50

VERHALEN_MAX = 300      # per keer
SECONDEN_MAX = 600
TEGELIJK = 6
VERS_UREN = 24          # korter dan dit in een lijst: nieuw, en dus altijd aan de beurt
FOUTEN_MAX = 5          # zoveel fouten achter elkaar: stoppen, de volgende keer weer

# De score hoort bij een vergelijking op woorden. Bij een oordeel van het model is het een vast getal
# in het juiste vak; de site toont het dan niet als gelijkenis.
SCORE_GEHAD = 0.9
SCORE_TWIJFEL = 0.4


# ───────────────────────── samenvoegen met koppelen.py ─────────────────────────

def _gezien(a):
    try:
        return {int(i) for i in json.loads(a.get('model_gezien') or '[]')}
    except (TypeError, ValueError):
        return set()


def _samen(regel, a):
    """Het oordeel over één verhaal, uit dat van koppelen.py (`regel`) en dat van het model."""
    oordeel = a.get('model_oordeel')
    basis = {'artikel_id': regel['artikel_id']}
    if oordeel == 'gehad':
        return dict(basis, eigen_id=a['model_eigen_id'], score=SCORE_GEHAD, oordeel='gehad')
    if not oordeel:
        return regel
    # Een eigen artikel dat het model nog niet zag (net verschenen): tot de volgende keer gelden de regels
    if regel['oordeel'] == 'gehad' and regel['eigen_id'] not in _gezien(a):
        return regel
    if oordeel == 'twijfel':
        return dict(basis, eigen_id=a['model_eigen_id'], score=SCORE_TWIJFEL, oordeel='twijfel')
    if regel['oordeel'] == 'gemist':
        return regel
    # Het model zegt nee op de koppen. Kwam de overeenkomst uit onze intro, dan heeft het model die
    # niet gezien en moet een mens kijken.
    if regel.get('via') == 'intro' or regel['eigen_id'] not in _gezien(a):
        return dict(regel, score=min(regel['score'], SCORE_TWIJFEL), oordeel='twijfel')
    return dict(basis, eigen_id=regel['eigen_id'], score=round(koppelen.TWIJFEL - 0.01, 2), oordeel='gemist')


def voeg_samen(regio, concurrent, uitkomst):
    if regio not in MODELREGIOS:
        return uitkomst
    per_id = {a['id']: a for a in concurrent}
    return [_samen(k, per_id.get(k['artikel_id'], {})) for k in uitkomst]


def gewijzigd(concurrent, uitkomst):
    """Alleen de koppelingen die anders zijn dan wat er in de database staat."""
    vorige = {a['id']: (a.get('vorige_eigen_id'), a.get('vorig_oordeel'), a.get('vorige_score'))
              for a in concurrent}
    return [k for k in uitkomst if vorige.get(k['artikel_id']) != (k['eigen_id'], k['oordeel'], k['score'])]


# ───────────────────────── kandidaten kiezen ─────────────────────────

def _lettergroepen(a):
    """Stukjes van vier letters uit de kop en het webadres. Vangt samenstellingen en vervoegingen
    die koppelen.py op hele woorden mist."""
    tekst = koppelen._zonder_accenten(f"{a.get('titel') or ''} {koppelen._adreswoorden(a.get('url'))}").lower()
    tekst = ' ' + ' '.join(koppelen._NIET_WOORD.split(tekst)).strip() + ' '
    return {tekst[i:i + 4] for i in range(len(tekst) - 3)}


def vragen(concurrent, eigen, uitkomst):
    """Welke verhalen het model moet zien, met per verhaal de kandidaten die het nog niet zag.
    Geeft [(verhaal, [eigen_id, ...])], eerst wat nog nooit beoordeeld is en dan het nieuwste."""
    k = koppelen.Koppelaar(concurrent, eigen)
    alle = k.concurrent + k.eigen
    telling = Counter()
    for a in alle:
        a['_g'] = _lettergroepen(a)
        telling.update(a['_g'])
    gewicht = {g: math.log(len(alle) / n) ** 2 for g, n in telling.items()}
    for a in alle:
        a['_lengte'] = math.sqrt(sum(gewicht[g] for g in a['_g'])) or 1.0
    regels = {r['artikel_id']: r for r in uitkomst}

    uit = []
    for a in k.concurrent:
        if a.get('model_oordeel') == 'gehad' or kansen.is_landelijk(a):
            continue
        paren = []
        for e in k.eigen:
            if a['_t'] and e['_t'] and not (a['_t'] - timedelta(days=koppelen.DAGEN_ERVOOR) <= e['_t']
                                            <= a['_t'] + timedelta(days=koppelen.DAGEN_ERNA)):
                continue
            letters = sum(gewicht[g] for g in a['_g'] & e['_g']) / a['_lengte'] / e['_lengte']
            paren.append((letters, k.bewijs(a, e), e))
        op_letters = sorted(paren, key=lambda p: -p[0])[:PER_MAAT]
        op_bewijs = sorted(paren, key=lambda p: -p[1])[:PER_MAAT]
        gezien = _gezien(a)
        l_min, b_min = (LETTERS_LATER, BEWIJS_LATER) if a.get('model_oordeel') else (LETTERS_MIN, BEWIJS_MIN)
        # Om en om uit de twee lijsten, elke kop één keer
        gekozen, koppen = [], set()
        for paar in [p for twee in zip(op_letters, op_bewijs) for p in twee]:
            letters, bewijs, e = paar
            if e['titel'] in koppen or e['id'] in gezien or (letters < l_min and bewijs < b_min):
                continue
            koppen.add(e['titel'])
            gekozen.append(e['id'])
        # Wat koppelen.py vond gaat altijd mee, ook als dat alleen op de intro was
        regel = regels.get(a['id'], {})
        if (regel.get('oordeel') in ('gehad', 'twijfel') and regel['eigen_id'] not in gezien
                and regel['eigen_id'] not in gekozen):
            gekozen.append(regel['eigen_id'])
        if gekozen:
            uit.append((a, gekozen))
    uit.sort(key=lambda v: v[0].get('eerste_gezien') or '', reverse=True)
    uit.sort(key=lambda v: bool(v[0].get('model_oordeel')))
    return uit


# ───────────────────────── de stap na een ronde ─────────────────────────

def _is_nieuw(a, nu):
    sinds = koppelen._tijd(a.get('eerste_gezien'))
    return not a.get('model_oordeel') and (sinds is None or nu - sinds < timedelta(hours=VERS_UREN))


def _tempo(nu):
    """Zoveel neurons mogen er op dit uur (UTC) gebruikt zijn aan werk dat kan wachten. Loopt op van
    1.500 naar 6.500; de Worker stopt hoe dan ook bij NEURONS_PER_DAG."""
    return 1500 + 5000 * (nu.hour * 60 + nu.minute) / 1440


def _vraag_alles(werk, tot):
    """Vraagt het model om alle oordelen in `werk` [(regio, verhaal, kandidaten)] en zet ze bij het
    verhaal. Geeft (aantal beoordeeld, reden om te stoppen of None, code van de laatste fout)."""
    stop = {'reden': None, 'fouten': 0, 'code': None, 'neurons': 0}
    nu = datetime.now(timezone.utc)
    tempo = _tempo(nu)

    def een(taak):
        regio, a, ids = taak
        if stop['reden']:
            return False
        if time.monotonic() > tot:
            stop['reden'] = 'tijd'
            return False
        if stop['neurons'] > tempo and not _is_nieuw(a, nu):
            stop['reden'] = 'tempo'         # de nieuwe verhalen staan vooraan en zijn al geweest
            return False
        try:
            r = opslag.vraag_model(regio, a['id'], ids)
        except opslag.OpslagFout:
            r = {'ok': False, 'reden': 'fout', 'code': 'worker'}
        if r.get('code'):
            stop['code'] = str(r['code'])
        if r.get('ok'):
            stop['fouten'] = 0
            stop['neurons'] = max(stop['neurons'], r.get('neurons') or 0)
            a.update(model_oordeel=r['oordeel'], model_eigen_id=r['eigen_id'],
                     model_gezien=json.dumps(r['gezien']))
            return True
        if r.get('reden') == 'fout':
            stop['fouten'] += 1
            if stop['fouten'] >= FOUTEN_MAX:
                stop['reden'] = 'fouten'
        elif r.get('reden') != 'onbekend':
            stop['reden'] = r.get('reden')
        return False

    with ThreadPoolExecutor(TEGELIJK) as p:
        gelukt = sum(p.map(een, werk))
    return gelukt, stop['reden'], stop['code']


REDENEN = {
    'tempo': 'wat nog wacht is ouder of al eens bekeken; dat gaat mee zodra er tegoed over is',
    'tegoed': 'Cloudflare zegt dat het gratis dagtegoed op is; tot het vrijkomt gelden de regels',
    'daggrens': 'de grens onder het gratis dagtegoed is bereikt; tot 00:00 UTC gelden de regels',
    'tijd': 'de tijd is op, de rest volgt na de volgende ronde',
    'fouten': 'het model gaf een paar keer achter elkaar een fout, de rest volgt na de volgende ronde',
    'geen_model': 'de Worker heeft nog geen toegang tot het taalmodel',
    'droogloop': 'droogloop, er is niets gevraagd',
}


def run():
    if not MODELREGIOS:
        print('Het taalmodel staat uit (JL_TAALMODEL).')
        return 0
    tot = time.monotonic() + SECONDEN_MAX
    stoffen, werk = {}, []
    for regio in MODELREGIOS:
        try:
            stof = opslag.haal_koppelstof(regio)
        except opslag.OpslagFout as e:      # de andere regio's gaan gewoon door
            print(f'✗ {regio} overgeslagen: {e}')
            continue
        regels = koppelen.koppel(stof['concurrent'], stof['eigen'])
        stoffen[regio] = (stof, regels)
        nieuw = vragen(stof['concurrent'], stof['eigen'], regels)
        # `vragen` geeft kopieën terug; de oordelen moeten bij de verhalen van `stof` komen
        per_id = {a['id']: a for a in stof['concurrent']}
        werk += [(regio, per_id[a['id']], ids) for a, ids in nieuw]
    werk.sort(key=lambda t: t[1].get('eerste_gezien') or '', reverse=True)
    nu = datetime.now(timezone.utc)
    werk.sort(key=lambda t: (not _is_nieuw(t[1], nu), bool(t[1].get('model_oordeel'))))
    te_doen = werk[:VERHALEN_MAX]
    gelukt, reden, code = _vraag_alles(te_doen, tot)

    regels_verslag = [f'{gelukt} verhalen beoordeeld, {len(werk) - gelukt} wachten nog.']
    if reden:
        regels_verslag.append(f'Gestopt: {REDENEN.get(reden, reden)}.' + (f' Laatste fout: {code}.' if code else ''))
        if reden in ('fouten', 'tegoed'):
            print(f'::warning::Het taalmodel antwoordt niet (fout {code}).')

    bereik = {p['site_id']: p['bereik'] for b in BRONNEN for p in plekken(b)}
    for regio, (stof, regels) in stoffen.items():
        uitkomst = voeg_samen(regio, stof['concurrent'], regels)
        anders = gewijzigd(stof['concurrent'], uitkomst)
        if anders:
            opslag.stuur_koppelingen(regio, anders)
            uit = kansen.bereken_alles(opslag.haal_kansstof(regio), bereik, gewichten_uit=stof['concurrent'])
            opslag.stuur_kansen(regio, uit['kansen'], uit['onderwerpen'], uit['alle'])
        voor, na = (Counter(k['oordeel'] for k in lijst) for lijst in (regels, uitkomst))
        regels_verslag.append(
            f"{regio}: {na['gehad']} hebben wij ook, {na['twijfel']} twijfel, {na['gemist']} niet bij ons "
            f"(zonder taalmodel {voor['gehad']}, {voor['twijfel']} en {voor['gemist']}).")

    klaar = opslag.model_klaar(gelukt, code)
    if klaar:
        regels_verslag.append(f"Vandaag {klaar.get('neurons')} neurons gebruikt; de Worker stopt bij "
                              f"{klaar.get('grens')}, gratis zijn er 10.000.")
    print('\n'.join(regels_verslag))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write('## Taalmodel bij "wat wij missen"\n\n' + '\n\n'.join(regels_verslag) + '\n')
    # Geen mislukte run bij een storing van het model: dan zou GitHub elke ronde mailen. Blijft het een
    # halve dag stil, dan meldt het alarm het één keer (worker/src/alarm.js).
    return 0


if __name__ == '__main__':
    sys.exit(run())
