"""Tajika (annual chart) machinery, ported from PyJHora for byte-identical output.

Ported from PyJHora horoscope/transit/tajaka.py, tajaka_yoga.py, horoscope/dhasa/annual/mudda.py,
horoscope/chart/strength.py (pancha_vargeeya_bala) and panchanga/drik.py (next_solar_date),
AGPL-3.0; the constants come from PyJHora const.py. The structure is kept on purpose, so
every quirk of the original is a "legacy variant" listed in docs/PENDING_OUTPUT_CHANGES.md.
"""
from __future__ import annotations

import swisseph as swe

from . import ephem, legacy, shadbala, vargas

# ---- constants (ported from PyJHora const.py, AGPL-3.0) ----------------------------------
TRI_RASI_DAYTIME_LORDS = [0, 5, 6, 5, 4, 1, 3, 2, 6, 2, 4, 1]
TRI_RASI_NIGHTTIME_LORDS = [4, 1, 3, 2, 0, 5, 6, 5, 6, 2, 4, 1]
PVB_THRESHOLD = 10
ORDER_OF_PLANETS_BY_SPEED = [6, 7, 8, 4, 2, 0, 5, 3, 1]       # Saturn slowest ... Moon fastest
DEEPTAAMSA_OF_PLANETS = [15, 12, 8, 7, 9, 7, 9]               # Sun..Saturn
TROPICAL_YEAR = 365.24219                                       # PyJHora const.tropical_year
# strength of planet (rows: Sun..Ketu) in sign (Aries..Pisces):
# 5 own, 4 exalted, 3 friend, 2 neutral, 1 enemy, 0 debilitated (ported, AGPL-3.0)
HOUSE_STRENGTHS = [
    [4, 1, 2, 2, 5, 2, 0, 3, 3, 1, 1, 3], [2, 4, 3, 5, 3, 3, 2, 0, 2, 2, 2, 2],
    [5, 2, 1, 0, 3, 1, 2, 5, 3, 4, 2, 3], [2, 3, 5, 1, 3, 5, 3, 2, 2, 2, 2, 0],
    [3, 1, 1, 4, 3, 1, 1, 3, 5, 0, 2, 5], [2, 5, 3, 1, 1, 0, 5, 2, 3, 3, 3, 4],
    [0, 3, 3, 1, 1, 3, 4, 1, 2, 5, 5, 2], [1, 4, 4, 1, 1, 3, 3, 0, 0, 3, 1, 3],
    [1, 0, 0, 1, 1, 3, 3, 4, 4, 3, 1, 3]]
OWNER, EXALTED, FRIEND, NEUTRAL, ENEMY, DEBILITATED = 5, 4, 3, 2, 1, 0
# hadda (term) lords: per sign, (planet, upper longitude) (ported, AGPL-3.0)
HADDA_LORDS = [
    [(4, 6), (5, 12), (3, 20), (2, 25), (6, 30)], [(5, 8), (3, 14), (5, 22), (6, 27), (2, 30)],
    [(3, 6), (5, 12), (4, 17), (2, 24), (6, 30)], [(2, 7), (5, 13), (3, 19), (4, 26), (6, 30)],
    [(4, 6), (5, 11), (6, 18), (3, 24), (2, 30)], [(3, 7), (5, 17), (4, 21), (2, 28), (6, 30)],
    [(6, 6), (3, 14), (4, 21), (5, 28), (2, 30)], [(2, 7), (5, 11), (3, 19), (4, 24), (6, 30)],
    [(4, 12), (5, 17), (3, 21), (2, 26), (6, 30)], [(3, 7), (4, 14), (5, 22), (6, 26), (2, 30)],
    # legacy variant: Aquarius ends Saturn's term at 50 (an obvious typo for 30), kept as ported; a
    # planet cannot reach it (signs end at 30), so the entry never changes a result
    [(3, 7), (5, 13), (4, 20), (2, 25), (6, 50)], [(5, 12), (4, 16), (3, 19), (2, 28), (6, 30)]]
