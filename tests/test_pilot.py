import json
import math
import tempfile
import unittest
from pathlib import Path

from pilot import protocol
from pilot.errors import InputBlocked, NavigationError
from pilot.navigator import Navigator, project, wrap
from pilot.protocol import WRIT_CRAFT, WRIT_NONE, WRIT_READY
from pilot.recorder import Recorder, simplify
from pilot.route import Route
from pilot.runner import Runner
from tests.sim import MAP_METRES, ORIGIN, SimGame, Thing

ROUTE = Path(__file__).resolve().parent.parent / "routes" / "alinor.json"


def alinor(seed=0, start=(1521.0, 3466.0), **options):
    data = json.loads(ROUTE.read_text(encoding="utf-8"))
    things = []
    for stop in data["stops"]:
        x, z = stop["pos"]
        bearing = -stop["heading"]
        things.append(Thing(stop["kind"], stop["crafts"], stop["match"][0],
                            (x + 1.8 * math.sin(bearing), z - 1.8 * math.cos(bearing)), 0.0))
    return SimGame(seed, start, things, **options)


def run(game, **options):
    lines = []
    runner = Runner(game, options.pop("route", ROUTE), log=lines.append, **options)
    left = runner.run()
    return left, lines


class ProtocolTest(unittest.TestCase):
    def cells(self, **values):
        raw = {"magic": protocol.MAGIC, "version": protocol.VERSION, **values}
        bits = "".join(format(raw.get(name, 0), f"0{width}b") for name, width in protocol.FIELDS)
        cells = [int(bit) for bit in bits]
        check = format(protocol.checksum(cells), "016b")
        return cells + [int(bit) for bit in check]

    def test_round_trip(self):
        state = protocol.decode(self.cells(
            x=146161, y=8388608 - 250, z=341851, zone=1011, heading=16384, flags=0b100000001,
            writs=0b01_10_00_00_00_00_01_00, target=int.from_bytes(b"Cooking Fire".ljust(32, b"\0"), "big")), 5.0)
        self.assertEqual((state.x, state.y, state.z, state.zone, state.target),
                         (1461.61, -2.5, 3418.51, 1011, "Cooking Fire"))
        self.assertAlmostEqual(state.bearing, 1.5 * math.pi)
        self.assertEqual(state.writs, (0, 1, 2, 0, 0, 0, 0, 1))
        self.assertTrue(state.hud and state.has_target and not state.moving)

    def test_any_damaged_cell_is_rejected(self):
        good = self.cells(x=123456, target=int.from_bytes(b"Enchanting Table".ljust(32, b"\0"), "big"))
        self.assertIsNotNone(protocol.decode(good, 0))
        for i in range(len(good)):
            bad = list(good)
            bad[i] ^= 1
            self.assertIsNone(protocol.decode(bad, 0), i)


