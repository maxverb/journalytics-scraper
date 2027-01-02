"""Alle bronnen die Journalytics volgt: de directe concurrenten van de regionale omroepen.
Welke omroepen er zijn staat in regios.py; een omroep heeft een bord zodra hij hier bronnen heeft.

Een bron is één pagina met een meest-gelezen-lijst. Elke bron heeft:
  site_id    unieke sleutel, wordt ook in de database gebruikt
  naam       leesbare naam
  regio      het bord waar de bron op staat, een van de regio's uit regios.py
  soort      'eigen', 'ad' (gemeentepagina van een dagblad van DPG Media), 'indebuurt', 'krant',
             'lokaal' (lokale omroep), 'online', of 'trending': een rubriek die de redactie van
             de bron zelf vult. Die staat op het bord onder zijn eigen kopje en telt nergens mee
             als ranglijst van lezers.
  concern    wie de bron uitgeeft: 'dpg', 'mediahuis', de keten van een weekblad, of de site_id
             van de bron zelf. Met JL_UIT zet je alle bronnen van één concern in één keer uit
             (zie uitgezet hieronder).
  ritme      '2u' (elke ronde), '8u' (om de ronde, vijf keer per dag) of '24u' (ongeveer twee keer per
             dag); zie SNEL hieronder
  volgorde   plek op het bord: eigen sites eerst, daarna op geschat bereik (zie BEREIK hieronder)
  scrape_url de pagina die wordt opgehaald
  scrape     functie die de lijst ophaalt
  ook        (zelden) extra plekken: dezelfde lijst staat ook op het bord van de andere regio.
             De bron wordt één keer opgehaald en onder een tweede site_id nog eens opgeslagen.

Een bron toevoegen of weghalen doe je alleen in dit bestand. De lokale sites komen uit het
lijstonderzoek van 9 december 2026, die van Utrecht en Gelderland uit dat van 13 december 2026.
Niet opgenomen, met reden:
  Midvliet    de lijst telt over maanden en zegt niets over nu
  Zuid-Holland  bij de tweede ronde op 13 december 2026, ook op artikelpagina's gekeken, geen
              lijst: Sleutelstad, Centraal+ (voorheen Unity), Studio Alphen, Bollenstreek Omroep,
              RTV Katwijk, Alphens.nl, Westlanders.nu, Voorschotense Krant, RTV Ridderkerk, ATOS
              RTV, Merwe RTV, RTV Papendrecht, Klokradio, DordtCentraal en Hoeksch Nieuws. RTV
              Lansingerland weigert de pagina. "Trending" bij OPEN Rotterdam is een rubriek die
              de redactie zelf vult ("the talk of the town") en geen ranglijst van lezers.
  District8   de balk "Nu trending" lijkt gewoon het laatste nieuws te zijn
  Utrecht     DUIC, Nieuws030, PEN.nl, VAR Nieuws, De Groene Venen, 0297.nl, De Nieuwe Meerbode en
              RTV Ronde Venen hebben geen lijst. RTV Stichtse Vecht, Omroep ZOUT en Omroep
              Lekstroom hebben er wel een maar vragen een eigen scraper; die volgen later.
  Gelderland  Barneveldse Krant (geen artikelen met een nummer op de voorpagina), Hoog en Laag
              (de site weigert met een controlepagina), Regiobode, Zevenaar Post, Westervoort
              Post en Hét Gemeentenieuws (geen lijst).
  Zuid-Holland  bij de derde ronde op 30 december 2026 (ruim 230 adressen). Geen lijst: onder andere
              Voorschotense Krant, Wassenaarders, Westland Report, Rebo Nieuws, Gouwe IJssel Nieuws,
              Studio Kaag en Braassem, RTV Hollands Midden, De Teyding, Drechtsteden Vandaag, ZHZ
              Actueel, DordtCentraal, De Ster en Vers Beton. Wel een blok maar leeg: Groot
              Voorschoten, De Leidenaar en Noordwijkerhouts Weekblad.
  112Press    zo'n dertig sites (112Rotterdam, 112Schiedam, 112Ridderkerk, 112Drenthe en andere). De lijst telt over weken: op
              26 december 2026 stond bij twee ervan een verhaal van 29 november bovenaan.
  Haarlem Updates  de balk "populair" toont willekeurige verhalen van de laatste zeven dagen
  XYTO        van de ruim negentig plaatselijke dagbladen staan alleen de grotere plaatsen in dit bestand
"""
from datetime import datetime, timezone

import eigen
import klok
import regios
from sites import ad_gemeente, indebuurt_stad, mediahuis, platforms, regiogroei_omroep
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
    'utrecht': 376, 'amersfoort': 162, 'veenendaal': 70, 'zeist': 67, 'nieuwegein': 66,
    'stichtse-vecht': 66, 'vijfheerenlanden': 61, 'woerden': 54, 'houten': 51,
    'utrechtse-heuvelrug': 51, 'soest': 48, 'de-ronde-venen': 46, 'de-bilt': 44,
    'ijsselstein': 34, 'leusden': 31, 'baarn': 25, 'wijk-bij-duurstede': 24,
    'bunschoten-spakenburg': 23, 'rhenen': 21, 'bunnik': 16, 'woudenberg': 15, 'lopik': 15,
    'montfoort': 14, 'oudewater': 10, 'eemnes': 10, 'renswoude': 6,
    'nijmegen': 187, 'apeldoorn': 168, 'arnhem': 167, 'ede': 122, 'barneveld': 62,
    'doetinchem': 59, 'west-betuwe': 52, 'harderwijk': 49, 'overbetuwe': 49, 'zutphen': 48,
    'lingewaard': 47, 'nijkerk': 45, 'zevenaar': 45, 'berkelland': 44, 'rheden': 43,
    'tiel': 42, 'wijchen': 42, 'wageningen': 41, 'oude-ijsselstreek': 40, 'montferland': 37,
    'berg-en-dal': 36, 'bronckhorst': 36, 'lochem': 34, 'epe': 33, 'renkum': 31,
    'culemborg': 30, 'oost-gelre': 30, 'zaltbommel': 30, 'winterswijk': 29, 'ermelo': 28,
    'nunspeet': 28, 'aalten': 27, 'buren': 27, 'beuningen': 26, 'maasdriel': 26,
    'duiven': 25, 'neder-betuwe': 25, 'voorst': 25, 'elburg': 24, 'oldebroek': 24,
    'putten': 24, 'brummen': 21, 'west-maas-en-waal': 20, 'druten': 19, 'heerde': 19,
    'heumen': 17, 'westervoort': 15, 'hattem': 12, 'doesburg': 11, 'scherpenzeel': 10,
    'rozendaal': 2,
    # Flevoland
    'almere': 229, 'lelystad': 85, 'noordoostpolder': 50, 'dronten': 44, 'zeewolde': 24, 'urk': 22,
    # Overijssel
    'enschede': 161, 'zwolle': 133, 'deventer': 103, 'hengelo': 83, 'almelo': 75,
    'hardenberg': 63, 'kampen': 56, 'steenwijkerland': 46, 'rijssen-holten': 39, 'raalte': 39,
    'hellendoorn': 36, 'hof-van-twente': 36, 'twenterand': 34, 'oldenzaal': 32, 'dalfsen': 30,
    'dinkelland': 27, 'borne': 25, 'wierden': 25, 'haaksbergen': 24, 'losser': 23,
    'zwartewaterland': 23, 'tubbergen': 22, 'olst-wijhe': 19, 'ommen': 19, 'staphorst': 18,
    # Zeeland
    'terneuzen': 56, 'middelburg': 50, 'vlissingen': 46, 'goes': 40, 'schouwen-duiveland': 34,
    'hulst': 27, 'tholen': 27, 'borsele': 23, 'reimerswaal': 23, 'sluis': 23, 'veere': 22,
    'kapelle': 13, 'noord-beveland': 8,
    # Groningen
    'groningen': 244, 'westerkwartier': 65, 'midden-groningen': 61, 'het-hogeland': 48,
    'eemsdelta': 45, 'oldambt': 40, 'stadskanaal': 32, 'veendam': 28, 'westerwolde': 25,
    'pekela': 13,
    # Drenthe
    'emmen': 110, 'assen': 71, 'hoogeveen': 57, 'meppel': 37, 'coevorden': 36, 'tynaarlo': 35,
    'midden-drenthe': 34, 'noordenveld': 32, 'aa-en-hunze': 26, 'borger-odoorn': 26,
    'de-wolden': 25, 'westerveld': 20,
    # Limburg. Beek, Bergen en Stein hebben de provincie in hun sleutel, zoals het AD in het adres
    'maastricht': 126, 'venlo': 104, 'sittard-geleen': 92, 'heerlen': 88, 'roermond': 61,
    'weert': 51, 'kerkrade': 46, 'peel-en-maas': 46, 'horst-aan-de-maas': 45, 'venray': 45,
    'landgraaf': 37, 'beekdaelen': 36, 'leudal': 36, 'echt-susteren': 32, 'brunssum': 27,
    'eijsden-margraten': 26, 'stein-l': 25, 'maasgouw': 24, 'roerdalen': 21, 'gennep': 18,
    'meerssen': 18, 'nederweert': 18, 'beek-l': 16, 'valkenburg-aan-de-geul': 16, 'beesel': 14,
    'gulpen-wittem': 14, 'bergen-l': 13, 'voerendaal': 12, 'simpelveld': 10, 'vaals': 10,
    'mook-en-middelaar': 8,
    # Noord-Brabant (CBS, 1 januari 2026). 's-Hertogenbosch heet in de adressen den-bosch
    'eindhoven': 250, 'tilburg': 231, 'breda': 190, 'den-bosch': 162, 'helmond': 97, 'oss': 96,
    'land-van-cuijk': 94, 'meierijstad': 85, 'roosendaal': 78, 'bergen-op-zoom': 71,
    'maashorst': 60, 'altena': 59, 'oosterhout': 59, 'waalwijk': 52, 'veldhoven': 48,
    'heusden': 47, 'etten-leur': 46, 'geldrop-mierlo': 41, 'moerdijk': 38, 'boxtel': 34,
    'deurne': 34, 'bernheze': 33, 'oisterwijk': 33, 'vught': 33, 'best': 32, 'gemert-bakel': 32,
    'valkenswaard': 32, 'halderberge': 31, 'sint-michielsgestel': 30, 'dongen': 28,
    'drimmelen': 28, 'gilze-en-rijen': 28, 'goirle': 25, 'steenbergen': 25, 'laarbeek': 24,
    'loon-op-zand': 24, 'nuenen-gerwen-en-nederwetten': 24, 'rucphen': 24, 'zundert': 23,
    'geertruidenberg': 22, 'woensdrecht': 22, 'bladel': 21, 'cranendonck': 21, 'eersel': 21,
    'oirschot': 20, 'someren': 20, 'bergeijk': 19, 'son-en-breugel': 18, 'waalre': 18,
    'asten': 17, 'heeze-leende': 17, 'hilvarenbeek': 16, 'reusel-de-mierden': 14, 'boekel': 12,
    'alphen-chaam': 10, 'baarle-nassau': 7,
    # Fryslân
    'leeuwarden': 130, 'sudwest-fryslan': 91, 'smallingerland': 57, 'de-fryske-marren': 52,
    'heerenveen': 52, 'waadhoeke': 47, 'noardeast-fryslan': 46, 'tytsjerksteradiel': 33,
    'opsterland': 30, 'achtkarspelen': 28, 'weststellingwerf': 27, 'ooststellingwerf': 26,
    'dantumadiel': 19, 'harlingen': 16, 'terschelling': 5, 'ameland': 4, 'schiermonnikoog': 1,
    'vlieland': 1,
    # Noord-Holland (CBS, 1 januari 2026). Bergen en Laren hebben de provincie in hun sleutel,
    # zoals het AD in het adres. Wijdemeren gaat per 1 januari 2027 op in Hilversum.
    'amsterdam': 942, 'haarlem': 169, 'haarlemmermeer': 167, 'zaanstad': 165, 'alkmaar': 113,
    'amstelveen': 96, 'purmerend': 96, 'hilversum': 95, 'dijk-en-waard': 91, 'hoorn': 76,
    'velsen': 70, 'gooise-meren': 61, 'den-helder': 57, 'hollands-kroon': 51, 'schagen': 49,
    'medemblik': 46, 'beverwijk': 43, 'huizen': 41, 'heemskerk': 40, 'castricum': 37,
    'edam-volendam': 37, 'aalsmeer': 33, 'diemen': 33, 'uithoorn': 32, 'bergen-nh': 30,
    'heemstede': 28, 'heiloo': 25, 'bloemendaal': 24, 'koggenland': 24, 'stede-broec': 22,
    'drechterland': 21, 'enkhuizen': 19, 'waterland': 18, 'zandvoort': 17, 'wormerland': 16,
    'ouder-amstel': 15, 'texel': 14, 'blaricum': 13, 'opmeer': 13, 'uitgeest': 13,
    'landsmeer': 12, 'laren-nh': 12, 'oostzaan': 10,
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


def _bron(site_id, naam, regio, soort, scrape_url, scrape, bereik, concern=None):
    bron = {
        'site_id': site_id, 'naam': naam, 'regio': regio, 'soort': soort,
        'scrape_url': scrape_url, 'scrape': scrape, 'bereik': bereik,
        'concern': concern or site_id,
    }
    bron['ritme'] = _ritme(bron)
    return bron


