"""Journalytics-scraper: de meest-gelezen-lijsten van de concurrenten van Omroep West, Rijnmond,
RTV Utrecht, Omroep Gelderland, Omroep Flevoland en RTV Oost.

Draait elk uur op GitHub Actions, 's nachts alleen de snelle bronnen. Er zijn drie niveaus (zie bronnen.py): de eigen sites en
de grootste concurrenten gaan elke ronde mee, de andere AD-pagina's, indebuurt en de lokale
omroepen minstens drie keer per dag, de huis-aan-huisbladen en online titels minstens één keer
per dag. Een ronde vult zijn tijd met wat het langst wacht, dus een gemiste ronde wordt vanzelf
ingehaald en als de bronnen sneller gaan komen ze vaker langs.

Instellingen (omgevingsvariabelen):
  JL_WORKER_URL, JL_INGEST_TOKEN   waar de resultaten heen gaan; zonder deze twee: droogloop
  JL_ALLES=1                       alle bronnen in één ronde (voor een testrun)
  JL_ALLEEN=ad_delft,wos_nl        alleen deze bronnen (dan geen "wat wij missen")
  JL_REGIO=west,rijnmond           extra ronde bij groot nieuws: alleen deze regio's
  JL_MAX_SECONDEN=600              stop met nieuwe bronnen na zoveel seconden (harde grens)
  JL_DOEL_SECONDEN=400             na zoveel seconden gaan alleen de snelle bronnen nog mee; de rest
                                   wacht op de volgende ronde. Houdt een gewone ronde onder de vier
                                   minuten die GitHub voor een besloten repo in rekening brengt:
                                   opstarten kost ongeveer 15 seconden en het werk na de bronnen
                                   20 tot 35. 0 = geen doel.
  JL_TEGELIJK=3                    zoveel uitgevers tegelijk ophalen (tegelijk.py); 1 = een voor een
  JL_AANLEIDING=schedule           gezet door de workflow: een run uit GitHubs eigen schema is de
                                   reserve en slaat over zolang de laatste ronde korter geleden is
                                   dan JL_RESERVE_MINUTEN
  JL_RESERVE_MINUTEN=135           Cloudflare start een ronde hooguit 130 minuten na de vorige; pas
                                   daarna mag de reserve inspringen
  JL_ZONDER_MISSEN=1               sla "wat wij missen" over (eigen artikelen en koppelen)
  JL_UIT=dpg,ad_delft              bronnen die uit staan: een concern, de naam van een concern of
                                   een site_id, gescheiden door komma's (zie uitgezet in bronnen.py)
  JL_TAALMODEL=west,rijnmond       alleen in deze regio's kijkt het taalmodel mee bij "wat wij missen";
                                   leeg = overal, 'uit' = nergens (zie taalmodel.py)
  JL_ARCHIEF_REPO, JL_ARCHIEF_TOKEN  waar het archief heen gaat (zie dagarchief.py); zonder: geen archief
"""
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import collega
import eigen
import experiment
import kansen
import klok
import koppelen
import licht
import netbinnen
import opslag
import ritme
import dagarchief
import snel
import taalmodel
import tegelijk
from bronnen import (ALTIJD_HERKANSEN, BRONNEN, MIN_WACHT_BRON, REGIOS, VAAKST, concern_naam, drang, groep_voor, kies_bronnen,
                     plekken, uitgezet)
from browser import BrowserSessie, haal_pagina_op, is_wachtpagina, laatste_pagina, vergeet_toestemming
from sites.lijst import GeenLijst

MAX_SECONDEN = int(os.environ.get('JL_MAX_SECONDEN', '600'))
# Zoveel bronnen van dezelfde uitgever achter elkaar mislukt: dan hapert de uitgever zelf en laat deze
# ronde de rest met rust. Op 30 december 2026 stuurde DPG twee uur lang elke pagina naar het
# toestemmingsscherm. Dat kostte 21 seconden per bron, en GitHub brak twee rondes na een kwartier af.
HAPERT_NA = 6
DOEL_SECONDEN = int(os.environ.get('JL_DOEL_SECONDEN', '400'))
RESERVE_MINUTEN = int(os.environ.get('JL_RESERVE_MINUTEN', '135'))
OPSLAAN_TEGELIJK = 2         # zoveel lijsten gaan er tegelijk naar de Worker

_telslot = threading.Lock()


def _aan(naam):
    return os.environ.get(naam, '').strip().lower() in ('1', 'true', 'ja', 'yes')


DEBUG_MAP = os.environ.get('JL_DEBUG_MAP', 'debug')


def _pagina_van(bron):
    """De pagina die het laatst voor deze bron is opgehaald, met de browser of zonder."""
    return next((p for p in (laatste_pagina(), licht.laatste_pagina())
                 if p and p.get('url') == bron['scrape_url']), None)


