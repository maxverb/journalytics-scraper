"""Stuurt de scrape-resultaten naar de Cloudflare Worker, die ze in de database zet.

Zonder JL_WORKER_URL en JL_INGEST_TOKEN draait de scraper als droogloop: hij haalt alles op
en print het, maar slaat niets op. Handig om lokaal een scraper te testen.
"""
import os
import threading
import time

import requests

WORKER_URL = os.environ.get('JL_WORKER_URL', '').rstrip('/')
INGEST_TOKEN = os.environ.get('JL_INGEST_TOKEN', '')
ACTIEF = bool(WORKER_URL and INGEST_TOKEN)

_VELDEN = ('positie', 'titel', 'url', 'uitgever', 'publisher_id',
           'premium', 'publicatie_tijd', 'sectie')
_NET_BINNEN = ('titel', 'url', 'uitgever', 'publisher_id', 'premium', 'sectie',
               'publicatie_tijd', 'publicatie_dag')


class OpslagFout(Exception):
    pass


# Hoeveel rijen de Worker in deze ronde las en schreef. De Worker meldt het per antwoord in de
# koppen X-Gelezen en X-Geschreven; aan het eind van de ronde gaan de totalen mee met
# /ingest/klaar. Zo staat op het statusscherm hoeveel er gebruikt is van wat Cloudflare gratis
# per dag toelaat (5 miljoen gelezen en 100.000 geschreven rijen).
gelezen = 0
geschreven = 0
_telslot = threading.Lock()      # er sturen er een paar tegelijk (main.py, _Opslaan)


def _tel(antwoord):
    global gelezen, geschreven
    for kop in ('X-Gelezen', 'X-Geschreven'):
        try:
            n = int(antwoord.headers.get(kop) or 0)
        except ValueError:
            n = 0
        with _telslot:
            if kop == 'X-Gelezen':
                gelezen += n
            else:
                geschreven += n


def _post(pad, data, pogingen=3, methode='POST', wachttijd=30):
    laatste = None
    for poging in range(1, pogingen + 1):
        try:
            r = requests.request(
                methode,
                f'{WORKER_URL}{pad}',
                json=data if methode == 'POST' else None,
                headers={'Authorization': f'Bearer {INGEST_TOKEN}'},
                timeout=wachttijd,
            )
            if r.status_code == 401:
                raise OpslagFout(
                    'De Worker weigert het wachtwoord (401). Draai de workflow '
                    '"Worker uitrollen" één keer opnieuw en probeer het daarna nog eens.'
                )
            if r.status_code < 500:
                if not r.ok:
                    raise OpslagFout(f'Worker gaf {r.status_code}: {r.text[:300]}')
                _tel(r)
                return r.json()
            laatste = f'Worker gaf {r.status_code}: {r.text[:300]}'
        except requests.RequestException as e:
            laatste = str(e)
        time.sleep(2 * poging)
    raise OpslagFout(f'Opslaan mislukt na {pogingen} pogingen: {laatste}')


def stuur_bron(ronde, bron, artikelen, succes, foutmelding, duur, net_binnen=None):
    """Slaat de lijst van één bron op, of legt vast dat het ophalen mislukte."""
    if not ACTIEF:
        return {'opgeslagen': len(artikelen), 'droogloop': True}
    return _post('/ingest', {
        'ronde': ronde,
        'site': {k: bron[k] for k in
                 ('site_id', 'naam', 'regio', 'soort', 'ritme', 'volgorde', 'scrape_url')},
        'succes': bool(succes),
        'foutmelding': (foutmelding or '')[:1000] or None,
        'duur_seconden': round(duur, 1),
        'artikelen': [{k: a.get(k) for k in _VELDEN} for a in artikelen],
        # wat de uitgever op dezelfde pagina als nieuw toont (netbinnen.py)
        'net_binnen': [{k: v.get(k) for k in _NET_BINNEN} for v in (net_binnen or [])],
    })


def rond_af(ronde, samenvatting):
    """Meldt dat de ronde klaar is. De Worker leegt dan zijn cache."""
    if not ACTIEF:
        return {'droogloop': True}
    global gelezen, geschreven
    uit = _post('/ingest/klaar', {'ronde': ronde, **samenvatting,
                                  'rijen_gelezen': gelezen, 'rijen_geschreven': geschreven})
    gelezen = geschreven = 0
    return uit


