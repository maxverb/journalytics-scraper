"""Het archief: elke afgeronde dag als CSV, bewaard op GitHub.

De Worker bewaart metingen maar een beperkte tijd (BEWAAR_DAGEN, standaard 30). Om later te
kunnen terugkijken schrijft de scraper elke afgeronde dag weg naar de branch `archief-data` van
een repo op GitHub. Zonder instelling is dat de repo van de scraper zelf, met de toegang die
GitHub elke run vanzelf meegeeft. Is de scraper-repo openbaar, dan hoort het archief in een
eigen, besloten repo (JL_ARCHIEF_REPO en JL_ARCHIEF_TOKEN); naar een openbare repo schrijft de
scraper het archief niet.

  posities/2026/2026-12-09.csv   elke meting: welke kop stond wanneer op welke plek bij welke bron
  eigen/2026/2026-12-09.csv      de artikelen die die dag op de eigen sites verschenen
  netbinnen/2026/2026-12-09.csv  wat de dagbladen die dag als nieuw toonden (het blok Net binnen)
  intros/2026/2026-12-09.csv     de intro en trefwoorden van de eigen artikelen van die dag
  mislukt/2026/2026-12-09.csv    de metingen die niets opleverden, met de reden
  ritme/ritme.json               hoe vaak elke bron opgehaald wordt (ritme.py), elke dag opnieuw
  LEESMIJ.md                     uitleg van de kolommen

Waarom een eigen branch en niet een map op main: zo haalt een scrape-ronde het groeiende
archief niet elke keer mee binnen en blijft de geschiedenis van de code leesbaar. De branch
heeft geen gedeelde geschiedenis met main en wordt de eerste keer vanzelf aangemaakt.

Een dag loopt van middernacht tot middernacht, Nederlandse tijd. Elke ronde kijkt de scraper
welke dagen nog ontbreken en vult ze aan, de oudste eerst. Valt het archief een tijd stil, dan
haalt hij dat dus vanzelf in, zolang de Worker de metingen nog heeft. Een bestand dat er al
staat wordt nooit overschreven. Net binnen en de intro's kwamen er op 25 december 2026 bij; voor
dagen die al in het archief stonden vult de scraper ze apart aan. De mislukte metingen kwamen er op
29 december 2026 bij en gaan op dezelfde manier.

Instellingen (omgevingsvariabelen, gezet in .github/workflows/scrapen.yml):
  JL_ARCHIEF_REPO     de repo, bijvoorbeeld maxverb/journalytics-scraper
  JL_ARCHIEF_TOKEN    de toegang van de run zelf (github.token), of een eigen sleutel als het
                      archief in een andere repo moet komen
  JL_ARCHIEF_BRANCH   de branch (standaard archief-data); leeg = de standaardbranch van de repo
  JL_ARCHIEF_MAX      hoeveel dagen hooguit per ronde (standaard 4)
  JL_ARCHIEF_OPENBAAR 1 = ook naar een openbare repo schrijven (standaard niet)
Zonder repo of sleutel gebeurt er niets. Het archief mag een ronde nooit laten mislukken.
"""
import base64
import csv
import io
import os
import re
from datetime import date, datetime, time as kloktijd, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

import opslag

REPO = os.environ.get('JL_ARCHIEF_REPO', '').strip()
TOKEN = os.environ.get('JL_ARCHIEF_TOKEN', '').strip()
BRANCH = os.environ.get('JL_ARCHIEF_BRANCH', 'archief-data').strip()
API = os.environ.get('JL_ARCHIEF_API', 'https://api.github.com').rstrip('/')
MAX_DAGEN = int(os.environ.get('JL_ARCHIEF_MAX', '4'))
ACTIEF = bool(REPO and TOKEN and re.fullmatch(r'[\w.-]+/[\w.-]+', REPO))

NL = ZoneInfo('Europe/Amsterdam')
# Een ronde krijgt het tijdstip waarop hij begint en duurt hooguit een kwartier. Een dag is dus
# pas af als hij ruim een kwartier voorbij is.
MARGE = timedelta(minutes=25)