def _bewaar_pagina(bron, fout):
    """Zet de pagina van een mislukte bron in debug/, zonder scripts en stijlen.
    GitHub Actions bewaart die map een paar dagen bij de run."""
    pagina = _pagina_van(bron)
    if not pagina:
        return
    try:
        html = re.sub(r'(?is)<(script|style|svg|noscript)\b.*?</\1>', '', pagina['html'])
        os.makedirs(DEBUG_MAP, exist_ok=True)
        kop = (f"<!-- bron: {bron['site_id']}\n     gevraagd: {pagina['url']}\n     uitgekomen op: "
               f"{pagina['eind_url']}\n     titel: {pagina['titel']}\n     melding: {fout.splitlines()[0][:300]} -->\n")
        with open(os.path.join(DEBUG_MAP, f"{bron['site_id']}.html"), 'w', encoding='utf-8') as f:
            f.write(kop + html[:600_000])
        print(f"  Pagina bewaard voor onderzoek: uitgekomen op {pagina['eind_url']} ('{pagina['titel'][:80]}')")
    except Exception as e:
        print(f'  Pagina bewaren lukte niet: {e}')


def _scrape(bron):
    """Haalt één bron op. Geeft (artikelen, foutmelding, duur, definitief) terug.
    Definitief betekent: de pagina was in orde maar heeft geen lijst, opnieuw proberen heeft geen zin."""
    start = time.monotonic()
    definitief = False
    try:
        artikelen = bron['scrape']() or []
        fout = None if artikelen else 'Niets gevonden'
        if not artikelen:
            # Stond er een wachtpagina of een controle voor de echte pagina, dan heeft de site zijn
            # lijst wel maar kregen wij hem niet te zien. Dat is een mislukte poging. "Niets
            # gevonden" zou op de site worden uitgelegd als "deze site toont zelf geen lijst".
            titel = ' '.join(((_pagina_van(bron) or {}).get('titel') or '').split())[:80]
            if is_wachtpagina(titel):
                fout = f'NietBinnen: de site zette een wachtpagina voor de lijst (de site toonde: {titel})'
    except GeenLijst as e:
        # De Worker en de site herkennen "Niets gevonden" als "geen lijst", niet als storing.
        # Een wachtpagina of een andere mislukte poging mag daarom nooit zo beginnen.
        artikelen, fout, definitief = [], f'Niets gevonden: {e}', True
    except Exception as e:
        artikelen, fout = [], f'{type(e).__name__}: {e}'
    if fout and not definitief:
        _bewaar_pagina(bron, fout)
    return artikelen, fout, time.monotonic() - start, definitief


def bij_wachtpagina(fout):
    """Mislukte deze bron omdat de site een wachtpagina voor de lijst hield?"""
    return bool(fout) and fout.startswith('NietBinnen') and is_wachtpagina(fout)


def _voorpagina(url):
    """Voor de eigen artikelen: eerst zonder browser, anders met."""
    try:
        return licht.haal(url)
    except licht.LichtFout:
        return haal_pagina_op(url)


def _bewaar(ronde, bron, artikelen, fout, duur, net_binnen):
    """Stuurt het resultaat naar de Worker. Geeft een foutmelding terug als dat mislukt.
    Een bron die op twee borden staat (de WOS) wordt onder elk van zijn plekken opgeslagen."""
    try:
        for plek in plekken(bron):
            opslag.stuur_bron(ronde, plek, artikelen, succes=not fout, foutmelding=fout, duur=duur,
                              net_binnen=net_binnen)
        return None
    except opslag.OpslagFout as e:
        return str(e)


def _eigen_artikelen(ronde, regio):
    """Verzamelt de artikelen van de eigen sites van een regio en stuurt ze naar de Worker.
    Moet binnen de browsersessie draaien. Geeft per site het aantal terug."""
    aantallen = {}
    for site in [s for s in eigen.EIGEN_SITES if s['regio'] == regio]:
        try:
            artikelen = eigen.verzamel(site, haal_pagina=_voorpagina)
            antwoord = opslag.stuur_eigen(ronde, site, artikelen)
            aantallen[site['naam']] = len(artikelen)
        except Exception as e:      # mag de ronde nooit breken
            print(f"  ✗ Eigen artikelen van {site['naam']} mislukt: {type(e).__name__}: {e}")
            aantallen[site['naam']] = None
            continue
        _vul_intros_aan(ronde, site, antwoord)
    return aantallen


def _vul_intros_aan(ronde, site, antwoord):
    """Haalt voor eigen artikelen zonder intro de artikelpagina op (hooguit een handvol per site
    per ronde) en stuurt wat daar staat naar de Worker. De Worker zegt welke artikelen dat zijn;
    een oudere Worker zegt niets en dan gebeurt hier niets."""
    zonder = (antwoord or {}).get('zonder_intro') or []
    if not zonder:
        return
    try:
        gelezen = eigen.vul_aan(site, zonder)
        if gelezen:
            opslag.stuur_eigen(ronde, site, gelezen, alleen_tekst=True)
        met = sum(1 for a in gelezen if a.get('intro'))
        print(f"  {site['naam']}: {len(zonder)} zonder intro, {len(gelezen)} artikelpagina's gelezen, "
              f"{met} met intro")
    except Exception as e:          # mag de ronde nooit breken
        print(f"  Intro's van {site['naam']} aanvullen lukte niet: {type(e).__name__}: {e}")


