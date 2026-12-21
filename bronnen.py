"""Alle bronnen die Journalytics volgt: de directe concurrenten van Omroep West en Rijnmond.

Een bron is één pagina met een meest-gelezen-lijst. Elke bron heeft:
  site_id    unieke sleutel, wordt ook in de database gebruikt
  naam       leesbare naam
  regio      'west' of 'rijnmond'
  soort      'eigen', 'ad', 'indebuurt', 'krant', 'lokaal' (lokale omroep) of 'online'
  ritme      '2u' (elke ronde), '8u' (minstens drie keer per dag) of '24u' (minstens één keer per dag);
             zie SNEL hieronder
  volgorde   plek op het bord: eigen sites eerst, daarna op geschat bereik (zie BEREIK hieronder)
  scrape_url de pagina die wordt opgehaald
  scrape     functie die de lijst ophaalt
  ook        (zelden) extra plekken: dezelfde lijst staat ook op het bord van de andere regio.
             De bron wordt één keer opgehaald en onder een tweede site_id nog eens opgeslagen.

Een bron toevoegen of weghalen doe je alleen in dit bestand. De lokale sites komen uit het
lijstonderzoek van 9 december 2026. Niet opgenomen, met reden:
  Midvliet    de lijst telt over maanden en zegt niets over nu
  District8   de balk "Nu trending" lijkt gewoon het laatste nieuws te zijn
"""
from datetime import datetime, timezone

from sites import ad_gemeente, indebuurt_stad, leidschdagblad_nl, platforms, regiogroei_omroep
from sites.lijst import maak_scraper

# ─────────────────────────── bereik: de volgorde op het bord ───────────────────────────
#
# De standaardvolgorde is een schatting van het bereik per bron: het aantal inwoners van het
# gebied waar de titel over schrijft, maal een gewicht voor het soort titel. Het is een
# voorstel, geen meting. Pas de gewichten of de inwonertallen gerust aan; de volgorde volgt.

# Inwoners per gemeente, afgerond op duizendtallen
INWONERS = {
    'den-haag': 565, 'zoetermeer': 128, 'leiden': 127, 'westland': 115,
    'alphen-aan-den-rijn': 115, 'delft': 109, 'leidschendam-voorburg': 78, 'gouda': 76,
    'katwijk': 67, 'lansingerland': 65, 'pijnacker-nootdorp': 58, 'rijswijk': 58,
    'zuidplas': 46, 'noordwijk': 45, 'teylingen': 39, 'bodegraven-reeuwijk': 36,
    'waddinxveen': 32, 'nieuwkoop': 30, 'kaag-en-braassem': 29, 'leiderdorp': 28,
    'wassenaar': 27, 'oegstgeest': 26, 'voorschoten': 26, 'hillegom': 23, 'lisse': 23,
    'midden-delfland': 20,
    'rotterdam': 670, 'dordrecht': 122, 'hoeksche-waard': 90, 'nissewaard': 87,
    'schiedam': 81, 'vlaardingen': 76, 'voorne-aan-zee': 75, 'capelle-aan-den-ijssel': 68,
    'krimpenerwaard': 58, 'goeree-overflakkee': 52, 'barendrecht': 49, 'ridderkerk': 47,
    'zwijndrecht': 45, 'molenlanden': 45, 'gorinchem': 38, 'maassluis': 36,
    'papendrecht': 32, 'hendrik-ido-ambacht': 32, 'krimpen-aan-den-ijssel': 30,
    'sliedrecht': 26, 'albrandswaard': 26, 'alblasserdam': 20, 'hardinxveld-giessendam': 19,
}

# Hoe zwaar een soort titel telt ten opzichte van de AD-gemeentepagina
GEWICHT = {
    'ad': 1.0,            # AD-gemeentepagina
    'dagblad': 0.8,       # betaalde regionale krant (Leidsch Dagblad)
    'indebuurt': 0.6,
    'omroep': 0.35,       # lokale omroep
    'huisaanhuis': 0.2,   # site van een huis-aan-huisblad
    'online': 0.1,        # alleen-online titels (Digitaal Dagblad, Lokaal24)
    'weekkrant': 0.08,    # betaalde weekkrant
}