HADDA_POINTS = [15, 7.5, 3.75]                                 # own, friend, enemy
VARSHA_VIMSOTTARI_ORDER = [0, 1, 2, 7, 4, 6, 3, 8, 5]          # keys of const.varsha_vimsottari_days
VIMSOTTARI_ORDER = [8, 5, 0, 1, 2, 7, 4, 6, 3]
VIMSOTTARI_YEARS = {8: 7, 5: 20, 0: 6, 1: 10, 2: 7, 7: 18, 4: 16, 6: 19, 3: 17}
_NODES = (7, 8)
# Tajika (Neelakanthi) aspects between signs: conjunction and the 3rd/11th, 4th/10th, 5th/9th and 7th
# relationships; the 2nd/12th (semi-sextile) and 6th/8th do not aspect. Symmetric.
TAJIKA_ASPECT_OFFSETS = frozenset({0, 2, 3, 4, 6, 8, 9, 10})
# natural friends / enemies as PyJHora const.friendly_planets / enemy_planets, rows Sun..Ketu
FRIENDLY = [[1, 2, 4], [0, 3], [0, 1, 4], [0, 5], [0, 1, 2], [3, 6, 7], [3, 5, 7], [5, 6], [0, 2]]
ENEMY_OF = [[5, 6, 7], [], [3], [1, 8], [3, 5, 7], [0, 1], [0, 1, 2, 8], [0, 1, 2], [5, 6]]


# ---- chart helpers ----------------------------------------------------------------------

snap_sign = ephem.snap_sign          # ported from PyJHora drik.dasavarga_from_long, AGPL-3.0


def house_planet_list(positions) -> list:
    """['L/0', '', '1/5', ...]: the planet ids (and 'L') in each sign (utils.get_house_planet_list_
    from_planet_positions, ported)."""
    out = [""] * 12
    for pid, pos in positions:
        out[pos[0]] += str(pid) + "/"
    return [x[:-1] for x in out]


def _planet_to_house(hp: list) -> dict:
    return {p: h for p in [*range(9), "L"] for h, planets in enumerate(hp) if str(p) in planets}


def _signs(hp, offsets, raasi):
    houses = [(raasi + o - 1) % 12 for o in offsets]
    planets = sum([hp[th].split("/") for th in houses if hp[th] != ""], [])
    return houses, [ap for ap in planets if ap.strip() != ""]


def _conjunction(hp, raasi):
    p_to_h = _planet_to_house(hp)
    planet = list(p_to_h.keys())[list(p_to_h.values()).index(raasi)]
    planets = hp[raasi].replace(str(planet), "").split("/") if hp[raasi] != "" else []
    return [raasi], [ap for ap in planets if ap.strip() != ""]


def benefic_aspects_of_the_planet(hp, planet):
    """Trinal (5th, 9th) and sextile (3rd, 11th) aspects: (signs, planets as strings)."""
    raasi = _planet_to_house(hp)[planet]
    trh, trp = _signs(hp, (5, 9), raasi)
    sxh, sxp = _signs(hp, (3, 11), raasi)
    return trh + sxh, trp + sxp


def malefic_aspects_of_the_planet(hp, planet):
    """Square (4th, 10th), conjunction and opposition (7th) aspects."""
    raasi = _planet_to_house(hp)[planet]
    sqh, sqp = _signs(hp, (4, 10), raasi)
    coh, cop = _conjunction(hp, raasi)
    oph, opp = _signs(hp, (7,), raasi)
    return sqh + coh + oph, sqp + cop + opp


def neutral_aspects_of_the_planet(hp, planet):
    """Semi-sextile (2nd, 12th) aspects."""
    return _signs(hp, (2, 12), _planet_to_house(hp)[planet])


def planets_have_aspects(hp, planet1, planet2) -> bool:
    """Whether the two planets aspect each other (Tajika aspects, symmetric, by their signs). Legacy
    (legacy.A13_ITHASALA_ASPECTS): the ported test that also took the 2nd/12th as an aspect and found a
    conjunction by removing the first planet in the sign from the list, so it was asymmetric."""
    if not legacy.A13_ITHASALA_ASPECTS:
        houses = _planet_to_house(hp)
        return (houses[planet2] - houses[planet1]) % 12 in TAJIKA_ASPECT_OFFSETS
    return any(str(planet2) in f(hp, planet1)[1]
               for f in (benefic_aspects_of_the_planet, malefic_aspects_of_the_planet,
                         neutral_aspects_of_the_planet))


def planet_has_benefic_aspect_on_house(hp, planet, house) -> bool:
    return house in benefic_aspects_of_the_planet(hp, planet)[0]


