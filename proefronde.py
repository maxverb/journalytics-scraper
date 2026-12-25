"""Tijdelijke proef: eigen artikelen per omroep, en staat de voorpagina van Flevoland in de sitemap?"""
import eigen, licht
from browser import BrowserSessie, haal_pagina_op
for site in [s for s in eigen.EIGEN_SITES if 'flevoland' in s['site_id']]:
    a = eigen.verzamel(site, haal_pagina=licht.haal)
    if 'flevoland' in site['site_id']:
        tijden = sorted(x['publicatie_tijd'] or '' for x in a)
        print('   ', tijden[0], tijden[-1], [x['titel'] for x in a[:3]])
        fl, ids = site, {x['publisher_id'] for x in a}
with BrowserSessie():
    b = eigen.uit_pagina(fl, haal_pagina_op(fl['basis']), fl['basis'])
    print('voorpagina met browser', len(b), 'niet gevonden:', [x['url'] for x in b if x['publisher_id'] not in ids])