class NavigatorTest(unittest.TestCase):
    def test_calibration_and_turns_for_any_mouse_setup(self):
        for gain in (-0.0022, 0.0022, 0.0005, 0.009):
            for delay in (1, 2, 5):
                with self.subTest(gain=gain, delay=delay):
                    game = SimGame(1, gain=gain, delay=delay)
                    nav = Navigator(game)
                    nav.calibrate()
                    self.assertAlmostEqual(nav.gain / gain, 1, 2)
                    begun = game.now()
                    nav.turn_to(game.bearing + math.pi * 0.95)
                    self.assertLess(game.now() - begun, 1.2)

    def test_steering_survives_a_wrong_lag_estimate(self):
        for delay in (1, 2, 4):
            for wrong_by in (-2, -1, 1, 2):
                with self.subTest(delay=delay, wrong_by=wrong_by):
                    game = SimGame(1, delay=delay)
                    nav = Navigator(game)
                    nav.calibrate()
                    nav.lag = max(0.0, nav.lag + wrong_by / 60)
                    begun, wanted, worst = game.now(), game.bearing + math.radians(170), [0.0]
                    game.on_tick = lambda g, wanted=wanted, worst=worst: worst.append(
                        max(worst[-1], wrap(g.bearing - wanted)))
                    nav.turn_to(wanted)
                    game.sleep(0.2)
                    self.assertLess(game.now() - begun, 1.6)
                    self.assertLess(math.degrees(worst[-1]), 4, "swung past the goal")

    def test_turns_are_smooth(self):
        """Seen live: the camera snapped round at up to 1800 degrees per second."""
        for angle in (15, 90, -170):
            with self.subTest(angle=angle):
                game = SimGame(1)
                nav = Navigator(game)
                nav.calibrate()
                seen = [game.bearing] * 2
                game.on_tick = lambda g, seen=seen: seen.append(g.bearing)
                nav.turn_to(game.bearing + math.radians(angle))
                game.sleep(0.1)
                steps = [math.degrees(wrap(b - a)) for a, b in zip(seen, seen[1:])]
                self.assertLess(max(map(abs, steps)) * 60, 260)
                # From one frame to the next; a mouse count is 0.13 degrees here.
                self.assertLess(max(abs(b - a) for a, b in zip(steps, steps[1:])), 0.6)
                self.assertGreater(min(step * angle for step in steps), -0.2 * abs(angle), "turned back")

    def test_blocked_input_is_reported(self):
        game = SimGame(1)
        game.look = lambda dx, dy=0: None
        with self.assertRaises(InputBlocked):
            Navigator(game).calibrate()

    def test_corners_are_followed_closely(self):
        game = SimGame(3)
        nav = Navigator(game)
        nav.calibrate()
        path = [(0, -12), (8, -12), (8, -4), (14, -4)]
        worst = 0.0

        def measure(state):
            nonlocal worst
            legs = zip([(0, 0), *path], path)
            worst = max(worst, min(math.dist(state.pos, project(state.pos, a, b)[0]) for a, b in legs))

        game.watch = measure
        nav.follow(path)
        self.assertLess(math.dist((game.x, game.z), path[-1]), 0.6)
        self.assertLess(worst, 0.9)

    def test_never_stands_still_on_the_way(self):
        """Seen live: the character stopped at every corner until the camera had turned."""
        for seed in range(8):
            for speed in (8.5, 13):
                with self.subTest(seed=seed, speed=speed):
                    game = SimGame(seed, run_speed=speed)
                    nav = Navigator(game)
                    nav.calibrate()
                    spots = []
                    game.on_tick = lambda g, spots=spots: spots.append((g.x, g.z))
                    nav.follow([(0, -12), (8, -12), (8, -4), (14, -4), (4, -1)], face=0.0)
                    self.assertLess(sum(a == b for a, b in zip(spots, spots[1:])), 5)

    def test_sharp_corner_right_at_the_start(self):
        """The character cut the corner, never came within reach of it and circled around its aim."""
        for degrees in range(0, 360, 30):
            for speed in (8.5, 10.6, 13):
                with self.subTest(degrees=degrees, speed=speed):
                    game = SimGame(1, delay=1, run_speed=speed)
                    nav = Navigator(game)
                    nav.calibrate()
                    game.bearing = math.radians(degrees)
                    game.sleep(0.1)
                    begun = game.now()
                    nav.follow([(-0.16, 0.74), (6.26, -0.3)])
                    self.assertLess(game.now() - begun, 2.0)

    def test_starting_in_the_wrong_direction_does_not_leave_the_path(self):
        """Seen live: leaving a station at 12 m/s while still turning ended behind a wall."""
        for seed in range(12):
            game = SimGame(seed)
            nav = Navigator(game)
            nav.calibrate()
            worst = [0.0]
            game.watch = lambda state: worst.append(max(worst[-1], abs(state.x)))
            nav.follow([(0, -20)])
            self.assertLess(worst[-1], 0.5)

    def test_gets_around_an_obstacle_on_the_path(self):
        for seed in range(10):
            game = SimGame(seed, obstacles=[(0, -5, 0.5)])
            nav = Navigator(game)
            nav.calibrate()
            nav.follow([(0, -10)])
            self.assertLess(math.dist((game.x, game.z), (0, -10)), 0.6)

    def test_wall_raises_instead_of_running_forever(self):
        game = SimGame(1, obstacles=[(0, -30, 25)])
        nav = Navigator(game)
        nav.calibrate()
        with self.assertRaises(NavigationError):
            nav.follow([(0, -30)])
        self.assertEqual(game.held, set())
        self.assertLess(game.now(), 45)


