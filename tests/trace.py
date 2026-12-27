"""Prints one simulated run: py -m tests.trace [seed]"""
import sys

from tests.test_pilot import alinor, run

game = alinor(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
left, lines = run(game)
print("\n".join(lines), "\nleft:", left, "time:", round(game.now()), "s")