def _bereik(gewicht, *gebied):
    """Geschat bereik: inwoners van het gebied (gemeentenamen of losse duizendtallen) maal gewicht."""
    inwoners = sum(INWONERS[g] if isinstance(g, str) else g for g in gebied)
    return round(inwoners * GEWICHT[gewicht], 1)


def _bron(site_id, naam, regio, soort, scrape_url, scrape, bereik):
    bron = {
        'site_id': site_id, 'naam': naam, 'regio': regio, 'soort': soort,
        'scrape_url': scrape_url, 'scrape': scrape, 'bereik': bereik,
    }
    bron['ritme'] = _ritme(bron)
    return bron


# ─────────────────────────── ritme: hoe vaak een bron wordt opgehaald ───────────────────────────
#
# Drie niveaus. Hoe vaker een lijst verandert en hoe groter het bereik, hoe vaker hij langskomt.
#   2u   elke ronde: de eigen sites, de vijf grootste AD-pagina's en indebuurt in de twee grote
#        steden
#   8u   minstens drie keer per dag: de andere AD-gemeentepagina's, de andere indebuurt-steden,
#        de lokale omroepen en het Leidsch Dagblad
#   24u  minstens één keer per dag: huis-aan-huisbladen, weekkranten en alleen-online titels; hun
#        lijsten veranderen traag
#
# De niveaus zijn een ondergrens. Een ronde neemt eerst de snelle bronnen en vult de rest van zijn
# tijd (JL_DOEL_SECONDEN in main.py) met de andere bronnen, te beginnen bij wat het langst wacht
# in verhouding tot zijn niveau. Hoe sneller de bronnen gaan, hoe meer er dus per ronde meegaan en
# hoe vaker elke bron langskomt, zonder dat een ronde langer duurt dan de drie minuten die GitHub
# in rekening brengt.
SNEL = {
    'omroepwest_nl', 'denhaagfm_nl', 'rijnmond_nl',
    'ad_rotterdam', 'ad_den_haag', 'ad_zoetermeer', 'ad_leiden', 'ad_dordrecht',
    'indebuurt_rotterdam', 'indebuurt_den_haag',
}
# Bronnen die naar hun soort op het langzaamste niveau zouden komen maar op het middelste horen
MIDDEN = {'leidschdagblad_nl'}
UREN = {'2u': 2, '8u': 8, '24u': 24}
# Ook als er tijd over is hoeft een bron niet elke ronde mee: zoveel uur zit er minstens tussen
# twee keer ophalen. Voor de snelle bronnen geldt dat niet, die gaan altijd mee.
MIN_WACHT = {'8u': 1.5, '24u': 11}
# Het Leidsch Dagblad zet in een verse browser vaak eerst een wachtpagina voor (in de eerste dag
# 8 van de 12 rondes). Het eerste bezoek kost dan 38 seconden en de lijst komt pas bij de
# herkansing. Daarom gaat het niet elke ronde mee maar hooguit om de vijfenhalf uur, ongeveer
# vier keer per dag, en mag het altijd herkansen. Tot 11 december 2026 stond het op '2u'.
MIN_WACHT_BRON = {'leidschdagblad_nl': 5.5}
ALTIJD_HERKANSEN = {'leidschdagblad_nl'}


def _ritme(bron):
    if bron['site_id'] in SNEL:
        return '2u'
    if bron['site_id'] in MIDDEN:
        return '8u'
    if bron['soort'] in ('krant', 'online'):
        return '24u'
    return '8u'


# ─────────────────────────── AD en indebuurt ───────────────────────────

