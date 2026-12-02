"""Vimshopaka Bala (BPHS ch.7): dignity of each planet across the sixteen vargas, out of 20.

Shodasha-varga weights (sum 20): D1 3.5, D2 1, D3 1, D4 .5, D7 .5, D9 3, D10 .5,
D12 .5, D16 2, D20 .5, D24 .5, D27 .5, D30 1, D40 .5, D45 .5, D60 4. In each varga a
planet scores 20 in its own sign, otherwise a share by its compound relationship (from
the Rasi chart) to the varga sign's lord: adhimitra 18, friend 15, neutral 10, enemy 7,
adhishatru 5. Scorpio and Aquarius have two claimants (Mars/Ketu, Saturn/Rahu): the
stronger one, judged inside that varga, is the lord (rules below).
"""
from __future__ import annotations

from . import constants as K
from . import legacy
from . import relations
from . import shadbala
from . import vargas

WEIGHTS = {1: 3.5, 2: 1, 3: 1, 4: 0.5, 7: 0.5, 9: 3, 10: 0.5, 12: 0.5, 16: 2, 20: 0.5,
           24: 0.5, 27: 0.5, 30: 1, 40: 0.5, 45: 0.5, 60: 4}
SCORES = (5, 7, 10, 15, 18)                      # by compound relation 0..4
RAHU, KETU = 7, 8
_CO_LORDS = {7: (2, KETU), 10: (6, RAHU)}        # Scorpio, Aquarius: (planet, node)
_NODE_EXALT = {RAHU: {1, 2}, KETU: {7, 8}}       # signs the nodes are exalted in (app convention)
# Legacy behaviours preserved so stored charts do not move (none of them is a BPHS rule):
#  * D2 is the parivritti hora with even-sign reversal, not the Leo/Cancer hora of `vargas`;
#  * D30's tie-break degree is (longitude x 30) mod 30, not the linear-in-part degree;
#  * the D24 used here is always the forward scheme, even when CalcSettings.d24 == "reverse";
#  * a node that is the stronger co-lord of the sign it occupies scores index 0 (5 virupas),
#    because it is compared with itself;
#  * under LEGACY_RULE2_DISPOSITOR (below) Mercury or Jupiter can be counted twice in Rule 2.
# Rule 2 of the co-lord choice (below) has always been evaluated by the PyJHora-based path with
# the dispositor's planet number compared against the sign number. Keeping that makes the
# output identical to every stored chart; the corrected reading (False) changes Vimshopaka
# in about one chart in eight. Flip only after a deliberate output-version decision.


def __getattr__(name):                      # alias: the switch itself lives in app.astro.legacy
    if name == "LEGACY_RULE2_DISPOSITOR":
        return legacy.LEGACY_RULE2_DISPOSITOR
    raise AttributeError(name)


_FIRE_SEED = {0: 0, 1: 3, 2: 6, 3: 9}            # D27 start sign by element of the sign


def _d27(sign: int, degree: float) -> tuple[int, float]:
    """Nakshatramsa: 27 parts of 1 deg 6' 40"; fire signs start at Aries, earth Cancer,
    air Libra, water Capricorn."""
    carry, arc = divmod(round(degree * vargas.UNITS_PER_DEGREE), vargas.SIGN)
    sign = (sign + carry) % 12
    part, progress = divmod(arc * 27, vargas.SIGN)
    return (_FIRE_SEED[sign % 4] + part) % 12, progress / vargas.UNITS_PER_DEGREE


