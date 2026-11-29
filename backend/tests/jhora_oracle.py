"""Test-only: make PyJHora's dasha functions (the parity oracles) count dasha years the way the app does.

The runtime no longer touches PyJHora's dasha-year helpers; the oracle tests still compare against
PyJHora's Vimshottari / Yogini / Narayana / Sudarshana / Mudda, which need the chart's dasha-year
setting pushed into it: fixed modes replace its start/end helpers with plain arithmetic
(days = years x constant), true modes use its own solar-arc searches. `install()` wraps
`jhora_compat.sync` so that every `apply(cs)` in an oracle test also does this, and `uninstall()`
removes it again; the `oracle_hooks` fixture (tests/conftest.py) does both around each oracle module.
Without PyJHora it does nothing.
"""
try:
    from jhora import const
    from jhora.panchanga import drik
except ImportError:                      # the jhora-free golden tests run with PyJHora blocked
    const = drik = None

_custom_year_days = None
_orig = {}
_YEAR_TYPES = {}
_CUSTOM_YEARS = {}
_state = {}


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
    from app.astro import jhora_compat
    _YEAR_TYPES.update({"true_tropical": const.DHASA_YEAR_DURATION.TRUE_TROPICAL_YEAR,
                        "true_sidereal": const.DHASA_YEAR_DURATION.TRUE_SIDEREAL_YEAR})
    _CUSTOM_YEARS.update({"julian": 365.25, "gregorian": const.average_gregorian_year,
                          "sidereal": const.sidereal_year, "savana_360": 360.0})
    dg = drik.sidereal_longitude.__globals__
    _orig.update(year=dg["dhasa_year_duration"], end=dg["_get_dhasa_end_jd"], start=dg["_get_dhasa_start_jd"])
    dg["dhasa_year_duration"] = drik.dhasa_year_duration = _dhasa_year_duration
    dg["_get_dhasa_end_jd"], dg["_get_dhasa_start_jd"] = _dhasa_end_jd, _dhasa_start_jd
    drik._get_dhasa_end_jd, drik._get_dhasa_start_jd = _dhasa_end_jd, _dhasa_start_jd
    original_sync = _state["sync"] = jhora_compat.sync

    def sync(cs):
        global _custom_year_days
        original_sync(cs)
        if cs.dasha_year in _CUSTOM_YEARS:
            _custom_year_days = _CUSTOM_YEARS[cs.dasha_year]
            const.dhasa_year_duration_default = const.DHASA_YEAR_DURATION.MEAN_SIDEREAL_YEAR
        else:
            _custom_year_days = None
            const.dhasa_year_duration_default = _YEAR_TYPES[cs.dasha_year]

    jhora_compat.sync = sync


def uninstall() -> None:
    global _custom_year_days
    if not _orig:
        return
    from app.astro import jhora_compat
    dg = drik.sidereal_longitude.__globals__
    dg["dhasa_year_duration"] = drik.dhasa_year_duration = _orig["year"]
    dg["_get_dhasa_end_jd"] = drik._get_dhasa_end_jd = _orig["end"]
    dg["_get_dhasa_start_jd"] = drik._get_dhasa_start_jd = _orig["start"]
    jhora_compat.sync = _state.pop("sync")
    _orig.clear()
    _custom_year_days = None