POSITIE_KOLOMMEN = (
    'datum', 'tijd', 'tijdstip_utc', 'regio', 'bron', 'bron_id', 'soort', 'plek', 'titel', 'url',
    'premium', 'rubriek', 'uitgever', 'artikel_id', 'gepubliceerd', 'eerste_gezien_utc',
    'bij_ons', 'gelijkenis', 'bij_ons_url',
)
EIGEN_KOLOMMEN = (
    'datum', 'tijd', 'eerste_gezien_utc', 'regio', 'site', 'site_id', 'titel', 'url', 'rubriek',
    'gepubliceerd',
)
NETBINNEN_KOLOMMEN = (
    'datum', 'tijd', 'eerste_gezien_utc', 'regio', 'bron', 'bron_id', 'titel', 'url', 'premium',
    'rubriek', 'gepubliceerd', 'publicatiedag', 'artikel_id', 'in_lijst_utc',
)
INTRO_KOLOMMEN = ('datum', 'regio', 'site_id', 'url', 'intro', 'trefwoorden')
MISLUKT_KOLOMMEN = (
    'datum', 'tijd', 'tijdstip_utc', 'regio', 'bron', 'bron_id', 'soort', 'reden', 'melding', 'duur_seconden',
)

LEESMIJ = """# Journalytics-archief

Dit archief wordt automatisch bijgehouden door de scraper van Journalytics. De database van
Journalytics zelf bewaart metingen maar ongeveer een maand; hier blijft alles staan. Deze branch
bevat alleen gegevens; de code staat op de branch main.

Per dag komen er vijf bestanden bij, in CSV (komma als scheidingsteken, UTF-8). Een dag loopt
van middernacht tot middernacht, Nederlandse tijd.

## posities/JAAR/JJJJ-MM-DD.csv

Eén rij per meting: een kop die op dat moment op die plek stond in de meest-gelezen-lijst van
die bron. Dezelfde kop komt dus terug bij elke meting waarin hij in een lijst stond.

| Kolom | Betekenis |
|---|---|
| datum, tijd | Moment van de meting, Nederlandse tijd |
| tijdstip_utc | Hetzelfde moment in UTC; alle bronnen van één ronde hebben hetzelfde tijdstip |
| regio | west, rijnmond, utrecht of gelderland: op welk bord de bron staat |
| bron, bron_id | Naam en vaste sleutel van de bron |
| soort | eigen, ad, indebuurt, krant, lokaal (lokale omroep) of online |
| plek | Plek in de lijst, 1 is bovenaan |
| titel, url | De kop en het adres van het artikel |
| premium | 1 als het artikel achter een betaalmuur staat, anders 0 |
| rubriek | Rubriek of plaats, als de bron die geeft |
| uitgever | Titels met dezelfde uitgever delen artikelen (bijvoorbeeld alle AD-pagina's) |
| artikel_id | Nummer van het artikel binnen Journalytics; gelijk over bronnen en dagen heen |
| gepubliceerd | Publicatietijd, als de bron die geeft |
| eerste_gezien_utc | Wanneer Journalytics dit artikel voor het eerst in een lijst zag |
| bij_ons | gehad, twijfel of gemist: of de eigen omroep van die regio het verhaal ook had |
| gelijkenis | Hoe sterk het best passende eigen artikel erop lijkt, van 0 tot 1 |
| bij_ons_url | Het best passende eigen artikel, als dat er is |

De kolommen bij_ons, gelijkenis en bij_ons_url zijn een automatische schatting op basis van de
koppen en zijn leeg bij de eigen sites.

## eigen/JAAR/JJJJ-MM-DD.csv

Eén rij per artikel dat die dag voor het eerst op een eigen site is gezien (Omroep West,
Den Haag FM, Rijnmond). Dit zijn alle artikelen, niet alleen de meest gelezen.

| Kolom | Betekenis |
|---|---|
| datum, tijd | Wanneer het artikel voor het eerst gezien is, Nederlandse tijd |
| eerste_gezien_utc | Hetzelfde moment in UTC |
| regio, site, site_id | Bij welke omroep |
| titel, url, rubriek | De kop, het adres en de rubriek |
| gepubliceerd | Publicatietijd, als de site die geeft |

## netbinnen/JAAR/JJJJ-MM-DD.csv

Eén rij per verhaal per regio dat die dag voor het eerst in het blok "Net binnen" van een dagblad
stond: wat de concurrent publiceert, ook als het nooit in een meest-gelezen-lijst komt.

| Kolom | Betekenis |
|---|---|
| datum, tijd | Wanneer Journalytics het verhaal voor het eerst zag, Nederlandse tijd |
| eerste_gezien_utc | Hetzelfde moment in UTC |
| regio, bron, bron_id | Op welke pagina het in die regio het eerst stond |
| titel, url, premium, rubriek | Zoals bij posities |
| gepubliceerd | Tijdstip van de uitgever; die toont dat alleen op de dag zelf |
| publicatiedag | De dag die de uitgever toont |
| artikel_id | Hetzelfde nummer als in posities, als het verhaal in een lijst kwam |
| in_lijst_utc | Wanneer het voor het eerst in een lijst stond, voor zover bekend bij het wegschrijven |

## intros/JAAR/JJJJ-MM-DD.csv

De intro (hooguit 320 tekens) en de trefwoorden van de eigen artikelen van die dag. Hoort bij
eigen/ via de kolom url. Alleen artikelen waarvan een intro of trefwoord bekend is.

## mislukt/JAAR/JJJJ-MM-DD.csv

Eén rij per meting die geen lijst opleverde. Zo is een gat in posities te verklaren: staat een bron
op een tijdstip niet in posities en wel hier, dan is het geprobeerd en mislukt. Staat hij in geen
van beide, dan was hij die ronde niet aan de beurt.

| Kolom | Betekenis |
|---|---|
| datum, tijd, tijdstip_utc | Moment van de meting, zoals bij posities |
| regio, bron, bron_id, soort | Zoals bij posities; leeg (behalve bron_id) als de bron er niet meer is |
| reden | geen lijst (de pagina was in orde, maar toonde geen lijst), wachtpagina (de site liet ons niet binnen) of storing |
| melding | De melding van de scraper |
| duur_seconden | Hoe lang de poging duurde |

Een dag zonder metingen (bijvoorbeeld door een storing) heeft geen bestand in posities. In
netbinnen, intros en mislukt betekent een bestand met alleen de kolomnamen: voor die dag was er
niets bewaard.
"""


