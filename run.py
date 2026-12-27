"""Daily writs for ESO.

    py run.py                      F9 start, F8 stop, F7 quit; goes on with the next character
    py run.py --one                only the character that is logged in
    py run.py --logout             log out at the end
    py run.py --route vivec        use routes/vivec.json
    py run.py record vivec         learn a route: do your writs once by hand, F8 saves
    py run.py doctor               show what the bot reads from the game, sends no input
    py run.py install              copy the addon into the ESO AddOns folder

DailyCrafter.exe takes the same options. It has no console; what it would print is in logs/console.log.
"""
import argparse
import ctypes
import sys
import threading
import time
import traceback

from pynput import keyboard

from install_addon import install
from pilot.errors import BridgeLost, InputBlocked, NavigationError, StepFailed, Stopped
from pilot.game import LIVE_FOLDER, LiveGame
from pilot.paths import HOME, own_route, route_file
from pilot.protocol import CRAFTS
from pilot.recorder import Recorder
from pilot.roster import Roster
from pilot.session import Session
from pilot.status import Status
from pilot.ui import Panel

ALREADY_EXISTS = 183


def roster():
    return Roster(LIVE_FOLDER / "SavedVariables" / "CrafterBridge.lua",
                  HOME / "exclude.txt", HOME / "state.json")


class App:
    def __init__(self, options):
        self.options = options
        known = roster()
        self.status = Status(known.exclude)
        if known.load():
            Session(None, route_file(options.route), known, progress=self.status.set_rows).report()
        Panel(self.status)
        self.stop_event = threading.Event()
        self.worker = None

    def start(self):
        if self.worker and self.worker.is_alive():
            return
        self.stop_event.clear()
        self.worker = threading.Thread(target=self._work, daemon=True)
        self.worker.start()

    def stop(self):
        self.stop_event.set()

    def _work(self):
        folder = HOME / "logs" / time.strftime("%Y%m%d%H%M%S")
        folder.mkdir(parents=True, exist_ok=True)
        began = time.perf_counter()
        with open(folder / "run.log", "w", encoding="utf-8") as file:
            def log(text):
                line = f"{time.perf_counter() - began:7.2f}  {text}"
                print(line)
                print(line, file=file, flush=True)

            game = LiveGame(self.stop_event, lambda text, level="info": log(text))
            self.status.start(game, time.perf_counter())
            phase = "failed"
            try:
                if self.options.command == "record":
                    self._record(game, log)
                else:
                    self._craft(game, log, folder)
                phase = "finished"
            except Stopped:
                log("stopped by user")
                phase = "stopped"
                self.status.show("Stopped with F8", "warning")
            except (BridgeLost, InputBlocked, NavigationError, StepFailed) as problem:
                log(f"aborted: {problem}")
                game.screenshot(folder / "aborted.png")
                self.status.show(str(problem), "error")
            except Exception:
                log(traceback.format_exc())
                self.status.show("Unexpected error, see the log", "error")
            finally:
                game.release_all()
                self.status.end(phase, time.perf_counter())

    def _craft(self, game, log, folder):
        session = Session(game, route_file(self.options.route), roster(), log, self.status.show, folder,
                          1 if self.options.one else None, self.options.logout, self.status.set_rows)
        result = session.run()
        left = [f"{name}, {CRAFTS.get(craft, 'skipped')}: {why}"
                for name, reasons in result.items() for craft, why in reasons.items()]
        if not result:
            self.status.show("Nobody has anything left to do today")
        elif left:
            self.status.show("Left over:\n" + "\n".join(left), "warning")
        else:
            self.status.show(f"All writs done on {len(result)} character{'s' * (len(result) != 1)}")

    def _record(self, game, log):
        recorder = Recorder()
        self.status.show("Recording: do your writs by hand, F8 saves")
        try:
            while True:
                recorder.feed(game.state())
                self.status.show(f"Recording, {len(recorder.stops)} stops; F8 saves")
        finally:
            if recorder.stops:
                file = own_route(self.options.name)
                file.parent.mkdir(exist_ok=True)
                recorder.save(file, self.options.name)
                log(f"saved {len(recorder.stops)} stops to {file}")


def doctor():
    game = LiveGame(notify=lambda text, level="info": print(text))
    for _ in range(20):
        started = time.perf_counter()
        state = game.state()
        print(f"{(time.perf_counter() - started) * 1000:5.1f} ms  {state}")
        time.sleep(0.5)


def tell(text):
    """The exe has no console, so it shows a message box."""
    if sys.stdout:
        print(text)
    else:
        ctypes.windll.user32.MessageBoxW(None, text, "Daily Crafter", 0x40)


def only_one():
    """False if the bot is open already; both would react to F9 and press keys."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    only_one.handle = kernel32.CreateMutexW(None, False, "DailyCrafterPanel")
    return ctypes.get_last_error() != ALREADY_EXISTS


def keep_output():
    if sys.stdout is None:
        (HOME / "logs").mkdir(exist_ok=True)
        sys.stdout = sys.stderr = open(HOME / "logs" / "console.log", "w", encoding="utf-8", buffering=1)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--route", default="alinor")
    parser.add_argument("--one", action="store_true")
    parser.add_argument("--logout", action="store_true")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("record").add_argument("name")
    commands.add_parser("doctor")
    commands.add_parser("install")
    options = parser.parse_args()
    if options.command == "install":
        tell(install())
        return
    if options.command == "doctor":
        keep_output()
        doctor()
        return
    if not only_one():
        tell("Daily Crafter is already open. F7 closes it.")
        return
    keep_output()

    app = App(options)

    def on_press(key):
        if key == keyboard.Key.f9:
            app.start()
        elif key == keyboard.Key.f8:
            app.stop()
        elif key == keyboard.Key.f7:
            app.stop()
            return False

    with keyboard.Listener(on_press=on_press) as listener:
        listener.join()
    if app.worker:
        app.worker.join(3)


if __name__ == "__main__":
    main()
