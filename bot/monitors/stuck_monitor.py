import time
import bot.utils
from bot.pause_handler import PauseHandler
from bot.utils import StoppableThread
from bot.input_manager import InputManager

class StuckMonitor:
    def __init__(self, navigation_controller, screen_reader, pause_handler):
        self.nav = navigation_controller
        self.screen = screen_reader
        self.monitor_thread = None
        self.is_active = False
        self.last_check_time = 0
        self.last_known_location = None
        
        # Handler to pause/resume the main thread logic
        # Should have .pause() and .resume() methods
        self.pause_handler = pause_handler

    def start(self):
        self.is_active = True
        self.monitor_thread = StoppableThread(target=self._stuck_check_loop)
        self.monitor_thread.daemon = True
        self.monitor_thread.start()

    def stop(self):
        self.is_active = False
        if self.monitor_thread:
            self.monitor_thread.stop()
            self.monitor_thread.join()
            self.monitor_thread = None

    def _stuck_check_loop(self):
        print("Background stuck monitor started.")
        while self.is_active:
            # Only check if we are supposed to be moving
            # And ensure we are not already paused (handling a stuck situation)
            if self.nav.is_moving and not self.pause_handler.is_paused():
                now = time.time()
                if now - self.last_check_time > 2.0:
                    self._check_stuck_state()
                    self.last_check_time = now
            else:
                self.last_check_time = time.time()
                # Update known location so we don't compare against old data when we start moving
                loc = self.screen.read_location(save_screenshot=False)
                if loc: self.last_known_location = loc
            
            time.sleep(1.5)

    def _check_stuck_state(self):
        curr_loc_data = self.screen.read_location(save_screenshot=False)
        if not curr_loc_data or not self.last_known_location:
            self.last_known_location = curr_loc_data
            return

        curr_coords = curr_loc_data[0]
        curr_heading = curr_loc_data[1]
        
        last_coords = self.last_known_location[0]
        last_heading = self.last_known_location[1]
        
        dist = bot.utils.distance(curr_coords, last_coords)
        heading_diff = abs(curr_heading - last_heading)
        
        # No position change and no rotation
        if dist < 0.05 and heading_diff < 0.05:
            print(f"BACKGROUND STUCK! Dist: {dist:.4f}, HeadingDiff: {heading_diff:.4f}")
            self.trigger_emergency_protocol()
        
        self.last_known_location = curr_loc_data

    def trigger_emergency_protocol(self):
        self.pause_handler.pause()
        
        # We manually reset moving state on nav to prevent check loop recursion
        self.nav.is_moving = False 
        
        try:
            self.nav.run_emergency_unstuck()
        finally:
            self.pause_handler.resume()
