"""Builds a route file from watching the player do the writs once by hand."""
import json
import math

from pilot.navigator import project
from pilot.protocol import IDLE, WRIT_NONE, WRIT_READY

SAMPLE_DISTANCE = 0.4   # m
MAX_DEVIATION = 0.25    # m


def simplify(points, deviation=MAX_DEVIATION):
    """Ramer-Douglas-Peucker."""
    if len(points) < 3:
        return list(points)
    offsets = [math.dist(p, project(p, points[0], points[-1])[0]) for p in points[1:-1]]
    worst = max(range(len(offsets)), key=offsets.__getitem__)
    if offsets[worst] <= deviation:
        return [points[0], points[-1]]
    return simplify(points[:worst + 2], deviation)[:-1] + simplify(points[worst + 1:], deviation)


class Recorder:
    def __init__(self):
        self.zone = None
        self.legs = [[]]        # walked points, split at stops so that stops stay exact
        self.stops = []
        self._last = self._view = None

    def feed(self, state):
        last, self._last = self._last, state
        self.zone = state.zone
        if state.hud and state.interaction == IDLE:
            if state.has_target or self._view is None:
                self._view = state
            leg = self.legs[-1]
            if not leg or math.dist(leg[-1], state.pos) >= SAMPLE_DISTANCE:
                leg.append(state.pos)
        if last is None:
            return
        if state.station and state.station != last.station:
            self._add("station", state.station)
        for craft in range(1, 8):
            before, after = last.writs[craft], state.writs[craft]
            if before == WRIT_NONE and after != WRIT_NONE:
                self._add("board", craft)
            elif before == WRIT_READY and after == WRIT_NONE:
                self._add("deliver", craft)

    def _add(self, kind, craft):
        view = self._view
        for stop in self.stops:
            same_board = kind == "board" == stop["kind"] and math.dist(stop["pos"], view.pos) < 1.0
            if same_board or (stop["kind"] == kind and craft in stop["crafts"]):
                if craft not in stop["crafts"]:
                    stop["crafts"].append(craft)
                return
        self.legs[-1].append(view.pos)
        self.legs.append([view.pos])
        self.stops.append({
            "kind": kind, "crafts": [craft], "pos": list(view.pos),
            "heading": round(-view.bearing % (2 * math.pi), 3),
            "match": [view.target] if view.target else []})

    def save(self, file, name):
        path = []
        for leg in self.legs:
            for point in simplify(leg):
                if not path or math.dist(path[-1], point) > 0.05:
                    path.append(point)
        rounded = [[round(v, 2) for v in point] for point in path]
        stops = [{**s, "pos": [round(v, 2) for v in s["pos"]]} for s in self.stops]
        with open(file, "w", encoding="utf-8", newline="\n") as handle:
            json.dump({"name": name, "zone": self.zone, "space": "world",
                       "path": rounded, "stops": stops}, handle, indent=1)