def planet_has_malefic_aspect_on_house(hp, planet, house) -> bool:
    return house in malefic_aspects_of_the_planet(hp, planet)[0]


def both_planets_within_their_deeptamsa(positions, planet1, planet2):
    """(within, type): type 1 present, 2 exact (within 1 degree), 3 approaching; planets are
    Sun..Saturn only (the nodes never)."""
    if planet1 in _NODES or planet2 in _NODES:
        return False, 0
    l1, l2 = positions[planet1 + 1][1][1], positions[planet2 + 1][1][1]
    d1, d2 = DEEPTAAMSA_OF_PLANETS[planet1], DEEPTAAMSA_OF_PLANETS[planet2]
    s1, e1 = l1 - d1, d1 + l1
    s2, e2 = l2 - d2, d2 + l2
    ithasala_type = None
    chk1 = l2 - d2 <= l1 <= d2 + l2
    chk1_1 = False
    if not chk1:
        chk1_1 = abs(l1 - s2) <= 1.0 or abs(l1 - e2) <= 1.0
    chk2 = s1 <= l2 <= e1
    chk2_1 = False
    if not chk2:
        chk2_1 = abs(l2 - s1) <= 1.0 or abs(l2 - e1) <= 1.0
    ithasala = chk1 and chk2
    if ithasala:
        ithasala_type = 1
    elif (chk1 and chk2_1) or (chk2 and chk1_1):
        ithasala_type = 3
        ithasala = True
    if abs(l1 - l2) <= 1.0:
        ithasala_type = 2
    return ithasala, ithasala_type


def both_planets_approaching(positions, planet1, planet2) -> bool:
    l1, l2 = positions[planet1 + 1][1][1], positions[planet2 + 1][1][1]
    faster = planet1
    if ORDER_OF_PLANETS_BY_SPEED.index(planet1) < ORDER_OF_PLANETS_BY_SPEED.index(planet2):
        faster = planet2
    advanced = planet1
    if l1 < l2:
        advanced = planet2
    return (advanced == planet2 and faster == planet1) or (advanced == planet1 and faster == planet2)


def ithasala_yoga(positions, planet1, planet2):
    """(present, type): an aspect, both within their deeptamsa, the faster one the less advanced."""
    hp = house_planet_list(positions)
    chk1 = planets_have_aspects(hp, planet1, planet2)
    chk2, ithasala_type = both_planets_within_their_deeptamsa(positions, planet1, planet2)
    chk3 = both_planets_approaching(positions, planet1, planet2)
    return chk1 and chk2 and chk3, ithasala_type


# ---- pancha vargeeya bala ----------------------------------------------------------------

def _hadda_points(sign, long_in_sign, p):
    lord = [planet for planet, upper in HADDA_LORDS[sign] if long_in_sign <= upper][0]
    if p == lord:
        return HADDA_POINTS[0]
    if lord in FRIENDLY[p]:
        return HADDA_POINTS[1]
    if lord in ENEMY_OF[p]:
        return HADDA_POINTS[2]
    return 0.0


def pancha_vargeeya_bala(positions) -> dict:
    """Kshetra + Uchcha + Hadda + (Drekkana + Navamsa), / 4 (PyJHora's divisor; the app rescales
    by 0.8 afterwards). `positions` = Rasi list with 'L' first.

    Drekkana and Navamsa bala score the planet's sign in D3 / D9 like Kshetra (own or exalted sign, friend,
    enemy): 10 / 5 / 2.5 in the Drekkana, 5 / 2.5 / 1.25 in the Navamsa, else 0 (BPHS ch.27).
    Legacy (legacy.A11_PANCHA_VARGEEYA): PyJHora zipped the two result dicts as their keys, so the
    planet's number 0..6 was added in their place, twice."""
    planets = {p: pos for p, pos in positions if p != "L"}
    kb = []
    for p in range(7):
        s = HOUSE_STRENGTHS[p][planets[p][0]]
        kb.append(30 if s > FRIEND else 15 if s == FRIEND else 7.5 if s == ENEMY else 0)
    ub = shadbala.uchcha(planets)
    hb = [_hadda_points(planets[p][0], planets[p][1], p) for p in range(7)]
    if legacy.A11_PANCHA_VARGEEYA:
        drek = nav = list(range(7))
    else:
        def varga_bala(number, points):
            out = []
            for p in range(7):
                s = HOUSE_STRENGTHS[p][vargas.position(number, *planets[p])[0]]
                out.append(points[0] if s > FRIEND else points[1] if s == FRIEND else points[2] if s == ENEMY else 0)
            return out
        drek, nav = varga_bala(3, (10, 5, 2.5)), varga_bala(9, (5, 2.5, 1.25))
    pvb = [round(sum(x) / 4.0, 2) for x in zip(kb, ub, hb, drek, nav)]
    return {p: pvb[p] for p in range(7)}


