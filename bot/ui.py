import tkinter as tk
import threading

class StatusOverlay:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        # Singleton pattern to ensure only one overlay exists
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(StatusOverlay, cls).__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self):
        if  self._initialized:
            return
            
        self._initialized = True
        self.root = None
        self.label_var = None
        self.label = None
        self.thread = threading.Thread(target=self._run_ui, daemon=True)
        self.thread.start()

    def _run_ui(self):
        self.root = tk.Tk()
        self.root.title("Bot Overlay")
        # Position: Top left corner, decent size
        self.root.geometry("400x60+20+20") 
        self.root.overrideredirect(True) # Remove windows decorations (title bar, etc)
        self.root.attributes('-topmost', True) # Keep always on top
        self.root.configure(bg='#222222')
        self.root.attributes('-alpha', 0.8) # Slight transparency

        self.label_var = tk.StringVar()
        self.label_var.set("Bot Ready")

        self.label = tk.Label(
            self.root, 
            textvariable=self.label_var, 
            fg='#00ff00', 
            bg='#222222', 
            font=('Consolas', 10, 'bold'),
            justify=tk.LEFT,
            wraplength=380
        )
        self.label.pack(expand=True, fill='both', padx=10, pady=5)
        
        # Drag functionality
        self.root.bind("<ButtonPress-1>", self.start_move)
        self.root.bind("<ButtonRelease-1>", self.stop_move)
        self.root.bind("<B1-Motion>", self.do_move)

        self.root.mainloop()

    def start_move(self, event):
        self.root.x = event.x
        self.root.y = event.y

    def stop_move(self, event):
        self.root.x = None
        self.root.y = None

    def do_move(self, event):
        deltax = event.x - self.root.x
        deltay = event.y - self.root.y
        x = self.root.winfo_x() + deltax
        y = self.root.winfo_y() + deltay
        self.root.geometry(f"+{x}+{y}")

    def update_status(self, text, level="info"):
        colors = {
            "info": "#00ff00",    # Green
            "warning": "#ffff00",  # Yellow
            "error": "#ff4444"     # Red
        }
        color = colors.get(level, level) # check if level is a color hex, otherwise fallback to level (which might be invalid, so maybe default to green if not found?)
        # Better safe approach:
        if level not in colors:
             # Assume it's a valid tk color if not in our map, or default to green
             if not level.startswith('#') and level not in ['red', 'yellow', 'green', 'white', 'black', 'blue']:
                 color = "#00ff00"
             else:
                 color = level
        else:
            color = colors[level]

        if self.root and self.label_var:
            # Thread-safe update
            def _update():
                self.label_var.set(text)
                if self.label:
                    self.label.config(fg=color)
            self.root.after(0, _update)
    
    def close(self):
        if self.root:
            self.root.after(0, self.root.destroy)
