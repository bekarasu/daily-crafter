"""What the bot is doing right now, put into words for the panel."""
import time
from dataclasses import dataclass, replace

from .protocol import CRAFTS, WRIT_CRAFT, WRIT_NONE, WRIT_READY

TODO, NOW, DONE, LEFT, SKIPPED = "todo", "now", "done", "left", "skipped"
EXCLUDED, UNKNOWN = "excluded", "unknown"       # from the exclude list
AWAY = -1       # stands for a craft where the character is not near the route


@dataclass(frozen=True)
class Row:
    """One character in the list."""
    name: str
    kind: str
    detail: str = ""


def overview(roster, results, who=None, zone=None, near=lambda pos: True):
    """Every character in the order of the list in the game. `results` are those of this run.
    `Status` adds who is excluded, as that can change at any moment."""
    rows = []
    for character in roster.in_order():
        left = results.get(character.key)
        reason = roster.obstacle(character, zone, near)
        if character.key == who:
            row = Row(character.name, NOW)
        elif roster.is_done(character.key):
            row = Row(character.name, DONE, time.strftime("%H:%M", time.localtime(roster.done_at(character.key))))
        elif left and AWAY in left:
            row = Row(character.name, SKIPPED, reason or "too far from the route")
        elif left:
            row = Row(character.name, LEFT, ", ".join(f"{CRAFTS[c]}: {why}" if c in CRAFTS else why
                                                      for c, why in left.items()))
        elif reason:
            row = Row(character.name, SKIPPED, reason)
        else:
            row = Row(character.name, TODO)
        rows.append(row)
    return rows


class Status:
    """Written by the bot, read by the panel from another thread."""

    def __init__(self, exclude):
        self.exclude = exclude
        self.phase = "ready"        # ready, running, finished, stopped, failed
        self.step, self.level = "", "info"
        self.rows = []
        self.game = None
        self.began = self.ended = 0.0
        self._character, self._taken = None, set()

    def start(self, game, now):
        self.game, self.began, self.ended = game, now, 0.0
        self.phase, self.step, self.level = "running", "", "info"

    def end(self, phase, now):
        self.phase, self.ended = phase, now

    def show(self, step, level="info"):
        self.step, self.level = step, level

    def set_rows(self, rows):
        self.rows = rows

    # -- for the panel ------------------------------------------------------
    def view(self, now):
        running = self.phase == "running"
        paused = running and self.game.paused
        rows = self._rows()
        seconds = int((self.ended or now) - self.began) if self.began else 0
        return {
            "phase": "paused, ESO is not in front" if paused else self.phase,
            "clock": f"{seconds // 60:02d}:{seconds % 60:02d}" if self.began else "",
            "step": self.step, "level": self.level,
            "command": self.game.doing if running else "",
            "keys": self.game.keys(now) if running and not paused else "",
            "writs": self._writs() if running else {},
            "rows": rows,
            "done": sum(row.kind == DONE for row in rows),
            "due": sum(row.kind in (TODO, NOW, DONE, LEFT) for row in rows),
        }

    def _rows(self):
        excluded = dict(self.exclude.names())
        rows = []
        for row in self.rows:
            if excluded.pop(row.name.casefold(), None):
                if row.kind == NOW:
                    row = replace(row, detail="excluded after this")
                else:
                    row = Row(row.name, EXCLUDED, f"excluded, done {row.detail}" if row.kind == DONE else "excluded")
            rows.append(row)
        if rows:
            rows += [Row(name, UNKNOWN, f"not found, see {self.exclude.file.name}") for name in excluded.values()]
        return rows

    def _writs(self):
        """Craft -> none, craft, ready or done for the character that is in the world."""
        state = self.game.frame
        if state is None:
            return {}
        if state.character != self._character:
            self._character, self._taken = state.character, set()
        self._taken |= {craft for craft in CRAFTS if state.writs[craft] != WRIT_NONE}
        return {craft: {WRIT_CRAFT: "craft", WRIT_READY: "ready"}.get(
            state.writs[craft], "done" if craft in self._taken else "none") for craft in CRAFTS}