# ─────────────────────────── ritme: hoe vaak een bron wordt opgehaald ───────────────────────────
#
# Drie niveaus. Hoe vaker een lijst verandert en hoe groter het bereik, hoe vaker hij langskomt.
#   2u   elke ronde: de eigen sites en de dagbladpagina's waarvan de lijst het vaakst verandert, en
#        bij de omroepen van de pilot ook alles wat elders op 8u staat (VAAKST)
#   8u   om de ronde, vijf keer per dag, en bij krappe tijd minstens drie keer: de andere
#        dagbladpagina's, de lokale omroepen, het Leidsch Dagblad (zie MEDIAHUIS_WACHT) en een
#        paar online titels waarvan de lijst steeds anders is (WISSELEND) of die vaker iets nieuws
#        hebben dan twee keer per dag (OM_DE_RONDE)
#   24u  ongeveer twee keer per dag: huis-aan-huisbladen, weekkranten, alleen-online titels en
#        indebuurt; hun lijsten veranderen traag. Ook de dagbladpagina's van gemeenten waar de
#        lijst zelden verandert of meestal ontbreekt (TRAAG)
#
# Het archief van 14 tot en met 20 december 2026 liet zien dat indebuurt in vier van de vijf
# metingen dezelfde verhalen toonde (minder dan één nieuw verhaal per dag, ook in Den Haag en
# Rotterdam) en dat 48 gemeentepagina's minder dan anderhalf nieuw verhaal per dag kregen. Die
# gaan sinds 22 december 2026 twee keer per dag mee. Nagespeeld op die week had dat 14 van de 782
# verhalen in die lijsten gekost.
#
# Vuistregel sinds 25 december 2026, uit dezelfde week: vier of meer nieuwe verhalen per dag is
# elke ronde, anderhalf tot vier is om de ronde, minder is twee keer per dag. De eigen sites gaan
# altijd elke ronde mee. De omroepen die op 25 december 2026 of later bijkwamen hadden toen nog
# geen geschiedenis; hun bronnen staan voorlopig op het niveau van hun groep.
#
# Welke AD-pagina's snel of traag zijn komt uit het archief van 10 en 11 december 2026. Delft en
# Gouda kregen ruim acht nieuwe verhalen per dag in de lijst, evenveel als Den Haag en Rotterdam.
# Noordwijk, Hillegom, Teylingen, Oegstgeest en Voorschoten kregen er hooguit één per twee dagen.
# In Utrecht zijn de twee grootste steden snel; Renswoude en Rhenen hadden op 13 december geen
# lijst (het is het gebied van De Gelderlander) en staan daarom op traag. In Gelderland zijn
# Nijmegen, Arnhem en Apeldoorn snel; de rest volgt na een week meten.
#
# De niveaus zijn een ondergrens. Een ronde neemt eerst de snelle bronnen en vult de rest van zijn
# tijd (JL_DOEL_SECONDEN in main.py) met de andere bronnen, te beginnen bij wat het langst wacht
# in verhouding tot zijn niveau. Hoe sneller de bronnen gaan, hoe meer er dus per ronde meegaan en
# hoe vaker elke bron langskomt, zonder dat een ronde langer duurt dan de vier minuten die GitHub
# voor een besloten repo in rekening brengt (tot 13 december 2026 was dat drie minuten, met 113
# bronnen en een doel van 120 seconden).
SNEL = {
    'omroepwest_nl', 'denhaagfm_nl', 'rijnmond_nl', 'rtvutrecht_nl', 'gld_nl',
    'gelderlander_nijmegen', 'gelderlander_arnhem', 'stentor_apeldoorn',
    'omroepflevoland_nl', 'stentor_almere', 'oost_nl', 'stentor_zwolle', 'tubantia_enschede',
    'ad_rotterdam', 'ad_den_haag', 'ad_zoetermeer', 'ad_dordrecht',
    # Vier of meer nieuwe verhalen per dag in de week van 14 tot en met 20 december 2026. AD Leiden
    # had er 1,6 en staat sindsdien op het middelste niveau.
    'ad_alphen_aan_den_rijn', 'ad_westland', 'ad_veenendaal', 'ad_woerden', 'tubantia_almelo',
    'stentor_deventer', 'wos_nl',
    'ad_delft', 'ad_gouda', 'ad_utrecht', 'ad_amersfoort',
    # Zeeland, Groningen, Drenthe en Limburg (23 december 2026): de eigen sites, en de stad met
    # een volle lijst
    'omroepzeeland_nl', 'rtvnoord_nl', 'rtvdrenthe_nl', 'l1_nl', 'ad_groningen', 'ad_venlo',
    # Brabant (25 december 2026): de eigen site en de vijf grootste steden
    'omroepbrabant_nl', 'ed_eindhoven', 'ed_helmond', 'bd_tilburg', 'bd_den_bosch', 'bndestem_breda',
    # NH (25 december 2026): de twee eigen sites, en de twee stadspagina's met een volle lijst
    'nhnieuws_nl', 'at5_nl', 'parool_amsterdam', 'ad_haarlem',
}
# Bronnen die naar hun soort op het langzaamste niveau zouden komen maar op het middelste horen:
# de regionale kranten van Mediahuis. In Groningen, Drenthe en Limburg heeft DPG geen eigen
# krant en is dit de grootste concurrent. (Het bronnenonderzoek zette ze op twee keer per dag
# om tijd te sparen; drie keer per dag kost samen zo'n tien seconden per ronde meer.)
MIDDEN = {'leidschdagblad_nl', 'dvhn_nl', 'limburger_nl', 'lc_nl',
          'noordhollandsdagblad_nl'}
# En andersom: naar hun soort op het middelste niveau, maar één keer per dag is genoeg
TRAAG = {
    'ad_noordwijk', 'ad_hillegom', 'ad_teylingen', 'ad_oegstgeest', 'ad_voorschoten',
    'ad_renswoude', 'ad_rhenen',
    # De pagina's van De Gelderlander voor dezelfde twee gemeenten: een lijst van één of twee verhalen
    'gelderlander_renswoude', 'gelderlander_rhenen',
    # Minder dan anderhalf nieuw verhaal per dag in de week van 14 tot en met 20 december 2026
    'ad_alblasserdam', 'ad_bunnik', 'ad_eemnes', 'ad_hardinxveld_giessendam',
    'ad_hendrik_ido_ambacht', 'ad_ijsselstein', 'ad_katwijk', 'ad_krimpen_aan_den_ijssel',
    'ad_lansingerland', 'ad_leiderdorp', 'ad_lisse', 'ad_lopik', 'ad_oudewater', 'ad_rijswijk',
    'ad_woudenberg', 'ad_zeist', 'ad_zwijndrecht',
    'gelderlander_buren', 'gelderlander_culemborg', 'gelderlander_druten', 'gelderlander_duiven',
    'gelderlander_heumen', 'gelderlander_montferland', 'gelderlander_oost_gelre',
    'gelderlander_scherpenzeel', 'gelderlander_west_maas_en_waal', 'gelderlander_westervoort',
    'gelderlander_wijchen',
    'stentor_brummen', 'stentor_dronten', 'stentor_elburg', 'stentor_epe', 'stentor_ermelo',
    'stentor_hattem', 'stentor_heerde', 'stentor_nunspeet', 'stentor_oldebroek',
    'stentor_olst_wijhe', 'stentor_ommen', 'stentor_staphorst', 'stentor_steenwijkerland',
    'stentor_urk', 'stentor_voorst', 'stentor_zeewolde', 'stentor_zwartewaterland',
    'tubantia_borne', 'tubantia_tubbergen', 'tubantia_wierden',
    'rtvdordrecht_nl', 'eenzwolle_nl', 'ditistwee_nl',
    # Groningen, Drenthe en Limburg: de AD-pagina's die op 23 december 2026 één of twee verhalen
    # in de lijst hadden. Opnieuw bekijken na een week meten.
    'ad_het_hogeland', 'ad_oldambt', 'ad_pekela', 'ad_stadskanaal', 'ad_westerkwartier',
    'ad_westerwolde',
    'ad_aa_en_hunze', 'ad_borger_odoorn', 'ad_coevorden', 'ad_de_wolden', 'ad_emmen',
    'ad_hoogeveen', 'ad_midden_drenthe', 'ad_westerveld',
    'ad_beek_l', 'ad_beekdaelen', 'ad_beesel', 'ad_bergen_l', 'ad_brunssum',
    'ad_eijsden_margraten', 'ad_gennep', 'ad_gulpen_wittem', 'ad_heerlen',
    'ad_horst_aan_de_maas', 'ad_kerkrade', 'ad_maasgouw', 'ad_maastricht', 'ad_meerssen',
    'ad_roerdalen', 'ad_simpelveld', 'ad_stein_l', 'ad_vaals', 'ad_valkenburg_aan_de_geul',
    'ad_venray', 'ad_voerendaal', 'ad_weert',
    # Fryslân: één of twee verhalen op 23 december 2026
    'ad_achtkarspelen', 'ad_ameland', 'ad_de_fryske_marren', 'ad_heerenveen', 'ad_leeuwarden',
    'ad_schiermonnikoog', 'ad_smallingerland', 'ad_terschelling', 'ad_weststellingwerf',
    # De lijst van FRYN telt over een hele maand
    'fryn_nl',
    # NH: één of twee verhalen op 23 december 2026
    'ad_aalsmeer', 'ad_alkmaar', 'ad_amstelveen', 'ad_bergen_nh', 'ad_beverwijk', 'ad_blaricum',
    'ad_bloemendaal', 'ad_castricum', 'ad_diemen', 'ad_dijk_en_waard', 'ad_drechterland',
    'ad_edam_volendam', 'ad_enkhuizen', 'ad_gooise_meren', 'ad_haarlemmermeer', 'ad_heemskerk',
    'ad_heemstede', 'ad_hilversum', 'ad_hoorn', 'ad_huizen', 'ad_koggenland', 'ad_landsmeer',
    'ad_laren_nh', 'ad_medemblik', 'ad_oostzaan', 'ad_opmeer', 'ad_ouder_amstel', 'ad_purmerend',
    'ad_stede_broec', 'ad_texel', 'ad_uitgeest', 'ad_velsen', 'ad_waterland', 'ad_zaanstad',
    'ad_zandvoort',
    # Lokale omroepen met drie tot vijf verhalen, waarvan er op 25 december 2026 een of meer al
    # een week of langer in de lijst stonden
    'omroepzvl_nl', 'rtvslingeland_nl', 'rtvstichtsevecht_nl', '1zuid_nl', 'vrmg_nl',
    # Drie verhalen, geteld over zeven dagen (29 december 2026)
    'a1mediagroep_nl',
    # Drie of vier verhalen, waarvan er op 26 december 2026 een of meer al bijna een week in de lijst stonden
    'regio8_nl', 'omroeppenm_nl', 'omroephorstaandemaas_nl', 'streek44_nl',
}
UREN = {'2u': 2, '8u': 8, '24u': 24}
# Ook als er tijd over is hoeft een bron niet elke ronde mee: zoveel uur zit er minstens tussen
# twee keer ophalen. Voor de snelle bronnen geldt dat niet, die gaan altijd mee. Het middelste
# niveau gaat om de ronde mee: tot 25 december 2026 was dit 1,5 uur en ging het elke ronde mee
# zolang er tijd over was, vaker dan nodig is bij gemiddeld twee tot drie nieuwe verhalen per dag.
MIN_WACHT = {'8u': 3.5, '24u': 11}
# Voor de ochtendvergadering: in de ronde van 08:00 (Nederlandse tijd) gaat het middelste niveau ook
# mee als het pas om 06:00 aan de beurt was. Daarna loopt het weer om de vier uur: 12, 16, 20 en 0 uur.
OCHTEND_UUR = 8
OCHTEND_WACHT = 1.5
# Het Leidsch Dagblad zet in een verse browser vaak eerst een wachtpagina voor (in de eerste dag
# 8 van de 12 rondes). Daarom gaat het niet elke ronde mee maar hooguit om de vijfenhalf uur, ongeveer
# vier keer per dag. Bij een wachtpagina stopt de scraper na zes seconden en volgt aan het eind van de
# ronde één tweede poging, zoals tot 26 december 2026: van 22 tot en met 24 december kwam de lijst
# vier van de vijf keer pas bij die poging. Van 26 tot en met 29 december was hij uitgezet. De
# andere kranten van Mediahuis hebben dezelfde voorpagina en krijgen dezelfde regel: zie
# MIN_WACHT_BRON en ALTIJD_HERKANSEN onderaan, die uit het concern van de bron volgen.
MEDIAHUIS_WACHT = 5.5
# Titels die naar hun soort op het langzaamste niveau zouden komen, maar waarvan de lijst in de week
# van 14 tot en met 20 december 2026 bij elke meting (om de twaalf uur) anders was: Digitaal Dagblad
# en Almere De Zeeweek. Zij gaan om de ronde mee.
WISSELEND = {
    'dagblad010_nl', 'dagblad070_nl', 'barendrechtsdagblad_nl', 'ridderkerksdagblad_nl',
    'albrandswaardsdagblad_nl', 'zoetermeersdagblad_nl', 'voorburgsdagblad_nl', 'goudsdagblad_nl',
    'rijswijksdagblad_nl', 'almeredezeweek_nl',
    # 112Twente: op 26 december 2026 waren alle vijf de verhalen hooguit twee dagen oud
    '112twente_nl',
}
# Eén keer per dag is genoeg: ongeveer één nieuw verhaal per week, en ophalen duurde op 24 december
# 2026 gemiddeld twintig seconden
# De drie kleinere kranten van Mediahuis in Noord-Holland toonden in beide proefrondes van 25 december
# 2026 de wachtpagina; één keer per dag proberen is dan genoeg.
DAGELIJKS = {
    'denhaagcentraal_net', '112hm_nl',
    'haarlemsdagblad_nl', 'gooieneemlander_nl', 'ijmuidercourant_nl',
}
DAGELIJKS_WACHT = 23
# De omroepen van de pilot: hun bronnen van het middelste niveau gaan elke ronde mee, behalve de titels
# die het zelf niet verdragen (Mediahuis, DAGELIJKS). Dat zijn er 37 en het kost ongeveer 50 seconden
# per ronde. Eén regio erbij of eraf is alles wat er voor een volgende omroep nodig is.
VAAKST = {'west', 'rijnmond'}

# Trage bronnen van de pilot die minstens zo vaak iets nieuws hadden als wij langskwamen: twee keer per
# dag opgehaald, twee of meer nieuwe verhalen per dag (archief van 29 december 2026 tot en met 1 januari
# 2027). Die gaan om de ronde mee en niet elke ronde, want zo vaak verandert hun lijst niet. Vanaf
# 9 januari stelt ritme.py ze verder bij.
OM_DE_RONDE = {'haagsdagblad_nl', 'rotterdammerdagblad_nl', 'ad_rijswijk', 'eilandennieuws_nl', 'brielsnieuwsland_nl'}


def _ritme(bron):
    if bron['site_id'] in SNEL:
        return '2u'
    if bron['site_id'] in OM_DE_RONDE:
        return '8u'
    ritme = _gewoon_ritme(bron)
    if (ritme == '8u' and bron['regio'] in VAAKST and bron['concern'] != 'mediahuis'
            and bron['site_id'] not in DAGELIJKS):
        return '2u'
    return ritme


def _gewoon_ritme(bron):
    if bron['site_id'] in MIDDEN or bron['site_id'] in WISSELEND:
        return '8u'
    if bron['site_id'] in TRAAG or bron['soort'] in ('krant', 'online', 'indebuurt'):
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

# Nagekeken in de browser op 13 december 2026: alle 26 pagina's bestaan. Bunschoten heet bij het
# AD Bunschoten-Spakenburg.
AD_UTRECHT = [
    ('utrecht', 'Utrecht'), ('amersfoort', 'Amersfoort'), ('veenendaal', 'Veenendaal'),
    ('zeist', 'Zeist'), ('nieuwegein', 'Nieuwegein'), ('stichtse-vecht', 'Stichtse Vecht'),
    ('vijfheerenlanden', 'Vijfheerenlanden'), ('woerden', 'Woerden'), ('houten', 'Houten'),
    ('utrechtse-heuvelrug', 'Utrechtse Heuvelrug'), ('soest', 'Soest'),
    ('de-ronde-venen', 'De Ronde Venen'), ('de-bilt', 'De Bilt'), ('ijsselstein', 'IJsselstein'),
    ('leusden', 'Leusden'), ('baarn', 'Baarn'), ('wijk-bij-duurstede', 'Wijk bij Duurstede'),
    ('bunschoten-spakenburg', 'Bunschoten-Spakenburg'), ('rhenen', 'Rhenen'),
    ('bunnik', 'Bunnik'), ('woudenberg', 'Woudenberg'), ('lopik', 'Lopik'),
    ('montfoort', 'Montfoort'), ('oudewater', 'Oudewater'), ('eemnes', 'Eemnes'),
    ('renswoude', 'Renswoude'),
]

INDEBUURT_WEST = [('den-haag', 'Den Haag'), ('zoetermeer', 'Zoetermeer'), ('leiden', 'Leiden'),
                  ('delft', 'Delft'), ('gouda', 'Gouda')]
INDEBUURT_RIJNMOND = [('rotterdam', 'Rotterdam'), ('dordrecht', 'Dordrecht'),
                      ('schiedam', 'Schiedam'), ('vlaardingen', 'Vlaardingen')]
# De enige vier edities in de provincie. Die van Utrecht heeft een nieuwere opmaak dan de rest
# (zie indebuurt_stad.py).
INDEBUURT_UTRECHT = [('utrecht', 'Utrecht'), ('amersfoort', 'Amersfoort'),
                     ('veenendaal', 'Veenendaal'), ('woerden', 'Woerden')]

# De artikelpagina van Omroep West toont vier items in de zijbalk, de homepage maar drie.
OMROEPWEST_ARTIKEL = (
    'https://www.omroepwest.nl/nieuws/3315939/'
    'extra-cameratoezicht-met-oud-en-nieuw-in-delft'
)


