"""Closed-loop camera and movement control on top of a Game object."""
import math
from collections import deque

from pilot.errors import InputBlocked, NavigationError

LOOK_AHEAD = 1.5        # m, how far along the path the camera aims
SWITCH_RADIUS = 0.6     # m, a passed waypoint counts as reached
# A buffed character runs at 10 to 13 m/s, so walking while still turning throws it off the path.
STOP_ERROR = math.radians(30)
GO_ERROR = math.radians(10)
MAX_OFF_PATH = 1.5      # m, further away the path is planned again
MAX_TURN = math.radians(45)     # per tick
TURN_SHARE = 0.35       # of the error per tick; stays stable when the lag estimate is off by 2 frames
# Camera pitch above its lower limit. Measured live: every stop is seen from 20 degrees upwards.
LEVEL_PITCH = math.radians(70)
SPRINT_DISTANCE = 5.0   # m of straight path ahead
SPRINT_MIN_STAMINA = 0.2
STUCK_WINDOW = 0.7      # s
STUCK_DISTANCE = 0.25   # m
MAX_RECOVERIES = 6


def wrap(angle):
    return (angle + math.pi) % (2 * math.pi) - math.pi


def bearing_to(a, b):
    """Clockwise from north; x points east and z south."""
    return math.atan2(b[0] - a[0], a[1] - b[1]) % (2 * math.pi)


def project(point, a, b):
    """Closest point to `point` on segment ab and its position 0..1."""
    dx, dz = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dz * dz
    part = 0.0 if length == 0 else ((point[0] - a[0]) * dx + (point[1] - a[1]) * dz) / length
    part = min(1.0, max(0.0, part))
    return (a[0] + part * dx, a[1] + part * dz), part


