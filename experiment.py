"""Grondstof voor het onderdeel Experimenteel op de site: het verloop van elk onderwerp, welke
verhalen blijven hangen, en wat er bij de buren speelt.

Draait aan het eind van elke ronde, na de kansenlijst (kansen.py), met de onderwerpen die daar al
gebundeld zijn. De Worker bewaart de uitkomst per regio in één rij (`experiment_<regio>` in de tabel
meta) en geeft hem via /api/experiment. Zo kost dit per regio per ronde één gelezen en één
geschreven rij, en hoeft niemand de tabel met alle plekken door te lezen.

1. Verloop. Per onderwerp de punten bij elke ronde: hoe hoog en in hoeveel lijsten het stond
   (de punten per lijst uit kansen.py kaal opgeteld, zonder tijdfactor en zonder per uitgever samen
   te nemen). Twee onderwerpen van opeenvolgende rondes
   zijn hetzelfde als ze een artikel delen. Zo loopt de lijn door als een titel een vervolg brengt
   en het eerste artikel uit de lijst zakt. Er komt alleen een punt bij als er iets veranderde.

2. Blijvers. Een onderwerp dat na BLIJVER_UREN nog in een lijst staat die zelf ververst. Lijsten
   van weekbladen en indebuurt veranderen soms een week niet; daarin is oud zijn geen prestatie.
   Winkels, horeca, uittips en landelijk nieuws tellen niet mee (zie kansen.py).

3. Bij de buren. Dezelfde bundeling als kansen.py, maar dan over de onderwerpen van alle regio's
   van de afgelopen BUREN_UREN uur. Wat in ten minste BUREN_REGIOS andere regio's speelt, elk met een
   eigen artikel, komt op de lijst: "Gratis ov voor kinderen in Schiedam" en "in Zoetermeer". Staat
   één en hetzelfde artikel in twee regio's (een krant op de grens, of de dagbladen van DPG die elkaars
   verhaal met dezelfde kop plaatsen), dan telt dat niet als twee. Ongelukken en ander 112-nieuws
   vallen af: twee aanrijdingen in twee provincies zijn geen onderwerp dat je lokaal kunt maken.

Er staat bewust niets in over wat een omroep zelf heeft: elke omroep mag dit van elke regio zien.
"""
import re
from datetime import datetime, timedelta, timezone

import kansen

BEWAAR_UREN = 96            # zo ver gaat een lijn terug
WEG_UREN = 48               # zo lang blijft een onderwerp staan nadat het uit alle lijsten verdween
WEG_MAX = 80                # en hooguit zoveel daarvan, de grootste
IDS_MAX = 30
BLIJVER_UREN = 48           # hoger kan niet: DPG toont een verhaal hooguit drie dagen
BUREN_UREN = 48
BUREN_REGIOS = 2
BUREN_MAX = 25

_INCIDENT = re.compile(
    r'aanrijding|ongeluk|ongeval|botsing|gewond|overleden na|overleden bij|dodelijk|brand\b|steekincident|'
    r'steekpartij|schietpartij|schietincident|\bgeraakt\b|belandt in|te water', re.IGNORECASE)

_VORM = '%Y-%m-%dT%H:%M:%SZ'


def _eerder(ronde, uren):
    moment = datetime.strptime(ronde, _VORM).replace(tzinfo=timezone.utc)
    return (moment - timedelta(hours=uren)).strftime(_VORM)


def piek(verhaal):
    return max((p[1] for p in verhaal['reeks']), default=0)


