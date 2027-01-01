"""Zet tussen twee rondes door "Hebben we" bij een verhaal, een paar minuten nadat wij het publiceren.

Tussen twee rondes zit een uur of twee. Zonder deze stap staat het vinkje er dus pas bij de volgende ronde. De
klok van Cloudflare start daarom overdag elke vijf minuten de workflow snel.yml (startSnel in
worker/src/index.js), en die draait dit bestand:

  1. haal de feeds van onze eigen sites op, en van elke regio wat de laatste ronde bewaarde;
  2. staat er iets nieuws van ons in, vergelijk dat dan met de verhalen op het bord die wij nog niet
     hadden, met dezelfde regels als in een ronde (koppelen.py);
  3. is een verhaal "gehad", geef dat dan door. De Worker legt het over de bewaarde lijsten heen
     (metSnel), zonder iets opnieuw uit te rekenen;
  4. lijkt een ander verhaal op een nieuw artikel, zonder dat de regels zeker zijn, dan gaat het naar het
     taalmodel (`python snel.py model`, op een eigen machine). Zegt dat ja, dan komt er ook een vinkje.

Alleen een zekere match telt; twijfel en "niet bij ons" veranderen pas bij de volgende ronde. Die ziet
de nieuwe artikelen zelf ook, dus een vinkje van hier vervalt zodra een ronde of het taalmodel er later
over geoordeeld heeft.

De database kost dit bijna niets. Wat er voor het vergelijken nodig is (duizenden rijen per regio) leest
een ronde toch al; die bewaart het ingepakt in één rij (`bewaar`), en hier wordt alleen die rij gelezen.

Mislukt er iets, dan is de run niet rood: GitHub zou anders elke vijf minuten mailen, en de volgende run
of ronde haalt het in. Blijft het misgaan, dan meldt het alarm het (worker/src/alarm.js): elke run zegt
aan het eind welke regio's niet lukten. Het logboek is openbaar: alleen aantallen, nooit koppen.
"""
import base64
import gzip
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import eigen
import klok
import koppelen
import licht
import opslag
import taalmodel
from bronnen import REGIOS

_VERHAAL = ('id', 'titel', 'url', 'sectie', 'eerste_gezien')
_OORDEEL = ('uitgever', 'begin', 'model_oordeel', 'model_eigen_id', 'model_gezien', 'model_bijgewerkt', 'redactie')
_ARTIKEL = ('id', 'site_id', 'titel', 'url', 'sectie', 'publicatie_tijd', 'eerste_gezien', 'intro', 'trefwoorden',
            'intro_op')

# Vlak na een ronde rekent die nog aan de lijsten. Wat in die minuten gevonden is wordt daarna nog een
# keer doorgegeven, anders lijkt het ouder dan de ronde en valt het weg.
NARONDE = timedelta(minutes=5)
STOF_OUD = timedelta(hours=5)       # ouder dan dit terwijl er rondes horen te lopen: er gaat iets mis
BEWAAR_UREN = 6         # zo lang blijft een vinkje van hier staan als er geen nieuwe ronde komt

# Het taalmodel tussendoor
VRAGEN_MAX = 30         # per regio per keer; ongeveer tien minuten werk. De rest ziet de volgende ronde
# Een machine starten betekent 14 GB ophalen. Daarom kijkt hij na zijn laatste vraag nog even of er
# meer komt; dat scheelt ongeveer een derde van de starts.
BLIJF_MINUTEN = 10
KIJK_SECONDEN = 30
MACHINE_MAX = 50 * 60   # daarna stopt hij als zijn vragen op zijn


def _kort(rij, velden):
    return {v: rij[v] for v in velden if rij.get(v) not in (None, '')}


# ───────────────────────── wat een ronde bewaart ─────────────────────────

def maak_stof(groepen, uitkomsten):
    """Wat er tot de volgende ronde nodig is: per groep (koppelen.groepen) de verhalen en onze artikelen.
    Alle koppen gaan mee, want die bepalen hoe zeldzaam een woord is. `open` zijn de verhalen die wij
    nog niet hebben. Ook het taalmodel leest dit na een ronde (`uit_ronde`), dus alles wat dat nodig heeft
    staat erin."""
    uit = []
    for (verhalen, artikelen), uitkomst in zip(groepen, uitkomsten):
        gehad = {k['artikel_id'] for k in uitkomst if k['oordeel'] == 'gehad'}
        uit.append({
            'verhalen': [dict(_kort(a, _VERHAAL + _OORDEEL), **({} if a['id'] in gehad else {'open': 1}))
                         for a in verhalen],
            'eigen': [_kort(e, _ARTIKEL) for e in artikelen] if not uit
                     else sorted({e['site_id'] for e in artikelen}),      # een deel van de eerste groep
        })
    return uit


