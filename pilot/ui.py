"""Always-on-top panel. It never takes the focus from the game, not even when it is clicked."""
import ctypes
import threading
import time
import tkinter as tk
from tkinter import font

from .protocol import CRAFTS
from .status import DONE, EXCLUDED, LEFT, NOW, SKIPPED, TODO, UNKNOWN

WIDTH, LEFT_EDGE, TOP = 310, 10, 205    # at 100 % scaling; below the strip and the usual FPS overlays
REFRESH_MS = 120
BACK, RAISED = "#14171c", "#232830"
TEXT, DIM, GREEN, AMBER, BLUE, RED = "#e8eaed", "#8d95a0", "#5fd38d", "#f2c14e", "#6cb6ff", "#ff7b72"
PHASES = {"ready": DIM, "running": GREEN, "finished": GREEN, "stopped": AMBER, "failed": RED}
LEVELS = {"info": TEXT, "warning": AMBER, "error": RED}
ROWS = {TODO: ("○", TEXT), NOW: ("▶", BLUE), DONE: ("✓", GREEN), LEFT: ("!", RED), SKIPPED: ("–", DIM),
        EXCLUDED: ("✕", DIM), UNKNOWN: ("?", AMBER)}
WRITS = {"none": ("–", DIM), "craft": ("○", AMBER), "ready": ("◐", BLUE), "done": ("✓", GREEN)}
SHORT = {1: "Smith", 2: "Cloth", 3: "Ench", 4: "Alch", 5: "Prov", 6: "Wood", 7: "Jewel"}
GWL_EXSTYLE = -20
TOOL_WINDOW, NO_ACTIVATE = 0x80, 0x8000000


