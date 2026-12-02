"""Shadbala (BPHS ch.27-28), Bhava Bala and the equal-house bhava chalit.

Everything is computed from the Rasi chart positions, the clock time and place; no
ephemeris state beyond the sidereal mode applied by the engine. Values are in virupas
(60 virupas = 1 rupa) and follow BPHS in structure, but several readings are the legacy
variants the app's stored charts were computed with (marked "legacy variant" below). Those
that are fixed in the 2026-12 output version sit behind a switch in app/astro/legacy.py
(True = the old PyJHora reading); the rest are listed in docs/PENDING_OUTPUT_CHANGES.md.

`positions` below is the engine's Rasi list [["L", (sign, deg)], [0, (sign, deg)], ... [8, ...]].
"""
from __future__ import annotations

import math

import swisseph as swe

from . import constants as K
from . import ephem, legacy, relations, vargas

SEVEN = range(7)
OWN = K.OWN_SIGNS
# Legacy variant: Saptavargaja scores the Moolatrikona 45 for the Moolatrikona *sign* in the Rasi
# whatever the degree (BPHS limits Moolatrikona to its degree range within the sign).
MOOLATRIKONA_SIGN = (4, 1, 0, 5, 8, 6, 10)             # Sun..Saturn
REQUIRED_RUPAS = (5, 6, 5, 7, 6.5, 5.5, 5)             # the table the app has always shown (Sun 5)

# Saptavargaja points by compound relationship 0..4 (adhishatru..adhimitra); own sign 30,
# moolatrikona sign in the Rasi 45.
SAPTAVARGAJA_BY_RELATION = (1.875, 3.75, 7.5, 15, 22.5)
SAPTAVARGAJA_VARGAS = (1, 2, 3, 7, 9, 12, 30)


def _sign(pos) -> int:
    return int(pos[0])


def _long(pos) -> float:
    return pos[0] * 30 + pos[1]


def _planets(positions) -> dict:
    return {pid: pos for pid, pos in positions if pid != "L"}


def snapped(positions) -> list:
    """The Rasi list with every planet within one arc second of a sign end rolled into the next sign
    (as PyJHora's chart code does; the Lagna is left alone). Idempotent."""
    return [[pid, pos if pid == "L" else ephem.snap_position(pos)] for pid, pos in positions]


# ------------------------------------------------------------------ Sthana bala

def uchcha(planets: dict) -> list:
    out = []
    for p in SEVEN:
        s, d = K.DEBILITATION[p]
        arc = (_long(planets[p]) + 360 - (s * 30 + d)) % 360
        if arc > 180:
            arc = 360 - arc
        out.append(round(arc / 3, 2))
    return out


def saptavargaja(planets: dict) -> list:
    cr = relations.compound_matrix({p: _sign(pos) for p, pos in planets.items()})
    columns = []
    for number in SAPTAVARGAJA_VARGAS:
        col = []
        for p in SEVEN:
            sign, deg = planets[p]
            sign = vargas.position(number, sign, deg)[0] if number != 1 else int(sign)
            if number == 1 and sign == MOOLATRIKONA_SIGN[p]:
                col.append(45)
            elif sign in OWN[p]:
                col.append(30)
            else:
                col.append(SAPTAVARGAJA_BY_RELATION[cr[p][K.SIGN_LORD[sign]]])
        columns.append(col)
    return [round(sum(c[p] for c in columns), 2) for p in SEVEN]


def ojayugma(planets: dict) -> list:
    """Moon and Venus like even signs, the rest odd signs: 15 each in Rasi and Navamsa."""
    out = []
    for p in SEVEN:
        sign, deg = planets[p]
        nav = vargas.position(9, sign, deg)[0]
        even_lovers = p in (1, 5)
        out.append(sum(15 for s in (int(sign), nav) if (s % 2 == 1) == even_lovers))
    return out


def kendradi(planets: dict, lagna_sign: int) -> list:
    out = []
    for p in SEVEN:
        offset = (_sign(planets[p]) - lagna_sign) % 12 % 3
        out.append((60, 30, 15)[offset])
    return out


_DREKKANA_LORDS = ((0, 2, 4), (3, 6), (1, 5))        # 1st: Sun Mars Jupiter, 2nd: Mercury Saturn, 3rd: Moon Venus