# De Gelderlander en de Stentor zijn van dezelfde uitgever als het AD en hebben dezelfde
# gemeentepagina's met hetzelfde blok. Nagekeken op 13 december 2026. De Gelderlander heeft voor
# 39 van de 51 Gelderse gemeenten een pagina met lijst; Rozendaal heeft een pagina zonder lijst.
# De elf gemeenten op de Noord-Veluwe hebben alleen bij de Stentor een pagina. Apeldoorn,
# Zutphen, Brummen en Lochem staan bij allebei, met een eigen lijst die deels overlapt; ze
# horen bij de Stentor, dus die pagina telt en die van De Gelderlander gaat niet mee.
GELDERLANDER = [
    ('nijmegen', 'Nijmegen'), ('arnhem', 'Arnhem'), ('ede', 'Ede'),
    ('barneveld', 'Barneveld'), ('doetinchem', 'Doetinchem'), ('west-betuwe', 'West Betuwe'),
    ('overbetuwe', 'Overbetuwe'), ('lingewaard', 'Lingewaard'),
    ('zevenaar', 'Zevenaar'), ('berkelland', 'Berkelland'), ('rheden', 'Rheden'),
    ('tiel', 'Tiel'), ('wijchen', 'Wijchen'), ('wageningen', 'Wageningen'),
    ('oude-ijsselstreek', 'Oude IJsselstreek'), ('montferland', 'Montferland'),
    ('berg-en-dal', 'Berg en Dal'), ('bronckhorst', 'Bronckhorst'), ('renkum', 'Renkum'), ('culemborg', 'Culemborg'), ('oost-gelre', 'Oost Gelre'),
    ('zaltbommel', 'Zaltbommel'), ('winterswijk', 'Winterswijk'), ('aalten', 'Aalten'),
    ('buren', 'Buren'), ('beuningen', 'Beuningen'), ('maasdriel', 'Maasdriel'),
    ('duiven', 'Duiven'), ('neder-betuwe', 'Neder-Betuwe'), ('west-maas-en-waal', 'West Maas en Waal'), ('druten', 'Druten'), ('heumen', 'Heumen'),
    ('westervoort', 'Westervoort'), ('doesburg', 'Doesburg'), ('scherpenzeel', 'Scherpenzeel'),
]

STENTOR_GELDERLAND = [
    ('apeldoorn', 'Apeldoorn'), ('harderwijk', 'Harderwijk'), ('zutphen', 'Zutphen'),
    ('nijkerk', 'Nijkerk'), ('lochem', 'Lochem'), ('epe', 'Epe'), ('ermelo', 'Ermelo'),
    ('nunspeet', 'Nunspeet'), ('voorst', 'Voorst'), ('elburg', 'Elburg'),
    ('oldebroek', 'Oldebroek'), ('putten', 'Putten'), ('brummen', 'Brummen'),
    ('heerde', 'Heerde'), ('hattem', 'Hattem'),
]
# Veenendaal, Rhenen en Renswoude liggen in de provincie Utrecht maar zijn gebied van De
# Gelderlander. Het AD heeft voor Rhenen en Renswoude een pagina zonder lijst, De Gelderlander
# heeft er wel een (13 december 2026: 2 en 1 verhalen, Veenendaal 5).
GELDERLANDER_UTRECHT = [('veenendaal', 'Veenendaal'), ('rhenen', 'Rhenen'), ('renswoude', 'Renswoude')]

# Flevoland en Overijssel (13 december 2026). De Stentor heeft alle zes Flevolandse gemeenten en
# in Overijssel alles buiten Twente. Tubantia heeft de veertien Twentse gemeenten; vijf daarvan
# (Almelo, Enschede, Hengelo, Hellendoorn en Rijssen-Holten) staan ook bij de Stentor, maar ze
# horen bij Tubantia en gaan dus alleen daar mee.
STENTOR_FLEVOLAND = [('almere', 'Almere'), ('lelystad', 'Lelystad'), ('noordoostpolder', 'Noordoostpolder'),
                     ('dronten', 'Dronten'), ('zeewolde', 'Zeewolde'), ('urk', 'Urk')]
STENTOR_OOST = [
    ('zwolle', 'Zwolle'), ('deventer', 'Deventer'), ('hardenberg', 'Hardenberg'), ('kampen', 'Kampen'),
    ('steenwijkerland', 'Steenwijkerland'), ('raalte', 'Raalte'), ('dalfsen', 'Dalfsen'),
    ('zwartewaterland', 'Zwartewaterland'), ('olst-wijhe', 'Olst-Wijhe'), ('ommen', 'Ommen'),
    ('staphorst', 'Staphorst'),
]
TUBANTIA = [
    ('enschede', 'Enschede'), ('hengelo', 'Hengelo'), ('almelo', 'Almelo'),
    ('rijssen-holten', 'Rijssen-Holten'), ('hellendoorn', 'Hellendoorn'),
    ('hof-van-twente', 'Hof van Twente'), ('twenterand', 'Twenterand'), ('oldenzaal', 'Oldenzaal'),
    ('dinkelland', 'Dinkelland'), ('borne', 'Borne'), ('wierden', 'Wierden'),
    ('haaksbergen', 'Haaksbergen'), ('losser', 'Losser'), ('tubbergen', 'Tubbergen'),
]
INDEBUURT_OOST = [('enschede', 'Enschede'), ('zwolle', 'Zwolle'), ('deventer', 'Deventer'),
                  ('hengelo', 'Hengelo'), ('almelo', 'Almelo')]

# De vijf edities in Gelderland, allemaal met de oude opmaak (13 december 2026)
INDEBUURT_GELDERLAND = [('nijmegen', 'Nijmegen'), ('apeldoorn', 'Apeldoorn'), ('arnhem', 'Arnhem'),
                        ('ede', 'Ede'), ('doetinchem', 'Doetinchem')]


# ─────────────────────────── Zeeland, Groningen, Drenthe en Limburg ───────────────────────────
#
# Aangesloten op 23 december 2026, na het bronnenonderzoek van 22 en 23 december. Elke lijst is
# toen één keer in de browser bekeken. Gemeenten zonder lijst op de dagbladpagina staan er niet
# in: Eemsdelta en Veendam (Groningen), Noordenveld (Drenthe) en Mook en Middelaar (Limburg).
#
# Zeeland: de PZC heeft voor alle dertien gemeenten een pagina met een lijst, overal even lang
# als of langer dan die van het AD.
PZC = [
    ('terneuzen', 'Terneuzen'), ('middelburg', 'Middelburg'), ('vlissingen', 'Vlissingen'),
    ('goes', 'Goes'), ('schouwen-duiveland', 'Schouwen-Duiveland'), ('hulst', 'Hulst'),
    ('tholen', 'Tholen'), ('borsele', 'Borsele'), ('reimerswaal', 'Reimerswaal'),
    ('sluis', 'Sluis'), ('veere', 'Veere'), ('kapelle', 'Kapelle'),
    ('noord-beveland', 'Noord-Beveland'),
]
INDEBUURT_ZEELAND = [('middelburg', 'Middelburg'), ('vlissingen', 'Vlissingen')]
# In het noorden en in Limburg heeft DPG geen regionale krant; daar is er alleen de pagina van
# het AD, buiten de steden vaak met één of twee verhalen (zie TRAAG).
AD_NOORD = [
    ('groningen', 'Groningen'), ('westerkwartier', 'Westerkwartier'),
    ('midden-groningen', 'Midden-Groningen'), ('het-hogeland', 'Het Hogeland'),
    ('oldambt', 'Oldambt'), ('stadskanaal', 'Stadskanaal'), ('westerwolde', 'Westerwolde'),
    ('pekela', 'Pekela'),
]
INDEBUURT_NOORD = [('groningen', 'Groningen')]
AD_DRENTHE = [
    ('emmen', 'Emmen'), ('assen', 'Assen'), ('hoogeveen', 'Hoogeveen'), ('meppel', 'Meppel'),
    ('coevorden', 'Coevorden'), ('tynaarlo', 'Tynaarlo'), ('midden-drenthe', 'Midden-Drenthe'),
    ('aa-en-hunze', 'Aa en Hunze'), ('borger-odoorn', 'Borger-Odoorn'),
    ('de-wolden', 'De Wolden'), ('westerveld', 'Westerveld'),
]
# Beek, Bergen en Stein heten bij het AD beek-l, bergen-l en stein-l; die sleutel staat ook in INWONERS
AD_LIMBURG = [
    ('maastricht', 'Maastricht'), ('venlo', 'Venlo'), ('sittard-geleen', 'Sittard-Geleen'),
    ('heerlen', 'Heerlen'), ('roermond', 'Roermond'), ('weert', 'Weert'), ('kerkrade', 'Kerkrade'),
    ('peel-en-maas', 'Peel en Maas'), ('horst-aan-de-maas', 'Horst aan de Maas'),
    ('venray', 'Venray'), ('landgraaf', 'Landgraaf'), ('beekdaelen', 'Beekdaelen'),
    ('leudal', 'Leudal'), ('echt-susteren', 'Echt-Susteren'), ('brunssum', 'Brunssum'),
    ('eijsden-margraten', 'Eijsden-Margraten'), ('stein-l', 'Stein'), ('maasgouw', 'Maasgouw'),
    ('roerdalen', 'Roerdalen'), ('gennep', 'Gennep'), ('meerssen', 'Meerssen'),
    ('nederweert', 'Nederweert'), ('beek-l', 'Beek'),
    ('valkenburg-aan-de-geul', 'Valkenburg aan de Geul'), ('beesel', 'Beesel'),
    ('gulpen-wittem', 'Gulpen-Wittem'), ('bergen-l', 'Bergen (L)'), ('voerendaal', 'Voerendaal'),
    ('simpelveld', 'Simpelveld'), ('vaals', 'Vaals'),
]
# Voor het bereik van een krant die een hele provincie bedient
GRONINGEN = ('groningen', 'westerkwartier', 'midden-groningen', 'het-hogeland', 'eemsdelta',
             'oldambt', 'stadskanaal', 'veendam', 'westerwolde', 'pekela')
DRENTHE = ('emmen', 'assen', 'hoogeveen', 'meppel', 'coevorden', 'tynaarlo', 'midden-drenthe',
           'noordenveld', 'aa-en-hunze', 'borger-odoorn', 'de-wolden', 'westerveld')
LIMBURG = tuple(sleutel for sleutel, _ in AD_LIMBURG) + ('mook-en-middelaar',)


# ─────────────────────────── Brabant en Fryslân ───────────────────────────
#
# Aangesloten op 25 december 2026, uit hetzelfde bronnenonderzoek. In Brabant verdelen drie
# kranten van DPG de provincie; elke gemeente staat bij de krant van haar gebied. Voor Someren
# heeft het Eindhovens Dagblad geen lijst en het AD wel, en het Land van Cuijk hoort bij De
# Gelderlander.
ED = [
    ('eindhoven', 'Eindhoven'), ('helmond', 'Helmond'), ('veldhoven', 'Veldhoven'),
    ('geldrop-mierlo', 'Geldrop-Mierlo'), ('deurne', 'Deurne'), ('best', 'Best'),
    ('gemert-bakel', 'Gemert-Bakel'), ('valkenswaard', 'Valkenswaard'), ('laarbeek', 'Laarbeek'),
    ('nuenen-gerwen-en-nederwetten', 'Nuenen'), ('bladel', 'Bladel'),
    ('cranendonck', 'Cranendonck'), ('eersel', 'Eersel'), ('oirschot', 'Oirschot'),
    ('bergeijk', 'Bergeijk'), ('son-en-breugel', 'Son en Breugel'), ('waalre', 'Waalre'),
    ('asten', 'Asten'), ('heeze-leende', 'Heeze-Leende'),
    ('reusel-de-mierden', 'Reusel-De Mierden'),
]
BD = [
    ('tilburg', 'Tilburg'), ('den-bosch', 'Den Bosch'), ('oss', 'Oss'),
    ('meierijstad', 'Meierijstad'), ('maashorst', 'Maashorst'), ('waalwijk', 'Waalwijk'),
    ('heusden', 'Heusden'), ('boxtel', 'Boxtel'), ('bernheze', 'Bernheze'),
    ('oisterwijk', 'Oisterwijk'), ('vught', 'Vught'),
    ('sint-michielsgestel', 'Sint-Michielsgestel'), ('goirle', 'Goirle'),
    ('loon-op-zand', 'Loon op Zand'), ('hilvarenbeek', 'Hilvarenbeek'), ('boekel', 'Boekel'),
]
BNDESTEM = [
    ('breda', 'Breda'), ('roosendaal', 'Roosendaal'), ('bergen-op-zoom', 'Bergen op Zoom'),
    ('altena', 'Altena'), ('oosterhout', 'Oosterhout'), ('etten-leur', 'Etten-Leur'),
    ('moerdijk', 'Moerdijk'), ('halderberge', 'Halderberge'), ('dongen', 'Dongen'),
    ('drimmelen', 'Drimmelen'), ('gilze-en-rijen', 'Gilze en Rijen'),
    ('steenbergen', 'Steenbergen'), ('rucphen', 'Rucphen'), ('zundert', 'Zundert'),
    ('geertruidenberg', 'Geertruidenberg'), ('woensdrecht', 'Woensdrecht'),
    ('alphen-chaam', 'Alphen-Chaam'), ('baarle-nassau', 'Baarle-Nassau'),
]
AD_BRABANT = [('someren', 'Someren')]
GELDERLANDER_BRABANT = [('land-van-cuijk', 'Land van Cuijk')]
INDEBUURT_BRABANT = [
    ('eindhoven', 'Eindhoven'), ('tilburg', 'Tilburg'), ('breda', 'Breda'),
    ('den-bosch', 'Den Bosch'), ('helmond', 'Helmond'), ('bergen-op-zoom', 'Bergen op Zoom'),
]
# Zes Friese gemeenten hebben op 23 december 2026 een AD-pagina zonder lijst: Dantumadiel,
# Harlingen, Opsterland, Tytsjerksteradiel, Vlieland en Waadhoeke. De lokale sites vullen dat
# deels aan.
AD_FRYSLAN = [
    ('leeuwarden', 'Leeuwarden'), ('sudwest-fryslan', 'Súdwest-Fryslân'),
    ('smallingerland', 'Smallingerland'), ('de-fryske-marren', 'De Fryske Marren'),
    ('heerenveen', 'Heerenveen'), ('noardeast-fryslan', 'Noardeast-Fryslân'),
    ('achtkarspelen', 'Achtkarspelen'), ('weststellingwerf', 'Weststellingwerf'),
    ('ooststellingwerf', 'Ooststellingwerf'), ('terschelling', 'Terschelling'),
    ('ameland', 'Ameland'), ('schiermonnikoog', 'Schiermonnikoog'),
]
FRYSLAN = tuple(sleutel for sleutel, _ in AD_FRYSLAN) + (
    'waadhoeke', 'tytsjerksteradiel', 'opsterland', 'dantumadiel', 'harlingen', 'vlieland')

