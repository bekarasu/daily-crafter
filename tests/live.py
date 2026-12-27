"""Helpers for checking the bot against the running game."""
import ctypes
import sys
import time
from ctypes import wintypes

import psutil

from pilot import game

user32 = game.user32


def bring_forward():
    """Put the ESO window in front and return its handle."""
    pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == game.GAME_EXE}
    windows = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(hwnd):
            windows.append(hwnd)
        return True

    user32.EnumWindows(each, 0)
    if windows and not game.foreground_game_window():
        user32.SetForegroundWindow(windows[0])
        time.sleep(1.0)
    hwnd = game.foreground_game_window()
    if not hwnd:
        raise SystemExit("ESO is not running or could not be brought forward")
    return hwnd


def reload_ui():
    """Load addon changes and wait until the strip is back."""
    hwnd = bring_forward()
    live = game.LiveGame()
    live.tap("enter")
    live.sleep(0.4)
    live.type_text("/reloadui")
    live.tap("enter")
    live.sleep(3)
    started = time.time()
    while not live._read(hwnd, live.now()):
        if time.time() - started > 60:
            raise SystemExit("the strip did not come back after /reloadui")
        live.sleep(0.2)
    live.sleep(2)


class TracedGame(game.LiveGame):
    """Writes position and state to trace.txt ten times a second."""

    def __init__(self, folder, *args):
        super().__init__(*args)
        self._trace = open(folder / "trace.txt", "w", encoding="utf-8")
        self._began, self._traced = self.now(), 0.0

    def state(self):
        state = super().state()
        if state.t - self._traced > 0.1:
            self._traced = state.t
            print(f"{state.t - self._began:.2f} {state.x:.2f} {state.z:.2f} {state.bearing:.3f} hud={state.hud:d} "
                  f"int={state.interaction} st={state.station} cr={state.crafting:d} w={state.writs[1:]} "
                  f"{sorted(self._held)} {state.target!r}", file=self._trace, flush=True)
        return state


def main(limit=300, characters=1):
    """One real run with a position trace: py -m tests.live [--reload] [--characters N]. F8 stops it."""
    import threading
    import traceback
    from pathlib import Path

    from pynput import keyboard

    from pilot.session import Session
    from pilot.status import Status
    from pilot.ui import Panel
    from run import roster

    root = Path(__file__).resolve().parent.parent
    folder = root / "logs" / time.strftime("%Y%m%d%H%M%S_live")
    folder.mkdir(parents=True)
    stop = threading.Event()
    timer = threading.Timer(limit, stop.set)
    timer.daemon = True
    timer.start()
    keyboard.Listener(on_press=lambda key: stop.set() if key == keyboard.Key.f8 else None, daemon=True).start()
    began = time.perf_counter()
    def log(text):
        line = f"{time.perf_counter() - began:7.2f}  {text}"
        print(line, flush=True)
        with open(folder / "run.log", "a", encoding="utf-8") as file:
            print(line, file=file)

    if "--wait" not in sys.argv:    # else it starts once the player goes back to the game
        bring_forward()
    live = TracedGame(folder, stop, lambda text, level="info": log(f"[{level}] {text}"))
    known = roster()
    status = Status(known.exclude)
    status.start(live, began)
    Panel(status)
    try:
        Session(live, root / "routes" / "alinor.json", known, log, status.show, folder, characters,
                progress=status.set_rows).run()
    except BaseException:
        log(traceback.format_exc())
    finally:
        live.release_all()
        live.screenshot(folder / "end.png")


if __name__ == "__main__":
    if "--reload" in sys.argv:
        reload_ui()
    count = int(sys.argv[sys.argv.index("--characters") + 1]) if "--characters" in sys.argv else 1
    main(150 if "--short" in sys.argv else 300 * count, count)
