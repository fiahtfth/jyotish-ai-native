"""Select interpretive clues from an already calculated chart. No event scores."""
from collections import Counter, defaultdict
from dataclasses import dataclass

from . import constants as K


# The father is read from the ninth in this convention. Some schools use
# the tenth. Never combine the two as independent confirmations.
RELATIONS = {
    "father": (9, "Sun", "D12"), "mother": (4, "Moon", "D12"),
    "younger": (3, "Mars", "D3"), "elder": (11, "Jupiter", "D3"),
    "spouse": (7, "Venus", "D9"), "child": (5, "Jupiter", "D7"),
}
TOPICS = {
    "strengths": ((10, 6, 2, 11, 5), ("D10", "D24"), "Amatyakaraka"),
    "personality": ((1, 3, 5), (), "Atmakaraka"),
    "studies": ((4, 5, 9), ("D24",), ""),
    "relationship": ((7, 1), ("D9",), "Darakaraka"),
    "past_life": ((5, 9, 12), ("D9", "D60"), "Atmakaraka"),
}
PLANETS = tuple(K.PLANET_NAMES[i] for i in range(7))


@dataclass(frozen=True)
class Evidence:
    house: int
    lord: str
    origin: int
    order: tuple
    clues: dict
    frames: tuple

    def record(self):
        return {"house": self.house, "ruler": self.lord, "relative_house": self.origin,
                "themes": list(self.order[:3]), "charts": list(self.frames)}


def derive(facts, topic, subject="", *, precision="exact"):
    """Weights order examples within a topic only. A repeated lord does not
    create another planet, and a book never adds a vote. No biography is used.
    """
    if precision == "unknown" or facts.get("moon_mode", {}).get("basis") == "chandra_lagna":
        return None
    origin, natural = 0, ""
    if topic in ("nature", "profession"):
        origin, natural, frame = RELATIONS[subject]
        # The first of the ten houses counted is the relative's own house.
        target = (origin - 1 + 9) % 12 + 1 if topic == "profession" else origin
        houses = (target, origin) if target != origin else (origin,)
        frames = (frame,)
        karaka = "Darakaraka" if subject == "spouse" else ""
    else:
        houses, frames, karaka = TOPICS[topic]
    planets = facts.get("planets") or {}
    rulers = facts.get("houses") or {}
    lord = (rulers.get(houses[0]) or {}).get("lord")
    if lord not in PLANETS or lord not in planets:
        return None
    scores, clues = Counter(), defaultdict(list)
    used = ["D1"]

    def add(planet, weight, clue):
        if planet in PLANETS and planet in planets and clue not in clues[planet]:
            scores[planet] += weight
            clues[planet].append(clue)

    for i, h in enumerate(houses):
        ruler = (rulers.get(h) or {}).get("lord")
        add(ruler, 5 if not i else 2, f"D1 lord of house {h}")
        for p in PLANETS:
            if planets.get(p, {}).get("house") == h:
                add(p, 3 if not i else 1, f"D1 occupant of house {h}")
    if natural:
        add(natural, 2, f"natural significator for {subject}")
    if topic in ("personality", "studies", "relationship", "past_life", "nature"):
        keys = {"personality": ("Moon", "Mercury"), "studies": ("Mercury", "Jupiter"),
                "relationship": ("Moon", "Venus"), "past_life": ("Ketu", "Rahu"), "nature": (natural,)}
        for p in keys[topic]:
            sign = planets.get(p, {}).get("sign")
            if sign in K.SIGN_LORD:
                add(K.PLANET_NAMES[K.SIGN_LORD[sign]], 3 if p != "Ketu" else 5,
                    f"{p} in {K.SIGN_NAMES[sign]}, sign ruler")
    jaimini = facts.get("jaimini") or {}
    if karaka:
        add((jaimini.get("karakas") or {}).get(karaka), 3, karaka)
    for frame in frames:
        if precision != "exact" or (facts.get("varga_reliability") or {}).get(frame) != "reliable":
            continue
        chart = (facts.get("vargas") or {}).get(frame) or {}
        asc = chart.get("Lagna", {}).get("sign")
        if asc not in K.SIGN_LORD:
            continue
        used.append(frame)
        focus = (4, 5, 9) if frame == "D24" else houses
        for p in PLANETS:
            sign = chart.get(p, {}).get("sign")
            if sign in K.SIGN_LORD and (h := K.house_from(sign, asc)) in focus:
                add(p, 1, f"{frame} occupant of house {h}")
        if topic == "past_life" and frame == "D9":
            ks = jaimini.get("karakamsha") or {}
            if ks.get("verified") and ks.get("sign") in K.SIGN_LORD:
                add(K.PLANET_NAMES[K.SIGN_LORD[ks["sign"]]], 1, "ruler of Karakamsha sign")
    # Use the existing strength measure solely to resolve ties in emphasis.
    strengths = facts.get("strength") or {}
    # Lead with the factor actually named to the reader. Rank the remaining
    # clues for a second perspective, never a stronger degree of certainty.
    order = [lord] + sorted((p for p in scores if p != lord), key=lambda p: (
        scores[p], (strengths.get(p) or {}).get("shadbala_ratio") or 0), reverse=True)
    return Evidence(houses[0], lord, origin, tuple(order), dict(clues), tuple(used))