# ─────────────────────────── NH ───────────────────────────
#
# Aangesloten op 25 december 2026. Alle gemeenten behalve Wijdemeren hebben een AD-pagina met een
# lijst, meestal van één of twee verhalen (zie TRAAG). Voor Amsterdam telt Het Parool, dat een
# eigen blok "Best gelezen" heeft (zie platforms.parool).
AD_NH = [
    ('haarlem', 'Haarlem'), ('haarlemmermeer', 'Haarlemmermeer'), ('zaanstad', 'Zaanstad'),
    ('alkmaar', 'Alkmaar'), ('amstelveen', 'Amstelveen'), ('purmerend', 'Purmerend'),
    ('hilversum', 'Hilversum'), ('dijk-en-waard', 'Dijk en Waard'), ('hoorn', 'Hoorn'),
    ('velsen', 'Velsen'), ('gooise-meren', 'Gooise Meren'), ('den-helder', 'Den Helder'),
    ('hollands-kroon', 'Hollands Kroon'), ('schagen', 'Schagen'), ('medemblik', 'Medemblik'),
    ('beverwijk', 'Beverwijk'), ('huizen', 'Huizen'), ('heemskerk', 'Heemskerk'),
    ('castricum', 'Castricum'), ('edam-volendam', 'Edam-Volendam'), ('aalsmeer', 'Aalsmeer'),
    ('diemen', 'Diemen'), ('uithoorn', 'Uithoorn'), ('bergen-nh', 'Bergen (NH)'),
    ('heemstede', 'Heemstede'), ('heiloo', 'Heiloo'), ('bloemendaal', 'Bloemendaal'),
    ('koggenland', 'Koggenland'), ('stede-broec', 'Stede Broec'),
    ('drechterland', 'Drechterland'), ('enkhuizen', 'Enkhuizen'), ('waterland', 'Waterland'),
    ('zandvoort', 'Zandvoort'), ('wormerland', 'Wormerland'), ('ouder-amstel', 'Ouder-Amstel'),
    ('texel', 'Texel'), ('blaricum', 'Blaricum'), ('opmeer', 'Opmeer'), ('uitgeest', 'Uitgeest'),
    ('landsmeer', 'Landsmeer'), ('laren-nh', 'Laren (NH)'), ('oostzaan', 'Oostzaan'),
]
INDEBUURT_NH = [('amsterdam', 'Amsterdam'), ('haarlem', 'Haarlem')]
# De edities van Rodi: het stuk in het adres, de naam en de gemeente. Twee edities zijn een deel
# van Amsterdam; het getal is het inwonertal van dat stadsdeel, in duizendtallen.
RODI_NH = [
    ('alkmaar', 'Alkmaar', 'alkmaar'), ('amsterdam-nieuw-west', 'Amsterdam Nieuw-West', 170),
    ('amsterdam-noord', 'Amsterdam-Noord', 110), ('bergen', 'Bergen', 'bergen-nh'),
    ('beverwijk', 'Beverwijk', 'beverwijk'), ('castricum', 'Castricum', 'castricum'),
    ('denhelder', 'Den Helder', 'den-helder'), ('dijkenwaard', 'Dijk en Waard', 'dijk-en-waard'),
    ('drechterland', 'Drechterland', 'drechterland'),
    ('edam-volendam', 'Edam-Volendam', 'edam-volendam'), ('enkhuizen', 'Enkhuizen', 'enkhuizen'),
    ('haarlem', 'Haarlem', 'haarlem'), ('haarlemmermeer', 'Haarlemmermeer', 'haarlemmermeer'),
    ('heemskerk', 'Heemskerk', 'heemskerk'), ('heiloo', 'Heiloo', 'heiloo'),
    ('hollandskroon', 'Hollands Kroon', 'hollands-kroon'), ('hoorn', 'Hoorn', 'hoorn'),
    ('koggenland', 'Koggenland', 'koggenland'), ('landsmeer', 'Landsmeer', 'landsmeer'),
    ('medemblik', 'Medemblik', 'medemblik'), ('oostzaan', 'Oostzaan', 'oostzaan'),
    ('opmeer', 'Opmeer', 'opmeer'), ('purmerend', 'Purmerend', 'purmerend'),
    ('schagen', 'Schagen', 'schagen'), ('stedebroec', 'Stede Broec', 'stede-broec'),
    ('uitgeest', 'Uitgeest', 'uitgeest'), ('waterland', 'Waterland', 'waterland'),
    ('wormerland', 'Wormerland', 'wormerland'), ('zaanstad', 'Zaanstad', 'zaanstad'),
]
NOORD_HOLLAND_NOORD = (
    'alkmaar', 'dijk-en-waard', 'hoorn', 'den-helder', 'hollands-kroon', 'schagen', 'medemblik',
    'bergen-nh', 'castricum', 'heiloo', 'koggenland', 'stede-broec', 'drechterland', 'enkhuizen',
    'texel', 'opmeer', 'uitgeest', 'zaanstad', 'purmerend', 'edam-volendam', 'waterland',
    'wormerland', 'landsmeer', 'oostzaan')

# De dagbladen van DPG Media met gemeentepagina's: voorvoegsel van de site_id, korte naam in de
# kop van een blok ('AD Delft', 'DG Nijmegen'; 'De Gelderlander Nijmegen' past daar niet) en het
# domein.
DPG_TITELS = {
    'ad': ('AD', 'ad.nl'),
    'gelderlander': ('DG', 'gelderlander.nl'),
    'stentor': ('Stentor', 'destentor.nl'),
    'tubantia': ('Tubantia', 'tubantia.nl'),
    'ed': ('ED', 'ed.nl'),
    'bd': ('BD', 'bd.nl'),
    'bndestem': ('BN DeStem', 'bndestem.nl'),
    'pzc': ('PZC', 'pzc.nl'),
}

# Onder welke uitgever een verhaal ontdubbeld wordt. Titels die kopij en artikelnummers delen en
# samen op één bord staan krijgen dezelfde: een verhaal dat bij allebei in een lijst staat telt
# dan als één verhaal, met het adres van de site waar het het laatst gezien is. Eén groep per
# bord. Het AD houdt op de borden van West, Rijnmond en Utrecht zijn eigen uitgever: zo verwijst
# een verhaal daar altijd naar ad.nl.
AD_NL = 'ad_nl'
DPG_OOST = 'dpg_oost'                  # De Gelderlander, de Stentor en Tubantia
DPG_ZUID = 'dpg_zuid'                  # ED, BD en BN DeStem, voor het bord van Brabant
DPG_ZEELAND = 'dpg_zeeland'            # PZC en de AD-pagina's op het bord van Zeeland
DPG_NOORDHOLLAND = 'dpg_noordholland'  # Het Parool en de AD-pagina's op het bord van NH


def _gemeente(regel):
    """Een regel uit een lijst met gemeentepagina's: (slug, naam) of (slug, naam, sleutel).

    De slug is het stuk in het adres van de site. De sleutel bepaalt de site_id en het
    inwonertal (INWONERS) en is alleen nodig als de slug niet uniek is: Bergen bestaat in
    Noord-Holland en in Limburg, dus ('bergen', 'Bergen', 'bergen-nh') en ('bergen', 'Bergen',
    'bergen-l')."""
    slug, naam, *rest = regel
    return slug, naam, (rest[0] if rest else slug)


def _dpg(regio, lijst, titel, uitgever):
    """De gemeentepagina's van een DPG-titel (zie DPG_TITELS). Ze tellen als soort 'ad': zelfde
    opbouw, zelfde gewicht, zelfde ritme."""
    kort, domein = DPG_TITELS[titel]
    for slug, naam, sleutel in map(_gemeente, lijst):
        site_id = f"{titel}_{sleutel.replace('-', '_')}"
        url = f'https://www.{domein}/{slug}'
        yield _bron(site_id, f'{kort} {naam}', regio, 'ad', url,
                    ad_gemeente.maak_scraper(site_id, f'{kort} {naam}', url, uitgever=uitgever),
                    _bereik('ad', sleutel), concern='dpg')


def _ad(regio, lijst):
    return _dpg(regio, lijst, 'ad', AD_NL)


def _stentor(regio, lijst):
    return _dpg(regio, lijst, 'stentor', DPG_OOST)


def _tubantia(regio, lijst):
    return _dpg(regio, lijst, 'tubantia', DPG_OOST)


def _gelderlander(regio, lijst):
    return _dpg(regio, lijst, 'gelderlander', DPG_OOST)


def _indebuurt(regio, lijst):
    # indebuurt is van DPG Media
    for slug, naam, sleutel in map(_gemeente, lijst):
        site_id = 'indebuurt_' + sleutel.replace('-', '_')
        yield _bron(site_id, f'indebuurt {naam}', regio, 'indebuurt',
                    f'https://indebuurt.nl/{slug}',
                    indebuurt_stad.maak_scraper(site_id, f'indebuurt {naam}', slug),
                    _bereik('indebuurt', sleutel), concern='dpg')


def _mediahuis(site_id, naam, regio, domein, *gebied, gewicht='dagblad'):
    """De voorpagina van een regionale krant van Mediahuis (sites/mediahuis.py). Een stadssite op
    hetzelfde platform (Sikkom) telt lichter dan een betaalde krant: geef dan een ander gewicht."""
    url = f'https://www.{domein}'
    return _bron(site_id, naam, regio, 'krant', url, mediahuis.maak_scraper(site_id, naam, url),
                 _bereik(gewicht, *gebied), concern='mediahuis')


def _regiogroei(site_id, regio, scrape_url=None, uitgever='regiogroei', alleen_met_kop=False):
    """Een eigen site op het platform van Regiogroei. Naam en adres komen uit regios.py. Eigen
    sites staan altijd vooraan; hun bereik doet voor de volgorde niet mee.

    De eerste zes omroepen delen de uitgever 'regiogroei': hun verhalen worden ontdubbeld op die
    naam plus het artikelnummer. Elke omroep nummert zelf, dus twee omroepen kunnen hetzelfde
    nummer hebben; de omroepen van 23 december 2026 krijgen daarom elk een eigen uitgever. De
    eerste zes omzetten zou hun verhalen in de database een nieuw nummer geven en staat nog open.

    Met `alleen_met_kop` leest de scraper alleen het blok met de kop "Meest gelezen" en nooit
    een ander blok van de pagina (zie sites/regiogroei_omroep.py)."""
    site = regios.eigen_site(site_id)
    return _bron(site_id, site['naam'], regio, 'eigen', scrape_url or site['basis'],
                 regiogroei_omroep.maak_scraper(site_id, site['naam'], site['basis'],
                                                scrape_url=scrape_url, uitgever=uitgever,
                                                alleen_met_kop=alleen_met_kop), 0)


# ─────────────────────────── lokale titels ───────────────────────────

def _pubble(site_id, naam, regio, url, *gebied, uitgever=None, concern=None, via_artikel=False):
    """Een huis-aan-huistitel op het Pubble-platform (Rodi, Het Kontakt en de MostRead-titels).
    `uitgever` is voor titels die één reeks artikelnummers delen. Is dat niet nagekeken maar horen
    ze wel bij dezelfde keten, geef dan alleen `concern`: dan zijn ze samen uit te zetten."""
    return _bron(site_id, naam, regio, 'krant', url, maak_scraper(
        site_id, naam, url, platforms.pubble, uitgever=uitgever,
        id_patroon=platforms.PUBBLE_ID, sectie=platforms.pubble_sectie,
        via_artikel=platforms.pubble_artikelen if via_artikel else None,
    ), _bereik('huisaanhuis', *gebied), concern=concern or uitgever)


def _rodi(editie, naam, regio, *gebied):
    # Alle Rodi-edities delen één reeks artikelnummers: hetzelfde verhaal in twee edities
    # telt dan als één verhaal in twee lijsten.
    return _pubble(f"rodi_{editie.replace('-', '_')}", f'Rodi {naam}', regio,
                   f'https://www.rodi.nl/{editie}', *gebied, uitgever='rodi')


def _bdu(site_id, naam, domein, *gebied, regio='utrecht', via_artikel=False):
    # De titels van BDU delen één reeks artikelnummers, net als Rodi.
    return _pubble(site_id, naam, regio, f'https://www.{domein}/', *gebied, uitgever='bdu',
                   via_artikel=via_artikel)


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
    ), _bereik('online', *gebied), concern='digitaaldagblad')


def _lokaal24(site_id, naam, domein, gemeente):
    url = f'https://{domein}/'
    return _bron(site_id, naam, 'rijnmond', 'online', url,
                 maak_scraper(site_id, naam, url, platforms.lokaal24),
                 _bereik('online', gemeente), concern='lokaal24')


def _los(site_id, naam, regio, soort, url, vind, gewicht, *gebied, concern=None, **opties):
    return _bron(site_id, naam, regio, soort, url,
                 maak_scraper(site_id, naam, url, vind, **opties), _bereik(gewicht, *gebied),
                 concern=concern or opties.get('uitgever'))


def _nieuwsnl(plaats, naam, regio, *gebied):
    """Een plaatselijke site van Nieuws.nl. De lijst staat alleen op artikelpagina's. De sites delen
    landelijke kopij; die telt per site apart, net als bij Digitaal Dagblad."""
    site_id = f"nieuwsnl_{plaats.replace('-', '_')}"
    return _los(site_id, f'Nieuws.nl {naam}', regio, 'online', f'https://{plaats}.nieuws.nl/',
                platforms.nieuws_nl, 'online', *gebied, concern='nieuwsnl',
                via_artikel=platforms.nieuws_nl_artikelen,
                te_oud=platforms.nieuws_nl_te_oud, sectie=platforms.eerste_padstuk)


def _xyto(site_id, naam, regio, *gebied):
    """Een plaatselijk dagblad van XYTO. Van de ruim negentig sites staan hier alleen die van grotere
    plaatsen: bij de kleine plaatsen bestaat de lijst bijna helemaal uit gedeelde stukken. Die worden
    overgeslagen (platforms.XYTO_GEDEELD)."""
    return _los(site_id, naam, regio, 'online', f"https://www.{site_id.replace('_nl', '.nl')}/",
                platforms.xyto_dagblad, 'online', *gebied, concern='xyto', sectie=platforms.eerste_padstuk)


def _112nederland(site_id, naam, regio, url, *gebied):
    """Een provinciale 112-site met dezelfde opbouw als NoorderNieuws: de lijst staat alleen op
    artikelpagina's. `gebied` is een paar grote gemeenten en niet de hele provincie, anders kwam zo'n
    site op het bord boven de krant van de grootste stad te staan."""
    return _los(site_id, naam, regio, 'online', url, platforms.noorder_nieuws, 'online', *gebied,
                concern='112nederland', via_artikel=platforms.nederland_112_artikelen)


def _streekomroep(site_id, naam, regio, *gebied):
    """Een lokale omroep op hetzelfde platform als RTV Dordrecht, met drie verhalen in de lijst."""
    return _los(site_id, naam, regio, 'lokaal', f"https://www.{site_id.replace('_nl', '.nl')}/",
                platforms.rtv_dordrecht, 'omroep', *gebied)


def _lokaal_west():
    return [
        _mediahuis('leidschdagblad_nl', 'Leidsch Dagblad', 'west', 'leidschdagblad.nl',
                   'leiden', 'leiderdorp', 'oegstgeest', 'voorschoten', 'katwijk'),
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
        # Gevonden bij de tweede ronde langs de lokale sites (13 december 2026)
        _pubble('lissernieuws_nl', 'LisserNieuws', 'west', 'https://www.lissernieuws.nl/', 'lisse'),
        _pubble('dewassenaarsekrant_nl', 'De Wassenaarse Krant', 'west',
                'https://www.dewassenaarsekrant.nl/', 'wassenaar'),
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

        # 112-nieuws uit Hollands Midden. De lijst telt over weken en verandert dus traag
        _los('112hm_nl', '112HM', 'west', 'online', 'https://112hm.nl/', platforms.hollands_midden_112,
             'online', 'gouda', 'alphen-aan-den-rijn', 'leiden', 'bodegraven-reeuwijk', 'waddinxveen',
             'zuidplas', 'krimpenerwaard'),
        # Gevonden op 26 december 2026
        _xyto('haagsdagblad_nl', 'Haags Dagblad', 'west', 'den-haag'),
        # Gevonden op 30 december 2026. In deze gemeenten was er nog geen eigen plaatselijke titel
        _pubble('allesoverkatwijk_nl', 'Alles over Katwijk', 'west', 'https://www.allesoverkatwijk.nl/', 'katwijk'),
        _pubble('hartvanzuidplas_nl', 'Hart van Zuidplas', 'west', 'https://www.hartvanzuidplas.nl/',
                'zuidplas', concern='hartvan'),
        _pubble('hartvanwaddinxveen_nl', 'Hart van Waddinxveen', 'west', 'https://www.hartvanwaddinxveen.nl/',
                'waddinxveen', concern='hartvan'),
    ]


