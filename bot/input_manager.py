from pynput import keyboard, mouse
from pynput.keyboard import Key

class InputManager:
    """
    Static class to manage inputs.
    Decouples hardcoded keys from logic.
    Handles keyboard and mouse control.
    """
    _kb = keyboard.Controller()
    _mse = mouse.Controller()

    # Movements
    FORWARD = 'w'
    BACKWARD = 's'
    LEFT = 'a'
    RIGHT = 'd'
    
    # Mouse
    MOUSE_LEFT = mouse.Button.left
    MOUSE_RIGHT = mouse.Button.right
    MOUSE_MIDDLE = mouse.Button.middle

    # Actions
    INTERACT = 'e'
    JUMP = Key.space
    SPRINT = Key.shift
    CROUCH = Key.ctrl_l
    
    # Combat
    ABILITY_1 = '1'
    ABILITY_2 = '2'
    ABILITY_3 = '3'
    ABILITY_4 = '4'
    ABILITY_5 = '5'
    ULTIMATE = 'r'
    SWAP_WEAPON = '`'
    
    # UI
    INVENTORY = 'i'
    CHARACTER = 'c'
    SKILLS = 'k'
    MAP = 'm'
    JOURNAL = 'j'
    GROUP = 'p'
    ALT_INTERACT = Key.alt_l
    ESC = Key.esc
    ENTER = Key.enter
    
    @staticmethod
    def get_movement_keys():
        return [InputManager.FORWARD, InputManager.BACKWARD, InputManager.LEFT, InputManager.RIGHT]

    # --- Keyboard Methods ---
    @staticmethod
    def press(key):
        InputManager._kb.press(key)

    @staticmethod
    def release(key):
        InputManager._kb.release(key)

    @staticmethod
    def tap(key):
        InputManager._kb.tap(key)
    
    @staticmethod
    def type(text):
        InputManager._kb.type(text)

    # --- Mouse Methods ---
    @staticmethod
    def mouse_move_relative(x, y):
        """Moves mouse relative to current position"""
        InputManager._mse.move(x, y)

    @staticmethod
    def mouse_set_position(x, y):
        """Sets absolute mouse position"""
        InputManager._mse.position = (x, y)

    @staticmethod
    def mouse_get_position():
        """Returns (x, y)"""
        return InputManager._mse.position

    @staticmethod
    def mouse_click(button, count=1):
        InputManager._mse.click(button, count)
        
    @staticmethod
    def mouse_scroll(x, y):
        InputManager._mse.scroll(x, y)

    
    
