import threading
import numpy as np
import math
from screeninfo import get_monitors

class StoppableThread(threading.Thread):
    """Thread class with a stop() method. The thread itself has to check
    regularly for the stopped() condition."""

    def __init__(self, *args, **kwargs):
        super(StoppableThread, self).__init__(*args, **kwargs)
        self._stop_event = threading.Event()

    def stop(self):
        self._stop_event.set()

    def stopped(self):
        return self._stop_event.is_set()


class RepeatedTimer(object):
    def __init__(self, interval, function, *args):
        self._timer = None
        self.interval = interval
        self.function = function
        self.args = args
        self.is_running = False
        self.start()

    def _run(self):
        self.is_running = False
        self.start()
        self.function(*self.args)

    def start(self):
        if not self.is_running:
            self._timer = threading.Timer(self.interval, self._run)
            self._timer.start()
            self.is_running = True

    def stop(self):
        self._timer.cancel()
        self.is_running = False


def angle_between(p1, p2):
    d1 = p2[0] - p1[0]
    d2 = p2[1] - p1[1]
    if d1 == 0:
        if d2 == 0:  # same points?
            deg = 0
        else:
            deg = 0 if p1[1] > p2[1] else 180
    elif d2 == 0:
        deg = 90 if p1[0] < p2[0] else 270
    else:
        deg = math.atan(d2 / d1) / np.pi * 180
        lowering = p1[1] < p2[1]
        if (lowering and deg < 0) or (not lowering and deg > 0):
            deg += 270
        else:
            deg += 90
    return deg


def distance(p1, p2):
    return round(math.dist(p1, p2), 5)


def set_origin(p1, p2):
    p2 = [p1[0] - p2[0], p1[1] - p2[1]]
    p1 = [0, 0]
    return [p1, p2]


def heading_to_angle(heading):
    return round(57.14 * heading, 2)  # 57.14 comes from 360 degree equal 6.3

def get_monitor_resolution():
    monitor = get_monitors()[0]  # Birden fazla monitör varsa ilkini alır
    return monitor.width, monitor.height