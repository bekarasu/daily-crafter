"""Sharpen a route with what worked in live runs: py -m tests.learn routes/alinor.json logs/<run> [...]

For every stop that was used successfully it takes over position, camera direction and target
name from the trace, and stores the route in world coordinates.
"""
import json
import math
import re
import sys
from pathlib import Path

from pilot.protocol import GameState
from pilot.recorder import Recorder

# Fixed for the Alinor city map, read from the addon: map position of one world point and the scale.
MAP_AT, WORLD_AT, MAP_PER_METRE = (0.31879606, 0.78195499), (1515.24, 3464.75), 0.00174506
LINE = re.compile(r"(\S+) (\S+) (\S+) (\S+) hud=(\d) int=(\d) st=(\d) cr=(\d) w=\((.*?)\) \[.*?\] (.*)")


def states(folder):
    for line in (Path(folder) / "trace.txt").read_text(encoding="utf-8").splitlines():
        t, x, z, bearing, hud, talk, station, crafting, writs, target = LINE.match(line).groups()
        name = target[1:-1]
        yield GameState(t=float(t), x=float(x), z=float(z), bearing=float(bearing), zone=1011,
                        hud=hud == "1", interaction=int(talk), station=int(station), crafting=crafting == "1",
                        writs=(0, *map(int, writs.split(", "))), target=name, has_target=bool(name))


def world(point):
    return [round(w + (p / 100 - m) / MAP_PER_METRE, 2) for p, m, w in zip(point, MAP_AT, WORLD_AT)]


def main(route_file, *folders):
    data = json.loads(Path(route_file).read_text(encoding="utf-8"))
    if data["space"] == "map":
        data["path"] = [world(p) for p in data["path"]]
        for stop in data["stops"]:
            stop["pos"] = world(stop["pos"])
        data.update(space="world", zone=1011)
    learned = {}
    for folder in folders:
        recorder = Recorder()
        for state in states(folder):
            recorder.feed(state)
        for stop in recorder.stops:
            for craft in stop["crafts"]:
                learned[stop["kind"], craft] = stop
    for stop in data["stops"]:
        seen = learned.get((stop["kind"], stop["crafts"][0]))
        if not seen or not seen["match"]:
            print("kept", stop["kind"], stop["crafts"])
            continue
        moved = math.dist(seen["pos"], stop["pos"])
        turned = math.degrees((seen["heading"] - stop["heading"] + math.pi) % (2 * math.pi) - math.pi)
        print(f"{stop['kind']:8} {stop['crafts']} moved {moved:.1f} m, turned {turned:.0f} deg, {seen['match'][0]!r}")
        stop.update(pos=[round(v, 2) for v in seen["pos"]], heading=round(seen["heading"], 3), match=seen["match"])
    rows = lambda items: ",\n    ".join(json.dumps(item) for item in items)
    Path(route_file).write_text(
        f'{{\n  "name": {json.dumps(data["name"])},\n  "zone": {data["zone"]},\n  "space": "world",\n'
        f'  "path": [\n    {rows(data["path"])}\n  ],\n  "stops": [\n    {rows(data["stops"])}\n  ]\n}}\n',
        encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
