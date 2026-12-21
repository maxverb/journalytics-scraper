"""Alle bronnen die Journalytics volgt: de directe concurrenten van Omroep West en Rijnmond.

Een bron is één pagina met een meest-gelezen-lijst. Elke bron heeft:
  site_id    unieke sleutel, wordt ook in de database gebruikt
  naam       leesbare naam
  regio      'west' of 'rijnmond'
  soort      'eigen', 'ad', 'indebuurt', 'krant', 'lokaal' (lokale omroep) of 'online'
  ritme      '2u' (elke ronde) of '6u' (één op de drie rondes)
  volgorde   plek op het bord: eigen sites eerst, daarna op geschat bereik (zie BEREIK hieronder)
  scrape_url de pagina die wordt opgehaald
  scrape     functie die de lijst ophaalt

Een bron toevoegen of weghalen doe je alleen in dit bestand. De lokale sites komen uit het
lijstonderzoek van 9 december 2026. Niet opgenomen, met reden:
  Midvliet    de lijst telt over maanden en zegt niets over nu
  District8   de balk "Nu trending" lijkt gewoon het laatste nieuws te zijn
"""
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


def _bron(site_id, naam, regio, soort, ritme, scrape_url, scrape, bereik):
    return {
        'site_id': site_id, 'naam': naam, 'regio': regio, 'soort': soort,
        'ritme': ritme, 'scrape_url': scrape_url, 'scrape': scrape, 'bereik': bereik,
    }


# ─────────────────────────── AD en indebuurt ───────────────────────────

# De vier grote regio's staan op '2u' en worden elke ronde opgehaald, de rest op '6u'.
AD_WEST = [
    ('den-haag', 'Den Haag', '2u'), ('zoetermeer', 'Zoetermeer', '2u'),
    ('leiden', 'Leiden', '6u'), ('westland', 'Westland', '6u'),
    ('alphen-aan-den-rijn', 'Alphen aan den Rijn', '6u'),
    ('leidschendam-voorburg', 'Leidschendam-Voorburg', '6u'),
    ('delft', 'Delft', '6u'), ('gouda', 'Gouda', '6u'), ('katwijk', 'Katwijk', '6u'),
    ('lansingerland', 'Lansingerland', '6u'), ('pijnacker-nootdorp', 'Pijnacker-Nootdorp', '6u'),
    ('rijswijk', 'Rijswijk', '6u'), ('zuidplas', 'Zuidplas', '6u'), ('noordwijk', 'Noordwijk', '6u'),
    ('teylingen', 'Teylingen', '6u'), ('bodegraven-reeuwijk', 'Bodegraven-Reeuwijk', '6u'),
    ('waddinxveen', 'Waddinxveen', '6u'), ('nieuwkoop', 'Nieuwkoop', '6u'),
    ('kaag-en-braassem', 'Kaag en Braassem', '6u'), ('leiderdorp', 'Leiderdorp', '6u'),
    ('wassenaar', 'Wassenaar', '6u'), ('oegstgeest', 'Oegstgeest', '6u'),
    ('voorschoten', 'Voorschoten', '6u'), ('hillegom', 'Hillegom', '6u'),
    ('lisse', 'Lisse', '6u'), ('midden-delfland', 'Midden-Delfland', '6u'),
]

AD_RIJNMOND = [
    ('rotterdam', 'Rotterdam', '2u'), ('dordrecht', 'Dordrecht', '2u'),
    ('hoeksche-waard', 'Hoeksche Waard', '6u'), ('nissewaard', 'Nissewaard', '6u'),
    ('schiedam', 'Schiedam', '6u'), ('vlaardingen', 'Vlaardingen', '6u'),
    ('capelle-aan-den-ijssel', 'Capelle aan den IJssel', '6u'),
    ('voorne-aan-zee', 'Voorne aan Zee', '6u'), ('krimpenerwaard', 'Krimpenerwaard', '6u'),
    ('goeree-overflakkee', 'Goeree-Overflakkee', '6u'), ('barendrecht', 'Barendrecht', '6u'),
    ('ridderkerk', 'Ridderkerk', '6u'), ('zwijndrecht', 'Zwijndrecht', '6u'),
    ('molenlanden', 'Molenlanden', '6u'), ('gorinchem', 'Gorinchem', '6u'),
    ('maassluis', 'Maassluis', '6u'), ('papendrecht', 'Papendrecht', '6u'),
    ('hendrik-ido-ambacht', 'Hendrik-Ido-Ambacht', '6u'),
    ('krimpen-aan-den-ijssel', 'Krimpen aan den IJssel', '6u'), ('sliedrecht', 'Sliedrecht', '6u'),
    ('alblasserdam', 'Alblasserdam', '6u'), ('hardinxveld-giessendam', 'Hardinxveld-Giessendam', '6u'),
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
    for slug, naam, ritme in lijst:
        site_id = 'ad_' + slug.replace('-', '_')
        url = f'https://www.ad.nl/{slug}'
        yield _bron(site_id, f'AD {naam}', regio, 'ad', ritme, url,
                    ad_gemeente.maak_scraper(site_id, f'AD {naam}', url), _bereik('ad', slug))


def _indebuurt(regio, lijst):
    for slug, naam in lijst:
        site_id = 'indebuurt_' + slug.replace('-', '_')
        yield _bron(site_id, f'indebuurt {naam}', regio, 'indebuurt', '6u',
                    f'https://indebuurt.nl/{slug}',
                    indebuurt_stad.maak_scraper(site_id, f'indebuurt {naam}', slug),
                    _bereik('indebuurt', slug))


def _regiogroei(site_id, naam, regio, basis_url, scrape_url=None):
    # Eigen sites staan altijd vooraan; hun bereik doet voor de volgorde niet mee.
    return _bron(site_id, naam, regio, 'eigen', '2u', scrape_url or basis_url,
                 regiogroei_omroep.maak_scraper(site_id, naam, basis_url, scrape_url=scrape_url), 0)


# ─────────────────────────── lokale titels ───────────────────────────

def _pubble(site_id, naam, regio, url, *gebied, uitgever=None, via_artikel=False):
    """Een huis-aan-huistitel op het Pubble-platform (Rodi, Het Kontakt en de MostRead-titels)."""
    return _bron(site_id, naam, regio, 'krant', '6u', url, maak_scraper(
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
    return _bron(site_id, naam, regio, 'online', '6u', url, maak_scraper(
        site_id, naam, url, platforms.digitaal_dagblad, sectie=platforms.eerste_padstuk,
    ), _bereik('online', *gebied))


def _lokaal24(site_id, naam, domein, gemeente):
    url = f'https://{domein}/'
    return _bron(site_id, naam, 'rijnmond', 'online', '6u', url,
                 maak_scraper(site_id, naam, url, platforms.lokaal24),
                 _bereik('online', gemeente))


def _los(site_id, naam, regio, soort, url, vind, gewicht, *gebied, **opties):
    return _bron(site_id, naam, regio, soort, '6u', url,
                 maak_scraper(site_id, naam, url, vind, **opties), _bereik(gewicht, *gebied))


def _lokaal_west():
    return [
        _bron('leidschdagblad_nl', 'Leidsch Dagblad', 'west', 'krant', '6u',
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
    for lijst in (west, rijnmond):
        op_bereik = sorted(lijst, key=lambda b: (b['soort'] != 'eigen', -b['bereik']))
        for volgorde, bron in enumerate(op_bereik, start=1):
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
