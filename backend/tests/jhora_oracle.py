"""Test-only PyJHora oracle support. The runtime never imports PyJHora; the parity tests that compare the
native code with it use this module for everything PyJHora needs:

  * `sync(cs)`: push a CalcSettings frame into PyJHora's process globals (ayanamsa, node kind, position
    flags). `install_sync()` hooks it behind `ephem.apply_frame`, so every `apply(cs)` / `apply_frame(cs)`
    in a test also configures the oracle (tests/conftest.py does this once per session);
  * `jplace` / `jdate`: PyJHora's Place and Date structs;
  * `install()` / `uninstall()`: make PyJHora's dasha functions count dasha years the way the app does
    (fixed modes replace its start/end helpers with plain arithmetic, days = years x constant; true modes
    use its own solar-arc searches); the `oracle_hooks` fixture does both around each oracle module.

Without PyJHora (the isolated golden run) every function here is a no-op.
"""
try:
    from jhora import const
    from jhora.panchanga import drik
except ImportError:                      # the jhora-free golden tests run with PyJHora blocked
    const = drik = None

from app.astro import ephem

_custom_year_days = None
_orig = {}
_YEAR_TYPES = {}
_CUSTOM_YEARS = {}
_state = {}
_synced = {"on": False, "ids": False}


def _drik_globals() -> dict:
    """The namespace drik's own functions resolve module globals in (`drik.X = v` updates only a copy)."""
    return drik.sidereal_longitude.__globals__


def sync(cs) -> None:
    """Push `cs` into PyJHora's globals (the swisseph half is `ephem.apply_frame`)."""
    if const is None:
        return
    if not _synced["ids"]:
        for name, sid in ephem.AYANAMSA_IDS.items():
            const.available_ayanamsa_modes[name] = sid
        ephem.configure(const._ephe_path)            # PyJHora's own ephemeris directory as a fallback
        _synced["ids"] = True
    drik.set_ayanamsa_mode(cs.ayanamsa)
    const._use_true_nodes_for_rahu_ketu = cs.node == "true"
    drik.set_planet_list(set_rahu_ketu_as_true_nodes=cs.node == "true")
    const.PLANET_POSITIONS_TRUE = cs.positions == "true"
    const.PLANET_POSITIONS_GEOCENTRIC = cs.center == "geocentric"
    drik.refresh_planet_flags()
    drik.PLANET_FLAGS = _drik_globals()["PLANET_FLAGS"]


def install_sync() -> None:
    """Make `ephem.apply_frame(cs)` also sync PyJHora."""
    if const is None or _synced["on"]:
        return
    original = ephem.apply_frame

    def apply_frame(cs):
        original(cs)
        sync(cs)

    _state["apply_frame"] = original
    ephem.apply_frame = apply_frame
    _synced["on"] = True


def jplace(place):
    """PyJHora Place from a (name, latitude, longitude, timezone) tuple or Place."""
    if isinstance(place, drik.Place):
        return place
    name, lat, lon, tz = place
    return drik.Place(name, lat, lon, tz)


def jdate(birth):
    return drik.Date(birth.year, birth.month, birth.day)


def _dhasa_year_duration(dhasa_duration_type=None, *a, **kw):
    if _custom_year_days is not None and dhasa_duration_type is None:
        return _custom_year_days
    return _orig["year"](dhasa_duration_type, *a, **kw)


def _dhasa_end_jd(start_jd, place, total_dasa_years):
    if _custom_year_days is not None:
        return start_jd + total_dasa_years * _custom_year_days
    return _orig["end"](start_jd, place, total_dasa_years)


def _dhasa_start_jd(jd_birth, place, fraction_elapsed, total_dasa_years, dasha_sesham_method=None):
    if _custom_year_days is None:
        return _orig["start"](jd_birth, place, fraction_elapsed, total_dasa_years, dasha_sesham_method)
    if dasha_sesham_method is None:
        dasha_sesham_method = const.default_dasha_sesham_method
    if dasha_sesham_method == const.DASHA_SESHAM_METHOD.REVERSE:
        fraction_elapsed = 1.0 - fraction_elapsed
    elif dasha_sesham_method == const.DASHA_SESHAM_METHOD.NONE:
        fraction_elapsed = 0.0
    return jd_birth - fraction_elapsed * total_dasa_years * _custom_year_days


def install() -> None:
    if const is None or _orig:
        return
    _YEAR_TYPES.update({"true_tropical": const.DHASA_YEAR_DURATION.TRUE_TROPICAL_YEAR,
                        "true_sidereal": const.DHASA_YEAR_DURATION.TRUE_SIDEREAL_YEAR})
    _CUSTOM_YEARS.update({"julian": 365.25, "gregorian": const.average_gregorian_year,
                          "sidereal": const.sidereal_year, "savana_360": 360.0})
    dg = drik.sidereal_longitude.__globals__
    _orig.update(year=dg["dhasa_year_duration"], end=dg["_get_dhasa_end_jd"], start=dg["_get_dhasa_start_jd"])
    dg["dhasa_year_duration"] = drik.dhasa_year_duration = _dhasa_year_duration
    dg["_get_dhasa_end_jd"], dg["_get_dhasa_start_jd"] = _dhasa_end_jd, _dhasa_start_jd
    drik._get_dhasa_end_jd, drik._get_dhasa_start_jd = _dhasa_end_jd, _dhasa_start_jd
    _state["year_default"] = const.dhasa_year_duration_default
    original_sync = sync

    def hooked_sync(cs):
        global _custom_year_days
        original_sync(cs)
        if cs.dasha_year in _CUSTOM_YEARS:
            _custom_year_days = _CUSTOM_YEARS[cs.dasha_year]
            const.dhasa_year_duration_default = const.DHASA_YEAR_DURATION.MEAN_SIDEREAL_YEAR
        else:
            _custom_year_days = None
            const.dhasa_year_duration_default = _YEAR_TYPES[cs.dasha_year]

    _state["sync"] = sync
    globals()["sync"] = hooked_sync


def uninstall() -> None:
    global _custom_year_days
    if not _orig:
        return
    dg = drik.sidereal_longitude.__globals__
    dg["dhasa_year_duration"] = drik.dhasa_year_duration = _orig["year"]
    dg["_get_dhasa_end_jd"] = drik._get_dhasa_end_jd = _orig["end"]
    dg["_get_dhasa_start_jd"] = drik._get_dhasa_start_jd = _orig["start"]
    globals()["sync"] = _state.pop("sync")
    const.dhasa_year_duration_default = _state.pop("year_default")
    _orig.clear()
    _custom_year_days = None
