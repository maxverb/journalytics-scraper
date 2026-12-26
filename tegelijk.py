"""Meer uitgevers tegelijk ophalen, en per uitgever altijd één verzoek tegelijk.

Een ronde haalt zijn bronnen op in een paar draden (JL_TEGELIJK, standaard 3). Elke uitgever is een
baan: zodra een draad een bron van een uitgever pakt, is die hele uitgever deze ronde van die draad.
Zo krijgt een site nooit twee verzoeken tegelijk, gelden de pauzes tussen twee verzoeken gewoon, en
blijft de cookietoestemming van het AD in dezelfde browser. Alleen verschillende uitgevers gaan
naast elkaar.

Elke draad heeft zijn eigen browser: Playwright laat zich niet over draden verdelen.
"""
import contextlib
import io
import os
import sys
import threading

import eigen

AANTAL = max(1, int(os.environ.get('JL_TEGELIJK') or 3))

_EIGEN_REGIO = {s['site_id']: s['regio'] for s in eigen.EIGEN_SITES}


def baan(bron):
    """De uitgever van een bron. De eigen sites van één omroep (NH en AT5, Omroep West en Den Haag
    FM) tellen samen als één uitgever."""
    regio = _EIGEN_REGIO.get(bron['site_id'])
    return eigen_baan(regio) if regio else bron['concern']


def eigen_baan(regio):
    return f'eigen:{regio}'


class Verdeler:
    """Deelt de bronnen uit aan de draden, en daarna de eigen sites per regio."""

    def __init__(self, te_doen, eigen_regios=(), een_draad=False):
        self._wacht = [(i, b, baan(b)) for i, b in enumerate(te_doen)]
        self._regios = list(eigen_regios)
        self._een_draad = een_draad
        self._van = {}              # baan → de draad die hem deze ronde heeft
        self._klaar = set()         # draden die geen bronnen meer ophalen, ook geen tweede poging
        self._slot = threading.Condition()

    def volgende(self, draad):
        """De volgende bron voor deze draad, of None als er voor hem niets meer is. De snelle
        bronnen gaan voor. Daarna maakt een draad eerst zijn eigen uitgevers af, zodat de grootste
        (het AD en de andere kranten van DPG) niet blijft liggen; dan pas pakt hij er een bij."""
        with self._slot:
            keuze = None
            for plek, (i, bron, b) in enumerate(self._wacht):
                eigenaar = self._van.get(b)
                if eigenaar not in (None, draad):
                    continue
                rang = (bron['ritme'] != '2u', eigenaar is None and not self._een_draad, i)
                if keuze is None or rang < keuze[0]:
                    keuze = (rang, plek)
            if keuze is None:
                return None
            _, bron, b = self._wacht.pop(keuze[1])
            self._van[b] = draad
            return bron

    def bronnen_klaar(self, draad):
        with self._slot:
            self._klaar.add(draad)
            self._slot.notify_all()

    def volgende_regio(self, draad):
        """De volgende regio waarvan de eigen artikelen verzameld mogen worden. Is een andere draad
        nog met die omroep bezig, dan wacht deze: ook daar gaat er één verzoek tegelijk heen."""
        with self._slot:
            while self._regios:
                for regio in self._regios:
                    eigenaar = self._van.get(eigen_baan(regio))
                    if eigenaar in (None, draad) or eigenaar in self._klaar:
                        self._regios.remove(regio)
                        return regio
                self._slot.wait()
            return None


# ───────────────────────── het logboek: per bron één blok ─────────────────────────

_draad = threading.local()


class _Uitvoer(io.TextIOBase):
    """Staat tijdens de ronde op de plek van sys.stdout. Wat een draad binnen blok() print gaat
    eerst in het geheugen, zodat de regels van twee bronnen niet door elkaar komen te staan."""

    def __init__(self, echt):
        self._echt = echt
        self._slot = threading.Lock()

    def write(self, tekst):
        buffer = getattr(_draad, 'buffer', None)
        if buffer is not None:
            buffer.append(tekst)
        else:
            with self._slot:
                self._echt.write(tekst)
        return len(tekst)

    def flush(self):
        with self._slot:
            self._echt.flush()


@contextlib.contextmanager
def logboek():
    """Zet het logboek per blok aan voor de duur van het ophalen."""
    echt = sys.stdout
    sys.stdout = _Uitvoer(echt)
    try:
        yield
    finally:
        sys.stdout = echt


@contextlib.contextmanager
def blok():
    """Alles wat deze draad hierbinnen print komt in één keer in het logboek."""
    _draad.buffer = []
    try:
        yield
    finally:
        tekst = ''.join(_draad.buffer)
        _draad.buffer = None
        if tekst:
            sys.stdout.write(tekst)
