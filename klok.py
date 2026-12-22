"""De nachtpauze: tussen de ronde van middernacht en 06:00 lopen er geen rondes.

De Worker start de rondes (worker/src/klok.js, dezelfde regel). Dit bestand is er voor de reserve:
een run uit GitHubs eigen schema mag 's nachts niet inspringen omdat hij denkt dat Cloudflare
een ronde gemist heeft.
"""
from datetime import timezone
from zoneinfo import ZoneInfo

NEDERLAND = ZoneInfo('Europe/Amsterdam')
PAUZE_TOT_UUR = 6           # de eerste ronde van de dag start om 06:00
# De laatste ronde start om 00:00. Start die iets te laat, dan mag hij tot 00:30 nog.
PAUZE_VANAF_MINUUT = 30


def in_nachtpauze(moment_utc):
    """Waar als er op dit moment geen ronde hoort te starten (Nederlandse tijd, zomer en winter)."""
    lokaal = moment_utc.astimezone(NEDERLAND) if moment_utc.tzinfo else \
        moment_utc.replace(tzinfo=timezone.utc).astimezone(NEDERLAND)
    if lokaal.hour >= PAUZE_TOT_UUR:
        return False
    return lokaal.hour > 0 or lokaal.minute >= PAUZE_VANAF_MINUUT
