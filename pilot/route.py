"""Route files: a walkable polyline plus the stops along it."""
import heapq
import json
import math
from dataclasses import dataclass
from itertools import permutations

from pilot.errors import NavigationError
from pilot.navigator import project

JOIN_RADIUS = 1.5       # m, route points this close are treated as connected
MAX_OFF_ROUTE = 40.0    # m
ENTRY_SLACK = 0.5       # m


@dataclass(frozen=True)
class Stop:
    kind: str           # "board", "station" or "deliver"
    crafts: tuple
    pos: tuple
    bearing: float
    match: tuple = ()   # any of these texts in the reticle target name

    def accepts(self, state):
        if not state.has_target or state.target_criminal or state.target_blocked:
            return False
        return any(text.lower() in state.target.lower() for text in self.match)


def crossing(a, b, c, d):
    """Where segments ab and cd cross, or None."""
    r, s = (b[0] - a[0], b[1] - a[1]), (d[0] - c[0], d[1] - c[1])
    turn = r[0] * s[1] - r[1] * s[0]
    if abs(turn) < 1e-9:
        return None
    gap = (c[0] - a[0], c[1] - a[1])
    on_ab = (gap[0] * s[1] - gap[1] * s[0]) / turn
    on_cd = (gap[0] * r[1] - gap[1] * r[0]) / turn
    if 0 <= on_ab <= 1 and 0 <= on_cd <= 1:
        return (a[0] + on_ab * r[0], a[1] + on_ab * r[1])
    return None


def connect(path):
    """Turn a walked line into a graph that is joined wherever the line meets itself."""
    nodes = [tuple(p) for p in path]
    legs = range(len(path) - 1)
    on_leg = {leg: {leg, leg + 1} for leg in legs}
    joins = set()

    def add(point):
        nodes.append(point)
        return len(nodes) - 1

    for one in legs:
        for other in range(one + 2, len(path) - 1):
            point = crossing(path[one], path[one + 1], path[other], path[other + 1])
            if point:
                node = add(point)
                on_leg[one].add(node)
                on_leg[other].add(node)
    for i in range(len(path)):
        for leg in legs:
            if i in (leg - 1, leg, leg + 1, leg + 2):
                continue
            point, _ = project(path[i], path[leg], path[leg + 1])
            if math.dist(point, path[i]) < JOIN_RADIUS:
                node = add(point)
                on_leg[leg].add(node)
                joins.add((i, node))

    edges = list(joins)
    for leg, members in on_leg.items():
        ordered = sorted(members, key=lambda n: (math.dist(path[leg], nodes[n]), n != leg))
        edges += zip(ordered, ordered[1:])
    return nodes, edges


class Route:
    def __init__(self, name, path, stops):
        self.name, self.stops = name, stops
        self.nodes, self.edges = connect(path)
        self._links = {i: [] for i in range(len(self.nodes))}
        for i, j in self.edges:
            length = math.dist(self.nodes[i], self.nodes[j])
            self._links[i].append((j, length))
            self._links[j].append((i, length))
        self._trees = {}

    @classmethod
    def load(cls, file, state=None):
        """Read a route and express it in world metres, using `state` as reference if it needs one."""
        with open(file, encoding="utf-8") as handle:
            data = json.load(handle)
        if state and data.get("zone") not in (None, state.zone):
            raise NavigationError(f"route {data['name']} is in zone {data['zone']}, you are in {state.zone}")
        if data["space"] == "world":
            place = tuple
        elif data["space"] == "map" and state is None:
            raise NavigationError("this route needs the position of a character")
        elif data["space"] == "map":
            if data.get("map_id") not in (None, state.map_id):
                raise NavigationError(f"route {data['name']} needs map {data['map_id']}, got {state.map_id}")
            if not state.map_sx or not state.map_sz:
                raise NavigationError("the addon has no map scale yet; close the world map")

            def place(point):
                return (state.x + (point[0] / 100 - state.map_x) / state.map_sx,
                        state.z + (point[1] / 100 - state.map_z) / state.map_sz)
        else:
            raise ValueError(f"unknown coordinate space {data['space']}")
        stops = [Stop(s["kind"], tuple(s["crafts"]), place(s["pos"]),
                      -s["heading"] % (2 * math.pi), tuple(s.get("match", ()))) for s in data["stops"]]
        route = cls(data["name"], [place(p) for p in data["path"]], stops)
        route.zone = data.get("zone") or (state and state.zone)
        return route

    def distance(self, here):
        """From `here` to the nearest part of the route."""
        return min(math.dist(here, project(here, *(self.nodes[n] for n in edge))[0]) for edge in self.edges)

    def _tree(self, goal):
        """Distance and next node towards `goal` for every node."""
        if goal not in self._trees:
            distance, after, queue = {goal: 0.0}, {goal: None}, [(0.0, goal)]
            while queue:
                so_far, node = heapq.heappop(queue)
                if so_far > distance[node]:
                    continue
                for other, length in self._links[node]:
                    if so_far + length < distance.get(other, math.inf):
                        distance[other], after[other] = so_far + length, node
                        heapq.heappush(queue, (so_far + length, other))
            self._trees[goal] = distance, after
        return self._trees[goal]

    def path(self, here, goal):
        """Points to walk from anywhere near the route to `goal`, and their length."""
        end = min(range(len(self.nodes)), key=lambda i: math.dist(self.nodes[i], goal))
        distance, after = self._tree(end)
        entries = [(edge, project(here, *(self.nodes[n] for n in edge))[0]) for edge in self.edges]
        off = min(math.dist(here, entry) for _, entry in entries)
        if off > MAX_OFF_ROUTE:
            raise NavigationError(f"{off:.0f} m away from the route; walk closer to it first")
        # Off the route there may be walls, so only its nearest part is a way in.
        _, entry, node = min(
            (math.dist(entry, self.nodes[node]) + distance[node], entry, node)
            for edge, entry in entries if math.dist(here, entry) <= off + ENTRY_SLACK for node in edge)
        off = math.dist(here, entry)
        points = [entry] if off > 0.5 else []
        while node is not None:
            points.append(self.nodes[node])
            node = after[node]
        if math.dist(points[-1], goal) > 0.05:
            points.append(goal)
        length = sum(math.dist(a, b) for a, b in zip([here, *points], points))
        return points, length

    def best_order(self, here, stops, finish=None):
        """Shortest visiting order (at most 7 stops, so trying all is instant)."""
        if len(stops) < 2:
            return list(stops)
        leg = {}
        for stop in stops:
            leg[None, stop] = self.path(here, stop.pos)[1]
            leg[stop, None] = self.path(stop.pos, finish)[1] if finish else 0.0
            for other in stops:
                if other is not stop:
                    leg[stop, other] = self.path(stop.pos, other.pos)[1]
        return list(min(permutations(stops), key=lambda order: sum(
            leg[a, b] for a, b in zip((None, *order), (*order, None)))))
