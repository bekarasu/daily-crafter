"""A tiny ESO stand-in with a virtual clock: movement, reticle, writs and mishaps."""
import math
import random
from collections import deque

from pilot.errors import BridgeLost
from pilot.navigator import bearing_to, wrap
from pilot.protocol import (CRAFTING, IDLE, LOOTING, OTHER, TALKING, WRIT_CRAFT, WRIT_NONE,
                            WRIT_READY, GameState)

TICK = 1 / 60
MAP_METRES = 573.0      # width of the Alinor city map
ORIGIN = (1460.0, 3400.0)

PITCH_DOWN, PITCH_UP = math.radians(70), math.radians(50)   # limits of the camera


class Thing:
    def __init__(self, kind, crafts, name, pos, pitch):
        self.kind, self.crafts, self.name, self.pos, self.pitch = kind, crafts, name, pos, pitch


class SimGame:
    def __init__(self, seed=0, pos=(0, 0), things=(), gain=-0.0022, delay=2, run_speed=10.6,
                 drop_input=0.0, offered=range(1, 8), missing_material=(), auto_exit=True, obstacles=()):
        self.random = random.Random(seed)
        self.time, self.x, self.z = 0.0, *pos
        self.start = tuple(pos)
        self.character, self.certified, self.zone, self.logging_out = 1, True, 1011, False
        self.bearing = self.random.uniform(0, 2 * math.pi)
        self.pitch = self.random.uniform(-PITCH_UP, PITCH_DOWN)     # wherever the player left it
        self.things, self.gain, self.delay, self.run_speed = list(things), gain, delay, run_speed
        self.drop_input, self.auto_exit = drop_input, auto_exit
        self.offered, self.missing = set(offered), set(missing_material)
        self.obstacles = list(obstacles)    # (x, z, radius)
        self.writs = [WRIT_NONE] * 8
        self.held, self.open, self.opened_at = set(), None, 0.0
        self.events = deque()               # (time, function)
        self.history = deque(maxlen=delay + 1)
        self.walked, self.menus_opened, self.pressed_e, self.crafting = 0.0, 0, 0, False
        self.watch = lambda state: None
        self.paused, self.frame, self.doing = False, None, ""
        self.keys = lambda now: " + ".join(sorted(self.held))
        self.on_tick = lambda game: None
        self._tick()

    # -- Game interface -----------------------------------------------------
    def now(self):
        return self.time

    def sleep(self, seconds):
        for _ in range(max(1, round(seconds / TICK))):
            self._tick()

    def state(self):
        self._tick()
        state = self.frame = self.history[0]
        self.watch(state)
        return state

    def hold(self, key):
        self.held.add(key)

    def release(self, key):
        self.held.discard(key)

    def release_all(self):
        self.held.clear()

    def look(self, dx, dy=0):
        if self.open is None:
            self.bearing = (self.bearing + dx * self.gain) % (2 * math.pi)
            self.pitch = max(-PITCH_UP, min(PITCH_DOWN, self.pitch + dy * abs(self.gain)))

    def tap(self, key):
        if key == "esc":
            if self.open in (None, "cursor"):
                self.menus_opened += 1
                self._show("menu")
            else:
                self._close()
        elif key == "cursor":
            if self.open in (None, "cursor"):
                self.open = "cursor" if self.open is None else None
        elif key == "e":
            self.pressed_e += 1
            if self.open is None and self.random.random() >= self.drop_input:
                target = self._target()
                if target:
                    self._later(0.2, lambda: self._interact(target))
        self.sleep(0.04)

    def screenshot(self, path):
        pass

    # -- world --------------------------------------------------------------
    def _later(self, seconds, action):
        self.events.append((self.time + seconds, action))

    def _show(self, what):
        self.open, self.opened_at = what, self.time

    def _close(self):
        self.open, self.crafting = None, False

    def _tick(self):
        self.time += TICK
        self.on_tick(self)
        for event in [e for e in self.events if e[0] <= self.time]:
            self.events.remove(event)
            event[1]()
        if self.open is None:
            self._move()
        target = self._target() if self.open is None else None
        kind = self.open.kind if isinstance(self.open, Thing) else self.open
        self.history.append(GameState(
            t=self.time, x=self.x, z=self.z, bearing=self.bearing, zone=self.zone, map_id=1,
            character=self.character, certified=self.certified, logging_out=self.logging_out,
            station=self.open.crafts[0] if kind == "station" else 0,
            interaction={None: IDLE, "station": CRAFTING, "board": TALKING, "deliver": TALKING,
                         "loot": LOOTING}.get(kind, OTHER if kind not in ("menu", "cursor") else IDLE),
            writs=tuple(self.writs), free_slots=50, hud=self.open is None,
            hud_cursor=self.open == "cursor", crafting=self.crafting,
            map_x=(self.x - ORIGIN[0]) / MAP_METRES, map_z=(self.z - ORIGIN[1]) / MAP_METRES,
            map_sx=1 / MAP_METRES, map_sz=1 / MAP_METRES,
            has_target=target is not None, target=target.name if target else ""))

    def _move(self):
        forward = ("w" in self.held) - ("s" in self.held)
        side = ("d" in self.held) - ("a" in self.held)
        if not forward and not side:
            return
        # As measured live: sideways as fast as forwards, backwards half as fast.
        speed = self.run_speed * (0.5 if forward < 0 else 1.15 if "shift" in self.held and forward else 1.0)
        heading = self.bearing + math.atan2(side, forward)
        x = self.x + math.sin(heading) * speed * TICK
        z = self.z - math.cos(heading) * speed * TICK
        for ox, oz, radius in self.obstacles:
            if math.dist((x, z), (ox, oz)) < radius:
                return
        self.walked += math.dist((x, z), (self.x, self.z))
        self.x, self.z = x, z

    def _target(self):
        def angle(thing):
            return abs(wrap(bearing_to((self.x, self.z), thing.pos) - self.bearing))
        near = [t for t in self.things if math.dist(t.pos, (self.x, self.z)) < 2.8
                and angle(t) < math.radians(10) and abs(self.pitch - t.pitch) < math.radians(9)]
        return min(near, key=angle, default=None)

    # -- what the writ addon and the server do ------------------------------
    def _interact(self, thing):
        if self.open is not None:
            return
        self._show(thing)
        visit = self.opened_at

        def still_here():
            return self.open is thing and self.opened_at == visit

        if thing.kind == "board":
            for n, craft in enumerate(c for c in thing.crafts if c in self.offered and not self.writs[c]):
                self._later(0.5 * (n + 1), lambda c=craft: still_here() and self._set(c, WRIT_CRAFT))
                self._later(0.5 * (n + 1) + 0.2, lambda: still_here() and self._board_empty(thing) and self._close())
        elif thing.kind == "station":
            craft = thing.crafts[0]
            if self.writs[craft] == WRIT_CRAFT and craft not in self.missing:
                self._later(0.4, lambda: still_here() and setattr(self, "crafting", True))
                self._later(3.4, lambda: still_here() and self._crafted(craft))
        elif self.writs[thing.crafts[0]] == WRIT_READY:
            self._later(0.6, lambda: still_here() and self._delivered(thing.crafts[0]))

    def _board_empty(self, thing):
        return all(self.writs[c] or c not in self.offered for c in thing.crafts)

    def _set(self, craft, value):
        self.writs[craft] = value

    def _crafted(self, craft):
        self.crafting = False
        self._set(craft, WRIT_READY)
        if self.auto_exit:
            self._later(0.2, self._close)

    def _delivered(self, craft):
        self._set(craft, WRIT_NONE)
        self.offered.discard(craft)
        self._show("loot")
        self._later(0.3, self._close)