def stuur_eigen(ronde, site, artikelen, alleen_tekst=False, nummers=False):
    """Slaat op welke artikelen er op een eigen site staan, met hun intro en trefwoorden als die
    bekend zijn. Het antwoord noemt in 'zonder_intro' de artikelen waarvan de Worker nog geen
    intro heeft. Met alleen_tekst=True gaat het om intro's die van de artikelpagina zijn gelezen:
    dan wordt alleen dat bijgewerkt. Met nummers=True staat in 'nummers' welk id elk artikel heeft."""
    if not ACTIEF or not artikelen:
        return {'opgeslagen': len(artikelen), 'droogloop': not ACTIEF}
    pakket = {
        'ronde': ronde, 'site_id': site['site_id'], 'regio': site['regio'],
        'artikelen': artikelen[:400],
    }
    if alleen_tekst:
        pakket['alleen_tekst'] = True
    if nummers:
        pakket['nummers'] = True
    return _post('/ingest/eigen', pakket)


def meld_groot(regios):
    """In deze regio's speelt groot nieuws. De Worker start dan om half een extra ronde voor alleen die."""
    if ACTIEF:
        _post('/ingest/groot', {'regios': regios}, pogingen=2)


def haal_koppelstof(regio):
    """De koppen van concurrenten en van onszelf, om te bepalen wat wij missen."""
    if not ACTIEF:
        return {'concurrent': [], 'eigen': []}
    return _post(f'/ingest/koppelstof?regio={regio}', None, methode='GET')


def stuur_koppelingen(regio, koppelingen):
    if not ACTIEF:
        return {'opgeslagen': len(koppelingen), 'droogloop': True}
    return _post('/ingest/koppelingen', {'regio': regio, 'koppelingen': koppelingen})


def stuur_modeloordelen(regio, oordelen):
    """Bewaart wat het taalmodel van verhalen van concurrenten vond (taalmodel.py)."""
    if not ACTIEF:
        return {'opgeslagen': len(oordelen), 'droogloop': True}
    return _post('/ingest/taalmodel', {'regio': regio, 'oordelen': oordelen})


def stuur_modelwerk(deel, werk, tel=False):
    """Bewaart de verhalen die machine `deel` aan het taalmodel voorlegt. Met tel=True telt de Worker
    de rijen mee die tot nu toe gelezen zijn (voor het statusscherm)."""
    if not ACTIEF:
        return {'droogloop': True}
    return _post('/ingest/taalmodel/werk', {'deel': deel, 'werk': werk, 'rijen_gelezen': gelezen if tel else 0})


def haal_modelwerk(deel):
    if not ACTIEF:
        return []
    return _post(f'/ingest/taalmodel/werk?deel={deel}', None, methode='GET')['werk']


def haal_onderwerpstof():
    """De nieuwste verhalen die nog geen onderwerp kregen (onderwerp.py)."""
    if not ACTIEF:
        return []
    return _post('/ingest/onderwerpstof', None, methode='GET')['verhalen']


def stuur_onderwerplabels(labels):
    if not ACTIEF:
        return {'opgeslagen': len(labels), 'droogloop': True}
    return _post('/ingest/onderwerplabels', {'labels': labels})


def haal_collega():
    """De eigen lijsten van alle omroepen van het afgelopen etmaal, en wat er al van bekend is (universeel.py)."""
    if not ACTIEF:
        return {'lijst': [], 'verhalen': []}
    return _post('/ingest/collega', None, methode='GET')


def stuur_collega(verhalen):
    if not ACTIEF:
        return {'opgeslagen': len(verhalen), 'droogloop': True}
    return _post('/ingest/collega', {'verhalen': verhalen})


def haal_voorbeelden():
    """Paren die een redacteur beoordeelde, en de uitkomst van de vorige meting (taalmodel.py, `leer`)."""
    if not ACTIEF:
        return {'paren': [], 'leren': None}
    return _post('/ingest/voorbeelden', None, methode='GET')


def stuur_leren(uitkomst):
    if not ACTIEF:
        return {'droogloop': True}
    return _post('/ingest/leren', uitkomst)


def model_klaar(beoordeeld=0, fout=None):
    """Meldt dat de stap met het taalmodel klaar is, hoeveel verhalen er lukten en welke fout er
    was. De Worker leegt zijn cache."""
    if not ACTIEF:
        return {}
    return _post('/ingest/taalmodel/klaar', {'rijen_gelezen': gelezen, 'rijen_geschreven': geschreven,
                                            'beoordeeld': beoordeeld, 'fout': fout})


def bewaar_snelstof(regio, stof):
    """Wat snel.py tot de volgende ronde nodig heeft, ingepakt als één tekst."""
    if ACTIEF:
        _post('/ingest/snelstof', {'regio': regio, 'stof': stof})


def haal_snel(regio):
    """{'op', 'stof'}: wat er het laatst bewaard is, en 'stand': wat snel.py er sindsdien bij vond."""
    return _post(f'/ingest/snel?regio={regio}', None, methode='GET', pogingen=2)