AD_WEST = [
    ('den-haag', 'Den Haag'), ('zoetermeer', 'Zoetermeer'),
    ('leiden', 'Leiden'), ('westland', 'Westland'),
    ('alphen-aan-den-rijn', 'Alphen aan den Rijn'),
    ('leidschendam-voorburg', 'Leidschendam-Voorburg'),
    ('delft', 'Delft'), ('gouda', 'Gouda'), ('katwijk', 'Katwijk'),
    ('lansingerland', 'Lansingerland'), ('pijnacker-nootdorp', 'Pijnacker-Nootdorp'),
    ('rijswijk', 'Rijswijk'), ('zuidplas', 'Zuidplas'), ('noordwijk', 'Noordwijk'),
    ('teylingen', 'Teylingen'), ('bodegraven-reeuwijk', 'Bodegraven-Reeuwijk'),
    ('waddinxveen', 'Waddinxveen'), ('nieuwkoop', 'Nieuwkoop'),
    ('kaag-en-braassem', 'Kaag en Braassem'), ('leiderdorp', 'Leiderdorp'),
    ('wassenaar', 'Wassenaar'), ('oegstgeest', 'Oegstgeest'),
    ('voorschoten', 'Voorschoten'), ('hillegom', 'Hillegom'),
    ('lisse', 'Lisse'), ('midden-delfland', 'Midden-Delfland'),
]

AD_RIJNMOND = [
    ('rotterdam', 'Rotterdam'), ('dordrecht', 'Dordrecht'),
    ('hoeksche-waard', 'Hoeksche Waard'), ('nissewaard', 'Nissewaard'),
    ('schiedam', 'Schiedam'), ('vlaardingen', 'Vlaardingen'),
    ('capelle-aan-den-ijssel', 'Capelle aan den IJssel'),
    ('voorne-aan-zee', 'Voorne aan Zee'), ('krimpenerwaard', 'Krimpenerwaard'),
    ('goeree-overflakkee', 'Goeree-Overflakkee'), ('barendrecht', 'Barendrecht'),
    ('ridderkerk', 'Ridderkerk'), ('zwijndrecht', 'Zwijndrecht'),
    ('molenlanden', 'Molenlanden'), ('gorinchem', 'Gorinchem'),
    ('maassluis', 'Maassluis'), ('papendrecht', 'Papendrecht'),
    ('hendrik-ido-ambacht', 'Hendrik-Ido-Ambacht'),
    ('krimpen-aan-den-ijssel', 'Krimpen aan den IJssel'), ('sliedrecht', 'Sliedrecht'),
    ('alblasserdam', 'Alblasserdam'), ('hardinxveld-giessendam', 'Hardinxveld-Giessendam'),
]

INDEBUURT_WEST = [('den-haag', 'Den Haag'), ('zoetermeer', 'Zoetermeer'), ('leiden', 'Leiden'),
                  ('delft', 'Delft'), ('gouda', 'Gouda')]
INDEBUURT_RIJNMOND = [('rotterdam', 'Rotterdam'), ('dordrecht', 'Dordrecht'),
                      ('schiedam', 'Schiedam'), ('vlaardingen', 'Vlaardingen')]

# De artikelpagina van Omroep West toont vier items in de zijbalk, de homepage maar drie.
OMROEPWEST_ARTIKEL = (
    'https://www.omroepwest.nl/nieuws/3315939/'
    'extra-cameratoezicht-met-oud-en-nieuw-in-delft'
)


def _ad(regio, lijst):
    for slug, naam in lijst:
        site_id = 'ad_' + slug.replace('-', '_')
        url = f'https://www.ad.nl/{slug}'
        yield _bron(site_id, f'AD {naam}', regio, 'ad', url,
                    ad_gemeente.maak_scraper(site_id, f'AD {naam}', url), _bereik('ad', slug))


def _indebuurt(regio, lijst):
    for slug, naam in lijst:
        site_id = 'indebuurt_' + slug.replace('-', '_')
        yield _bron(site_id, f'indebuurt {naam}', regio, 'indebuurt',
                    f'https://indebuurt.nl/{slug}',
                    indebuurt_stad.maak_scraper(site_id, f'indebuurt {naam}', slug),
                    _bereik('indebuurt', slug))


def _regiogroei(site_id, naam, regio, basis_url, scrape_url=None):
    # Eigen sites staan altijd vooraan; hun bereik doet voor de volgorde niet mee.
    return _bron(site_id, naam, regio, 'eigen', scrape_url or basis_url,
                 regiogroei_omroep.maak_scraper(site_id, naam, basis_url, scrape_url=scrape_url), 0)


# ─────────────────────────── lokale titels ───────────────────────────

