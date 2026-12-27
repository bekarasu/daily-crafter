import sys
from bot.bot import Bot
from pynput import keyboard

bot = Bot()

def on_press(key):
    if key == keyboard.Key.f9:
        bot.start()
    if key == keyboard.Key.f8:
        bot.stop()
    if key == keyboard.Key.f7:
        sys.exit()


listener = keyboard.Listener(on_press=on_press)
listener.start()
listener.join()