def _d2_parivritti(sign: int, degree: float) -> tuple[int, float]:
    """Hora by parivritti with even-sign reversal (the PVR / Uma Shambu reading the app's
    Vimshopaka has always used, not the Leo/Cancer-only hora of `vargas`): an odd sign
    runs (b, b+1) with b = 0, 4, 8 by sign pair; an even sign runs (b+1, b) with b = 2, 6, 10."""
    carry, arc = divmod(round(degree * vargas.UNITS_PER_DEGREE), vargas.SIGN)
    sign = (sign + carry) % 12
    part, progress = divmod(arc * 2, vargas.SIGN)
    deg = progress / vargas.UNITS_PER_DEGREE
    if sign % 2 == 0:
        return 4 * ((sign // 2) % 3) + part, deg
    return 2 + 4 * ((sign // 2) % 3) + 1 - part, 30.0 - deg     # even signs run backwards


def varga_position(number: int, sign: int, degree: float) -> tuple[int, float]:
    if number == 27:
        return _d27(sign, degree)
    if number == 2:
        return _d2_parivritti(sign, degree)
    if number == 30:
        # sign by the unequal Parashari parts; the degree used for tie-breaks is
        # (longitude x 30) mod 30, as for every other varga
        new_sign, _ = vargas.position(30, sign, degree)
        _, arc = divmod(round(degree * vargas.UNITS_PER_DEGREE), vargas.SIGN)
        return new_sign, (arc * 30 % vargas.SIGN) / vargas.UNITS_PER_DEGREE
    return vargas.position(number, sign, degree)


def _exalted(pid: int, sign: int) -> bool:
    if pid in _NODE_EXALT:
        return sign in _NODE_EXALT[pid]
    return K.EXALTATION[pid][0] == sign


def _own(pid: int, sign: int) -> bool:
    return pid < 7 and sign in K.OWN_SIGNS[pid]


def _aspects(sign_a: int, sign_b: int) -> bool:
    """Rasi drishti: movable sees fixed (not adjacent), fixed sees movable, dual sees dual."""
    ma, mb = K.SIGN_MODALITY[sign_a], K.SIGN_MODALITY[sign_b]
    if sign_a == sign_b:
        return False
    if ma == mb == "dual":
        return True
    return {ma, mb} == {"movable", "fixed"} and (sign_a - sign_b) % 12 not in (1, 11)


def stronger_colord(chart: dict, sign: int, legacy_rule2: bool | None = None, dasha_years=None) -> int:
    """Stronger of the two lords of Scorpio (Mars/Ketu) or Aquarius (Saturn/Rahu) in a chart.

    `chart` = {"L": (sign, deg), 0..8: (sign, deg)}. Rules in order: (basic) if exactly
    one lord sits in the sign itself the other is stronger; (1) more planets conjoined
    (the Lagna counts); (2) more of Mercury, Jupiter and the dispositor conjoining or
    aspecting the lord's sign (each planet once, by its actual sign; legacy.LEGACY_RULE2_DISPOSITOR
    restores the old reading: the dispositor's number compared with the sign number, and Mercury or
    Jupiter counted twice when it is the dispositor); (3) exalted beats not exalted; (4) dual > fixed > movable
    sign; (5) the one further advanced in its sign (a node counts 30 - degree). During a dasha
    calculation (`dasha_years(sign)` given) the lord whose sign carries the longer Narayana dasha
    wins before the degree rule (5a).
    """
    legacy_on = legacy.LEGACY_RULE2_DISPOSITOR if legacy_rule2 is None else legacy_rule2
    a, b = _CO_LORDS[sign]
    sa, sb = chart[a][0], chart[b][0]
    if sa == sign and sb != sign:
        return b
    if sb == sign and sa != sign:
        return a

    def conjoined(s):
        return sum(1 for body, (bs, _) in chart.items() if bs == s) - 1

    ca, cb = conjoined(sa), conjoined(sb)
    if ca != cb:
        return a if ca > cb else b

    def helpers(s):
        disp = K.SIGN_LORD[s]
        trio = {3, 4, disp}                          # a Mercury / Jupiter dispositor counts once
        if legacy_on:
            # inherited reading: the dispositor's planet NUMBER is compared with the sign
            # number, so it only counts when the two happen to coincide
            together = sum(1 for x in (chart[3][0], chart[4][0], disp) if x == s)
        else:
            together = sum(1 for x in trio if chart[x][0] == s)
        seen = sum(1 for x in ((3, 4, disp) if legacy_on else trio) if _aspects(chart[x][0], s))
        return together + seen

    ha, hb = helpers(sa), helpers(sb)
    if ha != hb:
        return a if ha > hb else b
    # (3) an exalted lord beats one that is not exalted, unless that one is in its own sign
    ea = _exalted(a, sa) and not _own(b, sb)
    eb = _exalted(b, sb) and not _own(a, sa)
    if ea != eb:
        return a if ea else b
    rank = {"dual": 3, "fixed": 2, "movable": 1}
    ma, mb = rank[K.SIGN_MODALITY[sa]], rank[K.SIGN_MODALITY[sb]]
    if ma != mb:
        return a if ma > mb else b
    if dasha_years is not None:
        ya, yb = dasha_years(sa), dasha_years(sb)
        if ya != yb:
            return a if ya > yb else b
    da = 30.0 - chart[a][1] if a in (RAHU, KETU) else chart[a][1]
    db = 30.0 - chart[b][1] if b in (RAHU, KETU) else chart[b][1]
    return a if da > db else b


def sign_lord(chart: dict, sign: int, dasha_years=None) -> int:
    return stronger_colord(chart, sign, None, dasha_years) if sign in _CO_LORDS else K.SIGN_LORD[sign]


def compute(rasi) -> dict[int, float]:
    """{planet id 0..8: vimshopaka out of 20}. `rasi` = [["L",(s,d)],[0,(s,d)],...[8,(s,d)]]."""
    natal = {body: pos for body, pos in shadbala.snapped(rasi)}
    rasi_signs = {pid: natal[pid][0] for pid in range(9)}
    out = {pid: 0.0 for pid in range(9)}
    for number, weight in WEIGHTS.items():
        chart = {body: varga_position(number, *pos) for body, pos in natal.items()}
        for pid in range(9):
            sign = chart[pid][0]
            if pid < 7 and sign in K.OWN_SIGNS[pid]:
                score = 20
            else:
                lord = sign_lord(chart, sign)
                score = SCORES[0 if lord == pid else relations.compound(rasi_signs, pid, lord)]
            out[pid] += weight * score / 20
    return out