def pak_in(stof):
    return base64.b64encode(gzip.compress(json.dumps(stof, ensure_ascii=False).encode(), mtime=0)).decode()


def pak_uit(tekst):
    return json.loads(gzip.decompress(base64.b64decode(tekst)))


def uit_ronde(regio, vanaf=None):
    """Wat de laatste ronde bewaarde, in de vorm van koppelen.groepen. Kost één gelezen rij in plaats van
    duizenden. Geeft None als er niets is, of niets van na `vanaf`: dan moet het uit de tabellen komen."""
    try:
        bewaard = opslag.haal_snel(regio)
        op = koppelen._tijd(bewaard.get('op'))
        if not bewaard.get('stof') or op is None or (vanaf and op < vanaf):
            return None
        stof = pak_uit(bewaard['stof'])
        eigen_ = stof[0]['eigen']
        return [(g['verhalen'], eigen_ if g is stof[0] else [e for e in eigen_ if e['site_id'] in g['eigen']])
                for g in stof]
    except Exception as e:
        print(f'  {regio}: wat de ronde bewaarde is niet te lezen ({type(e).__name__})')
        return None


def bewaar(regio, groepen, uitkomsten):
    """Aan het eind van het koppelen, in een ronde en na het taalmodel. Mag die nooit breken."""
    try:
        opslag.bewaar_snelstof(regio, pak_in(maak_stof(groepen, uitkomsten)))
    except Exception as e:
        print(f'  {regio}: gegevens voor de snelle vergelijking niet bewaard ({type(e).__name__})')


# ───────────────────────── de vergelijking ─────────────────────────

def _artikel(url):
    """Welk artikel dit is, ook als de kop en daarmee het adres later verandert."""
    m = eigen._ARTIKEL.match(urlparse(url).path)
    return (urlparse(url).netloc, m.group(2)) if m else url


def nieuw(gevonden, bekend):
    """Wat er in de feeds staat en niet, of onder een andere kop, in `bekend` ({adres: kop})."""
    return [a for a in gevonden if bekend.get(a['url']) != a['titel']]


def vergelijk(regio, stof, erbij):
    """Welke open verhalen gaan over een artikel uit `erbij`? Geeft {artikel_id: ons artikel}."""
    # Een nieuw artikel heeft hier nog geen nummer uit de database en krijgt een negatief. Een artikel met
    # een nieuwe kop houdt zijn nummer: wat het taalmodel of de redactie erover zei blijft dan gelden.
    nummers = {_artikel(e['url']): e['id'] for e in stof[0]['eigen']}
    vers = {}
    for i, a in enumerate(erbij, 1):
        nummer = nummers.get(_artikel(a['url']), -i)
        vers[nummer] = dict(a, id=nummer)
    alle = [e for e in stof[0]['eigen'] if e['id'] not in vers] + list(vers.values())
    uit = {}
    for groep in stof:
        # De tweede groep (de lijst van een tweede eigen site) kijkt alleen naar de hoofdsite
        kandidaten = alle if groep is stof[0] else [e for e in alle if e['site_id'] in groep['eigen']]
        if not any(e['id'] in vers for e in kandidaten):
            continue
        k = koppelen.Koppelaar(groep['verhalen'], kandidaten)
        # Eerst alleen tegen de nieuwe artikelen, dat scheelt bijna al het rekenwerk. Wat daar "gehad" is
        # gaat nog langs al onze artikelen: past een ouder artikel beter, dan was het verhaal al beoordeeld.
        alles = k._kandidaten
        k._kandidaten = lambda a: [i for i, e in enumerate(k.eigen) if e['id'] in vers]
        k.concurrent = [a for a in k.concurrent if a.get('open')]
        kans = {r['artikel_id'] for r in k.koppel() if r['oordeel'] == 'gehad'}
        k._kandidaten = alles
        k.concurrent = [a for a in k.concurrent if a['id'] in kans]
        for r in taalmodel.voeg_samen(regio, k.concurrent, k.koppel()):
            if r['oordeel'] == 'gehad' and r['eigen_id'] in vers:
                uit[r['artikel_id']] = vers[r['eigen_id']]
    return uit


