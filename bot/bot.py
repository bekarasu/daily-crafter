import sys
import time
from bot.crafter_engine import CrafterEngine
from bot.ui import StatusOverlay
from bot.monitors.foreground_monitor import ForegroundMonitor
from bot.utils import (
    StoppableThread,
    get_monitor_resolution,
)


class Bot:
    def __init__(self):
        ui = StatusOverlay()
        self.ui = ui
        self.engine = CrafterEngine(self.ui)
        self.main_thread = None
        # Foreground monitor replaces internal thread
        self.foreground_monitor = ForegroundMonitor(self.stop, self.ui)

    def start(self):
        self.ui.update_status("Bot is starting...")
        self.main_thread = StoppableThread(target=self.engine.start)
        self.engine.set_thread(self.main_thread)
        width, height = get_monitor_resolution()
        self.engine.set_resolution(width=width, height=height)
        self.main_thread.start()

        self.foreground_monitor.start_monitoring()

    def stop(self):
        self.ui.update_status("Bot is stopping...")

        self.foreground_monitor.stop_monitoring()

        try:
            self.engine.should_stop() # Trigger engine stop if possible, though thread.stop() handles loop
            self.main_thread.stop()
            self.main_thread.join()
            self.main_thread = None
            self.engine.set_thread(self.main_thread)
        except Exception as e:
            self.ui.update_status(f"Error during stop. Terminating...", level="error")
            time.sleep(2)
            sys.exit(1)
        finally:
            self.main_thread = None
            self.engine.set_thread(self.main_thread)
            self.ui.update_status("Bot has stopped.")