def _pubble(site_id, naam, regio, url, *gebied, uitgever=None, via_artikel=False):
    """Een huis-aan-huistitel op het Pubble-platform (Rodi, Het Kontakt en de MostRead-titels)."""
    return _bron(site_id, naam, regio, 'krant', url, maak_scraper(
        site_id, naam, url, platforms.pubble, uitgever=uitgever,
        id_patroon=platforms.PUBBLE_ID, sectie=platforms.pubble_sectie,
        via_artikel=platforms.pubble_eerste_artikel if via_artikel else None,
    ), _bereik('huisaanhuis', *gebied))


def _rodi(editie, naam, regio, *gebied):
    # Alle Rodi-edities delen één reeks artikelnummers: hetzelfde verhaal in twee edities
    # telt dan als één verhaal in twee lijsten.
    return _pubble(f"rodi_{editie.replace('-', '_')}", f'Rodi {naam}', regio,
                   f'https://www.rodi.nl/{editie}', *gebied, uitgever='rodi')


def _kontakt(editie, naam, regio, *gebied):
    return _pubble(f'kontakt_{editie}', f'Het Kontakt {naam}', regio,
                   f'https://www.hetkontakt.nl/{editie}', *gebied, uitgever='hetkontakt')


def _dagblad(site_id, naam, regio, domein, *gebied):
    """Een site uit het netwerk van Digitaal Dagblad. De sites delen landelijke kopij (rubriek
    'landelijk'). Die telt bewust per site apart: anders zou één landelijk bericht als
    "in negen lijsten" bovenaan de samenvattingen komen."""
    url = f'https://{domein}/'
    return _bron(site_id, naam, regio, 'online', url, maak_scraper(
        site_id, naam, url, platforms.digitaal_dagblad, sectie=platforms.eerste_padstuk,
    ), _bereik('online', *gebied))


def _lokaal24(site_id, naam, domein, gemeente):
    url = f'https://{domein}/'
    return _bron(site_id, naam, 'rijnmond', 'online', url,
                 maak_scraper(site_id, naam, url, platforms.lokaal24),
                 _bereik('online', gemeente))


def _los(site_id, naam, regio, soort, url, vind, gewicht, *gebied, **opties):
    return _bron(site_id, naam, regio, soort, url,
                 maak_scraper(site_id, naam, url, vind, **opties), _bereik(gewicht, *gebied))