def _lokaal_rijnmond():
    return [
        _los('rtvdordrecht_nl', 'RTV Dordrecht', 'rijnmond', 'lokaal', 'https://www.rtvdordrecht.nl/',
             platforms.rtv_dordrecht, 'omroep', 'dordrecht'),
        # Zelfde platform als RTV Dordrecht; de lokale omroep van Voorne-Putten
        _los('linqmedia_nl', 'LINQ Media', 'rijnmond', 'lokaal', 'https://www.linqmedia.nl/voorne-putten',
             platforms.rtv_dordrecht, 'omroep', 'nissewaard', 'voorne-aan-zee'),
        _los('omroeparchipel_nl', 'Omroep Archipel', 'rijnmond', 'lokaal', 'https://omroeparchipel.nl/',
             platforms.omroep_archipel, 'omroep', 'goeree-overflakkee', id_patroon=r'/(\d+)/?$'),
        # Twee is de lokale omroep van Vlaardingen en Schiedam (voorheen Schie); "Meest bekeken"
        _los('ditistwee_nl', 'Twee', 'rijnmond', 'lokaal', 'https://ditistwee.nl/',
             platforms.twee, 'omroep', 'vlaardingen', 'schiedam', id_patroon=r'/nieuws/(\d+)/'),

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
        # De twee edities van De Schakel delen één reeks artikelnummers (13 december 2026)
        _pubble('deschakelbarendrecht_nl', 'De Schakel Barendrecht', 'rijnmond',
                'https://www.deschakelbarendrecht.nl/', 'barendrecht', uitgever='schakel'),
        _pubble('deschakelalbrandswaard_nl', 'De Schakel Albrandswaard', 'rijnmond',
                'https://www.deschakelalbrandswaard.nl/', 'albrandswaard', uitgever='schakel'),
        _pubble('destadgorinchem_nl', 'De Stad Gorinchem', 'rijnmond',
                'https://www.destadgorinchem.nl/', 'gorinchem'),
        # Twee titels van BDU, gevonden op 25 december 2026
        _bdu('hetkompassliedrecht_nl', 'Het Kompas Sliedrecht', 'hetkompassliedrecht.nl', 'sliedrecht',
             regio='rijnmond'),
        _bdu('hetkompashardinxveld_giessendam_nl', 'Het Kompas Hardinxveld-Giessendam',
             'hetkompashardinxveld-giessendam.nl', 'hardinxveld-giessendam', regio='rijnmond',
             via_artikel=True),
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
        _lokaal24('maassluis24_nl', 'Maassluis24', 'maassluis24.nl', 'maassluis'),
        # Gevonden op 26 december 2026
        _xyto('rotterdammerdagblad_nl', 'Rotterdammer Dagblad', 'rijnmond', 'rotterdam'),
        # Gevonden op 29 december 2026
        # Niet te verwarren met Weekblad De Brug van weekblad-debrug.nl in Sint-Michielsgestel (Brabant)
        _pubble('weekbladdebrug_nl', 'Weekblad De Brug', 'rijnmond', 'https://www.weekbladdebrug.nl/',
                'hendrik-ido-ambacht', 'zwijndrecht'),
        # 112-nieuws, met een lijst van de laatste zeven dagen. Het artikelnummer staat in het zoekdeel.
        _los('flashphoto_nl', 'Flashphoto', 'rijnmond', 'online', 'https://www.flashphoto.nl/',
             platforms.flashphoto, 'online', 'schiedam', 'vlaardingen', 'maassluis', zoekdeel='id'),
        # Gevonden op 30 december 2026. De lijst telt over ongeveer twee weken
        _los('regiovoorneaanzee_nl', 'RegioVoorneaanZee', 'rijnmond', 'online', 'https://www.regiovoorneaanzee.nl/',
             platforms.regio_voorne_aan_zee, 'online', 'voorne-aan-zee'),
    ]


def _lokaal_utrecht():
    # Uit het lijstonderzoek van 13 december 2026: alle titels hieronder draaien op Pubble en
    # hebben de lijst op de voorpagina.
    kontakt = dict(uitgever='hetkontakt')
    return [
        _bdu('destadamersfoort_nl', 'De Stad Amersfoort', 'destadamersfoort.nl', 'amersfoort'),
        _bdu('baarnschecourant_nl', 'Baarnsche Courant', 'baarnschecourant.nl', 'baarn'),
        _bdu('soestercourant_nl', 'Soester Courant', 'soestercourant.nl', 'soest'),
        _bdu('leusderkrant_nl', 'Leusder Krant', 'leusderkrant.nl', 'leusden'),
        _bdu('dewoudenberger_nl', 'De Woudenberger', 'dewoudenberger.nl', 'woudenberg'),
        # Scherpenzeel ligt in Gelderland; voor Utrecht telt alleen Renswoude
        _bdu('scherpenzeelsekrant_nl', 'Scherpenzeelse Krant', 'scherpenzeelsekrant.nl', 'renswoude'),
        _bdu('derijnpost_nl', 'De Rijnpost', 'derijnpost.nl', 'veenendaal'),
        _bdu('nieuwsbladdekaap_nl', 'Nieuwsblad De Kaap', 'nieuwsbladdekaap.nl', 'utrechtse-heuvelrug'),
        _bdu('wijksnieuws_nl', 'Wijks Nieuws', 'wijksnieuws.nl', 'wijk-bij-duurstede'),
        _bdu('bunniksnieuws_nl', 'Bunniks Nieuws', 'bunniksnieuws.nl', 'bunnik'),
        _bdu('denieuwsbode_nl', 'De Nieuwsbode', 'denieuwsbode.nl', 'zeist'),
        _bdu('vierklank_nl', 'De Vierklank', 'vierklank.nl', 'de-bilt'),
        _bdu('houtensnieuws_nl', 'Houtens Nieuws', 'houtensnieuws.nl', 'houten'),

        _pubble('debunschoter_online_nl', 'De Bunschoter', 'utrecht',
                'https://www.debunschoter-online.nl/', 'bunschoten-spakenburg'),
        _pubble('ijsselbode_nl', 'De IJsselbode', 'utrecht', 'https://www.ijsselbode.nl/',
                'oudewater', 'montfoort'),

        # Vier titels van Het Kontakt, met dezelfde reeks artikelnummers als de edities in Rijnmond
        _kontakt('vijfheerenlanden', 'Vijfheerenlanden', 'utrecht', 'vijfheerenlanden'),
        _pubble('molenkruier_nl', 'De Molenkruier', 'utrecht', 'https://www.molenkruier.nl/',
                'nieuwegein', **kontakt),
        _pubble('zenderstreeknieuws_nl', 'Zenderstreeknieuws', 'utrecht',
                'https://www.zenderstreeknieuws.nl/', 'ijsselstein', 'lopik', **kontakt),
        _pubble('woerdensecourant_nl', 'Woerdense Courant', 'utrecht',
                'https://www.woerdensecourant.nl/', 'woerden', **kontakt),

        _los('omroepzout_nl', 'Omroep ZOUT', 'utrecht', 'lokaal', 'https://www.omroepzout.nl/',
             platforms.omroep_zout, 'omroep', 'zeist', 'de-bilt', 'utrechtse-heuvelrug',
             'wijk-bij-duurstede', 'bunnik'),
        _los('rtvstichtsevecht_nl', 'RTV Stichtse Vecht', 'utrecht', 'lokaal', 'https://rtvstichtsevecht.nl/',
             platforms.prepr_blok, 'omroep', 'stichtse-vecht'),
        _nieuwsnl('utrecht', 'Utrecht', 'utrecht', 'utrecht'),
        # Gevonden op 26 december 2026
        _xyto('dagbladutrecht_nl', 'Dagblad Utrecht', 'utrecht', 'utrecht'),
        _xyto('amersfoortsdagblad_nl', 'Amersfoorts Dagblad', 'utrecht', 'amersfoort'),
        # Gevonden op 29 december 2026
        _112nederland('112utrecht_nl', '112Utrecht', 'utrecht', 'https://112utrecht.nl/', 'utrecht', 'amersfoort'),
    ]


def _lokaal_gelderland():
    # Uit het lijstonderzoek van 13 december 2026. Alle titels draaien op Pubble. Achterhoek
    # Nieuws heeft de lijst alleen op artikelpagina's, de rest op de voorpagina.
    g = dict(regio='gelderland')
    return [
        _bdu('edestad_nl', 'EdeStad', 'edestad.nl', 'ede', **g),
        _bdu('harderwijkercourant_nl', 'Harderwijker Courant', 'harderwijkercourant.nl', 'harderwijk', **g),
        _bdu('stadnijkerk_nl', 'Stad Nijkerk', 'stadnijkerk.nl', 'nijkerk', **g),
        _bdu('stadwageningen_nl', 'Stad Wageningen', 'stadwageningen.nl', 'wageningen', **g),
        _bdu('ermelosweekblad_nl', "Ermelo's Weekblad", 'ermelosweekblad.nl', 'ermelo', **g),
        _pubble('achterhoeknieuws_nl', 'Achterhoek Nieuws', 'gelderland',
                'https://www.achterhoeknieuws.nl/', 'doetinchem', 'berkelland', 'oude-ijsselstreek',
                'montferland', 'bronckhorst', 'oost-gelre', 'winterswijk', 'aalten',
                via_artikel=True),
        _kontakt('westbetuwe', 'West Betuwe', 'gelderland', 'west-betuwe'),
        _kontakt('tielenburen', 'Tiel en Buren', 'gelderland', 'tiel', 'buren'),
        # Drie titels van één uitgever met één reeks artikelnummers; de lijst staat alleen op
        # artikelpagina's. De zustertitels Zevenaar Post, Westervoort Post en Hét Gemeentenieuws
        # hebben geen lijst.
        _pubble('arnhemsekoerier_nl', 'Arnhemse Koerier', 'gelderland',
                'https://www.arnhemsekoerier.nl/', 'arnhem', uitgever='koerier', via_artikel=True),
        _pubble('brugnijmegen_nl', 'De Brug Nijmegen', 'gelderland',
                'https://www.brugnijmegen.nl/', 'nijmegen', uitgever='koerier', via_artikel=True),
        _pubble('duiven_post_nl', 'Duiven Post', 'gelderland',
                'https://www.duiven-post.nl/', 'duiven', uitgever='koerier', via_artikel=True),
        # Zelfde opbouw als Het Kontakt; of de artikelnummers gedeeld zijn is niet nagekeken,
        # dus telt hij als eigen uitgever.
        _pubble('culemborgsecourant_nl', 'Culemborgse Courant', 'gelderland',
                'https://www.culemborgsecourant.nl/', 'culemborg'),
        # Gevonden op 25 december 2026. Nunspeet en Oldebroek nummeren samen door.
        _bdu('deputtenaer_nl', 'De Puttenaer', 'deputtenaer.nl', 'putten', via_artikel=True, **g),
        _bdu('rijnenveluwe_nl', 'Rijn en Veluwe', 'rijnenveluwe.nl', 'renkum', **g),
        _pubble('nunspeethuisaanhuis_nl', 'Nunspeet Huis aan Huis', 'gelderland',
                'https://www.nunspeethuisaanhuis.nl/', 'nunspeet', uitgever='huisaanhuis_veluwe'),
        _pubble('huisaanhuisoldebroek_nl', 'Huis aan Huis Oldebroek', 'gelderland',
                'https://www.huisaanhuisoldebroek.nl/', 'oldebroek', uitgever='huisaanhuis_veluwe'),
        _pubble('contactzutphen_nl', 'Contact Zutphen-Warnsveld', 'gelderland',
                'https://www.contactzutphen.nl/', 'zutphen', uitgever='achterhoeknieuws_nl'),
        _los('rtvslingeland_nl', 'RTV Slingeland', 'gelderland', 'lokaal', 'https://www.rtvslingeland.nl/',
             platforms.rtv_dordrecht, 'omroep', 'winterswijk', 'oost-gelre'),
        # Twee streekomroepen op het platform van de WOS
        _los('rn7_nl', 'RN7', 'gelderland', 'lokaal', 'https://www.rn7.nl/meest-gelezen', platforms.wos,
             'omroep', 'nijmegen', 'wijchen', 'druten', 'beuningen', 'overbetuwe',
             met_browser=True, wacht_op=platforms.WOS_ITEM),
        _los('rtvconnect_nl', 'RTV Connect', 'gelderland', 'lokaal', 'https://www.rtvconnect.nl/meest-gelezen',
             platforms.wos, 'omroep', 'arnhem', 'lingewaard',
             met_browser=True, wacht_op=platforms.WOS_ITEM),
        _los('vrmg_nl', 'VRMG', 'gelderland', 'lokaal', 'https://vrmg.nl/', platforms.vrmg, 'omroep',
             'barneveld', 'elburg', 'ermelo', 'harderwijk', 'nijkerk', 'nunspeet', 'oldebroek', 'putten',
             met_browser=True, wacht_op='div.sidebar-content-block a[href]'),
        _bdu('barneveldvandaag_nl', 'Barneveldse Krant', 'barneveldvandaag.nl', 'barneveld', **g),
        _pubble('huisaanhuiselburg_nl', 'Huis aan Huis Elburg', 'gelderland',
                'https://www.huisaanhuiselburg.nl/', 'elburg', uitgever='huisaanhuis_veluwe'),
        _pubble('doetinchemsvizier_nl', 'Doetinchems Vizier', 'gelderland',
                'https://www.doetinchemsvizier.nl/', 'doetinchem', uitgever='achterhoeknieuws_nl',
                via_artikel=True),
        _pubble('achterhoeknieuwswinterswijk_nl', 'Achterhoek Nieuws Winterswijk', 'gelderland',
                'https://www.achterhoeknieuwswinterswijk.nl/', 'winterswijk',
                uitgever='achterhoeknieuws_nl', via_artikel=True),
        _nieuwsnl('arnhem', 'Arnhem', 'gelderland', 'arnhem'),
        _nieuwsnl('nijmegen', 'Nijmegen', 'gelderland', 'nijmegen'),
        _nieuwsnl('apeldoorn', 'Apeldoorn', 'gelderland', 'apeldoorn'),
        _nieuwsnl('ede', 'Ede', 'gelderland', 'ede'),
        _nieuwsnl('barneveld', 'Barneveld', 'gelderland', 'barneveld'),
        # Gevonden op 26 december 2026
        _streekomroep('regio8_nl', 'REGIO8', 'gelderland', 'doetinchem', 'bronckhorst', 'montferland',
                      'oude-ijsselstreek', 'aalten'),
        # Apeldoorn, Zutphen en Deventer; staat daarom ook op het bord van Oost
        _los('stedendriehoek_nl', 'Stedendriehoek', 'gelderland', 'online',
             'https://www.stedendriehoek.nl/', platforms.stedendriehoek, 'online', 'apeldoorn', 'zutphen'),
        _pubble('montferlandjournaal_nl', 'Montferland Journaal', 'gelderland',
                'https://www.montferlandjournaal.nl/', 'montferland'),
        _pubble('nieuwsbladschaapskooi_nl', 'Nieuwsblad Schaapskooi', 'gelderland',
                'https://www.nieuwsbladschaapskooi.nl/', 'epe', 'heerde', uitgever='brugmedia', via_artikel=True),
        _xyto('arnhemmerdagblad_nl', 'Arnhemmer Dagblad', 'gelderland', 'arnhem'),
        _xyto('nijmeegsedagblad_nl', 'Nijmeegse Dagblad', 'gelderland', 'nijmegen'),
        # Gevonden op 29 december 2026
        _112nederland('gelrenieuws_nl', 'GelreNieuws', 'gelderland', 'https://www.gelrenieuws.nl/',
                      'arnhem', 'nijmegen', 'ede', 'apeldoorn'),
        _los('a1mediagroep_nl', 'A1 Mediagroep', 'gelderland', 'lokaal', 'https://www.a1mediagroep.nl/',
             platforms.a1_mediagroep, 'omroep', 'barneveld', 'nijkerk',
             met_browser=True, wacht_op=platforms.A1_ITEM),
    ]


