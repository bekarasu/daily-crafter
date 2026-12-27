import os
import time
import threading
import pyscreenshot as ImageGrab
import pytesseract
from PIL import ImageOps
from bot.config import TESSERACT_CMD

# Configure Tesseract just once
pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD

class ScreenReader:
    """Handles all screen capture and OCR operations."""
    def __init__(self, log_path, ui_overlay):
        self.log_path = log_path
        self.ui = ui_overlay
        self.shot_count = 0
        self.location_addon_pos = (1450, 5, 1750, 35)  # Default
        self.width = 1920
        self.height = 1080

    def set_resolution(self, width, height):
        self.width = width
        self.height = height

    def find_addon_position(self):
        """Locates the 'Location' addon on screen using OCR."""
        search_area = (int(self.width / 2), 0, int(self.width), int(self.height / 3))
        x_list, y_list = [], []
        
        print("Scanning for location addon...")
        # Try multiple times to find the text
        for _ in range(3):
            img = ImageGrab.grab(bbox=search_area)
            if img:
                # Preprocess for better OCR
                img = ImageOps.grayscale(img)
                img = ImageOps.autocontrast(img)
                img = img.point(lambda x: 0 if x < 180 else 255, "1")
                
                data = pytesseract.image_to_data(
                    img, output_type=pytesseract.Output.DICT, config="--psm 6"
                )
                
                for i, word in enumerate(data["text"]):
                    if "location" in word.lower():
                        x = data["left"][i] + search_area[0]
                        y = data["top"][i] + search_area[1]
                        x_list.append(x)
                        y_list.append(y)
        
        if x_list and y_list:
            x = int(sum(x_list) / len(x_list))
            y = int(sum(y_list) / len(y_list))
            # Adjust bbox padding based on found text position
            self.location_addon_pos = (x - 20, y - 3, x + 520, y + 25)
            print(f"Addon position set to: {self.location_addon_pos}")
            return True
        
        print("Reference text 'Location' not found on screen!")
        return False
    
    def set_thread(self, thread):
        self.thread = thread

    def read_location(self, save_screenshot=True, retry_count=0):
        """Reads coordinates and heading from screen."""
        if self.thread and self.thread.stopped():
            return None
        
        if retry_count >= 3:
            self.ui.update_status("Failed to read location after retries.", level="warning")
            return None

        try:
            self.ui.update_status("Reading from screen...")

            img = ImageGrab.grab(bbox=self.location_addon_pos)
            
            if img is None:
                raise ValueError("Failed to grab image")

            if save_screenshot and self.log_path:
                self.save_debug_screenshot(img)

            text = pytesseract.image_to_string(img)
            
            # Expected format like "Zone - 123.45, 678.90 - 3.14"
            parts = text.split("-")
            if len(parts) < 3:
                 raise ValueError("Invalid OCR format")
                 
            coords_text = parts[1].split(",")
            if len(coords_text) != 2:
                raise ValueError("Invalid coordinates format")
                
            x = float(coords_text[0].strip().replace(",", "."))
            y = float(coords_text[1].strip().replace(",", "."))
            heading = float(parts[2].strip().replace("\n", ""))
            
            self.ui.update_status("Screen read successfully")
            return [[x, y], heading]

        except Exception as e:
            time.sleep(0.5)
            return self.read_location(save_screenshot, retry_count + 1)

    def save_debug_screenshot(self, img):
        if not os.path.exists(self.log_path):
            try:
                os.makedirs(self.log_path, exist_ok=True)
            except OSError:
                return
            
        path = os.path.join(self.log_path, f"coords_{self.shot_count}.png")
        self.shot_count += 1
        # Async save
        threading.Thread(target=img.copy().save, args=(path,)).start()