def _lokaal_west():
    return [
        _bron('leidschdagblad_nl', 'Leidsch Dagblad', 'west', 'krant',
              leidschdagblad_nl.SCRAPE_URL, leidschdagblad_nl.scrape,
              _bereik('dagblad', 'leiden', 'leiderdorp', 'oegstgeest', 'voorschoten', 'katwijk')),
        # De lijst van de WOS komt er pas door JavaScript bij, dus die gaat met de browser
        _los('wos_nl', 'WOS', 'west', 'lokaal', 'https://wos.nl/meest-gelezen', platforms.wos,
             'omroep', 'westland', 'midden-delfland', 'maassluis',
             met_browser=True, wacht_op=platforms.WOS_ITEM),
        _los('omroepdelft_nl', 'Omroep Delft', 'west', 'lokaal', 'https://www.omroepdelft.nl/',
             platforms.omroep_delft, 'omroep', 'delft', sectie=platforms.eerste_padstuk),
        _los('denhaagcentraal_net', 'Den Haag Centraal', 'west', 'krant',
             'https://denhaagcentraal.net/', platforms.den_haag_centraal, 'weekkrant', 'den-haag',
             sectie=platforms.eerste_padstuk),

        _rodi('denhaag', 'Den Haag', 'west', 'den-haag'),
        _rodi('alphenaandenrijn', 'Alphen aan den Rijn', 'west',
              'alphen-aan-den-rijn', 'kaag-en-braassem', 'nieuwkoop'),
        _rodi('westland', 'Westland', 'west', 'westland'),
        _rodi('rijswijk', 'Rijswijk', 'west', 'rijswijk'),
        _rodi('midden-delfland', 'Midden-Delfland', 'west', 'midden-delfland'),

        _pubble('goudsepost_nl', 'Goudse Post', 'west', 'https://www.goudsepost.nl/', 'gouda'),
        _pubble('streekbladzoetermeer_nl', 'Streekblad Zoetermeer', 'west',
                'https://www.streekbladzoetermeer.nl/', 'zoetermeer'),
        _pubble('delftopzondag_nl', 'Delft op Zondag', 'west', 'https://www.delftopzondag.nl/', 'delft'),
        _pubble('herautonline_nl', 'De Heraut', 'west', 'https://www.herautonline.nl/', 'lansingerland'),
        _pubble('leiderdorpsweekblad_nl', 'Leiderdorps Weekblad', 'west',
                'https://www.leiderdorpsweekblad.nl/', 'leiderdorp'),
        _pubble('oegstgeestercourant_nl', 'Oegstgeester Courant', 'west',
                'https://www.oegstgeestercourant.nl/', 'oegstgeest'),
        _pubble('dehillegommer_nl', 'De Hillegommer', 'west', 'https://www.dehillegommer.nl/', 'hillegom'),
        _pubble('deteylinger_nl', 'De Teylinger', 'west', 'https://www.deteylinger.nl/', 'teylingen'),
        _pubble('denoordwijker_nl', 'De Noordwijker', 'west', 'https://www.denoordwijker.nl/', 'noordwijk'),
        # Bij deze drie staat de lijst alleen op artikelpagina's
        _pubble('telstar_online_nl', 'Telstar Online', 'west', 'https://www.telstar-online.nl/',
                'pijnacker-nootdorp', via_artikel=True),
        _pubble('hetkrantje_online_nl', 'Het Krantje', 'west', 'https://www.hetkrantje-online.nl/',
                'leidschendam-voorburg', via_artikel=True),
        _pubble('kobr_nl', 'Kijk op Bodegraven-Reeuwijk', 'west', 'https://www.kobr.nl/',
                'bodegraven-reeuwijk', via_artikel=True),

        _dagblad('dagblad070_nl', 'Dagblad070', 'west', 'dagblad070.nl', 'den-haag'),
        _dagblad('rijswijksdagblad_nl', 'Rijswijks Dagblad', 'west', 'rijswijksdagblad.nl', 'rijswijk'),
        _dagblad('voorburgsdagblad_nl', 'Voorburgs Dagblad', 'west', 'voorburgsdagblad.nl',
                 'leidschendam-voorburg'),
        _dagblad('zoetermeersdagblad_nl', 'Zoetermeers Dagblad', 'west', 'zoetermeersdagblad.nl',
                 'zoetermeer'),
        _dagblad('goudsdagblad_nl', 'Gouds Dagblad', 'west', 'goudsdagblad.nl', 'gouda'),
    ]


