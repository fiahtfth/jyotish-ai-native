"""Quarantine for PyJHora-specific state and helpers.

PyJHora keeps its calculation settings in process globals. Everything that
pushes `CalcSettings` into those globals or builds its `Place`/`Date` structs lives here.
`ephem.Place` must never reach PyJHora: call `jplace(...)` at every remaining PyJHora call site. Modules that
still import PyJHora directly are listed in the ALLOWLIST of
tests/test_runtime_boundary.py.

All entry points are called by `engine` while it holds `calc_lock`.
"""
import swisseph as swe
from jhora import const
from jhora.panchanga import drik
from jhora.horoscope.chart import charts

from . import ephem
from .settings import CalcSettings

JHORA_EPHE_PATH = const._ephe_path   # fallback search dir for PyJHora-internal ephemeris reads
_configured = False
_true_node_ok: bool | None = None


def _drik_globals() -> dict:
    """The namespace drik's own functions resolve module globals in.

    PyJHora loads `drik` into a private globals dict and re-exports a module
    object whose __dict__ is a copy: `drik.X = v` updates only the copy, so
    names read *inside* drik functions (PLANET_FLAGS) would keep the stale
    value. Patch this dict — and the module attribute too, for callers that
    read `drik.X` as an attribute.
    """
    return drik.sidereal_longitude.__globals__


def configure() -> None:
    """One-time PyJHora setup: the extra ayanamsa ids."""
    global _configured
    if _configured:
        return
    for name, sid in ephem.AYANAMSA_IDS.items():
        const.available_ayanamsa_modes[name] = sid
    _configured = True


def true_node_supported() -> bool:
    """Smoke test: PyJHora true-node mode returns Rahu equal to swe TRUE_NODE."""
    global _true_node_ok
    if _true_node_ok is None:
        prev = const._use_true_nodes_for_rahu_ketu
        try:
            drik.set_planet_list(set_rahu_ketu_as_true_nodes=True)
            jd = 2459580.5
            smoke = drik.Place("smoke", 25.4, 82.57, 5.5)
            swe.set_topo(82.57, 25.4, 0.0)   # safe; needed only if TOPOCTR flag is on
            rasi = charts.rasi_chart(jd, smoke)
            rahu = next(p for p in rasi if p[0] == 7)[1]
            got = rahu[0] * 30 + rahu[1]
            want = swe.calc_ut(jd - 5.5 / 24, swe.TRUE_NODE, drik.PLANET_FLAGS)[0][0] % 360
            d = abs(got - want) % 360
            _true_node_ok = min(d, 360 - d) < 0.01
        except Exception:
            _true_node_ok = False
        finally:
            drik.set_planet_list(set_rahu_ketu_as_true_nodes=prev)
    return _true_node_ok


def sync(cs: CalcSettings) -> None:
    """Push `cs` into PyJHora's globals (the swisseph half is `ephem.apply_frame`)."""
    configure()
    if cs.node == "true" and not true_node_supported():
        raise ValueError("node='true' is not supported: PyJHora's true-node mode failed "
                         "its smoke test in this environment; use node='mean'.")
    drik.set_ayanamsa_mode(cs.ayanamsa)
    const._use_true_nodes_for_rahu_ketu = cs.node == "true"
    drik.set_planet_list(set_rahu_ketu_as_true_nodes=cs.node == "true")
    const.PLANET_POSITIONS_TRUE = cs.positions == "true"
    # topocentric adds swe.FLG_TOPOCTR; drik._set_observer then feeds the
    # chart's lat/lon to swe.set_topo before every place-aware call.
    const.PLANET_POSITIONS_GEOCENTRIC = cs.center == "geocentric"
    drik.refresh_planet_flags()
    drik.PLANET_FLAGS = _drik_globals()["PLANET_FLAGS"]   # keep the copied module attr in sync


def jplace(place) -> "drik.Place":
    """PyJHora Place from a birth-like tuple/Place (name, latitude, longitude, timezone)."""
    if isinstance(place, drik.Place):
        return place
    name, lat, lon, tz = place
    return drik.Place(name, lat, lon, tz)


def jdate(birth) -> "drik.Date":
    return drik.Date(birth.year, birth.month, birth.day)


