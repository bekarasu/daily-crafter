"""Where the files are, for the script as well as for the single exe."""
import sys
from pathlib import Path

_PROJECT = Path(__file__).resolve().parent.parent
FROZEN = getattr(sys, "frozen", False)
# What comes with the bot. The exe unpacks it to a temporary folder that is gone after each run.
SHIPPED = Path(sys._MEIPASS) if FROZEN else _PROJECT
# What the bot writes: next to the exe.
HOME = Path(sys.executable).resolve().parent if FROZEN else _PROJECT


def own_route(name):
    return HOME / "routes" / f"{name}.json"


def route_file(name):
    """A route recorded here goes before one that came with the exe."""
    own = own_route(name)
    return own if own.exists() else SHIPPED / "routes" / f"{name}.json"
