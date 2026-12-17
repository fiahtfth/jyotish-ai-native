"""Legacy-behaviour switches for the 2026-12 output change (docs/PENDING_OUTPUT_CHANGES.md).

Each flag names one rule the app used to compute the way PyJHora did and now computes correctly.
False (the default) = the corrected rule; True = the old PyJHora reading, byte for byte. Code reads
the flag at call time (`legacy.A1_HORA`), so the PyJHora parity tests switch them all on with the
`pyjhora_compat` fixture (tests/conftest.py) and the oracle comparison keeps holding.
"""
A1_HORA = False                    # hora weekday flips at local noon (ceil(jd + 1) % 7), not at sunrise
A2_MIDNIGHT = False                # midnight mirrored (12 - mid) and gap = 5 x unfolded hour difference
A3_YUDDHA = False                  # nearest pair at any distance, no wrap, Sun/Moon stop the search
TRUEPOS_LAGNA = False             # legacy TRUE_CITRA reference uses the true-position flag
A4_MERCURY_LAGNA = False           # the Lagna is a candidate in Mercury's tie-break
A5_DIG = False                     # Dig bala arc not folded to 0..180
A6_PAKSHA = False                  # Paksha bala Sun-Moon arc not folded to 0..180
A7_LEAP_DAYS = False               # Ahargana adds leap days only after the base year
A9_NARAYANA_END = False            # last Narayana period ends at a fixed 365.2425-day year
A10_SOLAR_RETURN = False           # next_solar_date day-step search (a year late for fast Suns)
A11_PANCHA_VARGEEYA = False        # Pancha Vargeeya adds planet numbers twice for Drekkana / Navamsa
A12_MUDDA_SEED = False             # Mudda seed lord indexed by planet number
A13_ITHASALA_ASPECTS = False       # ported Tajika aspect test (2nd/12th, asymmetric conjunction)
A14_KARANA = False                 # karana from the tithi half-day clock comparison

# A8: inherited reading of the co-lord Rule 2 (the dispositor's planet number compared with a sign number,
# and Mercury / Jupiter counted twice when they are the dispositor). vimshopaka.LEGACY_RULE2_DISPOSITOR
# is an alias of this.
LEGACY_RULE2_DISPOSITOR = False


def all_flags() -> list:
    """Names of every switch above (what the `pyjhora_compat` fixture turns on)."""
    return [k for k, v in globals().items() if k.isupper() and isinstance(v, bool)]