class ArchiefFout(Exception):
    pass


def _iso(moment):
    return moment.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _moment(tekst):
    return datetime.strptime(tekst, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)


def grenzen(dag):
    """Begin en einde van een Nederlandse dag, als UTC-momenten."""
    begin = datetime.combine(dag, kloktijd.min, tzinfo=NL)
    einde = datetime.combine(dag + timedelta(days=1), kloktijd.min, tzinfo=NL)
    return begin.astimezone(timezone.utc), einde.astimezone(timezone.utc)


def afgeronde_dagen(oudste_utc, nu_utc):
    """Alle Nederlandse dagen vanaf de eerste meting die helemaal voorbij zijn."""
    dag = oudste_utc.astimezone(NL).date()
    laatste = (nu_utc - MARGE).astimezone(NL).date() - timedelta(days=1)
    dagen = []
    while dag <= laatste:
        dagen.append(dag)
        dag += timedelta(days=1)
    return dagen


def _nl(tekst):
    """(datum, tijd) in Nederlandse tijd van een UTC-tijdstip uit de database."""
    try:
        lokaal = _moment(tekst).astimezone(NL)
        return lokaal.strftime('%Y-%m-%d'), lokaal.strftime('%H:%M')
    except (TypeError, ValueError):
        return '', ''


def _csv(kolommen, rijen):
    uit = io.StringIO(newline='')
    schrijver = csv.writer(uit, lineterminator='\n')
    schrijver.writerow(kolommen)
    for rij in rijen:
        schrijver.writerow(['' if rij.get(k) is None else rij.get(k) for k in kolommen])
    return uit.getvalue()