# ---- solar return (ported from drik.next_solar_date) -------------------------------------

def _inverse_lagrange(x, y, ya):
    total = 0
    for i in range(len(x)):
        numer = 1
        denom = 1
        for j in range(len(x)):
            if j != i:
                numer *= (ya - y[j])
                denom *= (y[i] - y[j])
        total += numer * x[i] / denom
    return total


def _solar_longitude(jd_ut: float) -> float:
    return ephem.sidereal_longitude(jd_ut, swe.SUN)


def _next_solar_jd(jd: float, place, sun_long: float) -> float:
    """Legacy variant: day-by-day search for a day whose Sun lies in (target, target + 1 degree);
    when the Sun moves more than 1 degree a day (December to January) it can step over that
    window and return the return a whole year late. The search treats local-clock Julian days as
    UT and has no iteration limit upstream (here: 40000 days)."""
    jd_next = jd
    sl = _solar_longitude(jd_next)
    for _ in range(40000):
        if sun_long < sl < sun_long + 1:
            jd_next -= 1
            break
        jd_next += 1
        sl = _solar_longitude(jd_next)
    else:
        raise ephem.EphemerisError("solar return search did not converge")
    y, m, d, _ = swe.revjul(jd_next, swe.GREG_CAL)
    sank_sunrise = ephem.sunrise_jd(jd_next, place)
    offsets = [0.0, 0.25, 0.5, 0.75, 1.0]
    longs = [_solar_longitude(sank_sunrise + t) for t in offsets]
    solar_hour = _inverse_lagrange(offsets, longs, sun_long)
    sank_jd_utc = swe.julday(y, m, d, 0.0)
    hour = (sank_sunrise + solar_hour - sank_jd_utc) * 24 + place.timezone
    return swe.julday(y, m, d, hour)


def next_solar_date(jd_at_dob: float, place, years: int) -> float:
    """Local-clock JD of the solar return `years - 1` years after birth (years = 1 is the birth): the
    exact instant the Sun returns to its natal sidereal longitude (`ephem.solar_return`). Legacy
    (legacy.A10_SOLAR_RETURN): PyJHora's day-step search, which returns a return a whole year late
    when the Sun moves more than 1 degree a day (December-January births) and is interpolated to
    about 7 minutes."""
    if years == 1:
        return jd_at_dob
    if not legacy.A10_SOLAR_RETURN:
        return ephem.solar_return(jd_at_dob - place.timezone / 24.0, int(years) - 1, place) + place.timezone / 24.0
    ephem._observer(place)
    sun = snap_sign(_solar_longitude(jd_at_dob - place.timezone / 24.0) % 360.0)
    sun_long = sun[0] * 30.0 + sun[1]
    frac = (int(years) - 1) / 1.0
    target = (sun_long + 360.0 * frac) % 360.0
    return _next_solar_jd(jd_at_dob + TROPICAL_YEAR * frac, place, target)


def legacy_ascendant(jd_ut: float, lat: float, lon: float) -> tuple:
    """(sign, degree) of the sidereal Lagna as the Tajika charts take it: Placidus call with the
    rise-time flag set (which includes FLG_TRUEPOS, so a star-derived ayanamsa differs from the
    engine's Lagna by up to ~0.01 degree)."""
    flags = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.BIT_HINDU_RISING | swe.FLG_TRUEPOS | swe.FLG_SPEED
    lagna = swe.houses_ex(jd_ut, lat, lon, flags=flags)[1][0] % 360.0
    sign = int(lagna / 30)
    return sign, lagna - sign * 30


