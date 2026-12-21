import re

def verwerk_titel(ruwe_titel):
    titel = ruwe_titel.strip()
    titel = re.sub(r'PREMIUM', '', titel, flags=re.IGNORECASE).strip()
    titel = re.sub(r'^\d{2}[:\-]\d{2}\s*[:\-,]\s*', '', titel).strip()
    if len(titel) > 40:
        anker = re.escape(titel[:25])
        match = re.search(anker, titel[25:])
        if match:
            knip = 25 + match.start()
            titel = titel[:knip].strip()
    return titel[:500]

def is_premium(ruwe_titel):
    return bool(re.search(r'premium', ruwe_titel, re.IGNORECASE))

def haal_publicatie_tijd(ruwe_titel):
    match = re.match(r'^(\d{2}[:\-]\d{2})', ruwe_titel.strip())
    return match.group(1).replace('-', ':') if match else None

def haal_publisher_id(url, site_id):
    match = re.search(r'~([a-zA-Z0-9]{6,})', url)
    if match:
        return match.group(1)
    return None

def haal_sectie(url, site_id):
    try:
        pad = '/'.join(url.split('/', 3)[3:]) if url.count('/') >= 3 else ''
        sectie = pad.split('/')[0].split('?')[0].strip().lower()
        geen_sectie = {'', 'www', 'nl', 'artikel', 'nieuws', 'home', 'index', 'meest-gelezen'}
        return None if sectie in geen_sectie or len(sectie) < 2 else sectie
    except:
        return None
