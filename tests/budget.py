"""Where the time of live runs went: py -m tests.budget logs/<run> [...]"""
import math
import sys
from collections import Counter
from pathlib import Path

for folder in sys.argv[1:]:
    rows = [line.split(" ", 5) for line in (Path(folder) / "trace.txt").read_text(encoding="utf-8").splitlines()]
    spent, walked, speeds = Counter(), 0.0, []
    for a, b in zip(rows, rows[1:]):
        dt = float(b[0]) - float(a[0])
        step = math.dist((float(a[1]), float(a[2])), (float(b[1]), float(b[2])))
        if a[4] == "hud=0":
            kind = "crafting" if "cr=1" in a[5] else "station open" if "int=2" in a[5] else "dialogs"
        else:
            kind = "walking" if step > 0.05 else "standing"
        spent[kind] += dt
        if kind == "walking" and dt < 0.2:
            walked += step
            speeds.append(step / dt)
    speeds.sort()
    print(folder, f"total {float(rows[-1][0]):.0f} s, walked {walked:.0f} m, "
          f"median speed {speeds[len(speeds) // 2]:.1f} m/s, longest gap "
          f"{max(float(b[0]) - float(a[0]) for a, b in zip(rows, rows[1:])):.1f} s")
    print("  ", ", ".join(f"{kind} {seconds:.1f} s" for kind, seconds in spent.most_common()))