def _met_nummers(artikelen, bekend):
    """Onze artikelen met het nummer dat ze in de database kregen."""
    return [dict(a, id=bekend[a['url']]) for a in artikelen if bekend.get(a['url'])]


def zoek_vragen(regio, stof, vers, gehad):
    """Welke open verhalen lijken op een artikel uit `vers`, zonder dat de regels zeker waren? `gehad`
    zijn de verhalen die al een vinkje kregen. Geeft wat het taalmodel moet voorleggen."""
    nieuw_ = {e['id'] for e in vers}
    if regio not in taalmodel.MODELREGIOS or not vers:
        return []
    alle = [e for e in stof[0]['eigen'] if e['id'] not in nieuw_] + vers
    uit = []
    for groep in stof:
        kandidaten = {e['id']: e for e in alle if groep is stof[0] or e['site_id'] in groep['eigen']}
        for a, ids in taalmodel.vragen(groep['verhalen'], list(kandidaten.values()), [], nieuw_):
            if a['id'] not in gehad:
                uit.append({
                    'regio': regio, 'verhaal': _kort(a, taalmodel.VERHAAL_VELDEN),
                    'kandidaten': [{v: kandidaten[i].get(v) for v in _ARTIKEL} for i in ids]})
    return uit[:VRAGEN_MAX]


# ───────────────────────── de feeds ─────────────────────────

def _lees_site(site):
    """Wat er nu in de feed van een eigen site staat. Een site met vaste extra pagina's (Omrop Fryslân,
    waar de feed Fries is) levert die ook."""
    gevonden = {a['url']: a for a in eigen.uit_feed(site)}
    for adres in site.get('paginas', []):
        try:
            for a in eigen.uit_pagina(site, licht.haal(adres), adres):
                gevonden.setdefault(a['url'], a)
        except licht.LichtFout:
            pass
    return [dict(a, site_id=site['site_id']) for a in gevonden.values()]


def _met_intro(site, artikelen):
    """Zonder intro in de feed leest hij de pagina van het artikel, net als een ronde."""
    kaal = [a for a in artikelen if not a.get('intro')]
    gelezen = {a['url']: a for a in eigen.vul_aan(site, kaal)} if kaal else {}
    return [gelezen.get(a['url'], a) for a in artikelen]


def _waarom_mis(sites, op, nu):
    """Loopt de vergelijking wel, maar kan hij niets vinden? Geeft de reden, voor het alarm, of None."""
    leeg = [s['naam'] for s in sites if s['site_id'] not in eigen.feed_adres]
    if leeg:
        return f"de feed van {' en '.join(leeg)} is leeg of onbereikbaar"
    # Elke ronde bewaart nieuwe gegevens. Voor tien uur kunnen die nog van middernacht zijn.
    if nu - op > STOF_OUD and nu.astimezone(klok.NEDERLAND).hour >= 10:
        return 'de laatste rondes bewaarden geen gegevens om mee te vergelijken'
    return None


