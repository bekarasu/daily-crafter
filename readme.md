# Daily Crafter

Does the ESO daily crafting writs: takes them from the boards, crafts them, hands them in.

Automating input is against the ESO terms of service and can get an account banned.

## How it works

- `addon/CrafterBridge` draws the game state (position, camera, reticle target, writ progress)
  as a thin strip of black and white cells along the top left edge of the screen.
- `pilot/` reads that strip about 60 times a second and steers from it. Every step waits for the
  game state it needs, not for a fixed time, so a run can start anywhere on the route and with
  half-finished writs. At the end the character walks back to where the run began.
- Dolgubon's Lazy Writ Crafter does the actual crafting and the dialogs. Its automatic crafting,
  automatic quest accepting and "exit when done" options must be on.

## Install

```shell
py -m pip install -r requirements.txt
py install_addon.py
```

Restart ESO after the first install and enable "Crafter Bridge" in the addon list.
ESO must run in fullscreen (windowed) or windowed mode, with nothing covering the top left corner.

## Running

```shell
py run.py doctor            # shows what the bot reads, sends no input
py run.py                   # F9 start, F8 stop, F7 quit; goes on with the next character
py run.py --one             # only the character that is logged in
py run.py --logout          # log out at the end
py run.py record vivec      # learn another city: do your writs once by hand, F8 saves
py run.py --route vivec
```

### As a single exe

```shell
py build.py                 # makes DailyCrafter.exe, which needs no Python
```

`DailyCrafter.exe` takes the same options as `run.py`, for example `DailyCrafter.exe install` for the
addon. It keeps `state.json`, `exclude.txt`, `logs/` and recorded routes in its own folder, so move them
along with it. It has no console: the output of the last run is in `logs/console.log`. Build it again
after every change to the code, the routes or the addon.

### The panel

A panel on top of the game shows what is going on. It does not take the focus from the game; drag it by
its title if it is in the way:

- **Step**, **Command** and **Keys**: the task, what the bot is doing for it this moment, and the
  keys it holds down or pressed last.
- The seven crafts of the character that is logged in: to craft, ready to hand in, done.
- All characters: to do, at work, done (with the time), left over or skipped (with the reason).

F9 also works on the character list. The bot then starts with the first character that has writs to do.

### Characters

After the last delivery the bot logs out, picks the next character that still has writs today and
does them there. It skips characters below level 50, without a crafting certification, in another zone or more than
40 m away from the route, so park everybody once near the boards.

To leave a character out, click it on the panel; another click takes it back. This also works during a
run, but a character that is already at work is finished first. Only `--one` still works on an excluded
character. The list is kept in `exclude.txt`, which can also be edited by hand: everybody without a `#` in
front is excluded. The characters are known after the first logout with the addon.

`state.json` remembers who is done today and where everybody is in the character list; it can be deleted
at any time.

Logs, and a screenshot of every failed attempt, are in `logs/`.

## Tests

```shell
py -m unittest
```

They run the bot against a simulated game. Set `LUA_DLL` to a Lua DLL to also test the addon code.
`py -m tests.live` does a real run in the open game and writes a position trace to `logs/`; F8 stops it.
`--reload` loads addon changes first. It also needs `psutil`.

`bot/` and `main.py` are the previous, OCR based version (`py .\main.py`). It needs
[Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) and the ESOLocation addon.