class RunTest(unittest.TestCase):
    def assert_done(self, game, left, lines):
        self.assertEqual(left, {}, "\n".join(lines))
        self.assertEqual(game.writs, [WRIT_NONE] * 8)
        self.assertEqual(game.offered, set())
        self.assertEqual(game.menus_opened, 0, "ESC opened the game menu")
        self.assertLess(math.dist((game.x, game.z), game.start), 1.0, "did not walk back to the start")

    def test_full_run(self):
        game = alinor(start=(1521.7, 3469.4))
        route = Route.load(ROUTE, game.state())
        worst = 0.0

        def measure(state):
            nonlocal worst
            if "w" in game.held:
                worst = max(worst, min(math.dist(state.pos, project(state.pos, route.nodes[a], route.nodes[b])[0])
                                       for a, b in route.edges))

        game.sleep(0.1)
        game.watch = measure
        left, lines = run(game)
        # Stops lie up to 2.4 m beside the route, everything else has to stay on it.
        self.assertLess(worst, 2.5)
        self.assert_done(game, left, lines)
        print(f"\nfull run: {game.now():.0f} s, {game.walked:.0f} m, E pressed {game.pressed_e} times")
        self.assertLess(game.now(), 150)

    def test_many_seeds_with_lost_key_presses(self):
        for seed in range(25):
            with self.subTest(seed=seed):
                game = alinor(seed, drop_input=0.25)
                self.assert_done(game, *run(game))

    def test_blocked_way_back_does_not_spoil_the_result(self):
        game = alinor()

        def block(state):
            if not game.offered and not any(game.writs) and not game.obstacles:
                game.obstacles.append((game.x, game.z, 50))

        game.watch = block
        left, lines = run(game)
        self.assertEqual(left, {})
        self.assertTrue([line for line in lines if "way back" in line])

    def test_camera_pitch_does_not_drift(self):
        """Seen live: every target found by tilting left the camera a little lower, until it saw only the floor."""
        for seed in range(6):
            for side in (-1, 1):
                with self.subTest(seed=seed, side=side):
                    game = alinor(seed)
                    for thing in game.things:
                        thing.pitch = side * math.radians(13)
                    worst = [0.0]
                    game.watch = lambda state: "w" in game.held and worst.append(max(worst[-1], abs(game.pitch)))
                    self.assert_done(game, *run(game))
                    self.assertLess(math.degrees(worst[-1]), 1.0)

    def test_recorded_direction_is_wrong(self):
        """Seen live: the cooking fire came up on the way, but not from its recorded direction."""
        data = json.loads(ROUTE.read_text(encoding="utf-8"))
        for stop in data["stops"]:
            if stop["kind"] == "station":
                stop["heading"] += math.radians(110)
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "turned.json"
            file.write_text(json.dumps(data), encoding="utf-8")
            for seed in range(6):
                with self.subTest(seed=seed):
                    game = alinor(seed)
                    seen = []

                    def nudge(state):
                        if state.has_target and state.target not in seen:
                            seen.append(state.target)
                            game.bearing += math.radians(60)

                    game.watch = nudge
                    self.assert_done(game, *run(game, route=file))

    def test_target_lost_right_after_it_was_seen(self):
        """Seen live: the camera was still turning when the target came up."""
        for seed in range(10):
            with self.subTest(seed=seed):
                game = alinor(seed)
                seen = []

                def nudge(state):
                    if state.has_target and state.target not in seen:
                        seen.append(state.target)
                        game.bearing += math.radians(25)

                game.watch = nudge
                left, lines = run(game)
                self.assert_done(game, left, lines)
                self.assertFalse([line for line in lines if "no effect" in line])

    def test_station_that_does_not_close_itself(self):
        game = alinor(auto_exit=False)
        self.assert_done(game, *run(game))

    def test_unknown_names_still_work_for_boards_and_crates(self):
        game = alinor()
        for n, thing in enumerate(game.things):
            if thing.kind != "station":
                thing.name = f"Object {n}"
        self.assert_done(game, *run(game))

    def test_resumes_half_finished_writs(self):
        game = alinor(start=(1500.5, 3446.0))
        game.writs = [0, WRIT_READY, WRIT_CRAFT, WRIT_READY, WRIT_CRAFT, WRIT_READY, WRIT_CRAFT, WRIT_READY]
        left, lines = run(game)
        self.assert_done(game, left, lines)
        self.assertFalse([line for line in lines if line.startswith("board")])

    def test_missing_material_skips_only_that_craft(self):
        game = alinor(missing_material=[4])
        left, lines = run(game)
        self.assertEqual(list(left), [4])
        self.assertIn("material", left[4])
        self.assertEqual(game.offered, {4})
        self.assertLess(game.now(), 180)

    def test_uncertified_craft_is_ignored(self):
        game = alinor(offered=[1, 2, 6])
        self.assert_done(game, *run(game))

    def test_nothing_offered_finishes_quickly(self):
        game = alinor(offered=[])
        left, _ = run(game)
        self.assertEqual(left, {})
        self.assertLess(game.now(), 40)

    def test_shoved_off_course(self):
        for seed in range(10):
            with self.subTest(seed=seed):
                game = alinor(seed)
                kicks = {int(game.random.uniform(5, 90) * 60) for _ in range(8)}

                def shove(g, kicks=kicks):
                    if round(g.time * 60) in kicks and g.open is None:
                        angle = g.random.uniform(0, 2 * math.pi)
                        g.x += 2 * math.sin(angle)
                        g.z += 2 * math.cos(angle)

                game.on_tick = shove
                self.assert_done(game, *run(game))

    def test_starts_with_a_menu_open(self):
        game = alinor()
        game.open = "menu"
        game.sleep(0.2)
        self.assert_done(game, *run(game))

    def test_starts_in_cursor_mode(self):
        game = alinor()
        game.open = "cursor"
        game.sleep(0.2)
        self.assert_done(game, *run(game))

    def test_menu_pops_up_while_walking(self):
        game = alinor()
        moments = {int(12 * 60), int(47 * 60)}
        game.on_tick = lambda g: round(g.time * 60) in moments and g.open is None and g._show("menu")
        self.assert_done(game, *run(game))

    def test_unreachable_board_is_not_reported_as_done(self):
        game = alinor()
        board = next(t for t in game.things if t.crafts == [3, 4, 5])
        game.things.remove(board)
        left, _ = run(game)
        self.assertEqual(set(left), {3, 4, 5})
        self.assertEqual(game.offered, {3, 4, 5})

    def test_far_away_is_refused(self):
        with self.assertRaises(NavigationError):
            run(alinor(start=(1700, 3000)))