def _eigen_los(site_id, regio, vind, pad='/', **opties):
    """Een eigen site die niet op het platform van de andere omroepen draait. Naam en adres komen
    uit regios.py. Staat de lijst niet op de voorpagina, geef dan het pad van de pagina waar hij wel
    staat. De opgehaalde pagina gaat door naar eigen.py, voor "wat wij missen"."""
    site = regios.eigen_site(site_id)
    url = site['basis'] + pad
    return _bron(site_id, site['naam'], regio, 'eigen', url, maak_scraper(
        site_id, site['naam'], url, vind,
        na_lezen=lambda soup, adres: eigen.onthoud_pagina(site_id, soup, adres), **opties), 0)


def _lokaal_flevoland():
    # Uit het lijstonderzoek van 13 december 2026. Flevopost (ook De Noordoostpolder) heeft geen lijst.
    return [
        _pubble('almeredezeweek_nl', 'Almere Deze Week', 'flevoland',
                'https://www.almeredezeweek.nl/', 'almere'),
        _pubble('heturkerland_nl', 'Het Urkerland', 'flevoland', 'https://www.heturkerland.nl/', 'urk'),
        # De Drontenaar en De Swollenaer (Oost) delen één reeks artikelnummers
        _pubble('dedrontenaar_nl', 'De Drontenaar', 'flevoland', 'https://www.dedrontenaar.nl/',
                'dronten', uitgever='brugmedia'),
        _pubble('zeewolde_actueel_nl', 'Zeewolde Actueel', 'flevoland',
                'https://www.zeewolde-actueel.nl/', 'zeewolde', uitgever='brugmedia', via_artikel=True),
        _nieuwsnl('noordoostpolder', 'Noordoostpolder', 'flevoland', 'noordoostpolder'),
        _los('112lelystad_nl', '112Lelystad', 'flevoland', 'online', 'https://112lelystad.nl/',
             platforms.lelystad_112, 'online', 'lelystad'),
        # Gevonden op 26 december 2026
        _xyto('almeredagblad_nl', 'Almere Dagblad', 'flevoland', 'almere'),
        # Gevonden op 29 december 2026
        # Dezelfde opbouw als 1Zuid. De lijst staat op de nieuwspagina.
        _los('1almere_nl', '1Almere', 'flevoland', 'lokaal', 'https://1almere.nl/nieuws',
             platforms.prepr_blok, 'omroep', 'almere'),
    ]


def _lokaal_oost():
    # Uit het lijstonderzoek van 13 december 2026. Geen lijst: Salland Centraal en (25 december
    # 2026) 1Twente. Vechtdal Centraal heeft wel het kopje, maar zonder verhalen. Bij Hart van
    # Oldenzaal stond er één verhaal onder. Niet nagekeken: Hart van Nijverdal.
    return [
        _los('eenzwolle_nl', '1Zwolle', 'oost', 'lokaal', 'https://1zwolle.nl/', platforms.een_zwolle,
             'omroep', 'zwolle', id_patroon=r'/nieuws/(\d+)/'),
        _pubble('deswollenaer_nl', 'De Swollenaer', 'oost', 'https://www.deswollenaer.nl/',
                'zwolle', uitgever='brugmedia'),
        # Gevonden op 25 december 2026. De Stadskoerier nummert door met Zeewolde Actueel.
        _pubble('destadskoerier_nl', 'De Stadskoerier', 'oost', 'https://www.destadskoerier.nl/',
                'kampen', 'zwartewaterland', uitgever='brugmedia', via_artikel=True),
        _pubble('dekopvan_nl', 'Nieuwsbode De Kop', 'oost', 'https://www.dekopvan.nl/',
                'steenwijkerland', via_artikel=True),
        _pubble('detoren_net', 'De Toren', 'oost', 'https://www.detoren.net/', 'hardenberg'),
        _pubble('hartvanrijssen_nl', 'Hart van Rijssen', 'oost', 'https://www.hartvanrijssen.nl/',
                'rijssen-holten'),
        # Twee titels van één uitgever met één reeks artikelnummers
        _pubble('huisaanhuisenschede_nl', 'Huis aan Huis Enschede', 'oost',
                'https://www.huisaanhuisenschede.nl/', 'enschede', uitgever='huisaanhuis_twente'),
        _pubble('hengelosweekblad_nl', "Hengelo's Weekblad", 'oost',
                'https://www.hengelosweekblad.nl/', 'hengelo', uitgever='huisaanhuis_twente'),
        # Gevonden op 26 december 2026. Geen lijst: Hart van Losser en Hart van Noordoost Twente. Hart van
        # Wierden toonde maar een verhaal.
        _pubble('almeloosweekblad_nl', 'Almeloos Weekblad', 'oost', 'https://www.almeloosweekblad.nl/', 'almelo',
                uitgever='huisaanhuis_twente', via_artikel=True),
        _pubble('hartvanborne_nl', 'Hart van Borne', 'oost', 'https://www.hartvanborne.nl/', 'borne',
                uitgever='huisaanhuis_twente', via_artikel=True),
        _pubble('hartvannijverdal_com', 'Hart van Nijverdal', 'oost', 'https://www.hartvannijverdal.com/',
                'hellendoorn', uitgever='huisaanhuis_twente', via_artikel=True),
        _pubble('brugnieuws_nl', 'De Brug', 'oost', 'https://www.brugnieuws.nl/', 'kampen',
                uitgever='brugmedia', via_artikel=True),
        _los('112twente_nl', '112Twente', 'oost', 'online', 'https://112twente.nl/', platforms.twente_112,
             'online', 'enschede', 'hengelo', 'almelo', 'oldenzaal', 'hellendoorn'),
        # Twee sites van één uitgever die verhalen delen: hetzelfde verhaal telt als één verhaal
        _los('glimlachtwente_nl', 'Glimlach Twente', 'oost', 'online', 'https://www.glimlachtwente.nl/',
             platforms.glimlach_twente, 'online', 'oldenzaal', 'dinkelland', uitgever='lokaaltwente'),
        _los('lokaaltwente_nl', 'Lokaal Twente', 'oost', 'online', 'https://www.lokaaltwente.nl/',
             platforms.glimlach_twente, 'online', 'dinkelland', 'oldenzaal', 'losser', uitgever='lokaaltwente'),
        _xyto('enschedesdagblad_nl', 'Enschedes Dagblad', 'oost', 'enschede'),
        # Gevonden op 29 december 2026
        _112nederland('112_ov_nl', '112 Overijssel', 'oost', 'https://112-ov.nl/', 'zwolle', 'deventer', 'enschede'),
    ]


def _lokaal_zeeland():
    return [
        # Twee weekbladen op Tholen, allebei op Pubble. De Thoolse Bode is een editie van
        # Internetbode; de voorpagina van internetbode.nl zelf heeft geen lijst.
        _pubble('eendrachtbode_nl', 'Eendrachtbode', 'zeeland', 'https://www.eendrachtbode.nl/',
                'tholen', uitgever='eendrachtbode'),
        _pubble('internetbode_tholen', 'Thoolse Bode', 'zeeland',
                'https://www.internetbode.nl/tholen', 'tholen', uitgever='debode'),
        _los('omroepzvl_nl', 'Omroep ZVL', 'zeeland', 'lokaal', 'https://www.omroepzvl.nl/',
             platforms.rtv_dordrecht, 'omroep', 'terneuzen', 'hulst', 'sluis'),
        # 112-nieuws uit heel Zeeland, met een top 10 van de laatste zeven dagen
        _los('hvzeeland_nl', 'HVZeeland', 'zeeland', 'online', 'https://www.hvzeeland.nl/best-bekeken/',
             platforms.hv_zeeland, 'online', 390),
        _pubble('zva_online_nl', 'Zeeuwsch Vlaams Advertentieblad', 'zeeland', 'https://www.zva-online.nl/',
                'terneuzen', 'hulst', 'sluis', uitgever='zva', via_artikel=True),
        _pubble('hetgelekrantje_nl', 'Het Gele Krantje', 'zeeland', 'https://www.hetgelekrantje.nl/',
                'noord-beveland', uitgever='zva', via_artikel=True),
        # Gevonden op 26 december 2026
        _xyto('middelburgsdagblad_nl', 'Middelburgs Dagblad', 'zeeland', 'middelburg', 'vlissingen'),
    ]


def _lokaal_limburg():
    return [
        # Zelfde platform als de WOS: de lijst komt er door JavaScript bij
        _los('omroepvenlo_nl', 'Omroep Venlo', 'l1', 'lokaal', 'https://omroepvenlo.nl/meest-gelezen',
             platforms.wos, 'omroep', 'venlo', met_browser=True, wacht_op=platforms.WOS_ITEM),
        _nieuwsnl('venlo', 'Venlo', 'l1', 'venlo'),
        _nieuwsnl('venray', 'Venray', 'l1', 'venray'),
        _nieuwsnl('sittard-geleen', 'Sittard-Geleen', 'l1', 'sittard-geleen'),
        _nieuwsnl('parkstad', 'Parkstad', 'l1', 'heerlen', 'kerkrade', 'landgraaf', 'brunssum',
                  'beekdaelen', 'voerendaal', 'simpelveld'),
        _nieuwsnl('roermond', 'Roermond', 'l1', 'roermond'),
        _los('1zuid_nl', '1Zuid', 'l1', 'lokaal', 'https://1zuid.nl/', platforms.prepr_blok, 'omroep',
             'maastricht', 'meerssen', 'eijsden-margraten', 'valkenburg-aan-de-geul'),
        _pubble('maasduinencentraal_nl', 'MaasduinenCentraal', 'l1', 'https://www.maasduinencentraal.nl/',
                'bergen-l', 'gennep'),
        # Gevonden op 26 december 2026
        _streekomroep('omroeppenm_nl', 'Omroep P&M', 'l1', 'peel-en-maas'),
        _streekomroep('omroephorstaandemaas_nl', 'Omroep Horst aan de Maas', 'l1', 'horst-aan-de-maas'),
        _xyto('maastrichterdagblad_nl', 'Maastrichter Dagblad', 'l1', 'maastricht'),
    ]


def _lokaal_brabant():
    def bode(editie, naam, gemeente):
        # De edities van Internetbode, met BredaVandaag en Groot Eindhoven in één nummerreeks
        return _pubble(f"internetbode_{editie.replace('-', '_')}", naam, 'brabant',
                       f'https://www.internetbode.nl/{editie}', gemeente, uitgever='debode')

    def klik(plaats, naam, *gebied):
        return _pubble(f'kliknieuws{plaats}_nl', f'Kliknieuws {naam}', 'brabant',
                       f'https://www.kliknieuws{plaats}.nl/', *gebied, concern='kliknieuws')

    # Zelfde platform als de WOS: de lijst komt er door JavaScript bij
    prepr = dict(met_browser=True, wacht_op=platforms.WOS_ITEM)
    return [
        _los('studio040_nl', 'Studio040', 'brabant', 'lokaal', 'https://studio040.nl/meest-gelezen',
             platforms.wos, 'omroep', 'eindhoven', **prepr),
        _los('dtvnieuws_nl', 'DTV Nieuws', 'brabant', 'lokaal', 'https://dtvnieuws.nl/meest-gelezen',
             platforms.wos, 'omroep', 'den-bosch', 'oss', 'meierijstad', **prepr),

        _pubble('bredavandaag_nl', 'BredaVandaag', 'brabant', 'https://www.bredavandaag.nl/',
                'breda', uitgever='debode'),
        _pubble('grooteindhoven_nl', 'Groot Eindhoven', 'brabant', 'https://www.grooteindhoven.nl/',
                'eindhoven', uitgever='debode'),
        bode('bergen-op-zoom', 'Bergen op Zoomse Bode', 'bergen-op-zoom'),
        bode('etten-leur', 'Etten-Leurse Bode', 'etten-leur'),
        bode('halderberge', 'Halderbergse Bode', 'halderberge'),
        bode('moerdijk', 'Moerdijkse Bode', 'moerdijk'),
        bode('roosendaal', 'Roosendaalse Bode', 'roosendaal'),
        bode('rucphen', 'Rucphense Bode', 'rucphen'),
        bode('steenbergen', 'Steenbergse Bode', 'steenbergen'),
        bode('woensdrecht', 'Woensdrechtse Bode', 'woensdrecht'),
        bode('zundert', 'Zundertse Bode', 'zundert'),

        klik('oss', 'Oss', 'oss', 'bernheze'),
        klik('uden', 'Uden', 'maashorst'),
        klik('veghel', 'Veghel', 'meierijstad'),
        klik('denbosch', 'Den Bosch', 'den-bosch'),

        # Schaijk en Ravenstein; het getal is een schatting van het aantal inwoners
        _pubble('arenalokaal_nl', 'Arenalokaal', 'brabant', 'https://www.arenalokaal.nl/', 20),
        _pubble('weekbladvoordeurne_nl', 'Weekblad voor Deurne', 'brabant',
                'https://www.weekbladvoordeurne.nl/', 'deurne'),
        _pubble('peelbelangonline_nl', 'Peelbelang', 'brabant', 'https://www.peelbelangonline.nl/',
                'asten', 'someren'),
        _pubble('gemertsnieuwsblad_nl', 'Gemerts Nieuwsblad', 'brabant',
                'https://www.gemertsnieuwsblad.nl/', 'gemert-bakel', 'boekel'),
        _pubble('goirlesbelang_nl', 'Goirles Belang', 'brabant', 'https://www.goirlesbelang.nl/', 'goirle'),
        _pubble('groeiendbest_nl', 'Groeiend Best', 'brabant', 'https://www.groeiendbest.nl/', 'best'),
        _pubble('brabantscentrum_nl', 'Brabants Centrum', 'brabant', 'https://www.brabantscentrum.nl/',
                'boxtel', 'sint-michielsgestel'),
        _kontakt('altena', 'Altena', 'brabant', 'altena'),

        *(_nieuwsnl(plaats, naam, 'brabant', plaats) for plaats, naam in (
            ('oosterhout', 'Oosterhout'), ('waalwijk', 'Waalwijk'), ('veldhoven', 'Veldhoven'),
            ('etten-leur', 'Etten-Leur'), ('dongen', 'Dongen'), ('drimmelen', 'Drimmelen'),
            ('gilze-en-rijen', 'Gilze en Rijen'), ('geertruidenberg', 'Geertruidenberg'))),
        _los('tilburgers_nl', 'Tilburgers.nl', 'brabant', 'online', 'https://www.tilburgers.nl/',
             platforms.tilburgers, 'online', 'tilburg'),
        # Gevonden op 26 december 2026
        # Weekbladen van Em. de Jong Media, de uitgever van Goirles Belang en Groeiend Best.
        # Geen lijst: Oosterhout. Gilze & Rijen toonde maar een verhaal.
        _pubble('stadsnieuws_nl', 'Stadsnieuws Tilburg', 'brabant',
                'https://www.stadsnieuws.nl/', 'tilburg', concern='emdejong', via_artikel=True),
        _pubble('weekbladwaalwijk_nl', 'Weekblad Waalwijk', 'brabant',
                'https://www.weekbladwaalwijk.nl/', 'waalwijk', concern='emdejong', via_artikel=True),
        _pubble('weekbladheusden_nl', 'Weekblad Heusden', 'brabant',
                'https://www.weekbladheusden.nl/', 'heusden', concern='emdejong', via_artikel=True),
        _pubble('weekbladtcarillon_nl', "Weekblad 't Carillon", 'brabant',
                'https://www.weekbladtcarillon.nl/', 'drimmelen', concern='emdejong', via_artikel=True),
        _pubble('duinkoerier_nl', 'De Duinkoerier', 'brabant',
                'https://www.duinkoerier.nl/', 'loon-op-zand', concern='emdejong', via_artikel=True),
        _pubble('ons_weekblad_nl', 'Ons Weekblad', 'brabant',
                'https://www.ons-weekblad.nl/', 'alphen-chaam', 'baarle-nassau', concern='emdejong', via_artikel=True),
        _pubble('nieuwsklok_nl', 'De Nieuwsklok', 'brabant',
                'https://www.nieuwsklok.nl/', 'oisterwijk', concern='emdejong', via_artikel=True),
        _pubble('de_langstraat_nl', 'Weekblad De Langstraat', 'brabant',
                'https://www.de-langstraat.nl/', 'geertruidenberg', concern='emdejong', via_artikel=True),
        _pubble('oirschotsweekjournaal_nl', 'Oirschots Weekjournaal', 'brabant',
                'https://www.oirschotsweekjournaal.nl/', 'oirschot', concern='emdejong', via_artikel=True),
        # Weekbladen van DAS Mediacentrum, zusters van Weekblad voor Deurne en Peelbelang
        _pubble('valkenswaardsweekblad_nl', 'Valkenswaards Weekblad', 'brabant',
                'https://www.valkenswaardsweekblad.nl/', 'valkenswaard', concern='dasmedia', via_artikel=True),
        _pubble('middenstandsbelangen_nl', 'Middenstandsbelangen', 'brabant',
                'https://www.middenstandsbelangen.nl/', 'geldrop-mierlo', concern='dasmedia', via_artikel=True),
        _pubble('weekbladdeschakel_nl', 'Weekblad De Schakel', 'brabant',
                'https://www.weekbladdeschakel.nl/', 'waalre', concern='dasmedia', via_artikel=True),
        _pubble('hetcontact_nl', 'Het Contact', 'brabant',
                'https://www.hetcontact.nl/', 'someren', concern='dasmedia', via_artikel=True),
        _pubble('mooilaarbeek_nl', 'Mooi Laarbeek', 'brabant', 'https://www.mooilaarbeek.nl/', 'laarbeek'),
        # Schijndel hoort bij Meierijstad; het getal is een schatting van het aantal inwoners
        _pubble('mooischijndel_nl', 'Mooi Schijndel', 'brabant', 'https://www.mooischijndel.nl/', 24,
                via_artikel=True),
        klik('demaasdriehoek', 'De Maasdriehoek', 'land-van-cuijk'),
        _los('omroeplvc_nl', 'Omroep Land van Cuijk', 'brabant', 'lokaal',
             'https://www.omroeplvc.nl/meest-gelezen', platforms.wos, 'omroep', 'land-van-cuijk', **prepr),
        _xyto('dagbladeindhoven_nl', 'Dagblad Eindhoven', 'brabant', 'eindhoven'),
        _xyto('tilburgsdagblad_nl', 'Tilburgs Dagblad', 'brabant', 'tilburg'),
        _xyto('bredasdagblad_nl', 'Bredas Dagblad', 'brabant', 'breda'),
        # Gevonden op 29 december 2026
        _pubble('weekblad_debrug_nl', 'Weekblad De Brug', 'brabant', 'https://www.weekblad-debrug.nl/',
                'sint-michielsgestel'),
        _112nederland('112brabant_nl', '112Brabant', 'brabant', 'https://112brabant.nl/',
                      'eindhoven', 'tilburg', 'breda', 'den-bosch'),
        # Twee weekbladen van Em. de Jong met een korte lijst: twee of drie verhalen
        _pubble('hilverbode_nl', 'De Hilverbode', 'brabant', 'https://www.hilverbode.nl/', 'hilvarenbeek',
                concern='emdejong', via_artikel=True),
        _pubble('weekbladdongen_nl', 'Weekblad Dongen', 'brabant', 'https://www.weekbladdongen.nl/', 'dongen',
                concern='emdejong', via_artikel=True),
    ]