# De recente verhalen van concurrenten per regio, onthouden uit het koppelen: de kansenlijst
# gebruikt ze om te bepalen welke woorden bijzonder zijn.
_recent = {}
# En de eigen artikelen per regio: daarin zoekt collega.py of een andere omroep een verhaal al heeft
_eigen_van = {}


def _koppel(regios=REGIOS):
    """Zoekt bij elk recent verhaal van een concurrent het best passende eigen artikel.
    Alleen wat veranderd is gaat terug naar de Worker. Geeft per regio een telling terug."""
    tellingen = {}
    for regio in regios:
        try:
            stof = opslag.haal_koppelstof(regio)
            _recent[regio] = stof.get('concurrent', [])
            _eigen_van[regio] = stof.get('eigen', [])
            uitkomst = koppelen.koppel(stof.get('concurrent', []), stof.get('eigen', []))
            # Wat het taalmodel na een eerdere ronde al beoordeelde blijft gelden. Het model zelf
            # draait pas na de ronde, in een eigen workflow (taalmodel.py).
            uitkomst = taalmodel.voeg_samen(regio, stof.get('concurrent', []), uitkomst)
            gewijzigd = taalmodel.gewijzigd(stof.get('concurrent', []), uitkomst)
            groepen, uitkomsten = koppelen.groepen(stof), [uitkomst]
            for neven, hoofdsite in groepen[1:]:
                uitkomsten.append(taalmodel.voeg_samen(regio, neven, koppelen.koppel(neven, hoofdsite)))
                gewijzigd += taalmodel.gewijzigd(neven, uitkomsten[-1])
            opslag.stuur_koppelingen(regio, gewijzigd)
            snel.bewaar(regio, groepen, uitkomsten)
            telling = {o: sum(1 for k in uitkomst if k['oordeel'] == o)
                       for o in ('gemist', 'twijfel', 'gehad')}
            telling['eigen'] = len(stof.get('eigen', []))
            # Hoe vaak gaf de intro van ons artikel de doorslag, en hoeveel van onze artikelen
            # hebben er een? Alleen aantallen: zo is in het verslag te volgen wat de intro doet.
            telling['met_intro'] = sum(1 for e in stof.get('eigen', []) if e.get('intro'))
            for o in ('gehad', 'twijfel'):
                telling[f'intro_{o}'] = sum(1 for k in uitkomst if k['oordeel'] == o and k.get('via') == 'intro')
            tellingen[regio] = telling
            print(f"  {regio}: {telling['gemist']} niet bij ons, {telling['twijfel']} twijfel, "
                  f"{telling['gehad']} hebben wij ook ({telling['eigen']} eigen artikelen, "
                  f"{len(gewijzigd)} koppelingen bijgewerkt)")
            print(f"    {telling['met_intro']} van de {telling['eigen']} eigen artikelen met intro; via de intro: "
                  f"{telling['intro_gehad']} hebben wij ook, {telling['intro_twijfel']} twijfel")
        except Exception as e:      # mag de ronde nooit breken
            print(f'  ✗ Koppelen voor {regio} mislukt: {type(e).__name__}: {e}')
            tellingen[regio] = None
    return tellingen


def _collega(regio, uit):
    """Welke collega-omroep heeft het verhaal al dat wij missen (collega.py)? Mislukt dit, dan gaat de
    kansenlijst gewoon door zonder."""
    try:
        return collega.voeg_toe(regio, uit, _recent.get(regio, []), _eigen_van)
    except Exception as e:
        print(f'  ✗ Collega-omroepen voor {regio} mislukt: {type(e).__name__}: {e}')
        return 0


def _kansen(regios=REGIOS):
    """Rekent per regio de kansenlijst uit (kansen.py) en stuurt hem naar de Worker."""
    bereik = {p['site_id']: p['bereik'] for b in BRONNEN for p in plekken(b)}
    uitgever_van = {p['site_id']: b['concern'] for b in BRONNEN for p in plekken(b)}
    bronnen_van = {}
    for b in BRONNEN:
        for p in plekken(b):
            bronnen_van.setdefault(p['regio'], {})[p['site_id']] = {
                'bereik': p['bereik'], 'uitgever': b['concern']}
    onderwerpen_van = {}
    for regio in regios:
        try:
            uit = kansen.bereken_alles(opslag.haal_kansstof(regio), bereik,
                                       gewichten_uit=_recent.get(regio), uitgever_van=uitgever_van)
            lijst, onderwerpen = uit['kansen'], uit['onderwerpen']
            bij_collega = _collega(regio, uit)
            opslag.stuur_kansen(regio, lijst, onderwerpen, uit['alle'], bronnen_van.get(regio))
            onderwerpen_van[regio] = uit['alle']
            # Alleen aantallen: het logboek van een ronde is in een openbare repo voor iedereen te
            # lezen, en welk verhaal een redactie mist hoort daar niet in.
            print(f"  {regio}: {onderwerpen} onderwerpen in de lijsten, {len(lijst)} kansen, "
                  f"{bij_collega} ook bij een collega-omroep")
        except Exception as e:      # mag de ronde nooit breken
            print(f'  ✗ Kansenlijst voor {regio} mislukt: {type(e).__name__}: {e}')
    return onderwerpen_van


