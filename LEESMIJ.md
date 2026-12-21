# Journalytics-archief

Dit archief wordt automatisch bijgehouden door de scraper van Journalytics. De database van
Journalytics zelf bewaart metingen maar ongeveer een maand; hier blijft alles staan. Deze branch
bevat alleen gegevens; de code staat op de branch main.

Per dag komen er twee bestanden bij, in CSV (komma als scheidingsteken, UTF-8). Een dag loopt
van middernacht tot middernacht, Nederlandse tijd.

## posities/JAAR/JJJJ-MM-DD.csv

Eén rij per meting: een kop die op dat moment op die plek stond in de meest-gelezen-lijst van
die bron. Dezelfde kop komt dus terug bij elke meting waarin hij in een lijst stond.

| Kolom | Betekenis |
|---|---|
| datum, tijd | Moment van de meting, Nederlandse tijd |
| tijdstip_utc | Hetzelfde moment in UTC; alle bronnen van één ronde hebben hetzelfde tijdstip |
| regio | west of rijnmond: op welk bord de bron staat |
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

Een dag zonder metingen (bijvoorbeeld door een storing) heeft geen bestand.
