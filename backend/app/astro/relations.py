"""Planetary relationships: natural, temporal and the five-fold compound table (BPHS ch.3).

Natural (Naisargika) friendship for Sun..Saturn comes from `constants`. The nodes
have no BPHS table; the app has always read Rahu as friend to Venus and Saturn,
enemy to Sun, Moon and Mars, and Ketu as friend to Sun and Mars, enemy to Venus
and Saturn, everything else neutral. How the Sun..Saturn treat the nodes is the
mirror of that (below).

Temporal (Tatkalika) friendship: a planet in the 2nd, 3rd, 4th, 10th, 11th or 12th
sign from another is its friend; every other placement (including the same sign
and the 5th-9th) is an enemy. Compound = natural + temporal:
adhimitra (4) = friend+friend, friend (3) = neutral+friend, neutral (2) = friend+enemy
or enemy+friend, enemy (1) = neutral+enemy, adhishatru (0) = enemy+enemy.
"""
from __future__ import annotations

from . import constants as K

RAHU, KETU = 7, 8
_NODE_FRIENDS = {RAHU: {5, 6}, KETU: {0, 2}}
_NODE_ENEMIES = {RAHU: {0, 1, 2}, KETU: {5, 6}}
# how Sun..Saturn see each node: (friends, enemies) among {Rahu, Ketu}
_PLANET_TO_NODES = {0: (set(), {RAHU}), 1: (set(), set()), 2: (set(), set()),
                    3: (set(), {KETU}), 4: (set(), {RAHU}), 5: ({RAHU}, set()),
                    6: ({RAHU}, {KETU})}
_TEMP_FRIEND_OFFSETS = (1, 2, 3, 9, 10, 11)

ADHISHATRU, ENEMY, NEUTRAL, FRIEND, ADHIMITRA = range(5)
LABELS = ("adhishatru", "enemy", "neutral", "friend", "adhimitra")


def natural(pid: int, other: int) -> str:
    """'friend' | 'neutral' | 'enemy' for pid's view of `other` (0..8)."""
    if pid in (RAHU, KETU):
        if other in _NODE_FRIENDS[pid]:
            return "friend"
        return "enemy" if other in _NODE_ENEMIES[pid] else "neutral"
    if other in (RAHU, KETU):
        friends, enemies = _PLANET_TO_NODES[pid]
        return "friend" if other in friends else "enemy" if other in enemies else "neutral"
    return K.natural_relation(pid, other)


def temporal_friend(signs: dict[int, int], pid: int, other: int) -> bool:
    return (signs[other] - signs[pid]) % 12 in _TEMP_FRIEND_OFFSETS


def compound(signs: dict[int, int], pid: int, other: int) -> int:
    """0..4 (adhishatru..adhimitra) of `pid` toward `other`; signs = {planet id 0..8: sign}."""
    nat = natural(pid, other)
    tf = temporal_friend(signs, pid, other)
    if nat == "friend":
        return ADHIMITRA if tf else NEUTRAL
    if nat == "enemy":
        return NEUTRAL if tf else ADHISHATRU
    return FRIEND if tf else ENEMY


def compound_matrix(signs: dict[int, int]) -> list[list[int]]:
    """matrix[p][q] for planets 0..8 (diagonal 0)."""
    return [[0 if p == q else compound(signs, p, q) for q in range(9)] for p in range(9)]
