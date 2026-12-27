"""Layout of the cell strip drawn by addon/CrafterBridge. Keep both in step."""
import math
from dataclasses import dataclass

MAGIC = 0xE50C7A
VERSION = 4
TARGET_BYTES = 32
PAYLOAD_CELLS = 600
CHECKSUM_CELLS = 16
TOTAL_CELLS = PAYLOAD_CELLS + CHECKSUM_CELLS
CHECKSUM_MOD = 65521
FRACTION = 16777215
TWO_PI = 2 * math.pi

FIELDS = (
    ("magic", 24), ("version", 8), ("seq", 8), ("zone", 16),
    ("x", 24), ("y", 24), ("z", 24), ("heading", 16), ("flags", 16),
    ("station", 4), ("interaction", 4), ("writs", 16), ("free_slots", 8),
    ("map_id", 16), ("map_x", 24), ("map_z", 24), ("map_sx", 24), ("map_sz", 24),
    ("stamina", 8), ("character", 32), ("target", TARGET_BYTES * 8),
)

FLAG_NAMES = (
    "hud", "hud_cursor", "ui_mode", "moving", "combat", "dead", "mounted",
    "crafting", "has_target", "target_blocked", "target_criminal", "helper_ready", "certified",
    "logging_out",
)

CRAFTS = {
    1: "Blacksmithing", 2: "Clothing", 3: "Enchanting", 4: "Alchemy",
    5: "Provisioning", 6: "Woodworking", 7: "Jewelry",
}
WRIT_NONE, WRIT_CRAFT, WRIT_READY = 0, 1, 2
IDLE, TALKING, CRAFTING, LOOTING, OTHER = 0, 1, 2, 3, 4


@dataclass(frozen=True)
class GameState:
    """One decoded frame. Positions are metres, angles radians."""
    t: float
    seq: int = 0
    zone: int = 0
    x: float = 0.0          # east
    y: float = 0.0          # up
    z: float = 0.0          # south
    bearing: float = 0.0    # camera direction, clockwise from north
    station: int = 0        # craft id of the open crafting station
    interaction: int = IDLE
    writs: tuple = (0,) * 8  # indexed by craft id, slot 0 unused
    free_slots: int = 0
    map_id: int = 0
    map_x: float = 0.0
    map_z: float = 0.0
    map_sx: float = 0.0     # map units per metre
    map_sz: float = 0.0
    stamina: float = 1.0
    character: int = 0      # last nine digits of the character id
    target: str = ""
    hud: bool = True
    hud_cursor: bool = False
    ui_mode: bool = False
    moving: bool = False
    combat: bool = False
    dead: bool = False
    mounted: bool = False
    crafting: bool = False
    has_target: bool = False
    target_blocked: bool = False
    target_criminal: bool = False
    helper_ready: bool = True
    logging_out: bool = False   # counting down
    certified: bool = True  # knows at least one craft that gives daily writs

    @property
    def pos(self):
        return (self.x, self.z)


def checksum(cells):
    value = 0
    for cell in cells:
        value = (value * 33 + int(cell) + 1) % CHECKSUM_MOD
    return value


def _to_int(cells):
    value = 0
    for cell in cells:
        value = value << 1 | int(cell)
    return value


MAGIC_CELLS = tuple(MAGIC >> shift & 1 for shift in range(23, -1, -1))


def decode(cells, t):
    """Turn cell values (0 or 1) into a GameState, or None if the strip is not intact."""
    if len(cells) != TOTAL_CELLS or tuple(int(c) for c in cells[:len(MAGIC_CELLS)]) != MAGIC_CELLS:
        return None
    payload = cells[:PAYLOAD_CELLS]
    if checksum(payload) != _to_int(cells[PAYLOAD_CELLS:]):
        return None

    bits, left, raw = _to_int(payload), PAYLOAD_CELLS, {}
    for name, width in FIELDS:
        left -= width
        raw[name] = bits >> left & (1 << width) - 1
    if raw["version"] != VERSION:
        raise RuntimeError(
            f"CrafterBridge addon version {raw['version']} does not match {VERSION}; "
            "run install_addon.py and /reloadui")

    writs = (0,) + tuple(raw["writs"] >> 16 - 2 * craft & 3 for craft in range(1, 8))
    flags = {name: bool(raw["flags"] >> bit & 1) for bit, name in enumerate(FLAG_NAMES)}
    target = raw["target"].to_bytes(TARGET_BYTES, "big").split(b"\0")[0]
    return GameState(
        t=t, seq=raw["seq"], zone=raw["zone"],
        x=raw["x"] / 100, y=(raw["y"] - 8388608) / 100, z=raw["z"] / 100,
        bearing=-raw["heading"] / 65536 * TWO_PI % TWO_PI,
        station=raw["station"], interaction=raw["interaction"], writs=writs,
        free_slots=raw["free_slots"], map_id=raw["map_id"],
        map_x=raw["map_x"] / FRACTION, map_z=raw["map_z"] / FRACTION,
        map_sx=raw["map_sx"] / FRACTION / 10, map_sz=raw["map_sz"] / FRACTION / 10,
        stamina=raw["stamina"] / 255, character=raw["character"], target=target.decode("utf-8", "ignore"), **flags)
