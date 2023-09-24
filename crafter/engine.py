from pynput import keyboard, mouse
import utils
import pyscreenshot as ImageGrab
import pytesseract
import time
import json
import os
import math
import datetime
import os

import threading

mse = mouse.Controller()
kb = keyboard.Controller()
path_to_tesseract = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


# todo move to constant
class MOVEMENETS:
    Left = "a"
    Right = "d"
    Forward = "w"
    Backward = "s"


# todo move to constant
class RESOLUTION:
    FULLHD = "fullhd"


class Engine:
    logTxt = ""
    logPath = ""
    shot_count = 0
    started_time = None
    turn_thread = None
    move_thread = None
    ESOLocatePos = [1133, 3]

    def __init__(self):
        now = datetime.datetime.now()
        date_str = now.strftime("%Y%m%d%H%M%S")
        self.logPath = "./logs/" + date_str + "/"
        os.mkdir(self.logPath)

    def set_thread(self, thread):
        self.thread = thread

    def set_resolution(self, resolution):
        self.resolution = resolution

    def set_log(self, log):
        self.logTxt += (
            "Time: "
            + str(time.time() - self.started_time)
            + " Log: "
            + log
            + "Current Screenshot Count: "
            + str(self.shot_count)
            + "\n"
        )

    def save_log(self):
        text_file = open(self.logPath + "result.txt", "w")
        text_file.write(self.logTxt)
        text_file.close()
        self.logTxt = ""

    def start(self):
        self.started_time = time.time()
        self.shot_count = 0
        # todo summerset should be parametric
        f = open(os.getcwd() + "/scenerios/summerset.json")
        data = json.load(f)
        print("\ncrafting started")

        for move in data:
            self.set_log(json.dumps(move))

            if move["action"] == "calibrate":
                self.calibrate()
                continue
            if move["action"] == "move":
                self.move_char(move["direction"], move["duration"])
                self.take_screenshot()
                continue
            if move["action"] == "goto":
                for i in range(0, len(move["coords"])):
                    coord = move["coords"][i]
                    self.go_to(coord)
                    self.take_screenshot()
                continue
            if move["action"] == "check_coords":
                self.check_coords(False)
                continue
            if move["action"] == "rotate":
                try:
                    left = move["left"]
                except:
                    left = False

                self.rotate_char(move["angle"], left)
                self.take_screenshot()
                continue
            if move["action"] == "rotate_raw":
                self.turn_char_raw(move["pos"])
                continue
            if move["action"] == "enter":
                try:
                    wait_time = move["wait_time"]
                except:
                    wait_time = 5

                self.enter_station(wait_time)
                continue
            print("Invalid movement")

        print("\ncrafting completed...")
        self.save_log()

    def enter_station(self, station_duration=5):
        if self.thread.stopped() == False:
            kb.tap("e")
            time.sleep(station_duration)
            kb.tap(keyboard.Key.esc)
            time.sleep(0.5)

    def move_char(self, key, duration):
        if self.thread.stopped() == False:
            kb.press(key)
            time.sleep(duration)
            kb.release(key)
            time.sleep(0.05)
            self.check_coords()

    def go_to(self, target, current=None):
        if self.thread.stopped() == False:
            if current == None:
                location = self.check_coords()
            else:
                location = current
            heading = location[1]
            current = location[0]
            angle = utils.angle_between(current, target)
            speed = 0.88
            distance = utils.distance(current, target)
            duration = speed * distance
            perpective_angle = round(
                57.14 * heading, 2
            )  # 57.14 comes from 360 degree equal 6.3
            rotateAngle = (angle + perpective_angle) % 360

            logTxt = "distance: {} duration: {} angle: {} heading: {} pAngle: {} rAngle: {}".format(
                distance,
                duration,
                angle,
                heading,
                perpective_angle,
                rotateAngle,
            )

            self.set_log(logTxt)

            self.rotate_char_by_angle(rotateAngle)
            self.move_char(MOVEMENETS.Forward, duration)
            currentLoc = self.check_coords()
            currentDis = utils.distance(currentLoc[0], target)
            print("currentDis: {}".format(currentDis))
            if currentDis > 0.5:
                self.go_to(target, currentLoc)

    def rotate_char_by_angle(self, angle):
        if self.thread.stopped() == False:
            rotate_by = 4
            rotate_times = math.ceil(2.15 * math.ceil(angle))  # 2.15 comes from 790/360
            if angle < 0:
                rotate_by *= -1

            for _ in range(abs(rotate_times)):
                mse.move(rotate_by, 0)
                time.sleep(0.005)

    def rotate_char(self, angle, left=False):
        if self.thread.stopped() == False:
            rotate_by = 30
            rotate_times = int(angle / 3.46153)
            if left:
                rotate_by *= -1

            for _ in range(abs(rotate_times)):
                mse.move(rotate_by, 0)
                time.sleep(0.04)

    def take_screenshot(self):
        if self.thread.stopped() == False:
            self.shot_count += 1
            img = ImageGrab.grab(bbox=(0, 0, 1920, 1080))

            img.save(self.logPath + str(self.shot_count) + ".png")

    def turn_char_raw(self, pos):
        # unfinished
        if self.thread.stopped() == False:
            for i in range(len(pos)):
                item = pos[i]["pos"]
                mse.move((item[0] - 960) * 1.1, (item[1] - 540) * 1.1)
                time.sleep(0.01)

    def look_vertical_char(self, angle, down=False):
        if self.thread.stopped() == False:
            rotate_by = 30
            rotate_times = int(angle / 3.46153)
            if down:
                rotate_by *= -1

            for _ in range(abs(rotate_times)):
                mse.move(0, rotate_by)
                time.sleep(0.02)

    def ride_unride_mount(self):
        if self.thread.stopped() == False:
            kb.tap("h")

    def activate_sprint(self):
        if self.thread.stopped() == False:
            kb.press(keyboard.Key.shift)

    def deactivate_sprint(self):
        if self.thread.stopped() == False:
            kb.release(keyboard.Key.shift)

    def check_coords(self, logResult=True):
        if self.thread.stopped() == False:
            img = ImageGrab.grab(
                bbox=(
                    self.ESOLocatePos[0],
                    self.ESOLocatePos[1],
                    self.ESOLocatePos[0] + 250,
                    self.ESOLocatePos[1] + 30,
                )
            )
            pytesseract.pytesseract.tesseract_cmd = path_to_tesseract
            text = pytesseract.image_to_string(img)

            location = text.split("-")
            coordString = location[0]
            coords = coordString.split(",")

            for i in range(0, len(coords)):
                coords[i] = coords[i].replace(",", "")
                coords[i] = coords[i].replace(" ", "")
                coords[i] = coords[i].replace("\\n", "")
                try:
                    coords[i] = float(coords[i])
                except:
                    print("cant convert coords")
                    coords[i] = 0.00

            try:
                heading = location[1]
                heading = float(heading.replace(" ", ""))
            except:
                print("cant convert heading")
                heading = 0.00

            if logResult:
                self.set_log(json.dumps(coords))

            return [coords, heading]

    def calibrate(self):
        print("\ncalibrating...")
        mse.scroll(0, -1000)
        time.sleep(1)
        self.look_vertical_char(30)
        time.sleep(0.5)
        print("calibrating is done\n")