class Navigator:
    def __init__(self, game, log=lambda text: None):
        self.game = game
        self.log = log
        self.gain = None    # radians of bearing per mouse count, sign included
        self.lag = 0.05     # s from input to the frame that shows it
        self._tilted = 0    # mouse counts the camera pitch is away from LEVEL_PITCH
        self._sent = deque()

    # -- camera -------------------------------------------------------------
    def calibrate(self):
        """Measure mouse gain, inversion and lag from two small camera moves."""
        for angle in (None, math.radians(50)):
            counts = 60 if angle is None else round(angle / abs(self.gain))
            before = self.game.state()
            sent = self.game.now()
            self.game.look(counts)
            state, first_change = before, None
            while True:
                previous, state = state, self.game.state()
                if first_change is None and abs(wrap(state.bearing - before.bearing)) > 0.0005:
                    first_change = state.t
                elif first_change and abs(wrap(state.bearing - previous.bearing)) < 0.0002:
                    break
                if state.t - sent > 1.5:
                    raise InputBlocked(
                        "The camera does not follow the mouse. Close menus, and if ESO runs as "
                        "administrator start the bot as administrator too")
            self.gain = wrap(state.bearing - before.bearing) / counts
            self.lag = min(0.2, max(0.0, first_change - sent))
        self.log(f"mouse gain {math.degrees(self.gain):.4f} deg/count, lag {self.lag * 1000:.0f} ms")
        self.level()

    def _steer(self, state, wanted):
        """Turn towards `wanted`; returns the error left after input still in flight."""
        while self._sent and self._sent[0][0] <= state.t - self.lag + 0.004:
            self._sent.popleft()
        predicted = state.bearing + sum(angle for _, angle in self._sent)
        error = wrap(wanted - predicted)
        turn = max(-MAX_TURN, min(MAX_TURN, error * TURN_SHARE))
        counts = round(turn / self.gain)
        if counts:
            self.game.look(counts)
            self._sent.append((self.game.now(), counts * self.gain))
        return error

    def turn_to(self, bearing, tolerance=math.radians(1.0), until=None):
        deadline = self.game.now() + 2.0
        while self.game.now() < deadline:
            state = self.game.state()
            if until and until(state):
                return state
            if not state.hud:
                raise NavigationError("a window opened while turning")
            self._steer(state, bearing)
            if abs(wrap(bearing - state.bearing)) < tolerance:
                return state
        raise InputBlocked("The camera stopped following the mouse")

    def tilt(self, angle):
        """Move the camera down by `angle` radians (same gain as yaw)."""
        counts = round(angle / abs(self.gain))
        self.game.look(0, counts)
        self._tilted += counts

    def tilt_back(self):
        """Undo all tilting since the last `level`."""
        if self._tilted:
            self.game.look(0, -self._tilted)
            self._tilted = 0

    def level(self):
        """Bring the camera to a known pitch.

        The game does not tell the pitch, but the camera stops at its lower limit.
        """
        for _ in range(4):
            self.tilt(math.radians(50))
            self.game.sleep(0.02)
        self.game.sleep(self.lag + 0.05)
        self.tilt(-LEVEL_PITCH)
        self.game.sleep(self.lag + 0.05)
        self._tilted = 0

    # -- movement -----------------------------------------------------------
    def follow(self, points, tolerance=0.35, until=None, replan=None):
        """Walk a polyline without stopping at its corners.

        `replan(position)` gives a new polyline after the character was pushed off this one.
        Returns the state in which `until` became true, or None on arrival.
        """
        game = self.game
        state = game.state()
        path, lengths = self._start(state.pos, points)
        deadline = game.now() + 10 + sum(lengths) / 4
        leg, recoveries, trail, walking = 0, 0, deque(), False
        try:
            while True:
                state = game.state()
                if until and until(state):
                    return state
                if not state.hud:
                    raise NavigationError("a window opened while walking")
                if state.dead:
                    raise NavigationError("the character is dead")
                if game.now() > deadline:
                    raise NavigationError("took too long")

                here = state.pos
                speed = self._speed(trail)
                reach = SWITCH_RADIUS + speed * self.lag
                while leg < len(lengths) - 1 and (
                        math.dist(here, path[leg + 1]) < reach
                        or project(here, path[leg], path[leg + 1])[1] >= 1.0):
                    leg += 1
                on_path, _ = project(here, path[leg], path[leg + 1])
                to_corner = math.dist(on_path, path[leg + 1])
                if replan and math.dist(here, on_path) > MAX_OFF_PATH:
                    path, lengths = self._start(here, replan(here))
                    leg = 0
                    continue
                if leg == len(lengths) - 1 and math.dist(here, path[-1]) < tolerance + speed * self.lag:
                    return None

                error = self._steer(state, bearing_to(here, self._aim(path, leg, on_path, to_corner)))
                walking = abs(error) < (STOP_ERROR if walking else GO_ERROR)
                if not walking:
                    game.release("shift")
                    game.release("w")
                    trail.clear()
                    continue
                game.hold("w")
                if to_corner > SPRINT_DISTANCE and state.stamina > SPRINT_MIN_STAMINA:
                    game.hold("shift")
                else:
                    game.release("shift")

                trail.append((state.t, here))
                while trail[-1][0] - trail[0][0] > STUCK_WINDOW:
                    trail.popleft()
                if trail[-1][0] - trail[0][0] > STUCK_WINDOW * 0.9 \
                        and math.dist(trail[0][1], here) < STUCK_DISTANCE:
                    recoveries += 1
                    if recoveries > MAX_RECOVERIES:
                        raise NavigationError(f"stuck at {here[0]:.1f}, {here[1]:.1f}")
                    self.log(f"stuck at {here[0]:.1f}, {here[1]:.1f}; recovery {recoveries}")
                    self._recover(recoveries)
                    trail.clear()
                    walking = False
                    if replan:
                        here = game.state().pos
                        path, lengths = self._start(here, replan(here))
                        leg = 0
        finally:
            game.release("shift")
            game.release("w")

    @staticmethod
    def _start(here, points):
        path = [here, *points]
        return path, [math.dist(a, b) for a, b in zip(path, path[1:])]

    @staticmethod
    def _speed(trail):
        if len(trail) < 6:
            return 0.0
        (t0, a), (t1, b) = trail[-6], trail[-1]
        return math.dist(a, b) / (t1 - t0) if t1 > t0 else 0.0

    @staticmethod
    def _aim(path, leg, on_path, to_corner):
        left, start = LOOK_AHEAD, on_path
        if to_corner >= left or leg == len(path) - 2:
            end, span = path[leg + 1], to_corner
        else:
            left -= to_corner
            start, end = path[leg + 1], path[leg + 2]
            span = math.dist(start, end)
        part = min(1.0, left / span) if span else 1.0
        return (start[0] + part * (end[0] - start[0]), start[1] + part * (end[1] - start[1]))

    def _recover(self, attempt):
        """Get off an obstacle: hop first, then back out and sidestep, wider each time."""
        game = self.game
        if attempt == 1:
            game.tap("space")
            game.sleep(0.5)
            return
        game.release("shift")
        game.release("w")
        self.push("s", 0.8)
        # Alternate sides; each step also makes up for the one before it.
        self.push("d" if attempt % 2 == 0 else "a", 0.9 * (attempt - 1))
        self.push("w", 1.6)

    def push(self, key, distance):
        """Move by about `distance` metres in one direction, less if something is in the way."""
        start = self.game.state()
        self.game.hold(key)
        try:
            while True:
                state = self.game.state()
                if math.dist(state.pos, start.pos) >= distance or state.t - start.t > 0.3 + distance / 3:
                    return
        finally:
            self.game.release(key)