def posities_csv(rijen):
    """Maakt van de rijen van de Worker het dagbestand met metingen."""
    regels = []
    for r in rijen:
        datum, tijd = _nl(r.get('tijdstip'))
        regels.append({
            'datum': datum, 'tijd': tijd, 'tijdstip_utc': r.get('tijdstip'),
            'regio': r.get('regio'), 'bron': r.get('bron'), 'bron_id': r.get('site_id'),
            'soort': r.get('soort'), 'plek': r.get('positie'), 'titel': r.get('titel'),
            'url': r.get('url'), 'premium': 1 if r.get('premium') else 0,
            'rubriek': r.get('sectie'), 'uitgever': r.get('uitgever'),
            'artikel_id': r.get('artikel_id'), 'gepubliceerd': r.get('publicatie_tijd'),
            'eerste_gezien_utc': r.get('eerste_gezien'), 'bij_ons': r.get('oordeel'),
            'gelijkenis': None if r.get('score') is None else round(float(r['score']), 2),
            'bij_ons_url': r.get('eigen_url'),
        })
    return _csv(POSITIE_KOLOMMEN, regels)


def eigen_csv(rijen):
    regels = []
    for r in rijen:
        datum, tijd = _nl(r.get('eerste_gezien'))
        regels.append({
            'datum': datum, 'tijd': tijd, 'eerste_gezien_utc': r.get('eerste_gezien'),
            'regio': r.get('regio'), 'site': r.get('site') or r.get('site_id'),
            'site_id': r.get('site_id'), 'titel': r.get('titel'), 'url': r.get('url'),
            'rubriek': r.get('sectie'), 'gepubliceerd': r.get('publicatie_tijd'),
        })
    return _csv(EIGEN_KOLOMMEN, regels)


def netbinnen_csv(rijen):
    regels = []
    for r in rijen:
        datum, tijd = _nl(r.get('eerste_gezien'))
        regels.append({
            'datum': datum, 'tijd': tijd, 'eerste_gezien_utc': r.get('eerste_gezien'),
            'regio': r.get('regio'), 'bron': r.get('bron') or r.get('site_id'),
            'bron_id': r.get('site_id'), 'titel': r.get('titel'), 'url': r.get('url'),
            'premium': 1 if r.get('premium') else 0, 'rubriek': r.get('sectie'),
            'gepubliceerd': r.get('publicatie_tijd'), 'publicatiedag': r.get('publicatie_dag'),
            'artikel_id': r.get('artikel_id'), 'in_lijst_utc': r.get('in_lijst'),
        })
    return _csv(NETBINNEN_KOLOMMEN, regels)


def intros_csv(rijen):
    return _csv(INTRO_KOLOMMEN, [{
        'datum': _nl(r.get('eerste_gezien'))[0], 'regio': r.get('regio'), 'site_id': r.get('site_id'),
        'url': r.get('url'), 'intro': r.get('intro'), 'trefwoorden': r.get('trefwoorden'),
    } for r in rijen if r.get('intro') or r.get('trefwoorden')])


def _reden(melding):
    """De eerste woorden van een melding zeggen wat er was (zie _scrape in main.py)."""
    if melding.startswith('Niets gevonden'):
        return 'geen lijst'
    return 'wachtpagina' if melding.startswith('NietBinnen') else 'storing'


def mislukt_csv(rijen):
    regels = []
    for r in rijen:
        datum, tijd = _nl(r.get('ronde'))
        melding = ' '.join((r.get('foutmelding') or '').split())
        regels.append({
            'datum': datum, 'tijd': tijd, 'tijdstip_utc': r.get('ronde'), 'regio': r.get('regio'),
            'bron': r.get('bron'), 'bron_id': r.get('site_id'), 'soort': r.get('soort'),
            'reden': _reden(melding), 'melding': melding[:300], 'duur_seconden': r.get('duur_seconden'),
        })
    return _csv(MISLUKT_KOLOMMEN, regels)


# ─────────────────────────── GitHub ───────────────────────────

