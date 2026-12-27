import threading
import time

class PauseHandler:
    def __init__(self):
        self._paused = False
        self._lock = threading.Lock()

    def pause(self):
        with self._lock:
            self._paused = True

    def resume(self):
        with self._lock:
            self._paused = False

    def is_paused(self):
        with self._lock:
            return self._paused
            
    def wait_if_paused(self):
        while self.is_paused():
            time.sleep(0.1)
