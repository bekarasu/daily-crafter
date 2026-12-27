"""Walks to every stop of a route and aims, without interacting: py -m tests.dry [route] [kinds...].

Crates only react while their writ is waiting to be handed in. F8 stops it."""
import sys
import threading
import time
from pathlib import Path

from pynput import keyboard

from pilot.protocol import CRAFTS
from pilot.route import Route
from pilot.runner import Runner
from tests.live import TracedGame, bring_forward


def main(name="alinor", *kinds, limit=100):
    file = Path(__file__).resolve().parent.parent / "routes" / f"{name}.json"
    stop_event = threading.Event()
    timer = threading.Timer(limit, stop_event.set)
    timer.daemon = True
    timer.start()
    keyboard.Listener(on_press=lambda key: stop_event.set() if key == keyboard.Key.f8 else None, daemon=True).start()
    bring_forward()
    folder = file.parent.parent / "logs" / time.strftime("%Y%m%d%H%M%S_dry")
    folder.mkdir(parents=True)
    live = TracedGame(folder, stop_event)
    began = time.perf_counter()

    def log(text):
        print(f"{time.perf_counter() - began:7.2f}  {text}", flush=True)

    runner = Runner(live, file, log)
    runner.route = Route.load(file, live.state())
    missed = 0
    try:
        runner.nav.calibrate()
        for kind in kinds or ("board", "station", "deliver"):
            stops = [s for s in runner.route.stops if s.kind == kind]
            finish = next(s.pos for s in runner.route.stops if s.kind == "deliver")
            for stop in runner.route.best_order(live.state().pos, stops, finish if kind == "station" else None):
                label, started = f"{kind} {CRAFTS[stop.crafts[0]]}", live.now()
                try:
                    runner.reach(stop)
                    log(f"{label}: {live.state().target!r} in {live.now() - started:.1f} s")
                except Exception as problem:
                    missed += 1
                    log(f"{label}: MISSED {type(problem).__name__}: {problem}")
                    if stop_event.is_set():
                        return
        log(f"done, {missed} missed")
    finally:
        live.release_all()


if __name__ == "__main__":
    main(*sys.argv[1:])