def werk_bij(oud, alle, ronde):
    """Voegt de onderwerpen van deze ronde toe aan het verloop van een regio.

    oud     wat de vorige ronde teruggaf (of None)
    alle    kansen.bereken_alles(...)['alle']
    Geeft {'rondes': [...], 'verhalen': [...]} terug. In `reeks` van een verhaal staat per
    verandering [ronde, punten, aantal lijsten, hoogste plek], met de ronde als nummer in `rondes`.
    Punten 0: uit alle lijsten.
    """
    oud = oud or {}
    rondes = list(oud.get('rondes') or [])
    verhalen = [{**v, 'reeks': [list(p) for p in v['reeks']]} for v in oud.get('verhalen') or []]
    if rondes and rondes[-1] >= ronde:      # deze ronde is al verwerkt
        return {'rondes': rondes, 'verhalen': verhalen}
    rondes.append(ronde)
    nu = len(rondes) - 1

    blijft_sinds = _eerder(ronde, BLIJVER_UREN)
    van = {i: n for n, v in enumerate(verhalen) for i in v['ids']}
    bezet = set()
    for o in alle:
        # Met welk bekend verhaal deelt dit onderwerp de meeste artikelen?
        treffers = {}
        for i in o['ids']:
            if i in van and van[i] not in bezet:
                treffers[van[i]] = treffers.get(van[i], 0) + 1
        if treffers:
            n = max(treffers, key=lambda k: (treffers[k], -k))
            v = verhalen[n]
        else:
            n = len(verhalen)
            v = {'ids': [], 'sinds': o['sinds'], 'reeks': []}
            verhalen.append(v)
        bezet.add(n)
        v['ids'] = list(dict.fromkeys(o['ids'] + v['ids']))[:IDS_MAX]
        v['sinds'] = min(filter(None, (v['sinds'], o['sinds'])), default=None)
        for veld in ('titel', 'url', 'bron', 'premium', 'licht', 'landelijk'):
            v[veld] = o.get(veld)
        v['blijver'] = bool(o.get('levend') and not o.get('licht') and not o.get('landelijk')
                            and v['sinds'] and v['sinds'] <= blijft_sinds)
        stand = [o['som'], o['titels'], min((l['plek'] for l in o['lijsten']), default=0)]
        if not v['reeks'] or v['reeks'][-1][1:] != stand:
            v['reeks'].append([nu, *stand])
    for n, v in enumerate(verhalen):
        if n not in bezet and v['reeks'][-1][1] != 0:
            v['reeks'].append([nu, 0, 0, 0])
            v['blijver'] = False

    # Opruimen: wat te lang weg is, en metingen van voor de bewaartijd
    weg_grens = _eerder(ronde, WEG_UREN)
    in_lijst = [v for v in verhalen if v['reeks'][-1][1] != 0]
    weg = [v for v in verhalen if v['reeks'][-1][1] == 0 and rondes[v['reeks'][-1][0]] >= weg_grens]
    weg.sort(key=lambda v: -piek(v))
    verhalen = in_lijst + weg[:WEG_MAX]
    grens = _eerder(ronde, BEWAAR_UREN)
    eraf = sum(1 for r in rondes if r < grens)
    if eraf:
        for v in verhalen:
            voor = [p for p in v['reeks'] if p[0] < eraf]
            na = [[p[0] - eraf, *p[1:]] for p in v['reeks'] if p[0] >= eraf]
            # De stand op de grens blijft staan, anders begint de lijn te laat
            if voor and (not na or na[0][0] > 0):
                na.insert(0, [0, *voor[-1][1:]])
            v['reeks'] = na
        rondes = rondes[eraf:]
    return {'rondes': rondes, 'verhalen': verhalen}


def _kale_kop(titel):
    return re.sub(r'[^a-z0-9]+', '', titel.lower())


def _eigen_versies(per_regio):
    """In hoeveel regio's staat een eigen artikel? Een regio met alleen een artikel (hetzelfde nummer
    of dezelfde kop) dat bij een andere al meetelt, telt niet nog eens."""
    gezien, aantal = set(), 0
    for kenmerken in sorted(per_regio.values(), key=len):
        if not kenmerken & gezien:
            aantal += 1
        gezien |= kenmerken
    return aantal


def buren(per_regio):
    """Per regio wat er in de andere regio's speelt. per_regio: regio → uitkomst van werk_bij."""
    artikelen, herkomst = [], {}
    for regio, stand in per_regio.items():
        if not stand['rondes']:
            continue
        grens = _eerder(stand['rondes'][-1], BUREN_UREN)
        for v in stand['verhalen']:
            laatst = v['reeks'][-1]
            if v.get('landelijk') or (laatst[1] == 0 and stand['rondes'][laatst[0]] < grens):
                continue
            nummer = len(artikelen) + 1
            artikelen.append({'id': nummer, 'titel': v['titel'], 'url': v['url'], 'eerste_gezien': v['sinds']})
            herkomst[nummer] = (regio, v)

    uit = {regio: [] for regio in per_regio}
    for groep in kansen.bundel(artikelen):
        delen = {}
        for nummer in groep:
            regio, v = herkomst[nummer]
            delen.setdefault(regio, []).append(v)
        if len(delen) < BUREN_REGIOS:
            continue
        beste = {r: max(vs, key=piek) for r, vs in delen.items()}
        ids = {r: {i for v in vs for i in v['ids']} for r, vs in delen.items()}
        kenmerken = {r: ids[r] | {_kale_kop(v['titel']) for v in vs} for r, vs in delen.items()}
        for regio in per_regio:
            elders = [r for r in delen if r != regio]
            if _eigen_versies({r: kenmerken[r] for r in elders}) < BUREN_REGIOS:
                continue
            if all(_INCIDENT.search(beste[r]['titel']) for r in elders):
                continue
            elders.sort(key=lambda r: -piek(beste[r]))
            punten = sum(piek(beste[r]) for r in elders)
            licht = any(beste[r].get('licht') for r in elders)
            uit[regio].append({
                'punten': round(punten, 1),
                'licht': licht,
                'elders': [{'regio': r, 'id': beste[r]['ids'][0],
                            **{k: beste[r][k] for k in ('titel', 'url', 'bron', 'premium', 'sinds')}}
                           for r in elders],
                'hier': ({'ids': sorted(ids[regio])[:IDS_MAX],
                          **{k: beste[regio][k] for k in ('titel', 'url', 'bron', 'premium', 'sinds')}}
                         if regio in delen else None),
            })
    for lijst in uit.values():
        lijst.sort(key=lambda b: (b['licht'], -len(b['elders']), -b['punten'], b['elders'][0]['titel']))
        del lijst[BUREN_MAX:]
    return uit
