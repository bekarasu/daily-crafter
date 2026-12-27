"""Live connection to ESO: reads the addon strip and sends input."""
import ctypes
import math
import re
import threading
import time
from ctypes import wintypes
from pathlib import Path

import mss
import mss.tools
import numpy as np

from pilot import protocol
from pilot.errors import BridgeLost, Stopped

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# Work in physical pixels. Without this Windows display scaling shifts every coordinate.
user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

GAME_EXE = "eso64.exe"
SCAN_CODES = {
    "w": 0x11, "a": 0x1E, "s": 0x1F, "d": 0x20, "e": 0x12,
    "shift": 0x2A, "space": 0x39, "esc": 0x01, "enter": 0x1C,
    "up": 0xE048, "down": 0xE050,   # E0: extended keys
}
# ESO's default key for the mouse cursor is ".", which sits elsewhere on some keyboard layouts.
SCAN_CODES["cursor"] = user32.MapVirtualKeyW(0xBE, 0)
EXTENDED, KEY_UP, UNICODE, SCANCODE, MOUSE_MOVE = 0x1, 0x2, 0x4, 0x8, 0x1
LIVE_FOLDER = Path.home() / "Documents" / "Elder Scrolls Online" / "live"
LOAD_EVENTS = {"Load Screen - Show": "show", "Load Screen - Hide - Animation Complete": "hide"}
LOST_AFTER = 8.0
KEY_SHOWN = 1.2         # s a pressed key stays on the panel
MIN_PITCH, MAX_PITCH = 2.5, 5   # possible cell widths in pixels
SAMPLE_ROW = 3                  # cells are 8 pixels high


class _Mouse(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Keyboard(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Payload(ctypes.Union):
    _fields_ = [("mouse", _Mouse), ("keyboard", _Keyboard)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("payload", _Payload)]


def _send(event):
    user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_Input))


def _send_key(scan, flags):
    _send(_Input(1, _Payload(keyboard=_Keyboard(0, scan, flags, 0, 0))))


def _press(key, up=False):
    code = SCAN_CODES[key]
    _send_key(code & 0xFF, SCANCODE | (EXTENDED if code > 0xFF else 0) | (KEY_UP if up else 0))


def foreground_game_window():
    """Handle of the ESO window if it is in front, else None."""
    hwnd = user32.GetForegroundWindow()
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    process = kernel32.OpenProcess(0x1000, False, pid.value)
    if not process:
        return None
    try:
        name = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        kernel32.QueryFullProcessImageNameW(process, 0, name, ctypes.byref(size))
    finally:
        kernel32.CloseHandle(process)
    return hwnd if Path(name.value).name.lower() == GAME_EXE else None


def read_cells(pixels, pitch, row):
    """Sample cell centres from a BGRA image and return them as 0 or 1."""
    columns = ((np.arange(protocol.TOTAL_CELLS) + 0.5) * pitch).astype(int)
    if columns[-1] >= pixels.shape[1] or row >= pixels.shape[0]:
        return None
    return (pixels[row, columns, 1] > 127).astype(int)


def find_pitch(pixels):
    """Cell width in pixels, for setups where the UI is not drawn 1:1."""
    # Steps small enough that the last cell is still hit inside its borders.
    for pitch in [4, 3, *np.arange(MIN_PITCH, MAX_PITCH, 0.002)]:
        cells = read_cells(pixels, pitch, SAMPLE_ROW)
        if cells is not None and protocol.decode(cells, 0.0):
            return float(pitch)
    return None