class Panel:
    def __init__(self, status):
        self.status = status
        self.shown, self.hover = [], None       # rows on the panel, the one under the mouse
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        self.root = root = tk.Tk()
        self.scale = root.winfo_fpixels("1i") / 96
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.95)
        root.configure(bg=BACK)
        root.geometry(f"+{self._px(LEFT_EDGE)}+{self._px(TOP)}")
        self._build()
        root.update_idletasks()
        user32 = ctypes.windll.user32
        hwnd = user32.GetParent(root.winfo_id())
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                              | TOOL_WINDOW | NO_ACTIVATE)
        self._refresh()
        root.mainloop()

    def _px(self, value):
        return round(value * self.scale)

    def _label(self, parent, size=9, color=TEXT, bold=False, **options):
        options.setdefault("anchor", "w")
        return tk.Label(parent, bg=parent["bg"], fg=color, bd=0, padx=0, pady=0,
                        font=("Segoe UI", size, "bold" if bold else "normal"), **options)

    def _build(self):
        pad = self._px(10)
        body = tk.Frame(self.root, bg=BACK)
        body.pack(padx=pad, pady=self._px(8))
        tk.Frame(body, bg=BACK, width=self._px(WIDTH), height=0).pack()

        head = tk.Frame(body, bg=BACK)
        head.pack(fill="x")
        self._label(head, 10, bold=True, text="Daily Crafter").pack(side="left")
        self.clock = self._label(head, color=DIM)
        self.clock.pack(side="right")
        self.phase = self._label(head)
        self.phase.pack(side="right", padx=self._px(8))
        for part in (head, *head.winfo_children()):
            part.configure(cursor="fleur")
            part.bind("<Button-1>", self._grab)
            part.bind("<B1-Motion>", self._drag)

        # -- now
        now = tk.Frame(body, bg=RAISED)
        now.pack(fill="x", pady=self._px(6))
        inner = tk.Frame(now, bg=RAISED)
        inner.pack(fill="x", padx=self._px(8), pady=self._px(5))
        inner.columnconfigure(1, weight=1)
        self.now = {}
        for line, name in enumerate(("Step", "Command", "Keys")):
            self._label(inner, color=DIM, text=name).grid(row=line, column=0, sticky="nw", padx=(0, self._px(8)))
            self.now[name] = self._label(inner, justify="left", wraplength=self._px(WIDTH - 85))
            self.now[name].grid(row=line, column=1, sticky="w")
        self.now["Command"].configure(font=("Segoe UI", 9, "bold"))

        self.writs = {}
        crafts = tk.Frame(body, bg=BACK)
        crafts.pack(fill="x")
        for column, craft in enumerate(CRAFTS):
            crafts.columnconfigure(column, weight=1, uniform="craft")
            mark = self._label(crafts, 10, DIM, True, anchor="center")
            mark.grid(row=0, column=column, sticky="ew")
            self._label(crafts, 7, DIM, anchor="center", text=SHORT[craft]).grid(row=1, column=column, sticky="ew")
            self.writs[craft] = mark

        # -- characters
        title = tk.Frame(body, bg=BACK)
        title.pack(fill="x", pady=(self._px(6), self._px(1)))
        self._label(title, color=DIM, text="Characters").pack(side="left")
        self.count = self._label(title, color=DIM)
        self.count.pack(side="right")
        self.list = tk.Frame(body, bg=BACK)
        self.list.pack(fill="x")
        self.list.columnconfigure(1, weight=1)
        self.lines = []
        self.small = font.Font(family="Segoe UI", size=8)
        self._label(body, 8, DIM, text="Click a character to exclude it or take it back").pack(
            fill="x", pady=(self._px(5), 0))
        self._label(body, 8, DIM, text="F9 start    F8 stop    F7 quit").pack(fill="x")

    def _grab(self, event):
        self.grabbed = event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y()

    def _drag(self, event):
        self.root.geometry(f"+{event.x_root - self.grabbed[0]}+{event.y_root - self.grabbed[1]}")

    def _click(self, n):
        if n < len(self.shown):
            self.status.exclude.toggle(self.shown[n].name)
            self._draw()

    def _enter(self, n):
        self.hover = n

    def _line(self, n):
        while len(self.lines) <= n:
            at = len(self.lines)
            line = (self._label(self.list, bold=True, width=2), self._label(self.list),
                    self._label(self.list, color=DIM, anchor="e"))
            line[2].configure(font=self.small)
            for column, label in enumerate(line):
                label.grid(row=at, column=column, sticky="ew")
                label.configure(cursor="hand2")
                label.bind("<Button-1>", lambda event, n=at: self._click(n))
                label.bind("<Enter>", lambda event, n=at: self._enter(n))
                label.bind("<Leave>", lambda event: self._enter(None))
            self.lines.append(line)
        return self.lines[n]

    def _fit(self, text, width):
        """Shorten `text` to `width` pixels."""
        if self.small.measure(text) <= width:
            return text
        while text and self.small.measure(text + "…") > width:
            text = text[:-1]
        return text.rstrip() + "…"

    @staticmethod
    def _set(label, **options):
        """Only touch what changed; drawing over a running game is not free."""
        changed = {name: value for name, value in options.items() if str(label.cget(name)) != str(value)}
        if changed:
            label.configure(**changed)

    def _refresh(self):
        self._draw()
        self.root.after(REFRESH_MS, self._refresh)

    def _draw(self):
        view = self.status.view(time.perf_counter())
        phase = view["phase"]
        self._set(self.phase, text="● " + phase, fg=PHASES.get(phase, AMBER))
        self._set(self.clock, text=view["clock"])
        self._set(self.now["Step"], text=view["step"] or "–", fg=LEVELS[view["level"]])
        self._set(self.now["Command"], text=view["command"] or "–")
        self._set(self.now["Keys"], text=view["keys"] or "–")
        for craft, label in self.writs.items():
            mark, color = WRITS[view["writs"].get(craft, "none")]
            self._set(label, text=mark, fg=color)
        self._set(self.count, text=f"{view['done']} of {view['due']} done" if view["rows"] else
                  "known after the first logout")
        self.shown = view["rows"]
        for n, row in enumerate(self.shown):
            mark, color = ROWS[row.kind]
            sign, name, detail = self._line(n)
            back = RAISED if row.kind == NOW or n == self.hover else BACK
            self._set(sign, text=mark, fg=color, bg=back)
            self._set(name, text=row.name, fg=DIM if row.kind in (SKIPPED, EXCLUDED) else TEXT, bg=back)
            self._set(detail, text=self._fit(row.detail, self._px(150)), fg=RED if row.kind == LEFT else DIM, bg=back)
        for line in self.lines[len(view["rows"]):]:
            for label in line:
                self._set(label, text="", bg=BACK)