def _lokaal_fryslan():
    def groot(plaats, naam, *gebied):
        # De sites van GrootMedia nummeren door: Sneek 151741, Heerenveen 151740
        return _pubble(f"groot{plaats.replace('-', '_')}_nl", f'Groot{naam}', 'fryslan',
                       f'https://www.groot{plaats}.nl/', *gebied, uitgever='grootmedia')

    return [
        # Sneek en Bolsward liggen allebei in Súdwest-Fryslân: elk een deel van de gemeente
        groot('sneek', 'Sneek', 50),
        groot('bolsward-ijsselmeerkust', 'Bolsward-IJsselmeerkust', 40),
        groot('heerenveen', 'Heerenveen', 'heerenveen'),
        groot('leeuwarden', 'Leeuwarden', 'leeuwarden'),
        groot('defryskemarren', 'DeFryskeMarren', 'de-fryske-marren'),
        groot('sa', 'Sa', 'opsterland'),
        _pubble('actiefonline_nl', 'Actief Online', 'fryslan', 'https://www.actiefonline.nl/',
                'achtkarspelen', 'tytsjerksteradiel', 'dantumadiel'),
        _los('rtvnof_nl', 'RTV NOF', 'fryslan', 'lokaal', 'https://www.rtvnof.nl/', platforms.rtv_nof,
             'omroep', 'noardeast-fryslan', 'dantumadiel', 'achtkarspelen', 'tytsjerksteradiel'),
        _los('fryn_nl', 'FRYN', 'fryslan', 'lokaal', 'https://www.fryn.nl/', platforms.fryn, 'omroep',
             'smallingerland', 'opsterland', 'heerenveen', 'ooststellingwerf', 'weststellingwerf'),
        # WâldNet zet soms een tussenpagina voor; die ronde telt dan als mislukt
        _los('waldnet_nl', 'WâldNet', 'fryslan', 'online', 'https://www.waldnet.nl/', platforms.waldnet,
             'online', 'smallingerland', 'noardeast-fryslan', 'tytsjerksteradiel', 'opsterland',
             'achtkarspelen', 'dantumadiel', id_patroon=r'/nieuws/(\d+)/'),
        # Gevonden op 26 december 2026
        # RondOm Vandaag: een site met een voorpagina per streek. Sneek kwam er op 29 december bij.
        _pubble('rondomvandaag_drachten', 'RondOm Vandaag Drachten', 'fryslan',
                'https://www.rondomvandaag.nl/drachten', 'smallingerland', uitgever='rondomvandaag'),
        _pubble('rondomvandaag_heerenveen', 'RondOm Vandaag Heerenveen', 'fryslan',
                'https://www.rondomvandaag.nl/heerenveen', 'heerenveen', uitgever='rondomvandaag'),
        _pubble('rondomvandaag_leeuwarden', 'RondOm Vandaag Leeuwarden', 'fryslan',
                'https://www.rondomvandaag.nl/leeuwarden', 'leeuwarden', uitgever='rondomvandaag'),
        _pubble('rondomvandaag_stellingwerven', 'RondOm Vandaag Stellingwerven', 'fryslan',
                'https://www.rondomvandaag.nl/stellingwerven', 'weststellingwerf', uitgever='rondomvandaag'),
        _xyto('leeuwarderdagblad_nl', 'Leeuwarder Dagblad', 'fryslan', 'leeuwarden'),
        # Gevonden op 29 december 2026
        # De lijst van Sneek is kort: een of twee verhalen
        _pubble('rondomvandaag_sneek', 'RondOm Vandaag Sneek', 'fryslan',
                'https://www.rondomvandaag.nl/sneek', 'sudwest-fryslan', uitgever='rondomvandaag'),
    ]


def _parool(regio, gemeente, naam):
    """Een stadspagina van Het Parool. Het is een titel van DPG, maar het blok is anders dan bij het
    AD. Hij telt als soort 'ad', net als de andere gemeentepagina's."""
    site_id = f"parool_{gemeente.replace('-', '_')}"
    url = f'https://www.parool.nl/{gemeente}/'
    return _bron(site_id, f'Parool {naam}', regio, 'ad', url, maak_scraper(
        site_id, f'Parool {naam}', url, platforms.parool, uitgever=DPG_NOORDHOLLAND,
        id_patroon=r'~([A-Za-z0-9]{6,})', sectie=platforms.eerste_padstuk,
        wacht_op=platforms.PAROOL_ITEM), _bereik('ad', gemeente), concern='dpg')


