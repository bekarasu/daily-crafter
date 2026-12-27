import tempfile
import unittest
from pathlib import Path

from pilot.exclude import ExcludeList
from pilot.roster import Roster
from pilot.session import Session
from pilot.status import DONE, EXCLUDED, LEFT, NOW, SKIPPED, TODO, UNKNOWN, Row, Status
from tests.sim import Person, SimAccount
from tests.test_pilot import ROUTE, alinor
from tests.test_session import NOW as TODAY, START


class StatusTest(unittest.TestCase):
    def run_all(self, *people, click=lambda status, view: None, saved=False, **options):
        """Runs a session and returns every different view the panel would have shown."""
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            game = SimAccount(list(people), folder / "saved.lua", things=alinor().things,
                              reset_at=TODAY + 3600, **options)
            roster = Roster(folder / "saved.lua", folder / "exclude.txt", folder / "state.json",
                            clock=lambda: TODAY)
            status, views = Status(roster.exclude), []
            if saved:       # the list of characters is known from an earlier run
                game.go_to_list(0)
                game._arrive(0)
            status.start(game, game.now())
            self.assertEqual(status.view(game.now())["rows"], [])

            def look(_):
                view = status.view(game.now())
                view = {**view, "clock": "", "keys": ""}
                click(status, view)
                if not views or views[-1] != view:
                    views.append(view)

            game.on_tick = look
            Session(game, ROUTE, roster, notify=status.show, progress=status.set_rows).run()
            look(game)
        return views

    @staticmethod
    def kinds(view):
        return {row.name: row.kind for row in view["rows"]}

    def test_panel_follows_the_run(self):
        views = self.run_all(Person("Ann", START), Person("Bram", START), Person("Low", START, level=6),
                             Person("Far", (1900, 3000)))
        commands = {view["command"] for view in views}
        for command in ("walk to Clothing Station", "use Clothing Station", "craft: Clothing", "hand in: Clothing",
                        "take the writs from the board", "walk back to the start", "log out",
                        "wait for the character list", "pick the character: 3 x up, 1 x down", "wait for the load screen"):
            self.assertIn(command, commands)
        working = [self.kinds(view) for view in views if self.kinds(view).get("Bram") == NOW]
        self.assertTrue(working)
        self.assertTrue(all(kinds == {"Ann": DONE, "Bram": NOW, "Low": SKIPPED, "Far": TODO} for kinds in working))
        self.assertEqual(self.kinds(views[-1]), {"Ann": DONE, "Bram": DONE, "Low": SKIPPED, "Far": SKIPPED})
        self.assertEqual((views[-1]["done"], views[-1]["due"]), (2, 2))

    def test_writs_of_the_character_in_the_world(self):
        views = self.run_all(Person("Ann", START, offered=[2, 5]))
        shown = []
        for view in views:
            if view["writs"] and view["writs"][2] not in shown:
                shown.append(view["writs"][2])
        self.assertEqual(shown, ["none", "craft", "ready", "done"])
        self.assertTrue(all(view["writs"].get(1, "none") == "none" for view in views))

    def test_click_during_the_run(self):
        """Bram is excluded while Ann is at work, so the bot is through after Ann and stays with her.
        Cleo is excluded and taken back."""
        clicks = [("craft: Clothing", "Bram"), ("craft: Clothing", "Cleo"), ("craft: Alchemy", "Cleo")]

        def click(status, view):
            while clicks and view["command"] == clicks[0][0] and view["rows"]:
                status.exclude.toggle(clicks.pop(0)[1])

        views = self.run_all(Person("Ann", START), Person("Bram", START), Person("Cleo", START), click=click,
                             saved=True)
        self.assertEqual(clicks, [])
        self.assertIn({"Ann": NOW, "Bram": EXCLUDED, "Cleo": EXCLUDED}, [self.kinds(view) for view in views])
        self.assertEqual(self.kinds(views[-1]), {"Ann": DONE, "Bram": EXCLUDED, "Cleo": DONE})
        self.assertEqual((views[-1]["done"], views[-1]["due"]), (2, 2))
        self.assertNotIn("Bram", [name for view in views for name, kind in self.kinds(view).items() if kind == NOW])

    def test_everybody_else_excluded_during_the_run(self):
        def click(status, view):
            if view["command"] == "craft: Clothing" and self.kinds(view).get("Bram") == TODO:
                status.exclude.toggle("Bram")

        views = self.run_all(Person("Ann", START), Person("Bram", START), click=click, saved=True)
        self.assertNotIn("log out", {view["command"] for view in views})

    def test_exclude_list_on_the_panel(self):
        with tempfile.TemporaryDirectory() as folder:
            exclude = ExcludeList(Path(folder) / "exclude.txt")
            status = Status(exclude)
            exclude.toggle("Nobody")
            self.assertEqual(status.view(0)["rows"], [])        # characters are not known yet
            status.set_rows([Row("Ann", DONE, "10:50"), Row("Bram", NOW), Row("Cleo", SKIPPED, "level 6, below 50")])
            for name in ("Ann", "Bram", "Cleo"):
                exclude.toggle(name)
            self.assertEqual(status.view(0)["rows"], [
                Row("Ann", EXCLUDED, "excluded, done 10:50"), Row("Bram", NOW, "excluded after this"),
                Row("Cleo", EXCLUDED, "excluded"), Row("Nobody", UNKNOWN, "not found, see exclude.txt")])
            for name in ("Ann", "Bram", "Cleo", "Nobody"):
                exclude.toggle(name)
            self.assertEqual(status.view(0)["rows"], status.rows)

    def test_a_click_changes_only_its_line(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "exclude.txt"
            before = b"\xef\xbb\xbf# my notes \xfc\r\n#Ann\r\n # Zo\xc3\xab \r\nBram"
            file.write_bytes(before)
            exclude = ExcludeList(file)
            exclude.toggle("Zoë")
            exclude.toggle("bram")
            self.assertEqual(file.read_bytes(), b"\xef\xbb\xbf# my notes \xfc\r\n#Ann\r\nZo\xc3\xab\r\n#Bram")
            self.assertTrue("Zoë" in exclude and "Bram" not in exclude and "Ann" not in exclude)
            exclude.add(["Ann", "Dana"])
            self.assertTrue(file.read_bytes().endswith(b"\r\n#Bram\n#Dana\n"))

    def test_what_is_left_over(self):
        views = self.run_all(Person("Ann", START), Person("Bram", START), missing_material=[4])
        rows = {row.name: row for row in views[-1]["rows"]}
        self.assertEqual({name: row.kind for name, row in rows.items()}, {"Ann": LEFT, "Bram": LEFT})
        self.assertIn("Alchemy: not crafted", rows["Ann"].detail)


if __name__ == "__main__":
    unittest.main()
