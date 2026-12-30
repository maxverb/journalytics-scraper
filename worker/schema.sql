-- Journalytics-database (Cloudflare D1). Alle tijden staan in UTC als 'JJJJ-MM-DDTUU:MM:SSZ'.
-- Dit bestand mag elke keer opnieuw worden uitgevoerd: bestaande tabellen blijven staan.

CREATE TABLE IF NOT EXISTS sites (
  site_id          TEXT PRIMARY KEY,
  naam             TEXT NOT NULL,
  regio            TEXT NOT NULL,          -- een van de regio's uit regios.json
  soort            TEXT NOT NULL,          -- 'eigen', 'ad', 'indebuurt', 'krant', 'lokaal', 'online' of 'trending'
  ritme            TEXT NOT NULL,          -- '2u', '8u' of '24u' (tot 9 december 2026 ook '6u')
  volgorde         INTEGER NOT NULL DEFAULT 999,
  scrape_url       TEXT,
  laatste_poging   TEXT,                   -- ronde waarin het laatst geprobeerd is
  laatste_tijdstip TEXT,                   -- ronde van de laatste gelukte lijst
  laatste_aantal   INTEGER,
  laatste_fout     TEXT                    -- leeg als de laatste poging lukte
);

CREATE TABLE IF NOT EXISTS artikelen (
  id                  INTEGER PRIMARY KEY,
  sleutel             TEXT NOT NULL UNIQUE,  -- uitgever + artikel-id, of anders de url
  url                 TEXT NOT NULL,
  titel               TEXT NOT NULL,
  site_id             TEXT NOT NULL,         -- bron waar het artikel het eerst gezien is
  uitgever            TEXT,
  publisher_id        TEXT,
  premium             INTEGER NOT NULL DEFAULT 0,
  publicatie_tijd     TEXT,
  sectie              TEXT,
  eerste_gezien       TEXT NOT NULL,
  laatste_gezien      TEXT NOT NULL,
  aantal_keren_gezien INTEGER NOT NULL DEFAULT 1   -- niet meer bijgehouden sinds 25 december 2026
);

CREATE TABLE IF NOT EXISTS posities (
  site_id    TEXT NOT NULL,
  tijdstip   TEXT NOT NULL,                -- de ronde
  positie    INTEGER NOT NULL,
  artikel_id INTEGER NOT NULL,
  PRIMARY KEY (site_id, tijdstip, positie)
) WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS posities_artikel ON posities (artikel_id);
-- Er is geen index op tijdstip alleen: die kostte bij elke plek een extra geschreven rij.
-- Een opdracht op tijdstip begint daarom bij site_id (de
-- primaire sleutel), zoals VERWIJDER_PLEKKEN in src/index.js. Tot 26 december 2026 bestond hij wel.
DROP INDEX IF EXISTS posities_tijdstip;

