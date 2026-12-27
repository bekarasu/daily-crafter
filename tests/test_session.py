import re
import tempfile
import unittest
from pathlib import Path

from pilot.errors import StepFailed
from pilot.roster import DAY, Roster, parse_saved
from pilot.session import Session
from tests.sim import Person, SimAccount
from tests.test_pilot import ROUTE, alinor

START = (1516.7, 3466.9)
NOW = 1_800_000_000


class SessionTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.now = NOW
        self.lines = []

    def account(self, *people, **options):
        return SimAccount(list(people), self.folder / "saved.lua", things=alinor().things,
                          reset_at=NOW + 3600, **options)

    def roster(self):
        return Roster(self.folder / "saved.lua", self.folder / "exclude.txt", self.folder / "state.json",
                      clock=lambda: self.now)

    def run_all(self, game, **options):
        result = Session(game, ROUTE, self.roster(), self.lines.append, **options).run()
        self.assertEqual(game.stray_keys, 0, "\n".join(self.lines))
        self.assertEqual(game.menus_opened, 0)
        return result

    def test_every_character_gets_its_turn(self):
        game = self.account(Person("Ann", START), Person("Bram", START), Person("Cleo", START), current=1)
        result = self.run_all(game)
        self.assertEqual(result, {"Bram": {}, "Cleo": {}, "Ann": {}}, "\n".join(self.lines))
        self.assertEqual(list(result), ["Bram", "Cleo", "Ann"])
        self.assertEqual([p.offered for p in game.people], [set()] * 3)
        self.assertEqual(game.logins, ["Cleo", "Ann"])
        self.assertEqual(game.where, "world")
        print(f"\n3 characters: {game.now() / 60:.1f} min")

    def test_second_run_on_the_same_day_and_on_the_next(self):
        game = self.account(Person("Ann", START), Person("Bram", START))
        self.run_all(game)
        self.assertEqual(game.logins, ["Bram"])
        game.logins.clear()
        self.assertEqual(self.run_all(game), {"Bram": {}})
        self.assertEqual(game.logins, [], "everybody was done")
        self.now += DAY
        for person in game.people:
            person.offered |= {1, 5}
        self.run_all(game)
        self.assertEqual(game.logins, ["Ann"])
        self.assertEqual([p.offered for p in game.people], [set()] * 2)

    def test_characters_without_certification(self):
        game = self.account(Person("Ann", START, (), certified=False), Person("Bram", START),
                            Person("Cleo", START, (), certified=False))
        self.assertEqual(self.run_all(game), {"Ann": {}, "Bram": {}, "Cleo": {}})
        self.assertEqual(game.logins, ["Bram", "Cleo"])
        self.assertLess(game.walked, 700)       # only one of them walked
        game.logins.clear()
        self.now += DAY
        game.people[1].offered.add(1)
        self.run_all(game)
        self.assertEqual(game.logins, ["Bram"], "the others are known by now")

    def test_excluded_characters(self):
        file = self.folder / "exclude.txt"
        people = [Person("Ann", START), Person("Bram", START), Person("Zoë", START), Person("Dana", START)]
        file.write_text("bram \n# Dana\nZoé", encoding="utf-8")      # the last one is a typo
        game = self.account(*people)
        self.assertEqual(list(self.run_all(game)), ["Ann", "Zoë", "Dana"])
        self.assertEqual(file.read_text(encoding="utf-8"), "bram \n# Dana\nZoé\n#Ann\n#Zoë\n")

    def test_exclude_file_is_made_ready_to_edit(self):
        file = self.folder / "exclude.txt"
        game = self.account(Person("Ann", START), Person("Bram", START), Person("Cleo", START))
        self.run_all(game)
        self.assertEqual(file.read_text(encoding="utf-8").splitlines()[-3:], ["#Ann", "#Bram", "#Cleo"])
        # Edited with an editor that writes a byte order mark and Windows line ends.
        text = file.read_text(encoding="utf-8").replace("#Bram", "Bram").replace("#Cleo", "Cleo")
        file.write_bytes(b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode("utf-8"))
        before = file.read_bytes()
        self.now += DAY
        game = self.account(Person("Ann", START), Person("Bram", START), Person("Cleo", START))
        self.assertEqual(list(self.run_all(game)), ["Ann"])
        self.assertEqual(game.logins, [])
        self.assertEqual(file.read_bytes(), before)

    def test_excluded_character_in_the_world(self):
        """Not even writs it already has are touched, unless the player asks for just this one."""
        (self.folder / "exclude.txt").write_text("Ann\n")
        for limit, touched in ((None, False), (1, True)):
            with self.subTest(limit=limit):
                game = self.account(Person("Ann", START), Person("Bram", START))
                game.go_to_list(0)      # writes the list of characters
                game._arrive(0)
                game.writs[2] = 1
                game.offered.discard(2)
                self.run_all(game, limit=limit)
                self.assertEqual(game.people[0].writs[2] == 0, touched)

    def test_character_somewhere_else(self):
        game = self.account(Person("Ann", START), Person("Bram", (100, 100), zone=3, location="Glenumbra"),
                            Person("Cleo", (1900, 3000)), Person("Dana", START))
        result = self.run_all(game)
        self.assertEqual(game.logins, ["Cleo", "Dana"])
        self.assertIn("walk closer", *result["Cleo"].values())
        self.assertEqual((result["Ann"], result["Dana"]), ({}, {}))
        game.logins.clear()
        self.run_all(game)
        self.assertEqual(game.logins, [], "Cleo is known to be far away")

    def test_low_levels_are_left_alone(self):
        game = self.account(Person("Ann", START), Person("Bram", START, level=49), Person("Cleo", START),
                            Person("Dana", START, level=6))
        self.assertEqual(set(self.run_all(game)), {"Ann", "Cleo"})
        self.assertEqual(game.logins, ["Cleo"])
        game.people[1].level = 50
        self.now += DAY
        self.run_all(game)
        self.assertIn("Bram", game.logins)

    def test_player_is_in_another_window_during_the_login(self):
        """Seen live: the bot gave up half a minute after the load screen."""
        game = self.account(Person("Ann", START), Person("Bram", START))
        game.in_front = lambda: not game.logins or game.now() > away[0] + 200
        away = [0]
        play = game._play
        game._play = lambda: (away.__setitem__(0, game.now()), play())
        self.assertEqual(self.run_all(game), {"Ann": {}, "Bram": {}})

    def test_start_on_the_character_list(self):
        for selected in range(3):       # whatever the player clicked there
            with self.subTest(selected=selected):
                self.now += DAY
                game = self.account(Person("Ann", START), Person("Low", START, level=6), Person("Bram", START))
                game.go_to_list(selected)
                self.assertEqual(self.run_all(game), {"Ann": {}, "Bram": {}})
                self.assertEqual(game.logins, ["Ann", "Bram"])
                # All done: nobody is entered again.
                game.go_to_list(selected)
                self.assertEqual(self.run_all(game), {})
                self.assertEqual(game.logins, ["Ann", "Bram"])

    def test_position_lost_during_the_logout(self):
        """Seen live: the game saved zone 0, and the character would have been skipped from then on."""
        game = self.account(Person("Ann", START))
        game.go_to_list(0)
        file = self.folder / "saved.lua"
        text = file.read_text(encoding="utf-8")
        for name in ("zone", "x", "z"):
            text = re.sub(rf'\["{name}"\] = \d+', f'["{name}"] = 0', text)
        file.write_text(text, encoding="utf-8")
        self.assertEqual(self.run_all(game), {"Ann": {}})

    def test_countdown_before_the_logout(self):
        """Seen live outside of a town: asking again every 15 s started the countdown over."""
        # `tells` is False while the game still runs an older addon.
        for tells, countdown, asked in ((True, 30, 1), (False, 12, 1), (False, 30, 2)):
            with self.subTest(tells=tells, countdown=countdown):
                game = self.account(Person("Ann", START, countdown=countdown), Person("Bram", START))
                game.tells_countdown = tells
                self.now += DAY
                self.assertEqual(self.run_all(game), {"Ann": {}, "Bram": {}})
                self.assertEqual(game.asked, asked)

    def test_many_characters_far_away_do_not_end_the_run(self):
        far = [Person(name, (1900, 3000)) for name in ("Bram", "Cleo", "Dana", "Emil")]
        game = self.account(Person("Ann", START), *far, Person("Fay", START))
        self.assertEqual(self.run_all(game)["Fay"], {})
        self.assertEqual(game.people[-1].offered, set())

    def test_problems_on_every_character_end_the_run(self):
        game = self.account(*(Person(name, START) for name in ("Ann", "Bram", "Cleo", "Dana", "Emil")),
                            missing_material=[4])
        self.assertEqual(len(self.run_all(game)), 3)

    def test_list_sorted_by_the_player(self):
        names = ("Ann", "Bram", "Cleo", "Dana", "Emil")
        game = self.account(*(Person(name, START) for name in names), shown=[3, 0, 4, 2, 1])
        self.assertEqual(set(self.run_all(game)), set(names))
        self.assertLessEqual(len(game.logins), 5)
        for shown, extra in (([3, 0, 4, 2, 1], 0), ([1, 2, 3, 4, 0], 5)):    # as learned, then sorted anew
            game.shown = shown
            game.logins.clear()
            self.now += DAY
            for person in game.people:
                person.offered.add(1)
            self.assertEqual(set(self.run_all(game)), set(names))
            self.assertLessEqual(len(game.logins), 4 + extra, shown)
            self.assertFalse(any(person.offered for person in game.people))

    def test_left_over_writs_are_reported_and_tried_again_later(self):
        game = self.account(Person("Ann", START), Person("Bram", START), missing_material=[4])
        result = self.run_all(game)
        self.assertEqual({name: list(left) for name, left in result.items()}, {"Ann": [4], "Bram": [4]})
        self.assertEqual(game.logins, ["Bram"])
        game.missing.clear()
        self.assertEqual(self.run_all(game), {"Bram": {}, "Ann": {}})

    def test_only_one_and_logout(self):
        game = self.account(Person("Ann", START), Person("Bram", START))
        self.assertEqual(self.run_all(game, limit=1), {"character 1": {}})
        self.assertEqual((game.logins, game.where), ([], "world"))
        self.run_all(game, logout=True)
        self.assertEqual((game.logins, game.where), (["Bram"], "list"))


class RosterTest(unittest.TestCase):
    def test_saved_variables(self):
        text = 'X =\n{\n    ["a"] = \n    {\n        [1] = "say \\"hi\\"",\n        [2] = -1.5,\n    },\n    ["b"] = true,\n}\n'
        self.assertEqual(parse_saved(text), {"a": {1: 'say "hi"', 2: -1.5}, "b": True})


if __name__ == "__main__":
    unittest.main()