def chart_at(jd_local: float, place) -> list:
    """Rasi chart [['L', (s, d)], [0, ...] ... [8, ...]] at a local-clock JD, built as the annual
    chart has always been: snapped planet signs, the legacy Lagna."""
    ephem._observer(place)
    jd_ut = jd_local - place.timezone / 24.0
    out = [["L", legacy_ascendant(jd_ut, place.latitude, place.longitude)]]
    flags = ephem.flags()
    for pid, body in enumerate((*ephem.CLASSICAL_BODIES, ephem.node_body())):
        lon = swe.calc_ut(jd_ut, body, flags)[0][0] % 360.0
        out.append([pid, snap_sign(lon)])
        if pid == 7:
            out.append([8, snap_sign((lon + 180) % 360.0)])
    return out


def annual_chart(jd_at_dob: float, place, years: int) -> tuple:
    """(positions, return JD) of the annual chart for `years` (1 = birth)."""
    jd = next_solar_date(jd_at_dob, place, years)
    return chart_at(jd, place), jd


# ---- Mudda (Varsha Vimshottari) ------------------------------------------------------------

def mudda_rows(jd_local: float, years: int, moon_long: float, year_days: float, shift) -> list:
    """Mahadasha + antardasha rows [(lords, (y, m, d, hour), duration in years), ...] of the Mudda
    dasha of the year of life `years` (1 = birth year): the 120-unit Vimshottari cycle compressed
    into one solar year. `moon_long` = natal Moon longitude (snapped D1), `year_days` = the chart's
    dasha-year length, `shift(ref_local_jd, years)` = local JD after that many dasha years.

    The seed lord is the natal Moon-nakshatra lord's place in the Mudda order plus the completed years
    (Ashwini, 0 completed: Ketu). Legacy (legacy.A12_MUDDA_SEED): the lord's planet *number* plus the
    completed years indexed the Mudda order. Ported from PyJHora mudda.py / vimsottari.py (AGPL-3.0)."""
    one_star = 360 / 27.0
    nak = int(moon_long / one_star)
    rem = moon_long - nak * one_star
    natal_lord = VIMSOTTARI_ORDER[(nak - 3 + 3) % 9]
    completed = years - 1
    seed = natal_lord if legacy.A12_MUDDA_SEED else VARSHA_VIMSOTTARI_ORDER.index(natal_lord)
    lord = VARSHA_VIMSOTTARI_ORDER[(seed + completed) % 9]
    lord_period_days = (VIMSOTTARI_YEARS[lord] / float(120)) * year_days
    start = jd_local + completed * year_days - (rem / one_star) * lord_period_days
    scale = 1.0 / 120
    mahadashas = []
    for _ in range(9):
        md_years = float(VIMSOTTARI_YEARS[lord]) * scale
        end = shift(start, md_years)
        mahadashas.append((lord, start, end, md_years))
        start = end
        lord = VIMSOTTARI_ORDER[(VIMSOTTARI_ORDER.index(lord) + 1) % 9]
    rows = []
    for md_lord, md_start, md_end, md_years in mahadashas:
        order = VIMSOTTARI_ORDER[VIMSOTTARI_ORDER.index(md_lord):] + VIMSOTTARI_ORDER[:VIMSOTTARI_ORDER.index(md_lord)]
        durations = [md_years * float(VIMSOTTARI_YEARS[l]) / 120 for l in order]
        total = sum(durations) or 1.0
        span = md_end - md_start
        children = []
        if min(durations) * year_days >= 1.0:
            cursor, remaining = md_start, total
            for idx, (child, dur) in enumerate(zip(order, durations)):
                if idx == len(order) - 1:
                    end = md_end
                else:
                    end = shift(cursor, dur)
                    if not (cursor < end < md_end):
                        end = cursor + (md_end - cursor) * (dur / remaining if remaining > 0 else 0.0)
                children.append((child, cursor, end, dur))
                cursor = end
                remaining -= dur
        else:
            cum = 0.0
            for idx, (child, dur) in enumerate(zip(order, durations)):
                cstart = md_start + span * (cum / total)
                cum += dur
                cend = md_end if idx == len(order) - 1 else md_start + span * (cum / total)
                children.append((child, cstart, cend, dur))
        last = children[-1]
        children[-1] = (last[0], last[1], md_end, last[3])
        for child, cstart, _cend, dur in children:
            rows.append(((md_lord, child), swe.revjul(cstart, swe.GREG_CAL), round(float(dur), 6)))
    return rows