def _regio(regio, sites, nu, mis):
    """Eén regio. Geeft (nieuwe artikelen, vinkjes erbij, vragen voor het taalmodel), of None als er nog
    niets bewaard is. Zet in `mis` waarom deze regio niet meedoet, als dat zo is."""
    bewaard = opslag.haal_snel(regio)
    if not bewaard.get('stof'):
        mis[regio] = 'er zijn nog geen gegevens om mee te vergelijken'
        return None
    stof, op = pak_uit(bewaard['stof']), koppelen._tijd(bewaard['op'])
    bekend = {e['url']: e['titel'] for e in stof[0]['eigen']}
    stand = bewaard.get('stand') or {}
    zelfde_ronde = stand.get('stof_op') == bewaard['op']
    gedaan = stand.get('gedaan') or {} if zelfde_ronde else {}

    gevonden = {s['site_id']: nieuw(_lees_site(s), bekend) for s in sites}
    if reden := _waarom_mis(sites, op, nu):
        mis[regio] = reden
    vers = {s['site_id']: nieuw(gevonden[s['site_id']], gedaan) for s in sites}
    aantal = sum(len(v) for v in vers.values())
    opnieuw = bool(gedaan) and koppelen._tijd(stand['op']) < op + NARONDE <= nu
    if not aantal and not opnieuw:
        return 0, 0, []

    tijdstip = nu.strftime('%Y-%m-%dT%H:%M:%SZ')
    teksten = stand.get('teksten') or {} if zelfde_ronde else {}
    erbij, nummers = [], {}
    for s in sites:
        sid = s['site_id']
        if vers[sid]:
            aangevuld = _met_intro(s, vers[sid])
            teksten.update({a['url']: a['intro'] for a, b in zip(aangevuld, vers[sid])
                            if a.get('intro') and not b.get('intro')})
            antwoord = opslag.stuur_eigen(tijdstip, s, aangevuld, nummers=True)
            nummers.update({n['url']: n['id'] for n in antwoord.get('nummers') or []})
        erbij += [dict(a, eerste_gezien=tijdstip, intro=a.get('intro') or teksten.get(a['url'], ''),
                       trefwoorden=' | '.join(a.get('trefwoorden') or [])) for a in gevonden[sid]]

    vinkjes = vergelijk(regio, stof, erbij)
    # Wat er al stond blijft staan: tot de cache leeg is toont de site nog de lijsten van voor de ronde
    grens = (nu - timedelta(hours=BEWAAR_UREN)).strftime('%Y-%m-%dT%H:%M:%SZ')
    gehad = {g['id']: g for g in stand.get('gehad') or [] if g['op'] >= grens}
    voor = len(gehad)
    for artikel_id, a in vinkjes.items():
        gehad[artikel_id] = {'id': artikel_id, 'op': tijdstip, 'eigen': {
            'titel': a['titel'], 'url': a['url'], 'site_id': a['site_id'], 'tijd': a.get('publicatie_tijd') or tijdstip}}
    opslag.stuur_snel(regio, {
        'op': tijdstip, 'stof_op': bewaard['op'], 'gehad': list(gehad.values()),
        'gedaan': {a['url']: a['titel'] for a in erbij},
        'teksten': teksten,     # intro's die van de pagina van het artikel komen en niet uit de feed
    })
    return aantal, len(gehad) - voor, zoek_vragen(regio, stof, _met_nummers(erbij, nummers), set(gehad))


def run():
    if not opslag.ACTIEF:
        print('Zonder adres en sleutel van de Worker valt er niets te vergelijken.')
        return 0
    nu = datetime.now(timezone.utc)
    per_regio = {r: [s for s in eigen.EIGEN_SITES if s['regio'] == r] for r in REGIOS}
    totaal, vinkjes, fouten, vragen, mis = 0, 0, 0, [], {}
    with ThreadPoolExecutor(max_workers=6) as draden:
        werk = {r: draden.submit(_regio, r, sites, nu, mis) for r, sites in per_regio.items() if sites}
    for regio, w in werk.items():
        if w.exception():
            fouten += 1
            mis[regio] = f'de vergelijking geeft een fout ({type(w.exception()).__name__})'
            print(f'::warning::{regio}: snelle vergelijking mislukt ({type(w.exception()).__name__}).')
        elif w.result() and w.result()[0]:
            aantal, erbij, wacht = w.result()
            totaal, vinkjes, vragen = totaal + aantal, vinkjes + erbij, vragen + wacht
            print(f'{regio}: {aantal} nieuwe eigen artikelen, {erbij} keer "Hebben we" erbij, '
                  f'{len(wacht)} verhalen naar het taalmodel')
    if vragen:
        try:
            if opslag.stuur_snelwerk(vragen):
                _uitvoer('model', 'ja')
        except opslag.OpslagFout as e:
            print(f'::warning::De vragen voor het taalmodel zijn niet bewaard ({type(e).__name__}).')
    # Altijd, ook zonder nieuws: blijft dit bericht uit, dan meldt het alarm dat snel.py stilstaat
    opslag.snel_klaar(mis=mis)
    for regio, reden in mis.items():
        print(f'{regio}: {reden}')
    print(f'Samen {totaal} nieuwe eigen artikelen en {vinkjes} vinkjes; {fouten} regio\'s mislukt. '
          f'Database: {opslag.gelezen} rijen gelezen, {opslag.geschreven} geschreven.')
    return 0