def _lokaal_rijnmond():
    return [
        _los('rtvdordrecht_nl', 'RTV Dordrecht', 'rijnmond', 'lokaal', 'https://www.rtvdordrecht.nl/',
             platforms.rtv_dordrecht, 'omroep', 'dordrecht'),
        _los('omroeparchipel_nl', 'Omroep Archipel', 'rijnmond', 'lokaal', 'https://omroeparchipel.nl/',
             platforms.omroep_archipel, 'omroep', 'goeree-overflakkee', id_patroon=r'/(\d+)/?$'),

        # Hoek van Holland en Rozenburg horen bij Rotterdam; het getal is het inwonertal van de kern
        _rodi('schiedam', 'Schiedam', 'rijnmond', 'schiedam'),
        _rodi('vlaardingen', 'Vlaardingen', 'rijnmond', 'vlaardingen'),
        _rodi('maassluis', 'Maassluis', 'rijnmond', 'maassluis'),
        _rodi('hoekvanholland', 'Hoek van Holland', 'rijnmond', 10),
        _rodi('rozenburg', 'Rozenburg', 'rijnmond', 12),

        _kontakt('alblasserwaard', 'Alblasserwaard', 'rijnmond', 'molenlanden'),
        _kontakt('krimpenerwaard', 'Krimpenerwaard', 'rijnmond', 'krimpenerwaard'),
        _kontakt('klaroen', 'Klaroen', 'rijnmond', 'alblasserdam', 'papendrecht'),
        _pubble('ijsselenlekstreek_capelle', 'IJssel- en Lekstreek Capelle', 'rijnmond',
                'https://capelle.ijsselenlekstreek.nl/', 'capelle-aan-den-ijssel'),

        _pubble('dehavenloods_nl', 'De Havenloods', 'rijnmond', 'https://www.dehavenloods.nl/', 'rotterdam'),
        _pubble('grootnissewaard_nl', 'Groot Nissewaard', 'rijnmond',
                'https://www.grootnissewaard.nl/', 'nissewaard'),
        # Drie titels in één gemeente: elk een deel van Voorne aan Zee
        _pubble('groothellevoet_nl', 'Groot Hellevoet', 'rijnmond', 'https://www.groothellevoet.nl/', 40),
        _pubble('brielsnieuwsland_nl', 'Briels Nieuwsland', 'rijnmond', 'https://www.brielsnieuwsland.nl/', 18),
        _pubble('weekbladwestvoorne_nl', 'Weekblad Westvoorne', 'rijnmond',
                'https://www.weekbladwestvoorne.nl/', 15),
        _pubble('ggof_nl', 'Groot Goeree-Overflakkee', 'rijnmond', 'https://www.ggof.nl/',
                'goeree-overflakkee'),
        _pubble('hetkompasonline_nl', 'Het Kompas', 'rijnmond', 'https://www.hetkompasonline.nl/',
                'hoeksche-waard'),
        _pubble('decombinatieridderkerk_nl', 'De Combinatie Ridderkerk', 'rijnmond',
                'https://www.decombinatieridderkerk.nl/', 'ridderkerk'),
        _pubble('destadgorinchem_nl', 'De Stad Gorinchem', 'rijnmond',
                'https://www.destadgorinchem.nl/', 'gorinchem'),
        _pubble('eilandennieuws_nl', 'Eilanden-Nieuws', 'rijnmond', 'https://www.eilandennieuws.nl/',
                'goeree-overflakkee', via_artikel=True),

        _dagblad('dagblad010_nl', 'Dagblad010', 'rijnmond', 'dagblad010.nl', 'rotterdam'),
        _dagblad('barendrechtsdagblad_nl', 'Barendrechts Dagblad', 'rijnmond',
                 'barendrechtsdagblad.nl', 'barendrecht'),
        _dagblad('ridderkerksdagblad_nl', 'Ridderkerks Dagblad', 'rijnmond',
                 'ridderkerksdagblad.nl', 'ridderkerk'),
        _dagblad('albrandswaardsdagblad_nl', 'Albrandswaards Dagblad', 'rijnmond',
                 'albrandswaardsdagblad.nl', 'albrandswaard'),

        _lokaal24('schiedam24_nl', 'Schiedam24', 'schiedam24.nl', 'schiedam'),
        _lokaal24('vlaardingen24_nl', 'Vlaardingen24', 'vlaardingen24.nl', 'vlaardingen'),
    ]


def _ook_in(bron, regio, bereik):
    """Zet een bron ook op het bord van een andere regio, onder een eigen site_id."""
    plek = {k: bron[k] for k in ('naam', 'soort', 'ritme', 'scrape_url')}
    plek.update(site_id=f"{bron['site_id']}_{regio}", regio=regio, bereik=bereik)
    bron.setdefault('ook', []).append(plek)
    return plek


def plekken(bron):
    """Alle plekken waar de lijst van een bron wordt opgeslagen: de bron zelf en zijn extra plekken."""
    return [bron, *bron.get('ook', [])]


