"""Quarantine for PyJHora-specific state and helpers.

PyJHora keeps its calculation settings in process globals. Everything that
pushes `CalcSettings` into those globals, patches its dasha-year helpers or
builds its `Place`/`Date` structs lives here. `ephem.Place` must never reach
PyJHora: call `jplace(...)` at every remaining PyJHora call site. Modules that
still import PyJHora directly are listed in the ALLOWLIST of
tests/test_runtime_boundary.py.

All entry points are called by `engine` while it holds `calc_lock`.
"""
import swisseph as swe
from jhora import const
from jhora.panchanga import drik
from jhora.horoscope.chart import charts
from jhora.horoscope.chart import strength as jstrength

from . import ephem
from .settings import CalcSettings

# PyJHora derives true_tropical / true_sidereal dasha dates from solar-arc
# searches (native). Constant-length modes are applied by wrapping its
# start/end-date helpers with plain arithmetic: days = years * constant.
_YEAR_TYPES = {"true_tropical": const.DHASA_YEAR_DURATION.TRUE_TROPICAL_YEAR,
               "true_sidereal": const.DHASA_YEAR_DURATION.TRUE_SIDEREAL_YEAR}
_CUSTOM_YEARS = {"julian": 365.25, "gregorian": const.average_gregorian_year,
                 "sidereal": const.sidereal_year, "savana_360": 360.0}

JHORA_EPHE_PATH = const._ephe_path   # fallback search dir for PyJHora-internal ephemeris reads
_configured = False
_custom_year_days: float | None = None
_orig_dhasa_year_duration = None
_orig_end_jd = None
_orig_start_jd = None
_true_node_ok: bool | None = None


def _dhasa_year_duration(dhasa_duration_type=None, *a, **kw):
    if _custom_year_days is not None and dhasa_duration_type is None:
        return _custom_year_days
    return _orig_dhasa_year_duration(dhasa_duration_type, *a, **kw)


def _dhasa_end_jd(start_jd, place, total_dasa_years):
    if _custom_year_days is not None:
        return start_jd + total_dasa_years * _custom_year_days
    return _orig_end_jd(start_jd, place, total_dasa_years)


def _dhasa_start_jd(jd_birth, place, fraction_elapsed, total_dasa_years, dasha_sesham_method=None):
    if _custom_year_days is None:
        return _orig_start_jd(jd_birth, place, fraction_elapsed, total_dasa_years, dasha_sesham_method)
    if dasha_sesham_method is None:
        dasha_sesham_method = const.default_dasha_sesham_method
    if dasha_sesham_method == const.DASHA_SESHAM_METHOD.REVERSE:
        fraction_elapsed = 1.0 - fraction_elapsed
    elif dasha_sesham_method == const.DASHA_SESHAM_METHOD.NONE:
        fraction_elapsed = 0.0
    return jd_birth - fraction_elapsed * total_dasa_years * _custom_year_days


def _drik_globals() -> dict:
    """The namespace drik's own functions resolve module globals in.

    PyJHora loads `drik` into a private globals dict and re-exports a module
    object whose __dict__ is a copy: `drik.X = v` updates only the copy, so
    names read *inside* drik functions (PLANET_FLAGS, dhasa_year_duration)
    would keep the stale value. Patch this dict — and the module attribute
    too, for callers that read `drik.X` as an attribute.
    """
    return drik.sidereal_longitude.__globals__


def configure() -> None:
    """One-time PyJHora setup: extra ayanamsa ids and the dasha-year hooks."""
    global _configured, _orig_dhasa_year_duration, _orig_end_jd, _orig_start_jd
    if _configured:
        return
    for name, sid in ephem.AYANAMSA_IDS.items():
        const.available_ayanamsa_modes[name] = sid
    dg = _drik_globals()
    _orig_dhasa_year_duration = dg["dhasa_year_duration"]
    dg["dhasa_year_duration"] = drik.dhasa_year_duration = _dhasa_year_duration
    _orig_end_jd, _orig_start_jd = dg["_get_dhasa_end_jd"], dg["_get_dhasa_start_jd"]
    dg["_get_dhasa_end_jd"], dg["_get_dhasa_start_jd"] = _dhasa_end_jd, _dhasa_start_jd
    drik._get_dhasa_end_jd, drik._get_dhasa_start_jd = _dhasa_end_jd, _dhasa_start_jd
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
    global _custom_year_days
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
    if cs.dasha_year in _CUSTOM_YEARS:
        _custom_year_days = _CUSTOM_YEARS[cs.dasha_year]
        const.dhasa_year_duration_default = const.DHASA_YEAR_DURATION.MEAN_SIDEREAL_YEAR
    else:
        _custom_year_days = None
        const.dhasa_year_duration_default = _YEAR_TYPES[cs.dasha_year]


def jplace(place) -> "drik.Place":
    """PyJHora Place from a birth-like tuple/Place (name, latitude, longitude, timezone)."""
    if isinstance(place, drik.Place):
        return place
    name, lat, lon, tz = place
    return drik.Place(name, lat, lon, tz)


def jdate(birth) -> "drik.Date":
    return drik.Date(birth.year, birth.month, birth.day)



def cheshta_bala(jd_local: float, place) -> list:
    """Chesta bala row (Sun..Saturn) from PyJHora's Ujjain-epoch mean-longitude tables.

    Left on PyJHora: the tables round every digit of the day count, so a native mean-motion
    computation differs by hundredths of a virupa and would change stored charts."""
    return jstrength._cheshta_bala_new(jd_local, jplace(place), use_epoch_table=True)


def ishta_phala(jd_local: float, place) -> list:
    """PyJHora's Ishta phala row (Sun..Saturn), used by the precision layer's magnitude basis.

    Left on PyJHora: it scores non-exalted planets from a fixed compound-relationship table
    rather than the chart's own relationships, which a BPHS implementation would not reproduce."""
    return jstrength._ishta_phala(jd_local, jplace(place))