def _github(methode, pad, data=None, zoek=None, rauw=False):
    """Eén aanroep van de GitHub-API, binnen de repo. De sleutel gaat alleen in de kop mee en
    wordt nooit geprint."""
    try:
        return requests.request(
            methode, f'{API}/repos/{REPO}' + (f'/{pad}' if pad else ''), json=data, params=zoek,
            timeout=60,
            headers={'Authorization': f'Bearer {TOKEN}', 'Accept': 'application/vnd.github.raw+json' if rauw else 'application/vnd.github+json',
                     'X-GitHub-Api-Version': '2022-11-28'},
        )
    except requests.RequestException as e:
        raise ArchiefFout(f'GitHub is niet bereikbaar ({type(e).__name__})') from None


def _uitleg(r):
    """Leesbare melding bij een geweigerde aanroep."""
    if r.status_code == 401:
        return 'GitHub weigert de toegang (401). Is JL_ARCHIEF_TOKEN gezet in scrapen.yml?'
    if r.status_code in (403, 404):
        return (f'GitHub geeft {r.status_code} op {REPO}: de run mag daar niet schrijven. Staat het '
                'archief in deze repo zelf, dan moet "permissions: contents: write" in '
                '.github/workflows/scrapen.yml staan. Staat het in een eigen repo, dan moet het '
                'geheim JL_ARCHIEF_TOKEN een sleutel zijn die in die repo mag schrijven.')
    try:
        melding = str(r.json().get('message', ''))[:200]
    except ValueError:
        melding = r.text[:200]
    return f'GitHub gaf {r.status_code}: {melding}'


def _moet(r):
    if not r.ok:
        raise ArchiefFout(_uitleg(r))
    return r.json()


def weiger_openbaar():
    """Het archief bevat de lijsten van andere uitgevers en wat de eigen redacties misten. Dat
    hoort niet op een plek die iedereen kan lezen. Is de archiefrepo openbaar, dan wordt er niets
    geschreven, tenzij JL_ARCHIEF_OPENBAAR=1 dat uitdrukkelijk toestaat."""
    if os.environ.get('JL_ARCHIEF_OPENBAAR', '').strip() == '1':
        return
    if _moet(_github('GET', '')).get('private') is not True:
        raise ArchiefFout(
            f'de repo {REPO} is openbaar, dus het archief wordt daar niet neergezet. Zet het in '
            'een besloten repo: de variabele JL_ARCHIEF_REPO en het geheim JL_ARCHIEF_TOKEN, zie '
            'HANDLEIDING.md')


def zorg_voor_branch():
    """Maakt de archiefbranch aan als die er nog niet is: een lege branch met alleen de uitleg,
    zonder gedeelde geschiedenis met de code. Geeft True terug als hij nieuw is."""
    if not BRANCH:
        return False
    r = _github('GET', f'git/ref/heads/{BRANCH}')
    if r.ok:
        return False
    if r.status_code != 404:
        raise ArchiefFout(_uitleg(r))
    boom = _moet(_github('POST', 'git/trees', {'tree': [
        {'path': 'LEESMIJ.md', 'mode': '100644', 'type': 'blob', 'content': LEESMIJ}]}))
    commit = _moet(_github('POST', 'git/commits', {
        'message': 'Begin van het archief', 'tree': boom['sha'], 'parents': []}))
    _moet(_github('POST', 'git/refs', {'ref': f'refs/heads/{BRANCH}', 'sha': commit['sha']}))
    return True


def aanwezig(soort, jaar):
    """De dagen die al in het archief staan, voor één map en één jaar."""
    r = _github('GET', f'contents/{soort}/{jaar}', zoek={'ref': BRANCH} if BRANCH else None)
    if r.status_code == 404:
        return set()        # de map bestaat nog niet
    if not r.ok:
        raise ArchiefFout(_uitleg(r))
    lijst = r.json()
    return {i['name'][:-4] for i in lijst if isinstance(i, dict) and i.get('name', '').endswith('.csv')}


def zet(pad, inhoud, melding):
    """Zet een nieuw bestand in het archief. Bestaat het al, dan blijft het zoals het is.
    Geeft True terug als het bestand nieuw is aangemaakt."""
    data = {'message': melding, 'content': base64.b64encode(inhoud.encode('utf-8')).decode('ascii')}
    if BRANCH:
        data['branch'] = BRANCH
    r = _github('PUT', f'contents/{pad}', data)
    if r.status_code in (200, 201):
        return True
    if r.status_code == 422:        # bestaat al: zonder "sha" overschrijft GitHub niets
        return False
    raise ArchiefFout(_uitleg(r))


