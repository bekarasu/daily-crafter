import time
import json
import os
import datetime
import traceback

from bot.input_manager import InputManager
from bot.screen_reader import ScreenReader
from bot.navigation import Navigation
from bot.monitors.stuck_monitor import StuckMonitor
from bot.pause_handler import PauseHandler

# Main Orchestrator
class CrafterEngine:
    def __init__(self, ui):
        self.ui = ui
        # Logging Setup
        now = datetime.datetime.now()
        self.log_run_id = now.strftime('%Y%m%d%H%M%S')
        self.log_path = f"./logs/{self.log_run_id}/"
        self.session_log = []
        self.started_time = 0

        # Components
        self.pause_handler = PauseHandler()
        self.screen = ScreenReader(self.log_path, self.ui)
        self.thread = None  # Controls the main loop stop (from UI)
        
        # Navigation Controller
        self.nav = Navigation(
            self.screen, 
            check_stop_callback=self.should_stop,
            log_callback=self.log
        )
        
        # Background Monitor
        self.monitor = StuckMonitor(
            self.nav, 
            self.screen, 
            pause_handler=self.pause_handler
        )

    def set_thread(self, thread):
        """Sets the control thread object to check for stop signals."""
        self.thread = thread
        self.screen.set_thread(thread)

    def set_resolution(self, width, height):
        self.screen.set_resolution(width, height)
        self.nav.set_resolution_params(width, height)

    def log(self, message):
        elapsed = time.time() - self.started_time if self.started_time else 0
        entry = f"Time: {elapsed:.2f} Log: {message}"
        self.session_log.append(entry)

    def save_logs(self):
        if not os.path.exists(self.log_path):
            os.makedirs(self.log_path, exist_ok=True)
        with open(os.path.join(self.log_path, "result.txt"), "w") as f:
            f.write("\n".join(self.session_log))
        self.session_log = []

    def start(self):
        self.started_time = time.time()
        self.session_log = []
        
        json_path = os.path.join(os.getcwd(), "scenerios", "summerset.json")
        if not os.path.exists(json_path):
            print("Scenario file not found!")
            self.ui.update_status("Error: Scenario missing")
            return

        with open(json_path, "r") as f:
            actions = json.load(f)

        print("\nCrafting started...")
        self.monitor.start()

        try:
            for action_data in actions:
                if self.should_stop():
                    break
                
                # Check for pause (unstuck routine)
                self.pause_handler.wait_if_paused()

                self.execute_action(action_data)
        
        except Exception as e:
            print(f"Runtime error: {e}")
            traceback.print_exc()
        finally:
            self.monitor.stop()
            self.save_logs()
            self.ui.update_status("Crafting Completed")
            print("\nCrafting completed.")
            
    def stop(self):
        self.save_logs()
        InputManager.release(InputManager.FORWARD)
        InputManager.release(InputManager.LEFT)
        InputManager.release(InputManager.BACKWARD)
        InputManager.release(InputManager.RIGHT)
        InputManager.release(InputManager.SPRINT)
        self.monitor.stop()

    def should_stop(self):
        if self.thread and self.thread.stopped():
            # Only print once or handle gracefully, 
            # ideally the UI handles the "Stopping" status
            return True
        return False

    def execute_action(self, data):
        action_type = data.get("action")
        self.log(json.dumps(data))
        
        status_msg = f"Action: {action_type}"
        if "coords" in data and data["coords"]:
            status_msg += f"\nTarget: {data['coords'][-1]}"
        self.ui.update_status(status_msg)

        # Dispatcher
        if action_type == "calibrate":
            self.nav.calibrate_rotation()
        elif action_type == "move":
            self.nav.move_char(data["direction"], data["duration"])
        elif action_type == "goto":
            precise = data.get("precise", False)
            for coord in data.get("coords", []):
                self.nav.go_to_coordinate(coord, precise=precise)
        elif action_type == "enter":
            wait_time = data.get("wait_time", 5)
            dont_exit = data.get("dont_exit", False)
            self.nav.enter_station(data["heading"], wait_time, dont_exit)
        elif action_type == "logout":
            self._handle_logout()
        else:
            print(f"Unknown action: {action_type}")

    def _handle_logout(self):
        InputManager.tap(InputManager.ENTER)
        time.sleep(0.2)
        InputManager._kb.type("/logout")
        time.sleep(0.2)
        InputManager.tap(InputManager.ENTER)