class LiveGame:
    def __init__(self, stop_event=None, notify=lambda text, level="info": None):
        self._stop = stop_event or threading.Event()
        self._notify = notify
        self._held = set()
        self._screen = None
        self._pitch = None
        self._log_read = None
        self._last_press = ("", -math.inf)
        # For the panel:
        self.paused = False
        self.doing = ""         # set by whoever gives the commands
        self.frame = None       # newest one read

    def keys(self, now):
        """Keys held down, or the last one pressed."""
        held = sorted(self._held, key=lambda key: key == "shift")
        if held:
            return " + ".join(key.capitalize() for key in held)
        text, pressed = self._last_press
        return text if now - pressed < KEY_SHOWN else ""

    def _pause(self):
        if not self.paused:
            self.paused = True
            self._notify("Paused: ESO is not in front", "warning")

    # -- time ---------------------------------------------------------------
    now = staticmethod(time.perf_counter)

    def sleep(self, seconds):
        if self._stop.wait(seconds):
            raise Stopped()

    # -- state --------------------------------------------------------------
    def state(self):
        """Newest frame. Lets go of the keys while the game or the strip is away."""
        lost_since = None
        while True:
            if self._stop.is_set():
                raise Stopped()
            hwnd = foreground_game_window()
            if not hwnd:
                self.release_all()
                lost_since = None
                self._pause()
                self.sleep(0.25)
                continue
            self.paused = False
            taken = self.now()
            state = self._read(hwnd, taken)
            if state:
                self.frame = state
                return state
            lost_since = lost_since or taken
            if taken - lost_since > 0.15:
                self.release_all()
            if taken - lost_since > LOST_AFTER:
                raise BridgeLost("CrafterBridge strip not found in the top left corner of the game")

    def peek(self):
        """Newest frame, or None while there is no strip to read."""
        hwnd = foreground_game_window()
        return self._read(hwnd, self.now()) if hwnd else None

    def wait_front(self):
        while not foreground_game_window():
            self._pause()
            self.sleep(0.25)
        self.paused = False

    def on_character_list(self):
        """The game logs every screen it shows outside of the world."""
        try:
            log = (LIVE_FOLDER / "Logs" / "interface.log").read_bytes()
        except OSError:
            return False
        screens = re.findall(rb"PregameStateManager_SetState - from: \w+, to: (\w+)", log)
        return bool(screens) and screens[-1] == b"CharacterSelect"

    def loading(self):
        """Load screens that came up ("show") or went away ("hide") since the last call."""
        try:
            with open(LIVE_FOLDER / "Logs" / "interface.log", "rb") as file:
                size = file.seek(0, 2)
                if self._log_read is None or size < self._log_read:
                    self._log_read = size
                file.seek(self._log_read)
                new = file.read()
        except FileNotFoundError:
            return []
        new = new[:new.rfind(b"\n") + 1]        # leave a half-written line for later
        self._log_read += len(new)
        events = (line.partition(" ")[2] for line in new.decode("utf-8", "replace").splitlines())
        return [LOAD_EVENTS[event] for event in events if event in LOAD_EVENTS]

    def _read(self, hwnd, taken):
        if self._screen is None:  # mss handles belong to the thread that made them
            self._screen = mss.mss()
        origin = wintypes.POINT(0, 0)
        user32.ClientToScreen(hwnd, ctypes.byref(origin))
        client = wintypes.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(client))
        pitch = self._pitch or MAX_PITCH
        shot = self._screen.grab({
            "left": origin.x, "top": origin.y,
            "width": min(int(pitch * protocol.TOTAL_CELLS) + 1, client.right), "height": SAMPLE_ROW + 1})
        pixels = np.asarray(shot)
        if self._pitch is None:
            self._pitch = find_pitch(pixels)
            if self._pitch is None:
                return None
        cells = read_cells(pixels, self._pitch, SAMPLE_ROW)
        return protocol.decode(cells, taken) if cells is not None else None

    def screenshot(self, path):
        with mss.mss() as screen:
            shot = screen.grab(screen.monitors[1])
            mss.tools.to_png(shot.rgb, shot.size, output=str(path))

    # -- input --------------------------------------------------------------
    def hold(self, key):
        if key not in self._held:
            self._held.add(key)
            _press(key)

    def release(self, key):
        if key in self._held:
            self._held.discard(key)
            _press(key, up=True)

    def release_all(self):
        for key in list(self._held):
            self.release(key)

    def tap(self, key):
        self.wait_front()       # never type into another window
        self._last_press = (key.capitalize(), self.now())
        _press(key)
        try:
            self.sleep(0.04)
        finally:
            _press(key, up=True)

    def look(self, dx, dy=0):
        _send(_Input(0, _Payload(mouse=_Mouse(int(dx), int(dy), 0, MOUSE_MOVE, 0, 0))))

    def type_text(self, text):
        for char in text:
            self.wait_front()
            self._last_press = (text, self.now())
            _send_key(ord(char), UNICODE)
            _send_key(ord(char), UNICODE | KEY_UP)
            self.sleep(0.02)