def _bouw():
    west = [
        _regiogroei('omroepwest_nl', 'Omroep West', 'west',
                    'https://www.omroepwest.nl', scrape_url=OMROEPWEST_ARTIKEL),
        _regiogroei('denhaagfm_nl', 'Den Haag FM', 'west', 'https://www.denhaagfm.nl'),
        *_ad('west', AD_WEST),
        *_indebuurt('west', INDEBUURT_WEST),
        *_lokaal_west(),
    ]
    rijnmond = [
        _regiogroei('rijnmond_nl', 'Rijnmond', 'rijnmond', 'https://www.rijnmond.nl'),
        *_ad('rijnmond', AD_RIJNMOND),
        *_indebuurt('rijnmond', INDEBUURT_RIJNMOND),
        *_lokaal_rijnmond(),
    ]
    # De plek op het bord: eigen sites eerst, daarna op geschat bereik. Bij gelijk bereik
    # blijft de volgorde van dit bestand staan.
    #
    # De WOS schrijft over het Westland (West) én over Maassluis en Hoek van Holland (Rijnmond)
    # en staat daarom op beide borden. Hij wordt één keer opgehaald; de tweede plek telt mee in
    # de volgorde van Rijnmond maar is geen eigen bron in BRONNEN.
    extra = {'west': [], 'rijnmond': []}
    wos = next(b for b in west if b['site_id'] == 'wos_nl')
    extra['rijnmond'].append(_ook_in(wos, 'rijnmond', _bereik('omroep', 'maassluis', 10)))

    for regio, lijst in (('west', west), ('rijnmond', rijnmond)):
        lijst = lijst + extra[regio]
        op_bereik = sorted(lijst, key=lambda b: (b['soort'] != 'eigen', -b['bereik']))
        for volgorde, bron in enumerate(op_bereik, start=1):
            bron['volgorde'] = volgorde
    return west + rijnmond


BRONNEN = _bouw()

def groep_voor(tijd_utc):
    """Het hoeveelste tweeuursblok van de dag dit is (0 tot en met 11)."""
    return tijd_utc.hour // 2


def _vaste_groepen(tijd_utc):
    """De indeling op de klok: voor als de Worker niet kan zeggen wat het langst geleden is."""
    blok = groep_voor(tijd_utc)
    gekozen = []
    for ritme, uren in UREN.items():
        groepen = uren // 2
        van_dit_ritme = [b for b in BRONNEN if b['ritme'] == ritme]
        gekozen += [b for i, b in enumerate(van_dit_ritme) if i % groepen == blok % groepen]
    return gekozen


def wachttijd(bron, tijd_utc, laatste):
    """Hoeveel uur geleden de laatste poging was; nooit geprobeerd telt als heel lang."""
    tekst = (laatste or {}).get(bron['site_id'])
    try:
        vorige = datetime.strptime(tekst, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return 10 ** 6
    return (tijd_utc - vorige).total_seconds() / 3600


def drang(bron, tijd_utc, laatste):
    """De wachttijd in verhouding tot het niveau van de bron. Vanaf 1 is de bron aan de beurt:
    een bron op '8u' na acht uur, een bron op '24u' na een etmaal."""
    return wachttijd(bron, tijd_utc, laatste) / UREN[bron['ritme']]


def kies_bronnen(tijd_utc, alles=False, laatste=None):
    """De bronnen voor deze ronde, op volgorde.

    Met `laatste` (per site_id het tijdstip van de laatste poging, uit de Worker) staan de snelle
    bronnen voorop. Daarna volgen alle andere bronnen die lang genoeg geleden zijn opgehaald
    (MIN_WACHT), te beginnen bij wat het langst wacht in verhouding tot zijn niveau. De ronde
    werkt die rij af tot zijn tijd op is; wat niet aan bod komt staat de volgende keer verder
    vooraan. Zo raakt geen niveau achterop als de tijd krap is, en gaat er vanzelf meer mee als
    de bronnen sneller gaan. Slaat GitHub een ronde over of start hij te laat, dan schuift er
    niets scheef. Zonder `laatste` valt de keuze terug op een vaste indeling op de klok.
    """
    if alles:
        return list(BRONNEN)
    if laatste is None:
        return _vaste_groepen(tijd_utc)

    gekozen = [b for b in BRONNEN if b['ritme'] == '2u']
    rest = [b for b in BRONNEN if b['ritme'] != '2u'
            and wachttijd(b, tijd_utc, laatste) >= MIN_WACHT_BRON.get(b['site_id'], MIN_WACHT[b['ritme']])]
    # stabiel: bij gelijke stand de volgorde van BRONNEN
    rest.sort(key=lambda b: drang(b, tijd_utc, laatste), reverse=True)
    return gekozen + rest