def lees(pad):
    """De inhoud van een bestand in het archief, in bytes. None als het er niet is. Met `raw`, want in het
    gewone antwoord laat GitHub een bestand boven 1 MB weg."""
    r = _github('GET', f'contents/{pad}', zoek={'ref': BRANCH} if BRANCH else None, rauw=True)
    if r.status_code == 404:
        return None
    if not r.ok:
        raise ArchiefFout(_uitleg(r))
    return r.content


def vervang(pad, inhoud, melding):
    """Zet een bestand neer en vervangt wat er stond. Alleen voor wat elke dag opnieuw gemaakt wordt."""
    weiger_openbaar()
    data = {'message': melding, 'content': base64.b64encode(inhoud.encode('utf-8')).decode('ascii')}
    if BRANCH:
        data['branch'] = BRANCH
    oud = _github('GET', f'contents/{pad}', zoek={'ref': BRANCH} if BRANCH else None)
    if oud.ok:
        data['sha'] = oud.json()['sha']
    elif oud.status_code != 404:
        raise ArchiefFout(_uitleg(oud))
    _moet(_github('PUT', f'contents/{pad}', data))


def ververs_uitleg():
    """Zet de uitleg van nu in het archief als die veranderd is. Naast ritme/ritme.json het enige
    bestand dat wordt overschreven."""
    r = _github('GET', 'contents/LEESMIJ.md', zoek={'ref': BRANCH} if BRANCH else None)
    data = {'message': 'Uitleg van het archief',
            'content': base64.b64encode(LEESMIJ.encode('utf-8')).decode('ascii')}
    if r.ok:
        oud = r.json()
        if base64.b64decode(oud.get('content') or '').decode('utf-8', 'replace') == LEESMIJ:
            return
        data['sha'] = oud['sha']
    elif r.status_code != 404:
        raise ArchiefFout(_uitleg(r))
    if BRANCH:
        data['branch'] = BRANCH
    _moet(_github('PUT', 'contents/LEESMIJ.md', data))


def plek():
    """Waar het archief staat, voor het verslag en het statusscherm."""
    return f'{REPO}, branch {BRANCH}' if BRANCH else REPO


# ─────────────────────────── de dagelijkse gang ───────────────────────────

def _haal_dag(dag):
    """Alle metingen en eigen artikelen van één Nederlandse dag, uit de Worker."""
    begin, einde = grenzen(dag)
    van, tot = _iso(begin), _iso(einde)
    posities = []
    for ronde in opslag.haal_archief(van=van, tot=tot).get('rondes', []):
        posities += opslag.haal_archief(ronde=ronde).get('rijen', [])
    eigen = opslag.haal_archief(eigen=1, van=van, tot=tot).get('rijen', [])
    return posities, eigen


AANVULLING = ('netbinnen', 'intros', 'mislukt')


def _vul_aan(dagen):
    """Net binnen, de intro's en de mislukte metingen van de dagen die ze nog niet hebben, de oudste
    eerst. Los van de lijsten, zodat ook dagen die al in het archief stonden ze alsnog krijgen. Een dag waarvan
    niets bewaard is krijgt een bestand met alleen de kolomnamen; anders zou de scraper er elke
    ronde opnieuw naar vragen. Geeft het aantal dagen terug waarvoor er iets bij kwam."""
    staat_er = {(soort, jaar): aanwezig(soort, jaar)
                for soort in AANVULLING for jaar in sorted({d.year for d in dagen})}
    aantal = 0
    for dag in dagen:
        naam = dag.isoformat()
        mist = [s for s in AANVULLING if naam not in staat_er[(s, dag.year)]]
        if not mist:
            continue
        if aantal >= MAX_DAGEN:
            break
        van, tot = (_iso(m) for m in grenzen(dag))
        nieuw = False
        if 'netbinnen' in mist:
            rijen = opslag.haal_archief(netbinnen=1, van=van, tot=tot).get('rijen')
            if rijen is None:
                return aantal       # een Worker van voor deze uitbreiding: volgende ronde weer kijken
            nieuw |= zet(f'netbinnen/{dag.year}/{naam}.csv', netbinnen_csv(rijen),
                         f'Net binnen van {naam} ({len(rijen)})')
        if 'intros' in mist:
            rijen = opslag.haal_archief(eigen=1, van=van, tot=tot).get('rijen', [])
            if rijen and 'intro' not in rijen[0]:
                return aantal
            nieuw |= zet(f'intros/{dag.year}/{naam}.csv', intros_csv(rijen), f"Intro's van {naam}")
        if 'mislukt' in mist:
            rijen = opslag.haal_archief(mislukt=1, van=van, tot=tot).get('rijen')
            if rijen is None:
                return aantal
            nieuw |= zet(f'mislukt/{dag.year}/{naam}.csv', mislukt_csv(rijen),
                         f'Mislukte metingen van {naam} ({len(rijen)})')
        aantal += 1 if nieuw else 0
    if aantal:
        ververs_uitleg()
    return aantal


