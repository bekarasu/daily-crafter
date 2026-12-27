"""Copies the CrafterBridge addon into the ESO AddOns folder."""
import shutil

from pilot.game import LIVE_FOLDER
from pilot.paths import SHIPPED

SOURCE = SHIPPED / "addon" / "CrafterBridge"
ADDONS = LIVE_FOLDER / "AddOns"


def install():
    """Returns what to tell the user."""
    if not ADDONS.is_dir():
        return f"ESO AddOns folder not found: {ADDONS}"
    target = ADDONS / SOURCE.name
    shutil.copytree(SOURCE, target, dirs_exist_ok=True)
    return (f"Installed to {target}\n"
            "Restart ESO after the first install. After updates log out to the character list and back in.")


if __name__ == "__main__":
    print(install())
