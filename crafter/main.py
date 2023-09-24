import sys
from crafter import Crafter
from engine import Engine
from pynput import keyboard

crafter = Crafter(Engine())


def on_press(key):
    if key == keyboard.Key.f9:
        crafter.start()
    if key == keyboard.Key.f8:
        crafter.stop()
    if key == keyboard.Key.f7:
        sys.exit()


listener = keyboard.Listener(on_press=on_press)
listener.start()
listener.join()
