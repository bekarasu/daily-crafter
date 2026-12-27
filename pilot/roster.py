"""The characters of the account, and who still has writs to do today.

CrafterBridge keeps the list in its saved variables, which the game writes to disk on logout.
"""
import json
import math
import re
import time
from dataclasses import dataclass
from pathlib import Path

from .exclude import ExcludeList

DAY = 86400
MIN_LEVEL = 50
_TOKEN = re.compile(r'\s*(?:"((?:[^"\\]|\\.)*)"|(-?\d[\w.+-]*)|(\w+)|([{}\[\]=,]))')


def parse_saved(text):
    """Turn the table of a saved variables file into dicts."""
    tokens = [match.groups() for match in _TOKEN.finditer(text, text.index("{"))]
    at = 0

    def value():
        nonlocal at
        string, number, word, sign = tokens[at]
        at += 1
        if string is not None:
            return re.sub(r"\\(.)", r"\1", string)
        if number is not None:
            return float(number) if re.search(r"[.e]", number) else int(number)
        if word is not None:
            return {"true": True, "false": False}.get(word)
        if sign != "{":
            raise ValueError(f"unexpected {sign!r}")
        table = {}
        while tokens[at][3] != "}":
            if tokens[at][3] == ",":
                at += 1
                continue
            at += 1                     # [
            key = value()
            at += 2                     # ] =
            table[key] = value()
        at += 1
        return table

    return value()


@dataclass(frozen=True)
class Character:
    key: int                # what the strip shows for this character
    name: str
    level: int
    location: str
    certified: int = None   # the rest is known once the character was played with the addon
    zone: int = None
    pos: tuple = None


class Roster:
    def __init__(self, saved_file, exclude_file, state_file, clock=time.time):
        self.saved_file, self.exclude = Path(saved_file), ExcludeList(exclude_file)
        self.state_file, self.clock = Path(state_file), clock
        self.characters, self._reset_at = [], None
        state = json.loads(self.state_file.read_text()) if self.state_file.exists() else {}
        self._done = state.get("done", {})      # character key -> time
        # Character key -> place in the list on the screen. The addon only knows the order in which
        # the characters were made; the player can sort the list, so each login teaches one place.
        self._places = state.get("places", {})

    def _save(self):
        self.state_file.write_text(json.dumps({"done": self._done, "places": self._places}, indent=2) + "\n")

    def load(self):
        """Read the list again; False as long as the game never saved it."""
        if not self.saved_file.exists():
            return False
        saved = parse_saved(self.saved_file.read_text(encoding="utf-8-sig"))
        seen = saved.get("seen", {})
        self._reset_at = saved["resetAt"]
        self.characters = []
        for _, entry in sorted(saved["characters"].items()):
            known = seen.get(entry["id"], {})
            zone = known.get("zone") or None        # 0: saved in the middle of a logout
            pos = (known["x"] / 100, known["z"] / 100) if zone and "x" in known else None
            self.characters.append(Character(int(entry["id"][-9:]), entry["name"], entry["level"], entry["location"],
                                             known.get("certified"), zone, pos))
        self.exclude.add(c.name for c in self.in_order())
        return True

    def is_excluded(self, character):
        return character.name in self.exclude

    def find(self, key):
        return next((c for c in self.characters if c.key == key), None)

    def name(self, key):
        found = self.find(key)
        return found.name if found else f"character {key}"

    # -- today --------------------------------------------------------------
    def mark_done(self, key):
        self._done[str(key)] = self.clock()
        self._save()

    def is_done(self, key):
        """Handed everything in since the last daily reset."""
        if self._reset_at is None or str(key) not in self._done:
            return False
        now = self.clock()
        last_reset = self._reset_at - DAY * math.ceil((self._reset_at - now) / DAY)
        return self._done[str(key)] >= last_reset

    def done_at(self, key):
        return self._done[str(key)]

    # -- who is next --------------------------------------------------------
    def reason_to_skip(self, character, zone=None, near=lambda pos: True):
        return "excluded" if self.is_excluded(character) else self.obstacle(character, zone, near)

    def obstacle(self, character, zone=None, near=lambda pos: True):
        """Why there is nothing to do for the character, whatever the player wishes."""
        if self.is_done(character.key):
            return "done today"
        if character.level < MIN_LEVEL:
            return f"level {character.level}, below {MIN_LEVEL}"
        if character.certified == 0:
            return "no certification"
        if zone is not None:
            here = {c.location for c in self.characters if c.zone == zone}
            if character.zone is None and here and character.location not in here:
                return f"in {character.location}"
            if character.zone is not None and character.zone != zone:
                return f"in {character.location}"
            if character.pos and not near(character.pos):
                return "too far from the route"
        return None

    def place(self, key):
        """Where the character was found in the list, None if never seen there."""
        return self._places.get(str(key))

    def _expected(self):
        """Place -> character key. Without a sign that the player sorted the list, nobody moved."""
        found = {place: int(key) for key, place in self._places.items()}
        made = {i: c.key for i, c in enumerate(self.characters)}
        if all(made.get(place) == key for place, key in found.items()):
            return made
        places, keys = set(made) - set(found), set(made.values()) - set(found.values())
        if len(places) == len(keys) == 1:       # only one left for the last place
            found[places.pop()] = keys.pop()
        return found

    def in_order(self):
        """As in the list on the screen, with those not found there yet at the end."""
        place = {key: place for place, key in self._expected().items()}
        return sorted(self.characters, key=lambda c: place.get(c.key, len(self.characters)))

    def learn(self, key, place):
        self._places = {k: p for k, p in self._places.items() if p != place}
        self._places[str(key)] = place
        self._save()

    def following(self, key, tried, zone=None, near=lambda pos: True):
        """Place in the list where someone with writs to do is or may be, down from `key` and on
        from the top. None if there is nobody left."""
        due = {c.key for c in self.characters
               if c.key not in tried and not self.reason_to_skip(c, zone, near)}
        who = self._expected()
        anywhere = bool(due - set(who.values()))
        count, at = len(self.characters), next((place for place, k in who.items() if k == key), -1)
        for step in range(count):
            place = (at + 1 + step) % count
            if who[place] in due if place in who else anywhere:
                return place
        return None

    def at(self, place):
        return self.find(self._expected().get(place))
