"""Zet tussen twee rondes door "Hebben we" bij een verhaal, een paar minuten nadat wij het publiceren.

Tussen twee rondes zit een uur of twee. Zonder deze stap staat het vinkje er dus pas bij de volgende ronde. De
klok van Cloudflare start daarom overdag elke vijf minuten de workflow snel.yml (startSnel in
worker/src/index.js), en die draait dit bestand:

  1. haal de feeds van onze eigen sites op, en van elke regio wat de laatste ronde bewaarde;
  2. staat er iets nieuws van ons in, vergelijk dat dan met de verhalen op het bord die wij nog niet
     hadden, met dezelfde regels als in een ronde (koppelen.py);
  3. is een verhaal "gehad", geef dat dan door. De Worker legt het over de bewaarde lijsten heen
     (metSnel), zonder iets opnieuw uit te rekenen.

Alleen een zekere match telt; twijfel en "niet bij ons" veranderen pas bij de volgende ronde. Die ziet
de nieuwe artikelen zelf ook, dus een vinkje van hier vervalt zodra een ronde of het taalmodel er later
over geoordeeld heeft.

De database kost dit bijna niets. Wat er voor het vergelijken nodig is (duizenden rijen per regio) leest
een ronde toch al; die bewaart het ingepakt in één rij (`bewaar`), en hier wordt alleen die rij gelezen.

Mislukt er iets, dan is de run niet rood: GitHub zou anders elke vijf minuten mailen, en de volgende run
of ronde haalt het in. Het logboek is openbaar: alleen aantallen, nooit koppen.
"""
import base64
import gzip
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import eigen
import koppelen
import licht
import opslag
import taalmodel
from bronnen import REGIOS

_VERHAAL = ('id', 'titel', 'url', 'sectie', 'eerste_gezien')
_OORDEEL = ('begin', 'model_oordeel', 'model_eigen_id', 'model_gezien', 'redactie')
_ARTIKEL = ('id', 'site_id', 'titel', 'url', 'sectie', 'publicatie_tijd', 'eerste_gezien', 'intro', 'trefwoorden')

# Vlak na een ronde rekent die nog aan de lijsten. Wat in die minuten gevonden is wordt daarna nog een
# keer doorgegeven, anders lijkt het ouder dan de ronde en valt het weg.
NARONDE = timedelta(minutes=5)
BEWAAR_UREN = 6         # zo lang blijft een vinkje van hier staan als er geen nieuwe ronde komt


def _kort(rij, velden):
    return {v: rij[v] for v in velden if rij.get(v) not in (None, '')}


# ───────────────────────── wat een ronde bewaart ─────────────────────────

def maak_stof(groepen, uitkomsten):
    """Wat er tot de volgende ronde nodig is: per groep (koppelen.groepen) de verhalen en onze artikelen.
    Alle koppen gaan mee, want die bepalen hoe zeldzaam een woord is. `open` zijn de verhalen die wij
    nog niet hebben."""
    uit = []
    for (verhalen, artikelen), uitkomst in zip(groepen, uitkomsten):
        gehad = {k['artikel_id'] for k in uitkomst if k['oordeel'] == 'gehad'}
        uit.append({
            'verhalen': [_kort(a, _VERHAAL) if a['id'] in gehad else dict(_kort(a, _VERHAAL + _OORDEEL), open=1)
                         for a in verhalen],
            'eigen': [_kort(e, _ARTIKEL) for e in artikelen] if not uit
                     else sorted({e['site_id'] for e in artikelen}),      # een deel van de eerste groep
        })
    return uit


def pak_in(stof):
    return base64.b64encode(gzip.compress(json.dumps(stof, ensure_ascii=False).encode(), mtime=0)).decode()


def pak_uit(tekst):
    return json.loads(gzip.decompress(base64.b64decode(tekst)))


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


def _regio(regio, sites, nu):
    """Eén regio. Geeft (nieuwe artikelen, vinkjes erbij), of None als er nog niets bewaard is."""
    bewaard = opslag.haal_snel(regio)
    if not bewaard.get('stof'):
        return None
    stof, op = pak_uit(bewaard['stof']), koppelen._tijd(bewaard['op'])
    bekend = {e['url']: e['titel'] for e in stof[0]['eigen']}
    stand = bewaard.get('stand') or {}
    zelfde_ronde = stand.get('stof_op') == bewaard['op']
    gedaan = stand.get('gedaan') or {} if zelfde_ronde else {}

    gevonden = {s['site_id']: nieuw(_lees_site(s), bekend) for s in sites}
    vers = {s['site_id']: nieuw(gevonden[s['site_id']], gedaan) for s in sites}
    aantal = sum(len(v) for v in vers.values())
    opnieuw = bool(gedaan) and koppelen._tijd(stand['op']) < op + NARONDE <= nu
    if not aantal and not opnieuw:
        return 0, 0

    tijdstip = nu.strftime('%Y-%m-%dT%H:%M:%SZ')
    teksten = stand.get('teksten') or {} if zelfde_ronde else {}
    erbij = []
    for s in sites:
        sid = s['site_id']
        if vers[sid]:
            aangevuld = _met_intro(s, vers[sid])
            teksten.update({a['url']: a['intro'] for a, b in zip(aangevuld, vers[sid])
                            if a.get('intro') and not b.get('intro')})
            opslag.stuur_eigen(tijdstip, s, aangevuld)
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
    return aantal, len(gehad) - voor


def run():
    if not opslag.ACTIEF:
        print('Zonder adres en sleutel van de Worker valt er niets te vergelijken.')
        return 0
    nu = datetime.now(timezone.utc)
    per_regio = {r: [s for s in eigen.EIGEN_SITES if s['regio'] == r] for r in REGIOS}
    totaal, vinkjes, fouten = 0, 0, 0
    with ThreadPoolExecutor(max_workers=6) as draden:
        werk = {r: draden.submit(_regio, r, sites, nu) for r, sites in per_regio.items() if sites}
    for regio, w in werk.items():
        if w.exception():
            fouten += 1
            print(f'::warning::{regio}: snelle vergelijking mislukt ({type(w.exception()).__name__}).')
        elif w.result() and w.result()[0]:
            totaal, vinkjes = totaal + w.result()[0], vinkjes + w.result()[1]
            print(f'{regio}: {w.result()[0]} nieuwe eigen artikelen, {w.result()[1]} keer "Hebben we" erbij')
    if totaal:
        opslag.snel_klaar()
    print(f'Samen {totaal} nieuwe eigen artikelen en {vinkjes} vinkjes; {fouten} regio\'s mislukt. '
          f'Database: {opslag.gelezen} rijen gelezen, {opslag.geschreven} geschreven.')
    return 0


if __name__ == '__main__':
    sys.exit(run())
