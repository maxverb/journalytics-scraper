"""Alle bronnen die Journalytics volgt: de directe concurrenten van Omroep West en Rijnmond.

Een bron is één pagina met een meest-gelezen-lijst. Elke bron heeft:
  site_id    unieke sleutel, wordt ook in de database gebruikt
  naam       leesbare naam
  regio      'west' of 'rijnmond'
  soort      'ad', 'indebuurt', 'lokaal' of 'eigen'
  ritme      '2u' (elke ronde) of '6u' (één op de drie rondes)
  volgorde   vaste sorteervolgorde binnen de regio (grootste gemeente eerst)
  scrape_url de pagina die wordt opgehaald
  scrape     functie die de lijst ophaalt

Een bron toevoegen of weghalen doe je alleen in dit bestand.
"""
from sites import ad_gemeente, indebuurt_stad, regiogroei_omroep
from sites import leidschdagblad_nl, rtvdordrecht_nl, wos_nl

# AD-gemeentepagina's, gesorteerd op inwonertal (meest → minst).
# De vier grote regio's staan op '2u' en worden elke ronde opgehaald, de rest op '6u'.
AD_WEST = [
    ('den-haag',              'Den Haag',              '2u'),
    ('zoetermeer',            'Zoetermeer',            '2u'),
    ('leiden',                'Leiden',                '6u'),
    ('westland',              'Westland',              '6u'),
    ('alphen-aan-den-rijn',   'Alphen aan den Rijn',   '6u'),
    ('leidschendam-voorburg', 'Leidschendam-Voorburg', '6u'),
    ('delft',                 'Delft',                 '6u'),
    ('gouda',                 'Gouda',                 '6u'),
    ('katwijk',               'Katwijk',               '6u'),
    ('lansingerland',         'Lansingerland',         '6u'),
    ('pijnacker-nootdorp',    'Pijnacker-Nootdorp',    '6u'),
    ('rijswijk',              'Rijswijk',              '6u'),
    ('zuidplas',              'Zuidplas',              '6u'),
    ('noordwijk',             'Noordwijk',             '6u'),
    ('teylingen',             'Teylingen',             '6u'),
    ('bodegraven-reeuwijk',   'Bodegraven-Reeuwijk',   '6u'),
    ('waddinxveen',           'Waddinxveen',           '6u'),
    ('nieuwkoop',             'Nieuwkoop',             '6u'),
    ('kaag-en-braassem',      'Kaag en Braassem',      '6u'),
    ('leiderdorp',            'Leiderdorp',            '6u'),
    ('wassenaar',             'Wassenaar',             '6u'),
    ('oegstgeest',            'Oegstgeest',            '6u'),
    ('voorschoten',           'Voorschoten',           '6u'),
    ('hillegom',              'Hillegom',              '6u'),
    ('lisse',                 'Lisse',                 '6u'),
    ('midden-delfland',       'Midden-Delfland',       '6u'),
]

AD_RIJNMOND = [
    ('rotterdam',              'Rotterdam',              '2u'),
    ('dordrecht',              'Dordrecht',              '2u'),
    ('hoeksche-waard',         'Hoeksche Waard',         '6u'),
    ('nissewaard',             'Nissewaard',             '6u'),
    ('schiedam',               'Schiedam',               '6u'),
    ('vlaardingen',            'Vlaardingen',            '6u'),
    ('capelle-aan-den-ijssel', 'Capelle aan den IJssel', '6u'),
    ('voorne-aan-zee',         'Voorne aan Zee',         '6u'),
    ('krimpenerwaard',         'Krimpenerwaard',         '6u'),
    ('goeree-overflakkee',     'Goeree-Overflakkee',     '6u'),
    ('barendrecht',            'Barendrecht',            '6u'),
    ('ridderkerk',             'Ridderkerk',             '6u'),
    ('zwijndrecht',            'Zwijndrecht',            '6u'),
    ('molenlanden',            'Molenlanden',            '6u'),
    ('gorinchem',              'Gorinchem',              '6u'),
    ('maassluis',              'Maassluis',              '6u'),
    ('papendrecht',            'Papendrecht',            '6u'),
    ('hendrik-ido-ambacht',    'Hendrik-Ido-Ambacht',    '6u'),
    ('krimpen-aan-den-ijssel', 'Krimpen aan den IJssel', '6u'),
    ('sliedrecht',             'Sliedrecht',             '6u'),
    ('alblasserdam',           'Alblasserdam',           '6u'),
    ('hardinxveld-giessendam', 'Hardinxveld-Giessendam', '6u'),
]

