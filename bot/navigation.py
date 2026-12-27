import time
import math
import bot.utils
from bot.input_manager import InputManager

class Navigation:
    def __init__(self, screen_reader, check_stop_callback=None, log_callback=None):
        self.screen = screen_reader
        self.check_stop = check_stop_callback
        self.log_callback = log_callback
        
        # State
        self.is_moving = False
        self.char_speed = 0.75
        self.angle_multiplier = 2.15
        self.rotate_by = 4

    def set_resolution_params(self, width, height):
        if width == 1920 and height == 1080:
            self.angle_multiplier = 2.15
            self.rotate_by = 4
        elif width == 2560 and height == 1440:
            self.angle_multiplier = 2.0
            self.rotate_by = 5
        else:
            print(f"Warning: Untested resolution {width}x{height}")

    def should_stop(self):
        if self.check_stop and self.check_stop():
            return True
        return False

    def log(self, msg):
        if self.log_callback:
            self.log_callback(msg)

    def move_char(self, key, duration):
        if self.should_stop(): return
        
        self.is_moving = True
        InputManager.press(key)
        time.sleep(duration)
        InputManager.release(key)
        self.is_moving = False
        time.sleep(0.05)

    def rotate_char(self, angle):
        """Rotates character by angle degrees."""
        if self.should_stop(): return

        direction_mult = self.rotate_by if angle >= 0 else -self.rotate_by
        
        total_steps = abs(angle) * self.angle_multiplier
        steps = math.ceil(total_steps)

        for _ in range(steps):
             if self.should_stop(): break
             InputManager.mouse_move_relative(direction_mult, 0)
             time.sleep(0.005)

    def enter_station(self, target_heading, duration, dont_exit):
        if self.should_stop(): return
        
        current_loc = self.screen.read_location()
        if not current_loc: return

        current_heading = current_loc[1]
        
        # Calculate rotation needed
        diff_angle = bot.utils.heading_to_angle(current_heading - target_heading)
        self.rotate_char(diff_angle)
        
        # Nudge forward
        InputManager.press(InputManager.FORWARD)
        time.sleep(0.02)
        InputManager.release(InputManager.FORWARD)
        
        # Interact
        InputManager.tap(InputManager.INTERACT)
        time.sleep(duration)
        
        if not dont_exit:
            InputManager.tap(InputManager.ESC)
        time.sleep(0.5)

    def go_to_coordinate(self, target, current_loc=None, precise=False, attempt=0):
        if self.should_stop(): return
        if attempt > 4:
            print("Max movement attempts reached. Skipping.")
            return

        if current_loc is None:
            current_loc = self.screen.read_location()
            if not current_loc: return

        coords = current_loc[0]
        heading = current_loc[1]

        # Calculate navigation
        angle_to_target = bot.utils.angle_between(coords, target)
        dist_to_target = bot.utils.distance(coords, target)
        
        move_duration = self.char_speed * dist_to_target
        perspective_angle = bot.utils.heading_to_angle(heading)
        
        # The rotation needed relative to current facing
        rotate_angle = (angle_to_target + perspective_angle) % 360
        if rotate_angle > 180: rotate_angle -= 360
        
        log_txt = f"Dist: {dist_to_target:.2f}, Rot: {rotate_angle:.2f}, Dur: {move_duration:.2f}"
        self.log(log_txt)
        
        self.rotate_char(rotate_angle)
        self.move_char(InputManager.FORWARD, move_duration)

        # Verification step
        new_loc = self.screen.read_location()
        if new_loc:
            dist_moved = bot.utils.distance(coords, new_loc[0])
            
            # Stuck check during active move
            if move_duration > 0.5 and dist_moved < 0.05:
                print(f"Movement blocked detected! Attempt {attempt}")
                self.run_unstuck_routine()
                # Reset speed to default if calibration was bad or stuck
                self.char_speed = 0.75 
                self.go_to_coordinate(target, None, precise, attempt + 1)
                return

            if dist_moved > 0:
                # Adjust speed based on actual distance covered (Auto-calibration on the fly)
                self.char_speed = move_duration / dist_moved

            remaining_dist = bot.utils.distance(new_loc[0], target)
            threshold = 0.2 if precise else 1.0
            
            if remaining_dist > threshold:
                self.go_to_coordinate(target, new_loc, precise, 0) # Reset attempts on successful move

    def run_unstuck_routine(self):
        print("Executing standard unstuck maneuver...")
        self.move_char(InputManager.BACKWARD, 0.5)
        time.sleep(0.2)
        self.move_char(InputManager.RIGHT, 0.5)
        time.sleep(0.2)

    def run_emergency_unstuck(self):
        print("Taking control for EMERGENCY unstuck...")
        # Force stop excessive inputs
        InputManager.release(InputManager.FORWARD)
        
        self.rotate_char(90)
        
        InputManager.press(InputManager.FORWARD)
        time.sleep(1.0)
        InputManager.release(InputManager.FORWARD)
        print("Emergency unstuck done.")

    def calibrate_rotation(self, iterations=5, known_angle=15):
        print("\nStarting rotation calibration...")
        initial = self.screen.read_location()
        if not initial:
            print("Cannot calibrate: Location read failed.")
            return

        current_heading_val = initial[1]
        results = []

        for i in range(iterations):
            if self.should_stop(): break
            
            self.rotate_char(known_angle)
            time.sleep(0.05)
            
            new_loc = self.screen.read_location()
            if not new_loc: continue
            
            new_heading_val = new_loc[1]
            
            # Calculate difference accounting for 6.30 wrap
            diff = current_heading_val - new_heading_val
            deg_diff = diff * (360 / 6.30)
            
            results.append(deg_diff)
            current_heading_val = new_heading_val
            print(f"Trial {i+1}: Measured {deg_diff:.2f} deg")

        if results:
            avg = sum(results) / len(results)
            if avg != 0:
                correction = known_angle / avg
                self.angle_multiplier *= correction
                print(f"Calibration complete. New multiplier: {self.angle_multiplier:.4f}")
