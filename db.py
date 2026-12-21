import os
import requests
from datetime import datetime
from zoneinfo import ZoneInfo

SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")

def _headers():
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
    }

def db_get(tabel, filters={}):
    params = {k: f"eq.{v}" for k, v in filters.items()}
    params["select"] = "*"
    r = requests.get(f"{SUPABASE_URL}/rest/v1/{tabel}", headers=_headers(), params=params)
    return r.json()

def db_insert(tabel, data):
    h = {**_headers(), "Prefer": "return=representation"}
    r = requests.post(f"{SUPABASE_URL}/rest/v1/{tabel}", headers=h, json=data)
    return r.json()

def db_update(tabel, filters, data):
    params = {k: f"eq.{v}" for k, v in filters.items()}
    requests.patch(f"{SUPABASE_URL}/rest/v1/{tabel}", headers=_headers(), params=params, json=data)

def nu():
    return datetime.now(ZoneInfo('Europe/Amsterdam')).isoformat()

def sla_op(artikelen):
    if not artikelen:
        return 0
    opgeslagen = 0
    tijdstip = nu()
    for artikel in artikelen:
        try:
            bestaand = []
            if artikel.get('publisher_id'):
                bestaand = db_get('artikelen', {
                    'publisher_id': artikel['publisher_id'],
                    'uitgever': artikel['uitgever']
                })
            if not bestaand:
                bestaand = db_get('artikelen', {'url': artikel['url']})

            if bestaand and isinstance(bestaand, list) and len(bestaand) > 0:
                artikel_id = bestaand[0]['id']
                db_update('artikelen', {'id': artikel_id}, {
                    'laatste_gezien': tijdstip,
                    'titel': artikel['titel'],
                    'premium': artikel['premium'],
                    'sectie': artikel.get('sectie'),
                    'publisher_id': artikel.get('publisher_id'),
                    'publicatie_tijd': artikel.get('publicatie_tijd'),
                    'uitgever': artikel['uitgever'],
                    'aantal_keren_gezien': bestaand[0].get('aantal_keren_gezien', 1) + 1,
                })
            else:
                nieuw = db_insert('artikelen', {
                    'url': artikel['url'],
                    'titel': artikel['titel'],
                    'site_id': artikel['site_id'],
                    'uitgever': artikel['uitgever'],
                    'publisher_id': artikel.get('publisher_id'),
                    'premium': artikel['premium'],
                    'publicatie_tijd': artikel.get('publicatie_tijd'),
                    'sectie': artikel.get('sectie'),
                    'eerste_gezien': tijdstip,
                    'laatste_gezien': tijdstip,
                })
                artikel_id = nieuw[0]['id']

            db_insert('posities', {
                'artikel_id': artikel_id,
                'site_id': artikel['site_id'],
                'collectie_id': artikel['collectie_id'],
                'collectie_type': artikel['collectie_type'],
                'positie': artikel['positie'],
                'tijdstip': tijdstip,
                'scrape_url': artikel['scrape_url'],
            })
            opgeslagen += 1
        except Exception as e:
            print(f"  ✗ Opslaan: {e}")
    return opgeslagen

def log_run(site_id, succes, aantal, foutmelding=None, duur=0):
    try:
        db_insert('scrape_log', {
            'site_id': site_id,
            'succes': succes,
            'aantal_gevonden': aantal,
            'foutmelding': foutmelding,
            'duur_seconden': duur,
        })
    except:
        pass