def drekkana(planets: dict) -> list:
    return [15 if p in _DREKKANA_LORDS[int(planets[p][1] // 10)] else 0 for p in SEVEN]


def sthana(positions) -> list:
    planets = _planets(positions)
    parts = (uchcha(planets), saptavargaja(planets), ojayugma(planets),
             kendradi(planets, _sign(positions[0][1])), drekkana(planets))
    return [round(sum(part[p] for part in parts), 2) for p in SEVEN]


# ------------------------------------------------------------------ Dig bala

# Cusp index (0 = 1st house ... 9 = 10th) at which each planet has no directional strength:
# Sun and Mars at the 4th, Moon and Venus at the 10th, Mercury and Jupiter at the 7th,
# Saturn at the 1st (BPHS ch.27).
DIG_ZERO_CUSP = (3, 9, 3, 6, 6, 9, 0)


def placidus_cusps(jd_ut: float, lat: float, lon: float) -> list:
    """The twelve sidereal Placidus cusps (swisseph raises at polar latitudes)."""
    return list(swe.houses_ex(jd_ut, lat, lon, b"P", swe.FLG_SIDEREAL)[0])


def dig(planets: dict, cusps: list) -> list:
    # BPHS ch.27: the strength is the arc from the powerless cusp, reduced to 0..180, over 3
    # (60 virupas at the opposite point). Legacy (legacy.A5_DIG): the arc was not folded, so a
    # planet far round the zodiac scored above 60 virupas.
    out = []
    for p in SEVEN:
        arc = abs(cusps[DIG_ZERO_CUSP[p]] - _long(planets[p]))
        if not legacy.A5_DIG:
            arc %= 360
            if arc > 180:
                arc = 360 - arc
        out.append(round(arc / 3, 2))
    return out


# ------------------------------------------------------------------ Naisargika bala

def naisargika() -> list:
    """60 x rank / 7 with Saturn 1 ... Sun 7, to two decimals."""
    rank = {6: 1, 2: 2, 3: 3, 4: 4, 5: 5, 1: 6, 0: 7}
    return [round(60.0 * rank[p] / 7, 2) for p in SEVEN]


# ------------------------------------------------------------------ benefics / malefics

def benefics_and_malefics(planets: dict, lagna=None) -> tuple:
    """(benefics, malefics) among Sun..Saturn: Jupiter and Venus benefic; Sun, Mars, Saturn
    malefic; the waxing Moon benefic, the waning Moon malefic; Mercury follows the majority of
    the planets in its sign (alone or with more benefics: benefic), and on a tie the planet
    nearest to it in the sign decides (BPHS has no such tie-break; it is the app's convention).
    Legacy (legacy.A4_MERCURY_LAGNA): the Lagna `lagna` = (sign, degree) was also a candidate
    there and, not being a benefic, made Mercury malefic. Feeds Paksha and Drik bala."""
    benefic, malefic = [4, 5], [0, 2, 6]
    elongation = (_long(planets[1]) - _long(planets[0])) % 360
    (malefic if elongation > 180 else benefic).append(1)
    mercury_sign = _sign(planets[3])
    with_malefic = [p for p in malefic if _sign(planets[p]) == mercury_sign]
    with_benefic = [p for p in benefic if _sign(planets[p]) == mercury_sign]
    if (not with_benefic and not with_malefic) or len(with_benefic) > len(with_malefic):
        benefic.append(3)
    elif len(with_malefic) > len(with_benefic):
        malefic.append(3)
    else:
        field = dict(planets)
        if lagna is not None and legacy.A4_MERCURY_LAGNA:
            field = {"L": lagna, **field}
        mates = [p for p in field if p != 3 and _sign(field[p]) == mercury_sign]
        nearest = min(mates, key=lambda p: abs(field[p][1] - planets[3][1]), default=None)
        (benefic if nearest in benefic else malefic).append(3)
    return sorted(set(benefic)), sorted(set(malefic))


# ------------------------------------------------------------------ Drik bala

# Sphuta drishti in virupas by the angle from the aspecting planet to the aspected point
# (BPHS ch.26 piecewise rule), plus the special aspects of Mars (4th/8th), Jupiter (5th/9th)
# and Saturn (3rd/10th) as flat additions.
_SPECIAL_DRISHTI = {2: ((90, 120, 15), (210, 240, 15)),
                    4: ((120, 150, 30), (240, 270, 30)),
                    6: ((60, 90, 45), (270, 300, 45))}


def drishti(angle: float, aspecting: int) -> float:
    a = angle
    if a < 30:
        v = 0.0
    elif a < 60:
        v = 0.5 * (a - 30.0)
    elif a < 90:
        v = (a - 60.0) + 15
    elif a < 120:
        v = 0.5 * (120.0 - a) + 30
    elif a < 150:
        v = 150.0 - a
    elif a < 180:
        v = 2.0 * (a - 150)
    elif a < 300:
        v = 0.5 * (300.0 - a)
    else:
        v = 0.0
    for lo, hi, extra in _SPECIAL_DRISHTI.get(aspecting, ()):
        if lo <= a < hi:
            v += extra
    return v


def drik(planets: dict, lagna=None) -> list:
    benefic, malefic = benefics_and_malefics(planets, lagna)
    longs = {p: _long(planets[p]) for p in SEVEN}
    plus = [0] * 7
    minus = [0] * 7
    for aspected in SEVEN:
        for aspecting in SEVEN:
            angle = round((360.0 + longs[aspected] - longs[aspecting]) % 360, 2)
            v = round(drishti(angle, aspecting), 2)
            if aspecting in benefic:
                plus[aspected] += v
            if aspecting in malefic:
                minus[aspected] += v
    return [round((plus[p] - minus[p]) / 4, 2) for p in SEVEN]


# ------------------------------------------------------------------ Kala bala

def nathonnatha(jd_local: float, place) -> list:
    """Diurnal strength: Mercury always 60; Sun, Jupiter, Venus rise towards noon, Moon, Mars
    and Saturn towards midnight (BPHS ch.27).

    The strength is 5 virupas per hour of the circular distance from the midnight of
    `ephem.midnight_hours` (0 at midnight, 60 twelve hours away). Legacy (legacy.A2_MIDNIGHT):
    the midnight was mirrored (see ephem.midnight_hours) and the distance was not taken on the
    24-hour circle, which is up to about 1.9 virupa off."""
    hour = ephem.jd_to_ymdh(jd_local)[3]
    midnight = ephem.midnight_hours(jd_local, place, legacy.A2_MIDNIGHT)
    if legacy.A2_MIDNIGHT:
        gap = (hour - midnight) * 60 / 12 if hour < 12.0 else (24.0 + midnight - hour) * 60 / 12
    else:
        away = (hour - midnight) % 24.0
        gap = 5.0 * min(away, 24.0 - away)
    out = [0.0] * 7
    for p in (0, 4, 5):
        out[p] = round(gap, 2)
    for p in (1, 2, 6):
        out[p] = round(60 - gap, 2)
    out[3] = 60.0
    return out


def paksha(planets: dict, lagna=None) -> list:
    # BPHS ch.27: the Sun-Moon arc reduced to 0..180, over 3. Legacy (legacy.A6_PAKSHA): not
    # folded, so beyond 180 degrees the value passed 60.
    arc = abs(_long(planets[0]) - _long(planets[1]))
    if not legacy.A6_PAKSHA and arc > 180:
        arc = 360 - arc
    base = round(arc / 3.0, 2)
    benefic, malefic = benefics_and_malefics(planets, lagna)
    out = [base] * 7
    for p in malefic:
        out[p] = round(60.0 - base, 2)
    out[1] *= 2
    return out


def tribhaga(jd_local: float, place) -> list:
    """The ruler of the third of the day or night (Mercury, Sun, Saturn by day; Moon, Venus,
    Mars by night) gets 60; Jupiter always does."""
    hour = ephem.jd_to_ymdh(jd_local)[3]
    rise, sunset = ephem.sunrise_hours(jd_local, place), ephem.sunset_hours(jd_local, place)
    day = sunset - rise
    night = 24.0 + ephem.sunrise_hours(jd_local + 1, place) - sunset
    d3, n3 = day / 3, night / 3
    out = [0] * 7
    out[4] = 60
    if rise <= hour < rise + d3:
        out[3] = 60
    elif rise + d3 <= hour < rise + 2 * d3:
        out[0] = 60
    elif rise + 2 * d3 <= hour < sunset:
        out[6] = 60
    elif sunset < hour < sunset + n3:
        out[1] = 60
    elif (sunset + n3 <= hour < 24) or (0 <= hour < rise - n3):
        out[5] = 60
    elif rise - n3 <= hour < rise:
        out[2] = 60
    return out


# Weekday rulers counted from Tuesday (Mars, Mercury, Jupiter, Venus, Saturn, Sun, Moon).
_RULERS_FROM_TUESDAY = (2, 3, 4, 5, 6, 0, 1)
# Hora rulers in the order the horas follow each other (Saturn, Jupiter, Mars, Sun, Venus, Mercury, Moon).
_HORA_ORDER = (6, 4, 2, 0, 5, 3, 1)


def _days_since(year: int, base_year: int, base_days: int) -> int:
    """Days from the Ahargana base to 31 December of `year` (negative side included: before the base
    year the leap days are taken off too). Legacy (legacy.A7_LEAP_DAYS): before the base year every
    year counted as 365 days."""
    def leap(y):
        return (y % 4 == 0 and y % 100 != 0) or y % 400 == 0
    years = year - base_year
    if years < 0 and not legacy.A7_LEAP_DAYS:
        gone = range(year + 1, base_year + 1)
        return base_days - sum(366 if leap(y) else 365 for y in gone)
    leaps = sum(1 for y in range(base_year + 1, year + 1) if leap(y))
    return base_days + leaps * 366 + (years - leaps) * 365


def _ahargana(jd_local: float, base_year: int, base_days: int) -> int:
    year = ephem.jd_to_ymdh(jd_local)[0]
    elapsed = int(jd_local - swe.julday(year, 1, 1, 0.0) + 1)
    return _days_since(year - 1, base_year, base_days) + elapsed


def abda_masa_vara(jd_local: float, place) -> tuple:
    """Lords of the year (15), month (30) and weekday (45) from the Ahargana count."""
    abda, masa, vara = [0] * 7, [0] * 7, [0] * 7
    count = _ahargana(jd_local, 1951, 174)
    abda[_RULERS_FROM_TUESDAY[(count // 360 * 3 + 1) % 7]] = 15
    masa[_RULERS_FROM_TUESDAY[(count // 30 * 2 + 1) % 7]] = 30
    count = _ahargana(jd_local, 1827, 244)
    if ephem.jd_to_ymdh(jd_local)[3] < ephem.sunrise_hours(jd_local, place):
        count -= 1
    vara[_RULERS_FROM_TUESDAY[int(count) % 7]] = 45
    return abda, masa, vara


def hora(jd_local: float, place) -> list:
    """The ruler of the planetary hour gets 60: the weekday ruler (sunrise to sunrise,
    `ephem.weekday`) rules the first hour after sunrise and the rulers follow in the order Saturn,
    Jupiter, Mars, Sun, Venus, Mercury, Moon, one clock hour each.

    Legacy (legacy.A1_HORA): the weekday was `ceil(jd_local + 1) % 7`, which changes at local noon
    rather than at sunrise, and the start of the sequence was not the weekday ruler's place in it, so
    the hora lord was usually wrong. It also feeds the war totals in `yuddha`."""
    hour = ephem.jd_to_ymdh(jd_local)[3]
    rise = ephem.sunrise_hours(jd_local, place)
    out = [0] * 7
    if legacy.A1_HORA:
        weekday = int(math.ceil(jd_local + 1) % 7)
        if hour < rise:
            weekday = (weekday - 1) % 7
            hour += 24.0
        out[_HORA_ORDER[(int(hour - rise) + weekday + 1) % 7]] = 60
        return out
    if hour < rise:
        hour += 24.0                                # still the previous Vedic day
    start = _HORA_ORDER.index(ephem.weekday(jd_local, place))   # planet ids 0..6 are the weekday rulers
    out[_HORA_ORDER[(start + int(hour - rise)) % 7]] = 60
    return out


# Surya Siddhanta declination of the Sun at 0, 15, ... 90 degrees from the equinox, in arc
# minutes: the sampled table the ayana bala interpolates.
_DECLINATION_MINUTES = (0, 362, 703, 1002, 1238, 1388, 1440)


def _declination(bhuja: float) -> float:
    xs = [15.0 * i for i in range(7)]
    ys = [m / 60.0 for m in _DECLINATION_MINUTES]
    total = 0.0
    for i in range(7):
        weight = 1
        denom = 1
        for j in range(7):
            if j != i:
                weight *= bhuja - xs[j]
                denom *= xs[i] - xs[j]
        total += weight * ys[i] / denom
    return total


def ayana(planets: dict, ayanamsa: float) -> list:
    out = []
    for p in SEVEN:
        trop = (_long(planets[p]) + ayanamsa) % 360
        north = 0 <= trop < 180
        sign = (1 if p in (0, 2, 4, 5) else -1) if north else (1 if p in (1, 6) else -1)
        if p == 3:
            sign = 1
        bhuja = trop % 360
        if 90.0 < trop < 180.0:
            bhuja = 180.0 - trop
        elif 180.0 < trop < 270.0:
            bhuja = trop - 180.0
        elif 270.0 < trop < 360.0:
            bhuja = 360.0 - trop
        decl = sign * _declination(round(bhuja, 2))
        value = round((24.0 + decl) * 1.25, 2)
        out.append(value * 2 if p == 0 else value)
    return out


# Apparent disc diameters in seconds of arc used for the planetary-war quotient.
_DISC = {2: 9.4, 3: 6.6, 4: 190.4, 5: 16.6, 6: 158.0}


def yuddha(planets: dict, parts: list) -> list:
    """Planetary war (BPHS ch.27): two of Mars, Mercury, Jupiter, Venus, Saturn within 1 degree of
    each other (on the 360-degree circle) are at war; the one with the higher other strengths
    (`parts` = per-planet totals) wins, and the quotient of the strength difference over the
    difference in disc size is added to the winner and taken from the loser. Every such pair counts.

    Legacy (legacy.A3_YUDDHA): only the nearest pair of the seven planets at any distance, no wrap
    round 360 degrees, zero for the whole chart if that pair held the Sun or Moon, and the positive
    share to the lower longitude whichever planet was stronger."""
    out = [0] * 7
    longs = [_long(planets[p]) for p in SEVEN]
    if legacy.A3_YUDDHA:
        best = None
        for a in longs:
            for b in longs:
                if a != b:
                    gap = abs(a - b)
                    if best is None or gap < best[0]:
                        best = (gap, max(a, b), min(a, b))
        lo, hi = sorted((best[1], best[2]))
        pair = [longs.index(lo), longs.index(hi)]
        if 0 in pair or 1 in pair:
            return out
        first, second = pair
        quotient = round(abs(parts[first] - parts[second]) / abs(_DISC[first] - _DISC[second]), 2)
        out[first], out[second] = quotient, -quotient
        return out
    fighters = sorted(_DISC)
    for i, a in enumerate(fighters):
        for b in fighters[i + 1:]:
            gap = abs(longs[a] - longs[b])
            if min(gap, 360 - gap) < 1.0:
                win, lose = (a, b) if parts[a] >= parts[b] else (b, a)
                quotient = round(abs(parts[a] - parts[b]) / abs(_DISC[a] - _DISC[b]), 2)
                out[win] += quotient
                out[lose] -= quotient
    return out


def kala(positions, jd_local: float, place, sthana_row: list, dig_row: list, ayanamsa: float) -> list:
    planets = _planets(positions)
    nath = nathonnatha(jd_local, place)
    pak = paksha(planets, positions[0][1])
    tri = tribhaga(jd_local, place)
    abda, masa, vara = abda_masa_vara(jd_local, place)
    hor = hora(jd_local, place)
    ayn = ayana(planets, ayanamsa)
    other = [0] * 7
    for p in SEVEN:
        other[p] = 0
        for part in (sthana_row, dig_row, nath, pak, tri, hor):
            other[p] += part[p]
    war = yuddha(planets, other)
    out = []
    for p in SEVEN:
        total = 0
        for part in (nath, pak, tri, abda, masa, vara, hor, ayn, war):
            total += part[p]
        out.append(round(total, 2))
    return out


# ------------------------------------------------------------------ assembling Shadbala

def _np_round2(x: float) -> float:
    """round-half-even on x * 100, as the vectorised totals have always been rounded."""
    return round(x * 100.0) / 100.0


def total(rows: list) -> list:
    """Row-by-row sum of the six components (Sthana, Kala, Dig, Chesta, Naisargika, Drik)."""
    out = []
    for p in SEVEN:
        acc = rows[0][p]
        for row in rows[1:]:
            acc = acc + row[p]
        out.append(_np_round2(acc))
    return out


def shadbala(positions, jd_local: float, place, chesta_row: list) -> list:
    """[sthana, kala, dig, chesta, naisargika, drik, total virupas, rupas, ratio to required].

    `chesta_row` is supplied by the caller (it still comes from PyJHora's mean-longitude tables,
    see chesta.cheshta_bala). Raises swe.Error where Placidus cusps do not exist."""
    positions = snapped(positions)
    planets = _planets(positions)
    jd_ut = jd_local - place.timezone / 24.0
    cusps = placidus_cusps(jd_ut, place.latitude, place.longitude)
    st = sthana(positions)
    dg = dig(planets, cusps)
    # Legacy variant: the ayanamsa is read at the local clock Julian day, not UT.
    ayanamsa = swe.get_ayanamsa(jd_local)
    kb = kala(positions, jd_local, place, st, dg, ayanamsa)
    rows = [st, kb, dg, list(chesta_row), naisargika(), drik(planets, positions[0][1])]
    virupas = total(rows)
    rupas = [round(v / 60.0, 2) for v in virupas]
    ratio = [round(rupas[p] / REQUIRED_RUPAS[p], 2) for p in SEVEN]
    return [*rows, virupas, rupas, ratio]


# ------------------------------------------------------------------ bhava chalit

def bhava_chalit(positions) -> list:
    """Equal-house chalit with the Lagna degree at the middle of the 1st bhava: bhava h runs from
    the Lagna longitude + 30h - 15 to + 15. Returns [[sign of the middle, (start, middle, end),
    [planet ids]], ...] from the 1st bhava, planets 0..8 only."""
    positions = snapped(positions)
    lagna = _long(positions[0][1]) % 360.0
    planets = _planets(positions)
    rows = []
    for h in range(12):
        mid = (lagna + 30.0 * h) % 360.0
        start, end = (mid - 15.0) % 360.0, (mid + 15.0) % 360.0
        stop = end + 360 if end < start else end
        inside = [p for p, pos in planets.items()
                  if start <= _long(pos) < stop or start <= _long(pos) + 360 < stop]
        rows.append([int(mid / 30), (start, mid, stop), inside])   # end past 360 when the house wraps
    return rows


# ------------------------------------------------------------------ Bhava bala

def sripati_cusps(cusps: list) -> list:
    """Cusps 1, 4, 7, 10 as given; the two houses between each pair trisect the arc."""
    out = list(cusps)
    for lo, hi in ((0, 3), (3, 6), (6, 9), (9, 0)):
        a, b = out[lo], out[hi]
        if b < a:
            b += 360
        step = abs(b - a) / 3.0
        out[(lo + 1) % 12] = (out[lo] + step) % 360
        out[(hi - 1) % 12] = (out[hi] - step) % 360
    return out


# Sign groups and the bhava in which each is at full directional strength (BPHS ch.28):
# human signs in the 1st, water signs in the 4th, quadruped signs in the 10th, Scorpio in the 7th.
# Intervals are inclusive longitudes; the later group wins on a shared edge.
_BHAVA_DIG_GROUPS = (
    (0, ((60, 90), (150, 180), (180, 210), (240, 255), (300, 330))),
    (3, ((90, 120), (285, 300), (330, 360))),
    (9, ((0, 30), (30, 60), (120, 150), (255, 270), (270, 285))),
    (6, ((210, 240),)),
)


def bhava_dig(cusps: list) -> list:
    mids = sripati_cusps(cusps)
    chosen = {}
    for anchor, spans in _BHAVA_DIG_GROUPS:
        for house in range(12):
            if any(lo <= mids[house] <= hi for lo, hi in spans):
                gap = (house - anchor) % 12
                chosen[house] = abs(60 - min(gap, 12 - gap) * 10)
    return [chosen[h] for h in sorted(chosen)]


def _bhava_aspect(angle: float, planet: int) -> float:
    """Aspect strength on a bhava middle, quartered except for Mercury and Jupiter.
    Legacy variant: Saturn's special aspect is added in the 60-90 band and the 0.01 degree
    gaps between bands read as no aspect; the thresholds are those of the stored charts."""
    a = angle
    if 0 < a <= 30.0:
        v = 0.0
    elif 30.01 <= a <= 60.0:
        v = 0.5 * (a - 30.0)
    elif 60.01 <= a <= 90.0:
        v = (a - 60.0) + 15 + (45 if planet == 6 else 0)
    elif 90.01 <= a <= 120.0:
        v = 0.5 * (120.0 - a) + 30 + (15 if planet == 2 else 0)
    elif 120.01 <= a <= 150.0:
        v = (150.0 - a) + (30 if planet == 4 else 0)
    elif 150.01 <= a <= 180.0:
        v = 2.0 * (a - 150)
    elif 180.01 <= a <= 300.0:
        v = 0.5 * (300.0 - a)
        if planet == 2 and 210.01 < a < 240.01:
            v += 15
        if planet == 4 and 240.01 < a < 270.01:
            v += 30
        if planet == 6 and 270.01 < a < 300.01:
            v += 45
    else:
        v = 0.0
    return v if planet in (3, 4) else round(v * 0.25, 2)


_GRAHA_DRISHTI = {0: (7,), 1: (7,), 2: (4, 7, 8), 3: (7,), 4: (5, 7, 9), 5: (7,), 6: (3, 7, 10)}


def _raasi_aspected(sign: int) -> list:
    return [t for t in range(12) if _rashi_aspects(sign, t)]


def _rashi_aspects(a: int, b: int) -> bool:
    ma, mb = K.SIGN_MODALITY[a], K.SIGN_MODALITY[b]
    if a == b:
        return False
    if ma == mb == "dual":
        return True
    return {ma, mb} == {"movable", "fixed"} and (a - b) % 12 not in (1, 11)


def bhava_drik(positions, cusps: list) -> list:
    """Aspects of the planets on each bhava middle (Placidus cusps), benefics minus malefics, / 4.
    Legacy variants: a planet is taken to aspect bhava h when the house *after* it (h + 1,
    counted from 0 at the Lagna) is aspected, and the malefic sum is taken per bhava number (the
    1st, 3rd and 7th bhavas), not per aspecting planet."""
    planets = _planets(positions)
    lagna_sign = _sign(positions[0][1])
    aspected = {}
    for p in SEVEN:
        sign = _sign(planets[p])
        signs = {(sign + h - 1) % 12 for h in _GRAHA_DRISHTI[p]} | set(_raasi_aspected(sign))
        aspected[p] = {(s - lagna_sign) % 12 for s in signs}
    grid = [[0.0] * 7 for _ in range(12)]
    for h in range(12):
        for p in SEVEN:
            if h + 1 in aspected[p]:
                angle = round((360.0 + cusps[h] - _long(planets[p])) % 360, 2)
                grid[h][p] = round(_bhava_aspect(angle, p), 2)
    out = [0.0] * 12
    for h in range(12):
        plus = minus = 0
        for p in SEVEN:
            if p in (1, 3, 4, 5):
                plus += grid[h][p]
            if h in (0, 2, 6):
                minus += grid[h][p]
        out[h] = round((plus - minus) / 4, 2)
    return out


def bhava_bala(positions, place, jd_local: float, total_virupas: list) -> list:
    """[virupas, rupas, ratio to 7 rupas] for the 12 bhavas from the Lagna."""
    positions = snapped(positions)
    jd_ut = jd_local - place.timezone / 24.0
    cusps = placidus_cusps(jd_ut, place.latitude, place.longitude)
    lagna_sign, lagna_deg = positions[0][1]
    # Legacy variant: the Lagna bhava is taken to start in the previous sign when the
    # Lagna is in the first 15 degrees of its sign (it does start 15 degrees before the Lagna).
    base = int(lagna_sign) - 1 if lagna_deg - 15.0 < 0 else int(lagna_sign)
    lords = [total_virupas[K.SIGN_LORD[(h + base) % 12]] for h in range(12)]
    parts = (lords, bhava_dig(cusps), bhava_drik(positions, cusps))
    virupas = [round(sum(p[h] for p in parts), 2) for h in range(12)]
    rupas = [round(v / 60, 2) for v in virupas]
    return [virupas, rupas, [round(r / 7.0, 2) for r in rupas]]
