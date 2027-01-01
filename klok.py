"""De nachtpauze: tussen de ronde van middernacht en 06:00 lopen er alleen lichte rondes.

De Worker start de rondes (worker/src/klok.js, dezelfde uren). In de nachtpauze haalt een ronde alleen
de snelle bronnen op en rekent hij niets uit (main.py), volgt het taalmodel niet (taalmodel.py) en
springt een run uit GitHubs eigen schema niet in.
"""
from datetime import timezone
from zoneinfo import ZoneInfo

NEDERLAND = ZoneInfo('Europe/Amsterdam')
PAUZE_TOT_UUR = 6           # de eerste gewone ronde van de dag start om 06:00
# De laatste gewone ronde start om 00:00. Start die iets te laat, dan is hij tot 00:30 nog gewoon.
PAUZE_VANAF_MINUUT = 30


def oneven_uur(moment_utc):
    """Een extra ronde tussen twee gewone in: dan rekent alleen de pilot opnieuw (main.py) en slaat het
    taalmodel over (taalmodel.py)."""
    return moment_utc.astimezone(NEDERLAND).hour % 2 == 1


def in_nachtpauze(moment_utc):
    """Waar in de nacht, als er alleen lichte rondes lopen (Nederlandse tijd, zomer en winter)."""
    lokaal = moment_utc.astimezone(NEDERLAND) if moment_utc.tzinfo else \
        moment_utc.replace(tzinfo=timezone.utc).astimezone(NEDERLAND)
    if lokaal.hour >= PAUZE_TOT_UUR:
        return False
    return lokaal.hour > 0 or lokaal.minute >= PAUZE_VANAF_MINUUT