def stuur_snel(regio, stand):
    return _post('/ingest/snel', {'regio': regio, 'stand': stand})


def stuur_snelwerk(vragen):
    """Zet vragen klaar voor het taalmodel tussen twee rondes. Geeft of er een machine moet starten."""
    return _post('/ingest/snel/werk', {'erbij': vragen})['starten']


def neem_snelwerk(tot):
    """Haalt de wachtende vragen op. `tot`: tot wanneer deze machine blijft kijken, of None als hij stopt."""
    return _post('/ingest/snel/werk', {'tot': tot})['werk']


def stuur_snelmodel(regio, gehad):
    return _post('/ingest/snel/model', {'regio': regio, 'gehad': gehad})


def snel_klaar(**uitkomst):
    """Telt mee wat deze run in de database las en schreef. Voor het alarm: `mis` is {regio: reden} van
    de vergelijking, `model_klaar` zegt of het taalmodel zijn werk afmaakte."""
    _post('/ingest/snel/klaar', {'rijen_gelezen': gelezen, 'rijen_geschreven': geschreven, **uitkomst})


def haal_archief(**vraag):
    """Rijen voor het archief. Zonder parameters: vanaf wanneer er metingen zijn."""
    if not ACTIEF:
        return {}
    zoek = '&'.join(f'{k}={requests.utils.quote(str(v), safe="")}' for k, v in vraag.items())
    return _post('/ingest/archief' + (f'?{zoek}' if zoek else ''), None, methode='GET')


def meld_archief(laatste_dag, repo, fout=None):
    """Laat de Worker weten tot welke dag het archief is bijgewerkt (voor het statusscherm)."""
    if not ACTIEF:
        return {'droogloop': True}
    return _post('/ingest/archief', {'laatste_dag': laatste_dag, 'repo': repo, 'fout': fout})


def meld_uit(bronnen, onbekend=()):
    """Vertelt de Worker welke bronnen uit staan (JL_UIT), ook als dat er geen zijn. De Worker
    haalt ze van het bord en zet ze op het statusscherm; een bron die niet meer in de lijst staat
    komt bij zijn eerstvolgende meting vanzelf terug."""
    if not ACTIEF:
        return {'droogloop': True}
    return _post('/ingest/uit', {
        'bronnen': [{k: b[k] for k in ('site_id', 'naam', 'regio', 'soort', 'concern', 'concern_naam')}
                    for b in bronnen],
        'onbekend': [str(w)[:80] for w in onbekend][:20],
    })


rem = 0        # de stand van de rem (klok.js), bekend na haal_rooster; 3 = geen rondes meer vandaag


def haal_rooster():
    """Per bron wanneer hij voor het laatst geprobeerd is, om te kiezen wat aan de beurt is.
    Geeft None terug als de Worker het niet kan zeggen; de scraper valt dan terug op de klok."""
    global rem
    if not ACTIEF:
        return None
    try:
        antwoord = _post('/ingest/rooster', None, pogingen=2, methode='GET')
        rem = antwoord.get('rem') or 0
        return antwoord.get('laatste')
    except OpslagFout:
        return None


def haal_kansstof(regio):
    """Wat er nu bij de concurrenten van een regio in de lijsten staat, voor de kansenlijst."""
    if not ACTIEF:
        return {'bronnen': [], 'rijen': []}
    return _post(f'/ingest/kansstof?regio={regio}', None, methode='GET')


def stuur_kansen(regio, kansen, verhalen, onderwerpen=None, bronnen=None):
    """De kansenlijst van een regio, en (als ze zijn uitgerekend) alle onderwerpen die nu in de
    lijsten staan. `verhalen` is het aantal onderwerpen, `onderwerpen` de lijst zelf. `bronnen`
    is per bron van de regio het geschatte bereik en de uitgever: daarmee weegt de site bij "Sinds
    je vorige dienst" ook wat al uit de lijsten verdween."""
    if not ACTIEF:
        return {'droogloop': True}
    pakket = {'regio': regio, 'kansen': kansen, 'verhalen': verhalen}
    if onderwerpen is not None:
        pakket['onderwerpen'] = onderwerpen
        pakket['bronnen'] = bronnen or {}
    return _post('/ingest/kansen', pakket)


def haal_experiment(regio):
    """Het verloop van de onderwerpen tot en met de vorige ronde (experiment.py)."""
    if not ACTIEF:
        return {}
    return _post(f'/ingest/experiment?regio={regio}', None, methode='GET')


def stuur_experiment(regio, stand, buren):
    if not ACTIEF:
        return {'droogloop': True}
    return _post('/ingest/experiment', {'regio': regio, **stand, 'buren': buren})
