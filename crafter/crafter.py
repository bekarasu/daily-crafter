from engine import Engine, RESOLUTION
from pynput import keyboard
from utils import StoppableThread


class Crafter:
    def __init__(self, engine: Engine):
        self.engine = engine
        self.thread = None
        self.kb = keyboard.Controller()

    def start(self):
        print("crafter starting...")
        self.thread = StoppableThread(target=self.engine.start)
        self.engine.set_thread(self.thread)
        self.engine.set_resolution(RESOLUTION.FULLHD)
        self.thread.start()
        print("crafter started\n")
        # todo add detect if user is in game foreground or not 

    def stop(self):
        print("\ncrafter stopping...")

        if self.thread == None:
            print("none thread started")
            return

        self.kb.release("w")
        self.kb.release("a")
        self.kb.release("s")
        self.kb.release("d")
        self.kb.release(keyboard.Key.shift)
        self.thread.stop()
        self.thread.join()
        self.thread = None
        self.engine.set_thread(self.thread)
        self.engine.save_log()

        print("crafter stopped")