INDEBUURT_WEST = [
    ('den-haag',   'Den Haag'),
    ('zoetermeer', 'Zoetermeer'),
    ('leiden',     'Leiden'),
    ('delft',      'Delft'),
    ('gouda',      'Gouda'),
]

INDEBUURT_RIJNMOND = [
    ('rotterdam',   'Rotterdam'),
    ('dordrecht',   'Dordrecht'),
    ('schiedam',    'Schiedam'),
    ('vlaardingen', 'Vlaardingen'),
]

# De artikelpagina van Omroep West toont vier items in de zijbalk, de homepage maar drie.
OMROEPWEST_ARTIKEL = (
    'https://www.omroepwest.nl/nieuws/3315939/'
    'extra-cameratoezicht-met-oud-en-nieuw-in-delft'
)


def _bron(site_id, naam, regio, soort, ritme, scrape_url, scrape):
    return {
        'site_id': site_id, 'naam': naam, 'regio': regio, 'soort': soort,
        'ritme': ritme, 'scrape_url': scrape_url, 'scrape': scrape,
    }


def _ad(regio, lijst):
    for slug, naam, ritme in lijst:
        site_id = 'ad_' + slug.replace('-', '_')
        url = f'https://www.ad.nl/{slug}'
        yield _bron(site_id, f'AD {naam}', regio, 'ad', ritme, url,
                    ad_gemeente.maak_scraper(site_id, f'AD {naam}', url))


def _indebuurt(regio, lijst):
    for slug, naam in lijst:
        site_id = 'indebuurt_' + slug.replace('-', '_')
        yield _bron(site_id, f'indebuurt {naam}', regio, 'indebuurt', '6u',
                    f'https://indebuurt.nl/{slug}',
                    indebuurt_stad.maak_scraper(site_id, f'indebuurt {naam}', slug))


def _regiogroei(site_id, naam, regio, basis_url, scrape_url=None):
    return _bron(site_id, naam, regio, 'eigen', '2u', scrape_url or basis_url,
                 regiogroei_omroep.maak_scraper(site_id, naam, basis_url, scrape_url=scrape_url))


def _bouw():
    west = [
        _regiogroei('omroepwest_nl', 'Omroep West', 'west',
                    'https://www.omroepwest.nl', scrape_url=OMROEPWEST_ARTIKEL),
        _regiogroei('denhaagfm_nl', 'Den Haag FM', 'west', 'https://www.denhaagfm.nl'),
        *_ad('west', AD_WEST),
        *_indebuurt('west', INDEBUURT_WEST),
        _bron('leidschdagblad_nl', 'Leidsch Dagblad', 'west', 'lokaal', '6u',
              leidschdagblad_nl.SCRAPE_URL, leidschdagblad_nl.scrape),
        _bron('wos_nl', 'WOS', 'west', 'lokaal', '6u', wos_nl.SCRAPE_URL, wos_nl.scrape),
    ]
    rijnmond = [
        _regiogroei('rijnmond_nl', 'Rijnmond', 'rijnmond', 'https://www.rijnmond.nl'),
        *_ad('rijnmond', AD_RIJNMOND),
        *_indebuurt('rijnmond', INDEBUURT_RIJNMOND),
        _bron('rtvdordrecht_nl', 'RTV Dordrecht', 'rijnmond', 'lokaal', '6u',
              rtvdordrecht_nl.SCRAPE_URL, rtvdordrecht_nl.scrape),
    ]
    for lijst in (west, rijnmond):
        for volgorde, bron in enumerate(lijst, start=1):
            bron['volgorde'] = volgorde
    return west + rijnmond


BRONNEN = _bouw()

AANTAL_GROEPEN = 3  # de 6u-bronnen zijn verdeeld over drie rondes van 2 uur


def groep_voor(tijd_utc):
    """Welke van de drie 6u-groepen is aan de beurt in het tweeuursblok van dit tijdstip."""
    return (tijd_utc.hour // 2) % AANTAL_GROEPEN


def kies_bronnen(tijd_utc, alles=False):
    """De bronnen voor deze ronde: alle 2u-bronnen plus één derde van de 6u-bronnen."""
    if alles:
        return list(BRONNEN)
    groep = groep_voor(tijd_utc)
    gekozen = [b for b in BRONNEN if b['ritme'] == '2u']
    traag = [b for b in BRONNEN if b['ritme'] == '6u']
    gekozen += [b for i, b in enumerate(traag) if i % AANTAL_GROEPEN == groep]
    return gekozen