# ───────────────────────── het taalmodel tussendoor ─────────────────────────

def _uitvoer(naam, waarde):
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as f:
            f.write(f'{naam}={waarde}\n')


def blijft_gehad(regio, stof, verhaal_id, oordeel, eigen_):
    """Blijft een "ja" van het model staan naast de regels en de redactie? Rekent zoals een ronde, zodat
    een vinkje van hier er na de ronde ook nog staat."""
    for groep in stof:
        if not any(a['id'] == verhaal_id for a in groep['verhalen']):
            continue
        verhalen = [dict(a, model_oordeel='gehad', model_eigen_id=oordeel['eigen_id'],
                         model_gezien=json.dumps(oordeel['gezien'])) if a['id'] == verhaal_id else a
                    for a in groep['verhalen']]
        nummers = {e['id'] for e in eigen_}
        k = koppelen.Koppelaar(verhalen, [e for e in stof[0]['eigen'] if e['id'] not in nummers
                                          and (groep is stof[0] or e['site_id'] in groep['eigen'])] + eigen_)
        k.concurrent = [a for a in k.concurrent if a['id'] == verhaal_id]
        return taalmodel.voeg_samen(regio, k.concurrent, k.koppel())[0]['oordeel'] == 'gehad'
    return False                # een ronde haalde het verhaal intussen van het bord


def _leg_voor(w, voorbeelden):
    """Eén vraag. Geeft 1 als er een vinkje bij kwam."""
    regio, a, kandidaten = w['regio'], w['verhaal'], w['kandidaten']
    oordeel = taalmodel.nieuw_oordeel(a, kandidaten, voorbeelden)
    if oordeel['oordeel'] != 'gehad' and not a.get('model_oordeel'):
        return 0                # de volgende ronde legt dit verhaal nog met al onze artikelen voor
    opslag.stuur_modeloordelen(regio, [oordeel])
    if oordeel['oordeel'] != 'gehad':
        return 0
    if not blijft_gehad(regio, pak_uit(opslag.haal_snel(regio)['stof']), a['id'], oordeel, kandidaten):
        return 0
    e = next(e for e in kandidaten if e['id'] == oordeel['eigen_id'])
    nu = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    opslag.stuur_snelmodel(regio, [{'id': a['id'], 'op': nu, 'eigen': {
        'titel': e['titel'], 'url': e['url'], 'site_id': e['site_id'], 'tijd': e.get('publicatie_tijd') or nu}}])
    return 1


def model():
    """Op de machine met het taalmodel: de wachtrij leegmaken, en daarna nog even kijken of er meer komt."""
    begin = time.monotonic()
    voorbeelden = taalmodel.voorbeelden_nu()
    gevraagd, vinkjes, fouten = 0, 0, 0
    werk, stop, tot = [], begin, None
    while fouten < taalmodel.FOUTEN_MAX:
        if time.monotonic() >= stop and tot and not werk:
            tot = None                      # laatste keer kijken: vanaf nu start snel.py een nieuwe machine
        elif not tot or werk:
            stop = min(time.monotonic() + BLIJF_MINUTEN * 60, begin + MACHINE_MAX)
            tot = (datetime.now(timezone.utc) + timedelta(seconds=max(0, stop - time.monotonic()))
                   ).strftime('%Y-%m-%dT%H:%M:%SZ')
        werk += opslag.neem_snelwerk(tot)
        if not werk:
            if tot is None:
                break
            time.sleep(KIJK_SECONDEN)
            continue
        w = werk.pop(0)
        try:
            vinkjes += _leg_voor(w, voorbeelden)
            gevraagd, fouten = gevraagd + 1, 0
        except (taalmodel.ModelFout, opslag.OpslagFout) as e:
            fouten += 1
            print(f'::warning::Een vraag aan het taalmodel mislukte ({type(e).__name__}).')
    if fouten:
        opslag.neem_snelwerk(None)          # de volgende ronde legt ze alsnog voor
    opslag.snel_klaar(model_klaar=fouten < taalmodel.FOUTEN_MAX)
    print(f'{gevraagd} verhalen voorgelegd, {vinkjes} keer "Hebben we" erbij. '
          f'Database: {opslag.gelezen} rijen gelezen, {opslag.geschreven} geschreven.')
    return 0


if __name__ == '__main__':
    sys.exit(model() if sys.argv[1:] == ['model'] else run())