def _groot_nieuws(onderwerpen_van, nu):
    """Meldt de Worker in welke regio's nu iets groots speelt (kansen.is_groot)."""
    try:
        regios = [r for r, alle in onderwerpen_van.items() if any(kansen.is_groot(o, nu) for o in alle)]
        if regios:
            opslag.meld_groot(regios)
            print(f"  Groot nieuws in {', '.join(regios)}: om half volgt een extra ronde, als er ruimte voor is")
    except Exception as e:          # mag de ronde nooit breken
        print(f'  ✗ Groot nieuws melden mislukt: {type(e).__name__}: {e}')


def _extra_bronnen(regios):
    """De bronnen van een extra ronde: wat in die regio's vaak of om de ronde meegaat. Niet de kranten van
    Mediahuis en wat maar één keer per dag mag: hun wachttijd geldt altijd."""
    return [b for b in BRONNEN if b['ritme'] != '24u' and b['site_id'] not in MIN_WACHT_BRON
            and any(p['regio'] in regios for p in plekken(b))]


def _experiment(ronde, onderwerpen_van):
    """Het verloop per onderwerp, de blijvers en wat er bij de buren speelt (experiment.py)."""
    try:
        standen = {}
        for regio, alle in onderwerpen_van.items():
            # Lukt het lezen van de vorige stand niet, dan deze ronde overslaan: anders was het verloop weg
            try:
                standen[regio] = experiment.werk_bij(opslag.haal_experiment(regio), alle, ronde)
            except Exception as e:
                print(f'  ✗ Verloop voor {regio} mislukt: {type(e).__name__}: {e}')
        buren = experiment.buren(standen)
        for regio, stand in standen.items():
            try:
                opslag.stuur_experiment(regio, stand, buren[regio])
            except Exception as e:
                print(f'  ✗ Experiment voor {regio} bewaren mislukt: {type(e).__name__}: {e}')
        print(f"  {sum(len(s['verhalen']) for s in standen.values())} onderwerpen gevolgd, "
              f"{sum(map(len, buren.values()))} keer iets bij de buren")
    except Exception as e:          # mag de ronde nooit breken
        print(f'  ✗ Experiment mislukt: {type(e).__name__}: {e}')


def _samenvatting_markdown(ronde, resultaten, overgeslagen, totaal_duur, opslagfouten, missen=None,
                           archief=None):
    gelukt = [r for r in resultaten if not r['fout']]
    geen_lijst = [r for r in resultaten if r['fout'] and r.get('definitief')]
    mislukt = [r for r in resultaten if r['fout'] and not r.get('definitief')]
    regels = [
        f'## Journalytics-ronde {ronde}',
        '',
        f'**{len(gelukt)} van {len(resultaten)} bronnen gelukt** in {totaal_duur:.0f} seconden, '
        f'{sum(r["aantal"] for r in gelukt)} artikelen.',
        '',
    ]
    if not opslag.ACTIEF:
        regels += ['Droogloop: er is niets opgeslagen.', '']
    if opslagfouten:
        regels += [f'**Opslaan mislukt bij {len(opslagfouten)} bronnen.** Eerste melding: '
                   f'{opslagfouten[0]}', '']
    if overgeslagen:
        regels += [f'Aan de beurt, maar doorgeschoven naar de volgende ronde omdat de tijd op was: '
                   f'{", ".join(overgeslagen)}', '']
    if missen:
        eigen_tekst = ', '.join(f'{naam} {"mislukt" if n is None else n}'
                                for naam, n in missen['eigen'].items())
        regels += [f'Eigen artikelen gevonden: {eigen_tekst}.', '']
        for regio, t in missen['koppelingen'].items():
            regels.append(f'Wat wij missen, {regio}: koppelen mislukt.' if t is None else
                          f'Wat wij missen, {regio}: {t["gemist"]} niet bij ons, {t["twijfel"]} twijfel, '
                          f'{t["gehad"]} hebben wij ook. Via de intro van ons artikel: '
                          f'{t.get("intro_gehad", 0)} hebben wij ook, {t.get("intro_twijfel", 0)} twijfel '
                          f'({t.get("met_intro", 0)} van de {t["eigen"]} eigen artikelen hebben een intro).')
        regels.append('')
    if archief:
        regels += [f'Archief: {archief}', '']
    if geen_lijst:
        regels += [f'Geen lijst op de pagina (geen storing): {", ".join(r["naam"] for r in geen_lijst)}', '']
    if mislukt:
        regels += ['| Mislukt | Seconden | Melding |', '|---|---|---|']
        for r in mislukt:
            melding = r['fout'].splitlines()[0][:160].replace('|', '/')
            regels.append(f'| {r["naam"]} | {r["duur"]:.1f} | {melding} |')
        regels.append('')
    regels += ['| Bron | Artikelen | Seconden |', '|---|---|---|']
    for r in gelukt:
        regels.append(f'| {r["naam"]} | {r["aantal"]} | {r["duur"]:.1f} |')
    return '\n'.join(regels) + '\n'


def _schrijf_samenvatting(tekst):
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write(tekst)


