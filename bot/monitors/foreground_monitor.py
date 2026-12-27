import time
import threading
import psutil
import pygetwindow as gw

class ForegroundMonitor:
    def __init__(self, stop_callback, ui):
        self._stop_callback = stop_callback
        self.ui = ui
        self._monitoring = False
        self._monitor_thread = None

    def start_monitoring(self):
        if not self.is_eso_open_and_foreground():
            print("eso not open or not in foreground")
            # The original code printed this but continued execution

        self._monitoring = True
        self._monitor_thread = threading.Thread(
            target=self._monitor_loop, daemon=True
        )
        self._monitor_thread.start()

    def stop_monitoring(self):
        self._monitoring = False
        if self._monitor_thread and self._monitor_thread.is_alive():
            # Standard thread behavior, loop check flag
            pass 
        self._monitor_thread = None

    def _monitor_loop(self):
        while self._monitoring:
            if not self.is_eso_open_and_foreground():
                if self.ui:
                    self.ui.update_status("ESO not in foreground. Bot stopped.")
                if self._stop_callback:
                    self._stop_callback()
                break
            time.sleep(1)

    @staticmethod
    def is_eso_open_and_foreground():
        # Check if the ESO process is running
        eso_process_name = "eso64.exe"  # Adjust if needed
        try:
            eso_running = any(proc.name().lower() == eso_process_name for proc in psutil.process_iter())
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            eso_running = False

        if not eso_running:
            return False

        # Check if the ESO window is in the foreground
        eso_window_title = "Elder Scrolls Online"  # Adjust if needed
        try:
            active_window = gw.getActiveWindow()
            if active_window and eso_window_title in active_window.title:
                return True
        except Exception:
            pass

        return False