def werk_bij(nu_utc=None):
    """Schrijft de dagen weg die nog ontbreken. Geeft één regel terug voor het verslag.
    Gooit nooit een fout: het archief mag de ronde niet breken."""
    if not ACTIEF:
        return 'niet ingesteld (JL_ARCHIEF_REPO en JL_ARCHIEF_TOKEN ontbreken)'
    if not opslag.ACTIEF:
        return 'overgeslagen, dit is een droogloop'
    nu_utc = nu_utc or datetime.now(timezone.utc)
    geschreven, laatste = [], None
    try:
        oudste = opslag.haal_archief().get('oudste')
        if not oudste:
            return 'nog geen metingen om te bewaren'
        dagen = afgeronde_dagen(_moment(oudste), nu_utc)
        if not dagen:
            return 'nog geen afgeronde dag'
        weiger_openbaar()
        zorg_voor_branch()
        staat_er = {}
        for jaar in sorted({d.year for d in dagen}):
            staat_er[jaar] = aanwezig('posities', jaar)
        ontbreekt = [d for d in dagen if d.isoformat() not in staat_er[d.year]]
        laatste = max((d for d in dagen if d.isoformat() in staat_er[d.year]), default=None)

        for dag in ontbreekt:
            if len(geschreven) >= MAX_DAGEN:
                break
            posities, eigen = _haal_dag(dag)
            if not posities:
                continue        # een dag zonder metingen krijgt geen bestand
            naam = dag.isoformat()
            if not geschreven and not BRANCH:
                zet('LEESMIJ.md', LEESMIJ, 'Uitleg van het archief')
            # Eerst de eigen artikelen: het bestand met metingen is het teken dat de dag af is
            if eigen:
                zet(f'eigen/{dag.year}/{naam}.csv', eigen_csv(eigen),
                    f'Eigen artikelen van {naam} ({len(eigen)})')
            zet(f'posities/{dag.year}/{naam}.csv', posities_csv(posities),
                f'Metingen van {naam} ({len(posities)} rijen)')
            geschreven.append(naam)
            laatste = max(laatste, dag) if laatste else dag
        extra = _vul_aan(dagen)

        opslag.meld_archief(laatste.isoformat() if laatste else None, plek())
    except (ArchiefFout, opslag.OpslagFout, requests.RequestException, ValueError, KeyError) as e:
        fout = str(e)[:400]
        try:
            opslag.meld_archief(laatste.isoformat() if laatste else None, plek(), fout=fout)
        except Exception:       # het melden zelf mag ook niets breken
            pass
        return f'mislukt: {fout}'

    erbij = f'; aanvulling van {extra} dag(en) erbij' if extra else ''
    achter = len(ontbreekt) - len(geschreven)
    if geschreven:
        staart = f', nog {achter} dagen na te lopen' if achter > 0 and len(geschreven) >= MAX_DAGEN else ''
        return f'{len(geschreven)} dag(en) weggeschreven naar {plek()} ({", ".join(geschreven)}){staart}{erbij}'
    return f'bijgewerkt tot en met {laatste.isoformat()}{erbij}' if laatste else 'nog niets weg te schrijven'