def _minuten_sinds_laatste(rooster, nu):
    """Hoe lang de laatste poging van welke bron dan ook geleden is, in minuten."""
    laatste = None
    for tekst in (rooster or {}).values():
        try:
            t = datetime.strptime(tekst, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        laatste = t if laatste is None or t > laatste else laatste
    return float('inf') if laatste is None else (nu - laatste).total_seconds() / 60


class _Opslaan:
    """Stuurt de lijsten naar de Worker terwijl het ophalen doorgaat. Een lijst wegschrijven kost
    ongeveer 0,6 seconde; tot 26 december 2026 stond het ophalen daarop te wachten."""

    def __init__(self, ronde, start):
        self.fouten = []
        self._ronde = ronde
        self._start = start
        self._rij = ThreadPoolExecutor(max_workers=OPSLAAN_TEGELIJK, thread_name_prefix='opslaan')
        self._werk = []

    def zet_klaar(self, bron, artikelen, fout, duur):
        # Net binnen hoort bij deze poging, dus nu pakken en niet pas bij het versturen
        net_binnen = netbinnen.neem(bron['site_id'])
        self._werk.append(self._rij.submit(self._stuur, bron, artikelen, fout, duur, net_binnen))

    def _stuur(self, bron, artikelen, fout, duur, net_binnen):
        # Is de Worker onbereikbaar, dan duurt elke bron lang. Voorbij de harde grens houdt het
        # dan op, zodat de ronde zich nog kan afmelden voordat GitHub hem afbreekt.
        if self.fouten and time.monotonic() - self._start > MAX_SECONDEN:
            opslagfout = f"{bron['naam']} niet meer verstuurd: opslaan lukte eerder in deze ronde ook niet"
        else:
            opslagfout = _bewaar(self._ronde, bron, artikelen, fout, duur, net_binnen)
        if opslagfout:
            self.fouten.append(opslagfout)
            print(f"  ✗ {bron['naam']}: {opslagfout}")

    def wacht(self):
        """Tot alles verstuurd is. Een onverwachte fout telt als opslagfout."""
        self._rij.shutdown(wait=True)
        for werk in self._werk:
            if werk.exception():
                self.fouten.append(f'{type(werk.exception()).__name__}: {werk.exception()}')


class _Ophalen:
    """Het ophalen van een ronde: een paar draden halen elk hun eigen uitgevers op (tegelijk.py).
    Na draai() staat de uitkomst in resultaten, overgeslagen, kon_wachten, opslagfouten en
    eigen_aantallen."""

    def __init__(self, ronde, start, doel, te_doen, aan_de_beurt, met_eigen, eigen_regios=None):
        self.ronde = ronde
        self.start = start
        self.doel = doel
        self.aan_de_beurt = aan_de_beurt
        self.resultaten, self.overgeslagen, self.kon_wachten = [], [], 0
        self.eigen_aantallen = {}
        self._mis_op_rij = {}       # uitgever → hoeveel bronnen er nu achter elkaar mislukten
        self._volgorde = {b['site_id']: i for i, b in enumerate(te_doen)}
        self._aantal = max(1, min(tegelijk.AANTAL, len({tegelijk.baan(b) for b in te_doen})))
        regios = list(dict.fromkeys(s['regio'] for s in eigen.EIGEN_SITES
                                    if eigen_regios is None or s['regio'] in eigen_regios)) if met_eigen else []
        self._verdeler = tegelijk.Verdeler(te_doen, regios, een_draad=self._aantal == 1)
        self._opslaan = _Opslaan(ronde, start)

    def draai(self):
        if self._aantal > 1:
            print(f'{self._aantal} uitgevers tegelijk, per uitgever één verzoek tegelijk')
        with ThreadPoolExecutor(max_workers=self._aantal, thread_name_prefix='ophalen') as draden:
            werk = [draden.submit(self._draad, nummer) for nummer in range(self._aantal)]
        self._opslaan.wacht()
        for w in werk:
            w.result()              # een fout in de draad zelf breekt de ronde, zoals altijd
        self.resultaten.sort(key=lambda r: self._volgorde[r['bron']['site_id']])
        self.eigen_aantallen = {s['naam']: self.eigen_aantallen[s['naam']] for s in eigen.EIGEN_SITES
                                if s['naam'] in self.eigen_aantallen}

    @property
    def opslagfouten(self):
        return self._opslaan.fouten

    def _draad(self, nummer):
        mislukt = []
        with BrowserSessie(lui=True):
            try:
                while (bron := self._verdeler.volgende(nummer)) is not None:
                    if self._hapert(bron):
                        with _telslot:
                            self.overgeslagen.append(bron['naam'])
                        continue
                    if self._te_laat(bron):
                        continue
                    r = self._eerste_poging(bron)
                    self._onthoud(r)
                    if r['fout']:
                        mislukt.append(r)
                # Tweede kans voor bronnen die mislukten, zolang er tijd over is
                for r in mislukt:
                    self._tweede_poging(r)
            finally:
                self._verdeler.bronnen_klaar(nummer)
            while (regio := self._verdeler.volgende_regio(nummer)) is not None:
                with tegelijk.blok():
                    print(f'\n→ Eigen artikelen voor "wat wij missen", {regio}')
                    self.eigen_aantallen.update(_eigen_artikelen(self.ronde, regio))

    # Eén draad heeft een uitgever de hele ronde (tegelijk.py), dus hier is geen slot nodig
    def _hapert(self, bron):
        return self._mis_op_rij.get(bron['concern'], 0) >= HAPERT_NA

    def _onthoud(self, r):
        """Telt mislukte bronnen achter elkaar. "Geen lijst op de pagina" is geen storing, en
        de wachtpagina van Mediahuis heeft een eigen regel."""
        concern = r['bron']['concern']
        mis = bool(r['fout']) and not r['definitief'] and not bij_wachtpagina(r['fout'])
        self._mis_op_rij[concern] = self._mis_op_rij.get(concern, 0) + 1 if mis else 0
        if mis and self._mis_op_rij[concern] == HAPERT_NA:
            print(f'\n⚠ {concern_naam(concern)} hapert: {HAPERT_NA} bronnen achter elkaar mislukt, '
                  'de rest wacht op de volgende ronde')

    def _te_laat(self, bron):
        """Na het doel gaan alleen de snelle bronnen nog mee. De rest wacht op de volgende ronde en
        staat dan verder vooraan. Was zo'n bron echt aan de beurt, dan telt hij als overgeslagen;
        anders kon hij nog wachten."""
        verstreken = time.monotonic() - self.start
        if not (verstreken > MAX_SECONDEN or (self.doel and verstreken > self.doel and bron['ritme'] != '2u')):
            return False
        with _telslot:
            if bron['site_id'] in self.aan_de_beurt:
                self.overgeslagen.append(bron['naam'])
            else:
                self.kon_wachten += 1
        return True

    def _eerste_poging(self, bron):
        with tegelijk.blok():
            print(f"\n→ {bron['naam']}")
            artikelen, fout, duur, definitief = _scrape(bron)
            r = {'bron': bron, 'naam': bron['naam'], 'artikelen': artikelen,
                 'aantal': len(artikelen), 'fout': fout, 'duur': duur, 'definitief': definitief}
            self.resultaten.append(r)
            print(f"  – Geen lijst op de pagina ({duur:.1f}s)" if definitief
                  else f"  ✗ {fout.splitlines()[0]} ({duur:.1f}s)" if fout
                  else f"  ✓ {len(artikelen)} artikelen ({duur:.1f}s)")
        if not fout:
            self._opslaan.zet_klaar(bron, artikelen, None, duur)
        return r

    def _tweede_poging(self, r):
        bron = r['bron']
        verstreken = time.monotonic() - self.start
        # Voorbij de harde grens krijgt niets een tweede kans: anders breekt GitHub de ronde af
        if verstreken > MAX_SECONDEN or self._hapert(bron):
            self._opslaan.zet_klaar(bron, [], r['fout'], r['duur'])
            return
        binnen_de_tijd = verstreken <= (self.doel + 10 if self.doel else MAX_SECONDEN)
        # Bij een wachtpagina alleen de kranten van Mediahuis, net als tot 26 december 2026: één gewone
        # tweede aanvraag aan het eind van de ronde. Andere sites pas weer in een volgende ronde.
        altijd = bron['site_id'] in ALTIJD_HERKANSEN
        if not r['definitief'] and (altijd or not bij_wachtpagina(r['fout'])) and (
                binnen_de_tijd or bron['ritme'] == '2u' or altijd):
            with tegelijk.blok():
                print(f"\n↻ {bron['naam']} (tweede poging)")
                vergeet_toestemming(bron['scrape_url'])
                artikelen, fout, duur, definitief = _scrape(bron)
                r.update(artikelen=artikelen, aantal=len(artikelen), fout=fout,
                         duur=r['duur'] + duur, definitief=definitief)
                print(f"  ✗ {fout.splitlines()[0]}" if fout
                      else f"  ✓ {len(artikelen)} artikelen")
        self._opslaan.zet_klaar(bron, r['artikelen'], r['fout'], r['duur'])


def run():
    start = time.monotonic()
    nu = datetime.now(timezone.utc)
    ritmestand = ritme.pas_toe()
    ronde = nu.strftime('%Y-%m-%dT%H:%M:%SZ')

    alleen = [s.strip() for s in os.environ.get('JL_ALLEEN', '').split(',') if s.strip()]
    alles = _aan('JL_ALLES')
    # Een extra ronde tussen twee gewone in, voor een of een paar regio's (bewaakRondes in de Worker)
    extra_regios = [r for r in os.environ.get('JL_REGIO', '').replace(' ', '').split(',') if r in REGIOS]
    if os.environ.get('JL_REGIO', '').strip() and not extra_regios:
        print('JL_REGIO noemt geen bekende regio; er is niets te doen.')
        return 1
    doel = 0 if (alles or alleen) else DOEL_SECONDEN
    uit, uit_onbekend = uitgezet(os.environ.get('JL_UIT'))
    uit_ids = {b['site_id'] for b in uit}
    # 's Nachts alleen de snelle bronnen, zonder onze eigen artikelen, koppelen en kansen: dat rekenwerk
    # leest elke ronde bijna 100.000 rijen en om 06:00 is het vroeg genoeg. Met de hand alle of losse
    # bronnen ophalen kan ook 's nachts gewoon.
    nacht = klok.in_nachtpauze(nu) and not (alles or alleen or extra_regios)
    if alleen:
        te_doen = [b for b in BRONNEN if b['site_id'] in alleen and b['site_id'] not in uit_ids]
        keuze = 'met de hand gekozen'
    elif extra_regios:
        te_doen = [b for b in _extra_bronnen(extra_regios) if b['site_id'] not in uit_ids]
        rooster = None
        keuze = f"extra, groot nieuws in {', '.join(extra_regios)}"
    else:
        # Een run uit GitHubs eigen schema is de reserve. 's Nachts (klok.py) springt die niet in: een
        # gemiste lichte ronde is niet erg.
        if os.environ.get('JL_AANLEIDING') == 'schedule' and nacht:
            print('Nachtpauze: tussen de ronde van middernacht en 06:00 springt de reserve niet in. '
                  'Deze geplande run slaat over.')
            _schrijf_samenvatting('## Overgeslagen\n\nNachtpauze: tussen de ronde van middernacht en '
                                  '06:00 springt de reserve niet in.\n')
            return 0
        rooster = None if alles else opslag.haal_rooster()
        # De rondes worden gestart door de bewaker in de Worker, 118 tot 128 minuten na de vorige.
        # GitHubs eigen schema blijft als reserve staan en doet alleen iets als Cloudflare een
        # ronde gemist heeft. Tot 11 december 2026 sprong de reserve al na een uur in; dat gaf een
        # extra ronde terwijl Cloudflare gewoon werkte.
        if os.environ.get('JL_AANLEIDING') == 'schedule' and opslag.rem >= 3:
            print('De gratis ruimte van de database is bijna op: vandaag geen rondes meer. '
                  'Deze geplande run slaat over.')
            _schrijf_samenvatting('## Overgeslagen\n\nDe gratis ruimte van de database is bijna op.\n')
            return 0
        geleden = _minuten_sinds_laatste(rooster, nu)
        if os.environ.get('JL_AANLEIDING') == 'schedule' and geleden < RESERVE_MINUTEN:
            print(f'De laatste ronde is {geleden:.0f} minuten geleden; Cloudflare is nog niet te laat. '
                  'Deze geplande run slaat over.')
            _schrijf_samenvatting(f'## Overgeslagen\n\nDe laatste ronde is {geleden:.0f} minuten geleden. '
                                  f'De reserve van GitHub springt pas in na {RESERVE_MINUTEN} minuten, '
                                  'als Cloudflare een ronde gemist heeft.\n')
            return 0
        te_doen = kies_bronnen(nu, alles=alles, laatste=rooster, uit=uit)
        keuze = ('alle bronnen' if alles else 'wat het langst wacht' if rooster is not None
                 else f'vaste indeling op de klok, blok {groep_voor(nu) + 1} van de dag')
        if nacht:
            te_doen = [b for b in te_doen if b['ritme'] == '2u']
            keuze = 'nacht, alleen de snelle bronnen'

    # Welke bronnen echt aan de beurt zijn (hun acht of vierentwintig uur zijn om). De rest van de
    # rij gaat alleen mee als er tijd over is; komt zo'n bron niet aan bod, dan is er niets aan de
    # hand en telt hij niet als overgeslagen.
    if alleen or alles or rooster is None:
        aan_de_beurt = {b['site_id'] for b in te_doen}
    else:
        aan_de_beurt = {b['site_id'] for b in te_doen
                        if b['ritme'] == '2u' or drang(b, nu, rooster) >= 1}

    print('=' * 60)
    print(f'Journalytics, ronde {ronde} ({keuze})')
    per_ritme = ', '.join(f"{sum(1 for b in te_doen if b['ritme'] == r)} op {r}" for r in ('2u', '8u', '24u'))
    extra = len(te_doen) - len(aan_de_beurt)
    print(f'{len(te_doen)} van {len(BRONNEN) - len(uit)} bronnen in de rij ({per_ritme})'
          + (f', waarvan {extra} alleen als er tijd over is' if extra else '')
          + ('' if opslag.ACTIEF else ', DROOGLOOP: er wordt niets opgeslagen'))
    if uit:
        per_concern = {}
        for b in uit:
            per_concern[b['concern']] = per_concern.get(b['concern'], 0) + 1
        print('Uitgezet met JL_UIT: ' + ', '.join(f'{concern_naam(c)} ({n})' for c, n in per_concern.items()))
    if uit_onbekend:
        print(f"JL_UIT bevat iets dat geen uitgever of bron is: {', '.join(uit_onbekend)}")
    print('=' * 60)

    # De Worker hoort elke ronde welke bronnen uit staan, ook als dat er geen zijn: zo verdwijnen
    # ze van het bord en komen ze terug zodra JL_UIT weer leeg is.
    uit_fout = None
    try:
        opslag.meld_uit([dict(p, concern=b['concern'], concern_naam=concern_naam(b['concern']))
                         for b in uit for p in plekken(b)], uit_onbekend)
    except opslag.OpslagFout as e:
        # Een Worker van vóór 22 december 2026 kent dit pad nog niet (404). Staat er niets uit,
        # dan is er ook niets misgegaan.
        if uit or '404' not in str(e):
            uit_fout = str(e)
            print(f'✗ Doorgeven welke bronnen uit staan mislukt: {e}')

    licht.begin_ronde()
    met_missen = not _aan('JL_ZONDER_MISSEN') and not alleen and not nacht
    ophalen = _Ophalen(ronde, start, doel, te_doen, aan_de_beurt, met_eigen=met_missen,
                       eigen_regios=extra_regios or None)
    with tegelijk.logboek():
        ophalen.draai()
    resultaten, overgeslagen, kon_wachten = ophalen.resultaten, ophalen.overgeslagen, ophalen.kon_wachten
    opslagfouten = ([uit_fout] if uit_fout else []) + ophalen.opslagfouten
    print(f'\nOphalen klaar na {time.monotonic() - start:.0f}s')

    missen = {'eigen': ophalen.eigen_aantallen} if met_missen else None
    if missen is not None:
        print('\n→ Koppelen: wat hebben wij ook, wat niet')
        # Op de oneven uren alleen voor de omroepen van de pilot: het rekenwerk voor alle dertien leest
        # ruim 100.000 rijen, en de database geeft er per dag 5 miljoen gratis. De lijsten zelf en onze
        # eigen artikelen zijn wel van deze ronde. De reserve van GitHub doet altijd alles.
        alleen_pilot = klok.oneven_uur(nu) and not alles and os.environ.get('JL_AANLEIDING') != 'schedule'
        regios = extra_regios or ([r for r in REGIOS if r in VAAKST] if alleen_pilot else REGIOS)
        for regio in set(REGIOS) - set(regios):     # voor "ook bij" een collega-omroep, één rij per regio
            _eigen_van[regio] = (snel.uit_ronde(regio) or [([], [])])[0][1]
        missen['koppelingen'] = _koppel(regios)
        print('\n→ Kansenlijst: wat staat er nu het zwaarst in de lijsten')
        onderwerpen_van = _kansen(regios)
        _groot_nieuws(onderwerpen_van, nu)
        if not alleen_pilot and not extra_regios:       # "bij de buren" heeft alle regio's nodig
            print('\n→ Experimenteel: verloop, blijvers en de buren')
            _experiment(ronde, onderwerpen_van)
    eigen.vergeet_paginas()

    archief = None
    if not alleen and not extra_regios:
        print('\n→ Archief: afgeronde dagen wegschrijven')
        archief = dagarchief.werk_bij(nu)
        print(f'  {archief}')
        # Alleen als er nog ruim tijd is: dit haalt elf dagen uit het archief, ongeveer een halve minuut
        if time.monotonic() - start < DOEL_SECONDEN and (regel := ritme.werk_bij(ritmestand, nu)):
            print(f'  Ritme per bron: {regel}')

    totaal_duur = time.monotonic() - start
    gelukt = [r for r in resultaten if not r['fout']]
    geen_lijst = [r for r in resultaten if r['fout'] and r['definitief']]
    mislukt = [r for r in resultaten if r['fout'] and not r['definitief']]

    rijen = {}
    try:
        rijen = opslag.rond_af(ronde, {
            'bronnen_gelukt': len(gelukt),
            'bronnen_mislukt': len(mislukt) + len(geen_lijst),
            'bronnen_overgeslagen': len(overgeslagen),
            'artikelen': sum(r['aantal'] for r in gelukt),
            'duur_seconden': round(totaal_duur, 1),
            # Voor het alarm (alarm.js): of deze ronde onze eigen artikelen las, en of snel.py uit staat
            'eigen': met_missen and not extra_regios,
            'snel_uit': os.environ.get('JL_SNEL', '').strip() == 'uit',
        })
    except opslag.OpslagFout as e:
        opslagfouten.append(str(e))
        print(f'✗ Afronden mislukt: {e}')

    verslag = _samenvatting_markdown(ronde, resultaten, overgeslagen, totaal_duur, opslagfouten, missen,
                                     archief)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write(verslag)

    print(f"\nKlaar: {len(gelukt)} gelukt, {len(geen_lijst)} zonder lijst, {len(mislukt)} mislukt, "
          f"{len(overgeslagen)} overgeslagen, {totaal_duur:.0f}s"
          + (f" ({kon_wachten} bronnen die nog konden wachten zijn niet aan bod gekomen)" if kon_wachten else ''))
    if rijen.get('rijen_gelezen') is not None:
        # Cloudflare geeft gratis 5 miljoen gelezen en 100.000 geschreven rijen per dag; het
        # statusscherm telt ze op
        print(f"In de database deze ronde: {rijen['rijen_gelezen']} rijen gelezen, "
              f"{rijen.get('rijen_geschreven')} geschreven")

    # De run telt als mislukt (GitHub mailt je dan) als opslaan niet lukte
    # of als meer dan de helft van de bronnen niets opleverde.
    if opslagfouten:
        return 1
    if resultaten and len(mislukt) > len(resultaten) / 2:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(run())