def _lokaal_nh():
    # Twee ketens op Pubble. Of de titels binnen een keten hun artikelnummers delen is niet
    # nagekeken, dus elke titel telt als eigen uitgever; het concern is wel hetzelfde.
    gooi, regiomedia = dict(concern='entermedia'), dict(concern='regiomediagroep')
    return [
        *(_rodi(editie, naam, 'nh', gebied) for editie, naam, gebied in RODI_NH),
        _pubble('hilversumsnieuws_nl', 'HilversumsNieuws', 'nh', 'https://www.hilversumsnieuws.nl/',
                'hilversum', **gooi),
        _pubble('gooisemerennieuws_nl', 'GooiseMerenNieuws', 'nh',
                'https://www.gooisemerennieuws.nl/', 'gooise-meren', **gooi),
        _pubble('huizernieuws_nl', 'HuizerNieuws', 'nh', 'https://www.huizernieuws.nl/', 'huizen', **gooi),
        _pubble('belnieuws_nl', 'BelNieuws', 'nh', 'https://www.belnieuws.nl/',
                'blaricum', 'laren-nh', **gooi),
        # Weesp hoort bij Amsterdam; het getal is het inwonertal van de stad
        _pubble('weespernieuws_nl', 'WeesperNieuws', 'nh', 'https://www.weespernieuws.nl/', 21, **gooi),
        _pubble('castricummer_nl', 'De Castricummer', 'nh', 'https://www.castricummer.nl/',
                'castricum', **regiomedia),
        _pubble('amstelveensnieuwsblad_nl', 'Amstelveens Nieuwsblad', 'nh',
                'https://www.amstelveensnieuwsblad.nl/', 'amstelveen', **regiomedia),
        _pubble('hcnieuws_nl', 'HCnieuws', 'nh', 'https://www.hcnieuws.nl/', 'haarlemmermeer', **regiomedia),
        _pubble('texelsecourant_nl', 'Texelse Courant', 'nh', 'https://www.texelsecourant.nl/', 'texel'),
        _pubble('uitkijkpost_nl', 'Uitkijkpost', 'nh', 'https://www.uitkijkpost.nl/', 'heiloo', 'bergen-nh'),
        _pubble('zandvoortsecourant_nl', 'Zandvoortse Courant', 'nh',
                'https://www.zandvoortsecourant.nl/', 'zandvoort', via_artikel=True),

        _los('deorkaan_nl', 'De Orkaan', 'nh', 'online', 'https://www.deorkaan.nl/',
             platforms.de_orkaan, 'online', 'zaanstad', 'oostzaan', 'wormerland'),
        _los('streekomroepwestfriesland_nl', 'Streekomroep West-Friesland', 'nh', 'lokaal',
             'https://www.streekomroepwestfriesland.nl/', platforms.west_friesland, 'omroep', 'hoorn',
             'medemblik', 'drechterland', 'enkhuizen', 'stede-broec', 'koggenland', 'opmeer'),
        _los('nieuw_volendam_nl', 'NIVO', 'nh', 'online', 'https://www.nieuw-volendam.nl/',
             platforms.nivo, 'online', 'edam-volendam'),
        _nieuwsnl('haarlem', 'Haarlem', 'nh', 'haarlem'),
        _nieuwsnl('alkmaar', 'Alkmaar', 'nh', 'alkmaar'),
        # Gevonden op 26 december 2026
        _los('streek44_nl', 'Streek44', 'nh', 'lokaal', 'https://streek44.nl/', platforms.streek44, 'omroep',
             'haarlemmermeer', 'amstelveen', 'aalsmeer', 'uithoorn', 'ouder-amstel'),
        _pubble('weekbladvoorouderamstel_nl', 'Weekblad voor Ouder-Amstel', 'nh',
                'https://www.weekbladvoorouderamstel.nl/', 'ouder-amstel', via_artikel=True),
        _xyto('amsterdamsdagblad_nl', 'Amsterdams Dagblad', 'nh', 'amsterdam'),
        _xyto('zaandamsdagblad_nl', 'Zaandams Dagblad', 'nh', 'zaanstad'),
        _xyto('ijmuidensdagblad_nl', 'IJmuidens Dagblad', 'nh', 'velsen'),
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
    """Alle bronnen, per regio. Een regio uit regios.py die hier niet voorkomt heeft nog geen bord."""
    per_regio = {
        'west': [
            _regiogroei('omroepwest_nl', 'west', scrape_url=OMROEPWEST_ARTIKEL),
            _regiogroei('denhaagfm_nl', 'west'),
            *_ad('west', AD_WEST),
            *_indebuurt('west', INDEBUURT_WEST),
            *_lokaal_west(),
        ],
        'rijnmond': [
            _regiogroei('rijnmond_nl', 'rijnmond'),
            *_ad('rijnmond', AD_RIJNMOND),
            *_indebuurt('rijnmond', INDEBUURT_RIJNMOND),
            *_lokaal_rijnmond(),
        ],
        'utrecht': [
            _regiogroei('rtvutrecht_nl', 'utrecht'),
            *_ad('utrecht', AD_UTRECHT),
            *_gelderlander('utrecht', GELDERLANDER_UTRECHT),
            *_indebuurt('utrecht', INDEBUURT_UTRECHT),
            *_lokaal_utrecht(),
        ],
        'gelderland': [
            _regiogroei('gld_nl', 'gelderland'),
            *_gelderlander('gelderland', GELDERLANDER),
            *_stentor('gelderland', STENTOR_GELDERLAND),
            *_indebuurt('gelderland', INDEBUURT_GELDERLAND),
            *_lokaal_gelderland(),
        ],
        'flevoland': [
            # Omroep Flevoland heeft een eigen platform, met een sitemap in plaats van RSS
            _eigen_los('omroepflevoland_nl', 'flevoland', platforms.omroep_flevoland,
                       id_patroon=r'/nieuws/(\d+)/'),
            *_stentor('flevoland', STENTOR_FLEVOLAND),
            *_lokaal_flevoland(),
        ],
        'oost': [
            _regiogroei('oost_nl', 'oost'),
            *_stentor('oost', STENTOR_OOST),
            *_tubantia('oost', TUBANTIA),
            *_indebuurt('oost', INDEBUURT_OOST),
            *_lokaal_oost(),
        ],
        # De eigen sites van Zeeland, Noord en Drenthe staan op Regiogroei, maar de lijst "Meest
        # gelezen" staat daar niet op de voorpagina. Op /net-binnen wel, onder de lijst met de
        # nieuwste verhalen; daarom telt bij deze vier alleen het blok met die kop. (De voorpagina
        # van Omroep Zeeland heeft een langere lijst onder het kopje "Dit wordt veel gelezen";
        # daar zoekt de scraper niet op.)
        'zeeland': [
            _regiogroei('omroepzeeland_nl', 'zeeland', uitgever='regiogroei_zeeland', alleen_met_kop=True,
                        scrape_url='https://www.omroepzeeland.nl/net-binnen'),
            *_dpg('zeeland', PZC, 'pzc', DPG_ZEELAND),
            *_indebuurt('zeeland', INDEBUURT_ZEELAND),
            *_lokaal_zeeland(),
        ],
        'noord': [
            _regiogroei('rtvnoord_nl', 'noord', uitgever='regiogroei_noord', alleen_met_kop=True,
                        scrape_url='https://www.rtvnoord.nl/net-binnen'),
            *_ad('noord', AD_NOORD),
            _mediahuis('dvhn_nl', 'Dagblad van het Noorden', 'noord', 'dvhn.nl', *GRONINGEN),
            # Stadssite van Mediahuis op hetzelfde platform, met één lijst op de pagina
            _mediahuis('sikkom_nl', 'Sikkom', 'noord', 'sikkom.nl', 'groningen', gewicht='indebuurt'),
            *_indebuurt('noord', INDEBUURT_NOORD),
            _nieuwsnl('groningen', 'Groningen', 'noord', 'groningen'),
            _los('gic_nl', 'Groninger Internet Courant', 'noord', 'online', 'https://www.gic.nl/',
                 platforms.gic, 'online', 'groningen'),
            _los('oogtv_nl', 'OOG Groningen', 'noord', 'lokaal', 'https://www.oogtv.nl/', platforms.oog,
                 'omroep', 'groningen', via_artikel=platforms.oog_artikelen),
            _los('menterwolde_info', 'Menterwolde.info', 'noord', 'online', 'https://menterwolde.info/',
                 platforms.menterwolde, 'online', 'midden-groningen'),
            _los('noordernieuws_nl', 'NoorderNieuws', 'noord', 'online', 'https://www.noordernieuws.nl/',
                 platforms.noorder_nieuws, 'online', *GRONINGEN,
                 via_artikel=platforms.noorder_nieuws_artikelen),
            # Gevonden op 26 december 2026
            _los('oldambtnu_nl', 'OldambtNu', 'noord', 'online', 'https://www.oldambtnu.nl/',
                 platforms.oldambt_nu, 'online', 'oldambt'),
            _xyto('dagbladgroningen_nl', 'Dagblad Groningen', 'noord', 'groningen'),
        ],
        'drenthe': [
            _regiogroei('rtvdrenthe_nl', 'drenthe', uitgever='regiogroei_drenthe', alleen_met_kop=True,
                        scrape_url='https://www.rtvdrenthe.nl/net-binnen'),
            *_ad('drenthe', AD_DRENTHE),
            _nieuwsnl('drenthe', 'Drenthe', 'drenthe', *DRENTHE),
            _nieuwsnl('meppel', 'Meppel', 'drenthe', 'meppel'),
            _nieuwsnl('de-wolden', 'De Wolden', 'drenthe', 'de-wolden'),
            _los('drentsnieuws_nl', 'Drents Nieuws', 'drenthe', 'online', 'https://drentsnieuws.nl/',
                 platforms.drents_nieuws, 'online', *DRENTHE, concern='drentsnieuws'),
            _los('assenstad_nl', 'Assen Stad', 'drenthe', 'online', 'https://assenstad.nl/',
                 platforms.drents_nieuws, 'online', 'assen', concern='drentsnieuws'),
            # Gevonden op 29 december 2026
            _xyto('assensdagblad_nl', 'Assens Dagblad', 'drenthe', 'assen'),
            _xyto('emmensdagblad_nl', 'Emmens Dagblad', 'drenthe', 'emmen'),
        ],
        'l1': [
            # hier staat de lijst wel op de voorpagina
            _regiogroei('l1_nl', 'l1', uitgever='regiogroei_l1', alleen_met_kop=True),
            *_ad('l1', AD_LIMBURG),
            _mediahuis('limburger_nl', 'De Limburger', 'l1', 'limburger.nl', *LIMBURG),
            *_lokaal_limburg(),
        ],
        'brabant': [
            # Een eigen platform; /mostviewed is een ranglijst van dertig verhalen zonder kopje
            _eigen_los('omroepbrabant_nl', 'brabant', platforms.omroep_brabant, pad='/mostviewed',
                       id_patroon=r'/nieuws/(\d+)/'),
            *_dpg('brabant', ED, 'ed', DPG_ZUID),
            *_dpg('brabant', BD, 'bd', DPG_ZUID),
            *_dpg('brabant', BNDESTEM, 'bndestem', DPG_ZUID),
            *_dpg('brabant', AD_BRABANT, 'ad', DPG_ZUID),
            *_dpg('brabant', GELDERLANDER_BRABANT, 'gelderlander', DPG_ZUID),
            *_indebuurt('brabant', INDEBUURT_BRABANT),
            *_lokaal_brabant(),
        ],
        'fryslan': [
            # Omrop Fryslân toont nergens een meest-gelezen-lijst (gekeken op 23 december 2026) en
            # is daarom geen bron. De eigen artikelen gaan wel mee: zie regios.json en eigen.py.
            *_ad('fryslan', AD_FRYSLAN),
            _mediahuis('lc_nl', 'Leeuwarder Courant', 'fryslan', 'lc.nl', *FRYSLAN),
            *_lokaal_fryslan(),
        ],
        'nh': [
            # NH en AT5 zijn van één organisatie en hebben hetzelfde platform. AT5 telt als tweede
            # eigen site, zoals Den Haag FM bij West. Elk nummert zijn eigen artikelen.
            _eigen_los('nhnieuws_nl', 'nh', platforms.nh_media, id_patroon=r'/nieuws/(\d+)/'),
            _eigen_los('at5_nl', 'nh', platforms.nh_media, id_patroon=r'/artikelen/(\d+)/'),
            _parool('nh', 'amsterdam', 'Amsterdam'),
            *_dpg('nh', AD_NH, 'ad', DPG_NOORDHOLLAND),
            _mediahuis('noordhollandsdagblad_nl', 'Noordhollands Dagblad', 'nh',
                       'noordhollandsdagblad.nl', *NOORD_HOLLAND_NOORD),
            _mediahuis('haarlemsdagblad_nl', 'Haarlems Dagblad', 'nh', 'haarlemsdagblad.nl',
                       'haarlem', 'haarlemmermeer', 'heemstede', 'bloemendaal', 'zandvoort'),
            _mediahuis('gooieneemlander_nl', 'De Gooi- en Eemlander', 'nh', 'gooieneemlander.nl',
                       'hilversum', 'gooise-meren', 'huizen', 'blaricum', 'laren-nh'),
            _mediahuis('ijmuidercourant_nl', 'IJmuider Courant', 'nh', 'ijmuidercourant.nl',
                       'velsen', 'beverwijk', 'heemskerk'),
            *_indebuurt('nh', INDEBUURT_NH),
            *_lokaal_nh(),
        ],
    }
    onbekend = set(per_regio) - set(regios.ALLE_REGIOS)
    if onbekend:
        raise ValueError(f'Regio niet in regios.json: {sorted(onbekend)}')

    # De WOS schrijft over het Westland (West) én over Maassluis en Hoek van Holland (Rijnmond)
    # en staat daarom op beide borden. Hij wordt één keer opgehaald; de tweede plek telt mee in
    # de volgorde van Rijnmond maar is geen eigen bron in BRONNEN.
    extra = {regio: [] for regio in per_regio}
    wos = next(b for b in per_regio['west'] if b['site_id'] == 'wos_nl')
    extra['rijnmond'].append(_ook_in(wos, 'rijnmond', _bereik('omroep', 'maassluis', 10)))
    # Het Dagblad van het Noorden is de krant van Groningen én Drenthe: één voorpagina, twee borden
    dvhn = next(b for b in per_regio['noord'] if b['site_id'] == 'dvhn_nl')
    extra['drenthe'].append(_ook_in(dvhn, 'drenthe', _bereik('dagblad', *DRENTHE)))
    noorder = next(b for b in per_regio['noord'] if b['site_id'] == 'noordernieuws_nl')
    extra['drenthe'].append(_ook_in(noorder, 'drenthe', _bereik('online', *DRENTHE)))

    # Stedendriehoek schrijft over Apeldoorn en Zutphen (Gelderland) en over Deventer (Oost)
    driehoek = next(b for b in per_regio['gelderland'] if b['site_id'] == 'stedendriehoek_nl')
    extra['oost'].append(_ook_in(driehoek, 'oost', _bereik('online', 'deventer')))

    # De plek op het bord: eigen sites eerst, daarna op geschat bereik. Bij gelijk bereik
    # blijft de volgorde van dit bestand staan.
    alles = []
    for regio in regios.ALLE_REGIOS:        # de volgorde van regios.json
        lijst = per_regio.get(regio, [])
        op_bereik = sorted(lijst + extra.get(regio, []),
                           key=lambda b: (b['soort'] != 'eigen', -b['bereik']))
        for volgorde, bron in enumerate(op_bereik, start=1):
            bron['volgorde'] = volgorde
        alles += lijst

    ids = [p['site_id'] for b in alles for p in plekken(b)]
    dubbel = sorted({i for i in ids if ids.count(i) > 1})
    if dubbel:
        raise ValueError(f'Dubbele site_id: {dubbel}. Geef de gemeente een eigen sleutel (zie _gemeente).')
    return alles


BRONNEN = _bouw()
# De regio's met een bord: die waar bronnen voor zijn, in de volgorde van regios.json
REGIOS = tuple(dict.fromkeys(b['regio'] for b in BRONNEN))

# De voorpagina's van Mediahuis: hooguit om de vijfenhalf uur, en altijd een tweede kans, ook
# na een wachtpagina (_tweede_poging in main.py)
MIN_WACHT_BRON = {b['site_id']: MEDIAHUIS_WACHT for b in BRONNEN if b['concern'] == 'mediahuis'}
ALTIJD_HERKANSEN = set(MIN_WACHT_BRON)
MIN_WACHT_BRON.update({site_id: DAGELIJKS_WACHT for site_id in DAGELIJKS})


# ─────────────────────────── uitzetten per uitgever ───────────────────────────
#
# Met de variabele JL_UIT (GitHub, Settings, Secrets and variables, Actions, tabblad Variables)
# zet je bronnen uit zonder de code aan te raken: een concern ('dpg'), een naam ('DPG Media') of
# een losse site_id ('ad_delft'), gescheiden door komma's. Vanaf de eerstvolgende ronde worden ze
# niet meer opgehaald en verdwijnen hun blokken van de site. Maak de variabele leeg en ze komen
# terug. Wat al opgeslagen was verloopt vanzelf met de bewaartermijn.

CONCERN_NAMEN = {
    'dpg': 'DPG Media', 'mediahuis': 'Mediahuis', 'rodi': 'Rodi Media', 'bdu': 'BDU',
    'hetkontakt': 'Kontakt Mediapartners', 'digitaaldagblad': 'Digitaal Dagblad',
    'lokaal24': 'Lokaal24', 'schakel': 'De Schakel', 'koerier': 'De Koerier',
    'debode': 'Uitgeverij de Bode', 'grootmedia': 'GrootMedia', 'kliknieuws': 'Kliknieuws',
    'nieuwsnl': 'Nieuws.nl', 'entermedia': 'Enter Media', 'regiomediagroep': 'Regio Media Groep',
    'brugmedia': 'Brugmedia', 'huisaanhuis_twente': 'Huis aan Huis Twente',
    'huisaanhuis_veluwe': 'Huis aan Huis Veluwe',
    'zva': 'Zeeuwsch Vlaams Advertentieblad', 'drentsnieuws': 'Drents Nieuws',
    'emdejong': 'Em. de Jong Media', 'dasmedia': 'DAS Mediacentrum', 'xyto': 'Dagbladen van XYTO',
    'rondomvandaag': 'RondOm Vandaag', '112nederland': '112-sites per provincie',
    'hartvan': 'Hart van Zuidplas en Waddinxveen',
}


def _plat(tekst):
    return ''.join(c for c in tekst.lower() if c.isalnum() or c == '_')


def uitgezet(tekst):
    """Leest JL_UIT. Geeft de bronnen die uit staan en de woorden die niets betekenden.

    Een woord is een concern ('dpg'), de naam van een concern ('DPG Media', hoofdletters en
    spaties maken niet uit) of een site_id. Eigen sites kun je alleen op hun site_id uitzetten."""
    woorden = [w.strip() for w in (tekst or '').replace(';', ',').split(',') if w.strip()]
    op_naam = {_plat(naam): sleutel for sleutel, naam in CONCERN_NAMEN.items()}
    concerns, losse, onbekend = set(), set(), []
    alle_concerns = {b['concern'] for b in BRONNEN if b['soort'] != 'eigen'}
    alle_ids = {b['site_id'] for b in BRONNEN}
    for woord in woorden:
        plat = _plat(woord)
        if plat in alle_concerns:
            concerns.add(plat)
        elif op_naam.get(plat) in alle_concerns:
            concerns.add(op_naam[plat])
        elif plat in alle_ids:
            losse.add(plat)
        else:
            onbekend.append(woord)
    uit = [b for b in BRONNEN
           if b['site_id'] in losse or (b['concern'] in concerns and b['soort'] != 'eigen')]
    return uit, onbekend


def concern_naam(sleutel):
    return CONCERN_NAMEN.get(sleutel, sleutel)


def groep_voor(tijd_utc):
    """In welk blok van twee uur dit valt, Nederlandse tijd: 0 vanaf 06:00 tot en met 9 om 00:00.
    Een ronde in de nachtpauze krijgt 10 of 11."""
    lokaal = tijd_utc.astimezone(klok.NEDERLAND)
    return ((lokaal.hour - klok.PAUZE_TOT_UUR) % 24) // 2


# Voor de vaste indeling: in hoeveel groepen een niveau verdeeld is. Met tien blokken per dag komt
# het middelste niveau zo drie of vier keer per dag langs en het langzame twee keer.
GROEPEN = {'2u': 1, '8u': 3, '24u': 5}


def _vaste_groepen(tijd_utc, bronnen):
    """De indeling op de klok: voor als de Worker niet kan zeggen wat het langst geleden is."""
    blok = groep_voor(tijd_utc)
    gekozen = []
    for ritme, groepen in GROEPEN.items():
        van_dit_ritme = [b for b in bronnen if b['ritme'] == ritme]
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


def _is_ochtendronde(tijd_utc):
    return tijd_utc.astimezone(klok.NEDERLAND).hour == OCHTEND_UUR


def _min_wacht(bron, tijd_utc):
    """Hoeveel uur er minstens tussen twee keer ophalen zit. De uitzonderingen per bron (Mediahuis)
    gaan altijd voor, ook in de ochtend."""
    if bron['site_id'] in MIN_WACHT_BRON:
        return MIN_WACHT_BRON[bron['site_id']]
    if bron['ritme'] == '8u' and _is_ochtendronde(tijd_utc):
        return OCHTEND_WACHT
    return MIN_WACHT[bron['ritme']]


def kies_bronnen(tijd_utc, alles=False, laatste=None, uit=()):
    """De bronnen voor deze ronde, op volgorde. Bronnen in `uit` (zie uitgezet) gaan nooit mee.

    Met `laatste` (per site_id het tijdstip van de laatste poging, uit de Worker) staan de snelle
    bronnen voorop. Daarna volgen alle andere bronnen die lang genoeg geleden zijn opgehaald
    (MIN_WACHT), te beginnen bij wat het langst wacht in verhouding tot zijn niveau. De ronde
    werkt die rij af tot zijn tijd op is; wat niet aan bod komt staat de volgende keer verder
    vooraan. Zo raakt geen niveau achterop als de tijd krap is, en gaat er vanzelf meer mee als
    de bronnen sneller gaan. Slaat GitHub een ronde over of start hij te laat, dan schuift er
    niets scheef. Zonder `laatste` valt de keuze terug op een vaste indeling op de klok.
    """
    weg = {b['site_id'] for b in uit}
    bronnen = [b for b in BRONNEN if b['site_id'] not in weg]
    if alles:
        return bronnen
    if laatste is None:
        return _vaste_groepen(tijd_utc, bronnen)

    gekozen = [b for b in bronnen if b['ritme'] == '2u']
    rest = [b for b in bronnen if b['ritme'] != '2u'
            and wachttijd(b, tijd_utc, laatste) >= _min_wacht(b, tijd_utc)]
    # stabiel: bij gelijke stand de volgorde van BRONNEN
    rest.sort(key=lambda b: drang(b, tijd_utc, laatste), reverse=True)
    if _is_ochtendronde(tijd_utc):
        # Eerst het middelste niveau; wat daardoor blijft liggen past in de rustige ronde van 09:00
        rest.sort(key=lambda b: b['ritme'] != '8u' or b['site_id'] in MIN_WACHT_BRON)
    return gekozen + rest
