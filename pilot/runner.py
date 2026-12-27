"""Does the daily writs. Every step is judged by the game's own state, never by a timer."""
import math
from pathlib import Path

from pilot.errors import NavigationError, StepFailed
from pilot.navigator import Navigator
from pilot.protocol import CRAFTS, IDLE, TALKING, WRIT_CRAFT, WRIT_NONE, WRIT_READY
from pilot.route import Route

ATTEMPTS = 3
ROUNDS = 2      # a second pass picks up what failed in the first
# (yaw, pitch) in degrees around the recorded direction, nearest first.
SWEEP = ((0, 0), (-8, 0), (8, 0), (0, -8), (0, 8), (-16, 0), (16, 0), (-10, -8), (10, -8),
         (-10, 8), (10, 8), (-26, 0), (26, 0), (-38, 0), (38, 0))
# Around the direction in which the target was just seen.
QUICK_SWEEP = ((0, 0), (-6, 0), (6, 0), (-12, 0), (12, 0), (0, -6), (0, 6), (-20, 0), (20, 0))

# Last resort for a stop whose name is known: once around.
LOOK_AROUND = tuple((yaw, 0) for yaw in range(50, 311, 20))


class Runner:
    def __init__(self, game, route_file, log=lambda text: None, notify=lambda text, level="info": None,
                 evidence_dir=None):
        self.game, self.route_file = game, route_file
        self.log, self.notify = log, notify
        self.evidence_dir = evidence_dir
        self.nav = Navigator(game, log)
        self.route = None
        self.problems = {}          # craft -> reason
        self.finished = set()       # stops with nothing more to gain in this run
        self.last_target = ""
        self.wrong_targets = {}     # stop -> names that turned out to be something else

    # -- the whole job ------------------------------------------------------
    def run(self):
        started = self.game.now()
        self.ensure_hud()
        state = self.game.state()
        if not state.helper_ready:
            raise StepFailed("In Lazy Writ Crafter turn on automatic crafting, automatic quest "
                             "accepting and 'exit when done'")
        self.route = Route.load(self.route_file, state)
        home = state.pos
        self.game.doing = "measure mouse and lag"
        self.nav.calibrate()

        first_delivery = next((s.pos for s in self.route.stops if s.kind == "deliver"), None)
        for _ in range(ROUNDS):
            self.visit("board", WRIT_NONE, self.accept_writs)
            self.visit("station", WRIT_CRAFT, self.craft, first_delivery)
            self.visit("deliver", WRIT_READY, self.deliver)
            if not self.problems:
                break

        left = {c: "not finished" for c in CRAFTS if self.game.state().writs[c] != WRIT_NONE}
        left.update(self.problems)
        self.log(f"finished in {self.game.now() - started:.0f} s; left over: "
                 f"{ {CRAFTS[c]: why for c, why in left.items()} or 'nothing'}")
        self.go_back(home)
        return left

    def go_back(self, home):
        """Walk to where the run began, ready for the next day. The writs count without it too."""
        def path(here):
            # The way from there to here is known to be free, the start may lie off the route.
            return [*reversed(self.route.path(home, here)[0]), home]

        begun = self.game.now()
        self.notify("Back to the start")
        for attempt in range(1, ATTEMPTS + 1):
            try:
                self.ensure_hud()
                self.game.doing = "walk back to the start"
                self.nav.tilt_back()
                self.nav.follow(path(self.game.state().pos), replan=path)
                self.log(f"back at the start in {self.game.now() - begun:.1f} s")
                return
            except (NavigationError, StepFailed) as problem:
                self.log(f"way back: attempt {attempt} failed: {problem}")
        self.notify("Writs are done, but the way back failed", "warning")

    def needed(self, stop, wanted):
        writs = self.game.state().writs
        return any(writs[craft] == wanted for craft in stop.crafts)

    def visit(self, kind, wanted, act, finish=None):
        """Do `act` at every stop of this kind that has a craft in the `wanted` state."""
        stops = [s for s in self.route.stops if s.kind == kind and s not in self.finished
                 and self.needed(s, wanted)]
        for stop in self.route.best_order(self.game.state().pos, stops, finish):
            if not self.needed(stop, wanted):
                continue
            label = f"{stop.kind}: {', '.join(CRAFTS[c] for c in stop.crafts)}"
            for attempt in range(1, ATTEMPTS + 1):
                self.notify(label + (f" (try {attempt})" if attempt > 1 else ""))
                begun = self.game.now()
                try:
                    self.ensure_hud()
                    if attempt > 1:
                        self.nav.level()
                    act(stop)
                    self.log(f"{label}: ok in {self.game.now() - begun:.1f} s")
                    for craft in stop.crafts:
                        self.problems.pop(craft, None)
                    break
                except (NavigationError, StepFailed) as problem:
                    self.log(f"{label}: attempt {attempt} failed: {problem}")
                    self.keep_evidence(f"{stop.kind}_{stop.crafts[0]}_{attempt}")
                    for craft in stop.crafts:
                        self.problems[craft] = str(problem)
                    if problem.final:
                        self.finished.add(stop)
                        break
            else:
                self.notify(f"Skipped {label}", "warning")

    # -- steps --------------------------------------------------------------
    def accept_writs(self, stop):
        """The writ addon accepts every quest on the board from one interaction."""
        self.reach(stop)
        before = self.game.state().writs
        self.interact(stop, lambda s: s.interaction == TALKING or s.writs != before)
        self.game.doing = "take the writs from the board"
        self.settle(lambda s: all(s.writs[c] != WRIT_NONE for c in stop.crafts), idle=2.0)
        # Nothing on offer is fine: done today already, or the craft is not certified.
        self.finished.add(stop)
        self.ensure_hud()

    def craft(self, stop):
        craft = stop.crafts[0]
        self.reach(stop)
        self.interact(stop, lambda s: s.station == craft or s.writs[craft] == WRIT_READY)
        self.game.doing = f"craft: {CRAFTS[craft]}"
        done = self.settle(lambda s: s.writs[craft] == WRIT_READY, idle=6.0, limit=60.0)
        self.ensure_hud()
        if not done and self.game.state().writs[craft] != WRIT_READY:
            full = self.game.state().free_slots == 0
            raise StepFailed("bag is full" if full else "not crafted; material or recipe missing?", final=True)

    def deliver(self, stop):
        craft = stop.crafts[0]
        self.reach(stop)
        self.interact(stop, lambda s: s.interaction == TALKING or s.writs[craft] == WRIT_NONE)
        self.game.doing = f"hand in: {CRAFTS[craft]}"
        done = self.settle(lambda s: s.writs[craft] == WRIT_NONE, idle=3.0)
        self.ensure_hud()
        if not done:
            self.wrong_targets.setdefault(stop, set()).add(self.last_target)
            raise StepFailed(f"the writ was not handed in at '{self.last_target}'")

    # -- building blocks ----------------------------------------------------
    def reach(self, stop):
        """Walk to the stop and put it under the reticle."""
        seen = None

        def path(here):
            return self.route.path(here, stop.pos)[0]

        def look_out(state):
            # No reason to stop: the camera is still turning and would swing past it.
            nonlocal seen
            if not seen and stop.accepts(state):
                seen = state

        self.game.doing = f"walk to {self.label(stop)}"
        self.nav.tilt_back()
        self.nav.follow(path(self.game.state().pos), until=look_out, replan=path, face=stop.bearing)
        if seen:
            if self.sweep(stop.bearing, QUICK_SWEEP, stop.accepts):
                return
            self.nav.follow([seen.pos])
            if self.sweep(seen.bearing, QUICK_SWEEP, stop.accepts):
                return
        if self.aim_at(stop):
            return
        if seen:
            # The recorded spot is no good, but on the way there it was in sight.
            self.nav.follow([seen.pos])
            if self.sweep(seen.bearing, SWEEP, stop.accepts):
                return
        if stop.match and self.sweep(stop.bearing, LOOK_AROUND, stop.accepts, passing=stop.accepts):
            return
        raise StepFailed("nothing to interact with here")

    def sweep(self, bearing, offsets, found, passing=None, inspect=lambda state, yaw, pitch: None):
        """Point the camera at each offset until `found` holds for a camera at rest."""
        tilted = 0
        try:
            for yaw, pitch in offsets:
                if pitch != tilted:
                    self.nav.tilt(math.radians(pitch - tilted))
                    tilted = pitch
                self.nav.turn_to(bearing + math.radians(yaw), until=passing)
                self.game.sleep(self.nav.lag + 0.04)
                state = self.game.state()
                if found(state):
                    tilted = 0      # keep looking at it
                    return True
                inspect(state, yaw, pitch)
            return False
        finally:
            if tilted:
                self.nav.tilt(math.radians(-tilted))

    def aim_at(self, stop):
        """Search around the recorded direction, then once more from slightly closer."""
        self.game.doing = f"look for {self.label(stop)}"
        wrong = self.wrong_targets.get(stop, ())
        others = []

        def usable(state):
            return (state.has_target and not state.target_criminal and not state.target_blocked
                    and state.target not in wrong)

        def inspect(state, yaw, pitch):
            if usable(state):
                others.append((stop.bearing + math.radians(yaw), pitch, state.target))

        # A stop recorded without a name takes what the recorded direction points at. Neighbours
        # passed while turning do not count; the writ state shows later whether it was right.
        found = stop.accepts if stop.match else usable
        passing = stop.accepts if stop.match else None
        for push in (0.0, 0.6):
            if push:
                self.nav.turn_to(stop.bearing)
                self.nav.push("w", push)
            if self.sweep(stop.bearing, SWEEP, found, passing, inspect):
                return True
        if not others or stop.kind == "station":
            self.wrong_targets.pop(stop, None)
            return False
        bearing, pitch, name = others[0]
        self.log(f"no known name matched, trying '{name}'")
        return self.sweep(bearing, ((0, pitch),), usable)

    @staticmethod
    def label(stop):
        return stop.match[0] if stop.match else f"{stop.kind} for {CRAFTS[stop.crafts[0]]}"

    def interact(self, stop, opened):
        for _ in range(3):
            state = self.game.state()
            if opened(state):
                return
            if state.hud and state.has_target and not state.target_criminal:
                self.last_target = state.target
                self.log(f"interact with '{state.target}'")
                self.game.doing = f"use {state.target}"
                self.game.tap("e")
            elif state.hud and not self.sweep(state.bearing, QUICK_SWEEP, lambda s: s.has_target and (
                    stop.accepts(s) or s.target == self.last_target or not stop.match)):
                break
            if self.wait(opened, 1.5):
                return
        raise StepFailed("pressing interact had no effect")

    def wait(self, condition, timeout):
        deadline = self.game.now() + timeout
        while True:
            state = self.game.state()
            if condition(state):
                return True
            if self.game.now() > deadline:
                return False

    def settle(self, condition, idle, limit=30.0):
        """Wait for `condition` for as long as the game keeps making progress."""
        started = progress = self.game.now()
        last = None
        while True:
            state = self.game.state()
            if condition(state):
                return True
            sign = (state.writs, state.free_slots, state.interaction, state.crafting)
            if sign != last or state.crafting:
                last, progress = sign, self.game.now()
            if state.hud and state.interaction == IDLE and self.game.now() - progress > 1.0:
                return False
            if self.game.now() - progress > idle or self.game.now() - started > limit:
                return False

    def ensure_hud(self):
        """Back to the plain game view. ESC only while something is really open."""
        def clear(state):
            return state.hud and state.interaction == IDLE

        if self.wait(clear, 1.0):
            return
        for attempt in range(5):
            if self.game.state().crafting:
                self.wait(lambda s: not s.crafting, 10.0)
            if self.wait(clear, 0.1):
                return
            # In cursor mode nothing is open, ESC would bring up the game menu.
            cursor_only = self.game.state().hud_cursor and attempt == 0
            self.game.doing = "close the open window"
            self.game.tap("cursor" if cursor_only else "esc")
            if self.wait(clear, 1.2):
                return
        raise StepFailed("could not get back to the game view")

    def keep_evidence(self, name):
        if self.evidence_dir:
            self.game.screenshot(Path(self.evidence_dir) / f"{name}.png")