-- Een meting waarop de lijst precies gelijk was aan een eerdere: één rij in plaats van alle plekken
-- opnieuw. De plekken staan in `posities` onder tijdstip `van` (zie METINGEN in src/index.js).
CREATE TABLE IF NOT EXISTS gelijk (
  site_id  TEXT NOT NULL,
  tijdstip TEXT NOT NULL,                  -- de ronde
  van      TEXT NOT NULL,                  -- de ronde waar de plekken van in `posities` staan
  PRIMARY KEY (site_id, tijdstip)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS scrape_log (
  id            INTEGER PRIMARY KEY,
  ronde         TEXT NOT NULL,
  site_id       TEXT NOT NULL,
  succes        INTEGER NOT NULL,
  aantal        INTEGER NOT NULL DEFAULT 0,
  duur_seconden REAL,
  foutmelding   TEXT
);

CREATE INDEX IF NOT EXISTS scrape_log_ronde ON scrape_log (ronde);

CREATE TABLE IF NOT EXISTS rondes (
  ronde                TEXT PRIMARY KEY,
  klaar_om             TEXT NOT NULL,
  bronnen_gelukt       INTEGER NOT NULL DEFAULT 0,
  bronnen_mislukt      INTEGER NOT NULL DEFAULT 0,
  bronnen_overgeslagen INTEGER NOT NULL DEFAULT 0,
  artikelen            INTEGER NOT NULL DEFAULT 0,
  duur_seconden        REAL
);

CREATE TABLE IF NOT EXISTS meta (
  sleutel TEXT PRIMARY KEY,
  waarde  TEXT
);

-- Mislukte inlogpogingen per (versleuteld) adres per tien minuten, tegen eindeloos raden.
CREATE TABLE IF NOT EXISTS inlogpogingen (
  wie     TEXT NOT NULL,
  venster INTEGER NOT NULL,
  n       INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (wie, venster)
) WITHOUT ROWID;

-- Gebruik van de site: per dag welke apparaten (browsers) hem openden. Het apparaat is een
-- willekeurig nummer dat de browser zelf bewaart, hier gezouten en versleuteld opgeslagen. Geen
-- namen, geen adressen. Eén rij per apparaat per dag.
CREATE TABLE IF NOT EXISTS gebruik (
  dag      TEXT NOT NULL,                  -- Nederlandse datum, JJJJ-MM-DD
  apparaat TEXT NOT NULL,
  regio    TEXT NOT NULL,                  -- de regio die het apparaat die dag het eerst opende
  tv       INTEGER NOT NULL DEFAULT 0,     -- 1 = het bord op een tv-scherm
  PRIMARY KEY (dag, apparaat)
) WITHOUT ROWID;

-- Wat er gebruikt wordt: per apparaat per dag per regio één rij met tellingen, als JSON
-- ('scherm:start' → 3, 'knop:zoek' → 1, 'klik:concurrent:start' → 2, 'bezoek:ochtend' → 1). Het
-- apparaat is dezelfde afdruk als in `gebruik`. Geen naam, geen kop, geen zoekwoord. De site
-- stuurt telkens de stand van de hele dag; de rij wordt dan vervangen.
CREATE TABLE IF NOT EXISTS gebruik_tel (
  dag       TEXT NOT NULL,                 -- Nederlandse datum, JJJJ-MM-DD
  apparaat  TEXT NOT NULL,
  regio     TEXT NOT NULL,
  tellingen TEXT NOT NULL,                 -- JSON: wat → hoe vaak die dag
  PRIMARY KEY (dag, apparaat, regio)
) WITHOUT ROWID;

-- Net binnen: wat een uitgever op zijn pagina als nieuw toont (het blok "Net binnen" op de
-- gemeentepagina's van de dagbladen). Eén rij per verhaal per regio, met het moment waarop het
-- voor het eerst gezien is. Komt het verhaal later in een meest-gelezen-lijst, dan heeft het in
-- `artikelen` dezelfde sleutel.
CREATE TABLE IF NOT EXISTS gepubliceerd (
  regio           TEXT NOT NULL,
  sleutel         TEXT NOT NULL,           -- uitgever + artikel-id, zoals in artikelen
  site_id         TEXT NOT NULL,           -- de pagina waar het in deze regio het eerst stond
  url             TEXT NOT NULL,
  titel           TEXT NOT NULL,
  premium         INTEGER NOT NULL DEFAULT 0,
  sectie          TEXT,
  publicatie_tijd TEXT,                    -- het tijdstip dat de uitgever toont (alleen op de dag zelf)
  publicatie_dag  TEXT,                    -- de dag die de uitgever toont, JJJJ-MM-DD
  eerste_gezien   TEXT NOT NULL,           -- de ronde
  PRIMARY KEY (regio, sleutel)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS gepubliceerd_tijd ON gepubliceerd (regio, eerste_gezien);

-- Alle artikelen die op de eigen sites staan (niet alleen de meest gelezen). Hiermee wordt
-- bepaald of wij een verhaal van een concurrent ook hebben.
CREATE TABLE IF NOT EXISTS eigen_artikelen (
  id              INTEGER PRIMARY KEY,
  sleutel         TEXT NOT NULL UNIQUE,    -- site + artikel-id, of anders site + url
  site_id         TEXT NOT NULL,
  regio           TEXT NOT NULL,
  url             TEXT NOT NULL,
  titel           TEXT NOT NULL,
  sectie          TEXT,
  publicatie_tijd TEXT,                    -- alleen als de site die zelf geeft
  eerste_gezien   TEXT NOT NULL,
  laatste_gezien  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS eigen_artikelen_regio ON eigen_artikelen (regio, laatste_gezien);

-- De intro en de trefwoorden van een eigen artikel, voor de vergelijking: een concurrent kopt
-- hetzelfde nieuws vaak anders, in onze intro staan de naam, de plaats en het onderwerp meestal
-- wel. In een eigen tabel en niet als kolommen erbij: dit bestand wordt bij elke uitrol opnieuw
-- uitgevoerd en een kolom toevoegen kan maar één keer.
CREATE TABLE IF NOT EXISTS eigen_tekst (
  sleutel        TEXT PRIMARY KEY,         -- dezelfde als in eigen_artikelen
  intro          TEXT NOT NULL DEFAULT '',
  trefwoorden    TEXT NOT NULL DEFAULT '', -- gescheiden door ' | '
  pagina_gelezen INTEGER NOT NULL DEFAULT 0, -- de versie van de lezer (PAGINA_LEZER) die de artikelpagina las; 0: nog niet gelezen
  bijgewerkt     TEXT NOT NULL
) WITHOUT ROWID;

-- Per verhaal van een concurrent en per regio: het best passende eigen artikel en het oordeel.
-- Per regio, omdat een bron in twee regio's op het bord kan staan (de WOS) en West en Rijnmond
-- elk met hun eigen artikelen vergelijken. Tot 9 december 2026 heette dit "koppelingen" en was
-- het er één per artikel; die tabel wordt weggegooid, de scraper vult de nieuwe binnen één ronde.
DROP TABLE IF EXISTS koppelingen;

CREATE TABLE IF NOT EXISTS oordelen (
  artikel_id INTEGER NOT NULL,
  regio      TEXT NOT NULL,
  eigen_id   INTEGER,                      -- leeg als er niets op lijkt
  score      REAL NOT NULL DEFAULT 0,      -- 0 tot 1
  oordeel    TEXT NOT NULL,                -- 'gehad', 'twijfel' of 'gemist'
  bijgewerkt TEXT NOT NULL,
  PRIMARY KEY (artikel_id, regio)
) WITHOUT ROWID;
-- Alleen de twijfelgevallen: zo leest /api/twijfel niet alle oordelen van alle omroepen
CREATE INDEX IF NOT EXISTS oordelen_twijfel ON oordelen (bijgewerkt) WHERE oordeel = 'twijfel';

-- Wat het taalmodel vond, apart van `oordelen`: daar schrijft de vergelijking op woorden elke ronde
-- overheen. koppelen.py en dit oordeel worden samengevoegd in taalmodel.py.
CREATE TABLE IF NOT EXISTS modeloordelen (
  artikel_id INTEGER NOT NULL,
  regio      TEXT NOT NULL,
  eigen_id   INTEGER,                      -- leeg bij 'gemist'
  oordeel    TEXT NOT NULL,                -- 'gehad', 'twijfel' of 'gemist'
  gezien     TEXT NOT NULL,                -- JSON: de eigen artikelen die het model al voorgelegd kreeg
  bijgewerkt TEXT NOT NULL,
  PRIMARY KEY (artikel_id, regio)
) WITHOUT ROWID;


-- Het onderwerp van een verhaal (onderwerp.py): '112', 'politiek', 'verkeer', 'sport', 'wonen', 'zorg' of
-- 'natuur'. Leeg: bekeken, maar niet zeker genoeg. Het hoort bij het verhaal, niet bij een regio.
CREATE TABLE IF NOT EXISTS onderwerplabels (
  artikel_id INTEGER PRIMARY KEY,
  onderwerp  TEXT NOT NULL
) WITHOUT ROWID;

-- Wat een redacteur van een paar vond (het onderdeel Twijfel en "Klopt niet" op de site). Gaat boven
-- `oordelen` en `modeloordelen`. De koppen staan erbij en deze tabel wordt niet opgeruimd: het zijn de
-- voorbeelden waarmee gemeten wordt of het taalmodel het goed doet.
CREATE TABLE IF NOT EXISTS redactieoordelen (
  regio       TEXT NOT NULL,
  artikel_id  INTEGER NOT NULL,            -- het verhaal van de concurrent
  eigen_id    INTEGER NOT NULL,            -- het artikel van ons
  antwoord    TEXT NOT NULL,               -- 'zelfde', 'anders' of 'onbekend' (weet ik niet)
  titel       TEXT NOT NULL,
  eigen_titel TEXT NOT NULL,
  eigen_intro TEXT NOT NULL DEFAULT '',
  was         TEXT NOT NULL,               -- wat de site ervan vond: 'gehad', 'twijfel' of 'gemist'
  model       TEXT,                        -- wat het taalmodel ervan vond; leeg als het dit paar niet zag
  rol         TEXT NOT NULL,               -- met welke soort inlog: 'gedeeld', 'omroep' of 'beheer'
  bijgewerkt  TEXT NOT NULL,
  PRIMARY KEY (regio, artikel_id, eigen_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS redactieoordelen_tijd ON redactieoordelen (regio, bijgewerkt);