class RecorderTest(unittest.TestCase):
    def test_simplify_keeps_corners(self):
        line = [(x / 10, 0) for x in range(50)] + [(5, z / 10) for z in range(50)]
        self.assertEqual(len(simplify(line)), 3)

    def test_recorded_route_can_be_run(self):
        teacher, recorder = alinor(), Recorder()
        teacher.watch = recorder.feed
        run(teacher)
        self.assertEqual(sorted(s["kind"] for s in recorder.stops),
                         ["board"] * 2 + ["deliver"] * 7 + ["station"] * 7)
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "copy.json"
            recorder.save(file, "copy")
            game = alinor(seed=4)
            left, lines = run(game, route=file)
        self.assertEqual((left, game.offered), ({}, set()), "\n".join(lines))


class RouteTest(unittest.TestCase):
    def test_map_coordinates_are_converted(self):
        state = alinor().state()
        spot = [(state.x - ORIGIN[0]) / MAP_METRES * 100, (state.z - ORIGIN[1]) / MAP_METRES * 100]
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "map.json"
            file.write_text(json.dumps({"name": "m", "space": "map", "path": [spot, [50, 50]], "stops": []}))
            route = Route.load(file, state)
        self.assertLess(math.dist(route.nodes[0], state.pos), 0.01)
        self.assertLess(math.dist(route.nodes[1], [o + MAP_METRES / 2 for o in ORIGIN]), 0.01)

    def test_paths_stay_on_the_route_and_use_its_crossings(self):
        """Seen live: from the alchemy station the bot cut through a wall towards the crates."""
        state = alinor().state()
        route = Route.load(ROUTE, state)
        chain = sum(math.dist(a, b) for a, b in zip(route.nodes[:36], route.nodes[1:36]))
        alchemy = next(s for s in route.stops if s.kind == "station" and s.crafts == (4,))
        crates = next(s for s in route.stops if s.kind == "deliver")
        points, length = route.path(alchemy.pos, crates.pos)
        self.assertLess(length, chain * 0.45)
        recorded = json.loads(ROUTE.read_text(encoding="utf-8"))["path"]
        for a, b in zip([alchemy.pos, *points], points):
            for part in (0.25, 0.5, 0.75):
                spot = (a[0] + part * (b[0] - a[0]), a[1] + part * (b[1] - a[1]))
                self.assertLess(min(math.dist(spot, project(spot, c, d)[0])
                                    for c, d in zip(recorded, recorded[1:])), 1.5)

    def test_order_is_never_longer_than_the_recorded_one(self):
        game = alinor()
        route = Route.load(ROUTE, game.state())
        stations = [s for s in route.stops if s.kind == "station"]

        def length(order):
            points = [game.state().pos, *(s.pos for s in order)]
            return sum(route.path(a, b)[1] for a, b in zip(points, points[1:]))

        self.assertLessEqual(length(route.best_order(game.state().pos, stations)), length(stations) + 1e-6)


if __name__ == "__main__":
    unittest.main()
