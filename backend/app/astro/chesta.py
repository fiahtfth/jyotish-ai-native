"""Chesta bala from mean longitudes (Raman's Ujjain-1900 tables), ported from PyJHora.

Ported from PyJHora horoscope/chart/strength.py (get_planet_mean_longitude,
get_planet_mean_longitude_using_epoch_table, _cheshta_bala_new), AGPL-3.0. The mean longitude of a
planet is assembled digit by digit from the table of the day count since 1900-01-01 at Ujjain; the
tables are rounded to 2-4 decimals, so this cannot be replaced by a mean-motion formula without
changing stored charts.

Legacy variants (see docs/PENDING_OUTPUT_CHANGES.md): the day count is taken from the decimal
text of a float (`str(days)`); the Moon's row is not used; Mercury and Venus use the Sun's mean
longitude as the planet and their own as the sighrocha.
"""
from __future__ import annotations

import swisseph as swe

from . import tajaka
from .chesta_tables import (CORRECTION_FACTORS, EPOCH_LONGITUDE, EPOCH_YEAR, JD_EPOCH,
                            MEAN_POSITION_AT_EPOCH, SPEED_AT_EPOCH, UJJAIN_EPOCH_TABLE)


def _days_from_epoch(jd_local: float, place) -> float:
    return jd_local - JD_EPOCH + (EPOCH_LONGITUDE - place.longitude) / 15 / 24


def _correction(planet: int, years_since_epoch: int) -> float:
    sign, base, per_year = CORRECTION_FACTORS[planet]
    return sign * (base + per_year * years_since_epoch)


def mean_longitude(jd_local: float, place, planet: int) -> float:
    """Linear mean longitude (used for the Sun)."""
    if planet == 1:
        return 0.0
    days = _days_from_epoch(jd_local, place)
    years = swe.revjul(jd_local, swe.GREG_CAL)[0] - EPOCH_YEAR
    return ((MEAN_POSITION_AT_EPOCH[planet] + days * SPEED_AT_EPOCH[planet]) + _correction(planet, years)) % 360


def mean_longitude_from_table(jd_local: float, place, planet: int) -> float:
    if planet == 1:
        return 0.0
    days = _days_from_epoch(jd_local, place)
    year = swe.revjul(jd_local, swe.GREG_CAL)[0]
    table = UJJAIN_EPOCH_TABLE[planet]
    has_tens = len(next(iter(table.values()))) > 4
    digits = str(days).split(".")
    whole = int(digits[0])
    decimal_part = float(f"0.{digits[1]}") if len(digits) > 1 else 0
    ten_thousands = (whole // 10000) % 10
    thousands = (whole // 1000) % 10
    hundreds = (whole // 100) % 10
    tens_and_units = whole % 100
    tens = (whole // 10) % 10
    units = whole % 10
    value_ten_thousands = table.get(ten_thousands, [0, 0, 0, 0])[-1]
    value_thousands = table.get(thousands, [0, 0, 0, 0])[-2]
    value_hundreds = table.get(hundreds, [0, 0, 0, 0])[-3]
    if has_tens:
        combined = table.get(tens, [0, 0, 0, 0, 0])[1] + table.get(units, [0, 0, 0, 0])[0]
    else:
        combined = 10 * table.get(tens_and_units // 10, [0, 0, 0, 0])[0]
    value_decimal = decimal_part * table.get(1, [0, 0, 0, 0])[0]
    total = (value_ten_thousands + value_thousands + value_hundreds + combined + value_decimal
             + MEAN_POSITION_AT_EPOCH[planet])
    total += _correction(planet, year - EPOCH_YEAR)
    return total % 360


def cheshta_bala(jd_local: float, place) -> list:
    """Chesta bala (virupas) for Sun..Saturn: the Sun and Moon are 0 here (the app substitutes
    their own values elsewhere)."""
    chart = {p: pos for p, pos in tajaka.chart_at(jd_local, place) if p != "L"}
    out = [0] * 7
    sun_mean = mean_longitude(jd_local, place, 0)
    for p in (2, 3, 4, 5, 6):
        mean_long = mean_longitude_from_table(jd_local, place, p)
        sighrocha = sun_mean
        if p in (3, 5):
            sighrocha = mean_long
            mean_long = sun_mean
        true_long = chart[p][0] * 30 + chart[p][1]
        average = 0.5 * (true_long + mean_long)
        out[p] = round(abs(sighrocha - average) / 3, 2)
    return out