class Person:
    def __init__(self, name, pos, offered=range(1, 8), certified=True, zone=1011, location="Summerset",
                 level=50, countdown=0):
        self.name, self.pos, self.offered, self.certified = name, tuple(pos), set(offered), certified
        self.countdown = countdown      # s until a logout goes through
        self.zone, self.location, self.level, self.writs = zone, location, level, [WRIT_NONE] * 8


class SimAccount(SimGame):
    """Several characters behind the character list. Times as measured in the live game."""

    def __init__(self, people, saved_file, current=0, shown=None, reset_at=0, **options):
        super().__init__(pos=people[current].pos, **options)
        self.people, self.saved_file, self.reset_at = people, saved_file, reset_at
        self.shown = shown or list(range(len(people)))      # order on the screen
        self.current, self.selected = current, 0
        self.where, self.typed, self.loads = "world", None, []
        self.in_front = lambda: True
        self.asked, self.tells_countdown = 0, True
        self.seen, self.logins, self.stray_keys = {}, [], 0
        self._arrive(current)

    def _id(self, n):
        return f"8798292{n + 1:09d}"

    def _arrive(self, n):
        person = self.people[n]
        self.current, self.where, self.open, self.typed = n, "world", None, None
        self.x, self.z = person.pos
        self.start, self.zone = person.pos, person.zone
        self.offered, self.writs = person.offered, person.writs
        self.character, self.certified = n + 1, person.certified
        self.seen[n] = person
        self.history.clear()
        self._tick()

    def _leave(self):
        self.people[self.current].pos = (self.x, self.z)
        self.where, self.logging_out = "loading", False
        self._later(3.7, lambda: self.loads.append("show"))
        self._later(7.6, self._list)

    def _list(self):
        rows = "".join(f"""        [{n + 1}] = 
        {{
            ["id"] = "{self._id(n)}",
            ["name"] = "{person.name}",
            ["level"] = {person.level},
            ["location"] = "{person.location}",
        }},
""" for n, person in enumerate(self.people))
        seen = "".join(f"""        ["{self._id(n)}"] = 
        {{
            ["certified"] = {6 * person.certified},
            ["zone"] = {person.zone},
            ["x"] = {person.pos[0] * 100:.0f},
            ["z"] = {person.pos[1] * 100:.0f},
        }},
""" for n, person in self.seen.items())
        self.saved_file.write_bytes(f"""CrafterBridgeRoster =
{{
    ["world"] = "EU Megaserver",
    ["resetAt"] = {self.reset_at},
    ["characters"] = 
    {{
{rows}    }},
    ["seen"] = 
    {{
{seen}    }},
}}
""".replace("\n", "\r\n").encode("utf-8"))
        self.loads.append("hide")
        self.where, self.selected = "list", self.shown.index(self.current)

    def _play(self):
        n = self.shown[self.selected]
        self.where = "loading"
        self.logins.append(self.people[n].name)
        self._later(0.6, lambda: self.loads.append("show"))
        self._later(15.0, lambda: self._arrive(n))
        self._later(22.0, lambda: self.loads.append("hide"))

    def state(self):
        if self.where != "world":
            raise BridgeLost("read outside the world")
        return super().state()

    def peek(self):
        self._tick()
        return self.history[0] if self.where == "world" and self.in_front() else None

    def go_to_list(self, selected):
        """As if the player had logged out and then clicked somebody."""
        self._list()
        self.loads.clear()
        self.selected = selected

    def on_character_list(self):
        return self.where == "list"

    def wait_front(self):
        while not self.in_front():
            self.sleep(0.25)

    def loading(self):
        events, self.loads = self.loads, []
        return events

    def type_text(self, text):
        if self.where != "world" or self.typed is None:
            self.stray_keys += 1
        else:
            self.typed += text

    def tap(self, key):
        if self.where == "world" and key != "enter":
            super().tap(key)
            return
        if self.where == "world":
            typed, self.typed = self.typed, "" if self.typed is None else None
            if typed == "/logout":
                self.asked += 1
                countdown = self.people[self.current].countdown
                self.logging_out = countdown > 0 and self.tells_countdown
                self._later(countdown, lambda asked=self.asked: asked == self.asked and self._leave())
        elif self.where == "list" and key == "enter":
            self._play()
        elif self.where == "list" and key in ("up", "down"):
            self.selected = max(0, min(len(self.shown) - 1, self.selected + (1 if key == "down" else -1)))
        else:
            self.stray_keys += 1
        self.sleep(0.04)
