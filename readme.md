# Daily Crafter 🔨

Hi! If you play The Elder Scrolls Online, you know the routine: run to the boards, grab seven writs,
visit seven stations, run to the crates, log out, and do it all again on the next character.

Daily Crafter does that round for you. It takes the writs, crafts them, hands them in, walks back to
where it started and moves on to your next character. In my runs a character takes about a minute and a half.

> [!WARNING]
> Automating input is against the ESO terms of service and can get your account banned.
> Please decide for yourself whether that is worth it.

## What you need

- Windows, and ESO in windowed or fullscreen (windowed) mode
- Python 3 (I use 3.11)
- [Dolgubon's Lazy Writ Crafter](https://www.esoui.com/downloads/info1346-DolgubonsLazyWritCreator.html),
  which does the actual crafting. Turn on **automatic crafting**, **automatic quest accepting** and
  **exit when done** in its settings.
- ESO's default movement and interact keys
- The game in English, if you use the included Alinor route: it looks for stations and crates by name
- Characters at level 50 with a crafting certification, some materials and a bit of free bag space

## Getting started

**1. Install it**

```shell
git clone https://github.com/bekarasu/daily-crafter.git
cd daily-crafter
py -m pip install -r requirements.txt
py run.py install
```

The last line copies a small addon called Crafter Bridge into your ESO AddOns folder. Restart the game
and enable it in the addon list.

**2. Park your characters**

Leave everybody near the writ boards in Alinor (Summerset). Within 40 m of the route is close enough.

**3. Check that the bot can see the game**

```shell
py run.py doctor
```

Switch to ESO and wait a few seconds. This only reads and never presses a key. If lines with your position
and writs show up in the terminal, you are good to go.

**4. Let it run**

```shell
py run.py
```

Go back to the game and press **F9**.

| Key | What it does |
| --- | --- |
| F9 | Start, also from the character list |
| F8 | Stop |
| F7 | Quit |

You can start anywhere near the route, even with half-finished writs. If you switch to another window, the bot
lets go of the keys and waits until you are back.

## Handy options

```shell
py run.py --one             # only the character that is logged in
py run.py --logout          # log out when everything is done
py run.py --route vivec     # use a route you recorded yourself
```

### Teach it another city

Only Alinor is included, but you can show the bot any other city by doing your writs there once:

```shell
py run.py record vivec
```

Press **F9**, do your writs by hand, then press **F8** to save. The route ends up in `routes/vivec.json`.

### Build a single exe

```shell
py build.py
```

This makes `DailyCrafter.exe`, which runs without Python and takes the same options as `run.py`. It keeps its
logs, settings and recorded routes in its own folder, so move them along with it. Build it again after changing
the code, the routes or the addon.

## The panel

A small panel sits on top of the game and never takes the focus away from it. Drag it by its title if it is in
the way. It shows:

- what the bot is doing right now, and which keys it is pressing
- the seven crafts of the current character: to craft, ready to hand in, or done
- all your characters: to do, at work, done, skipped or left over, and why

The list of characters appears after your first logout with the addon.

**Want to leave a character out?** Click the name on the panel, and click again to bring it back. This works
during a run too, but a character that is already at work is finished first. `--one` ignores this list.

## When something goes wrong

| What you see | What to try |
| --- | --- |
| "CrafterBridge strip not found" | Enable the addon, and keep the top left corner of the game free of overlays |
| "In Lazy Writ Crafter turn on…" | Turn on the three settings listed under [What you need](#what-you-need) |
| "not crafted; material or recipe missing?" | Restock that character, or learn the recipe |
| "bag is full" | Make some room and press F9 again |
| "too far from the route" | Walk the character closer to the boards |

Every run has its own folder in `logs/`, with a log and a screenshot of each failed attempt. That is the best place
to start looking. After three characters in a row with problems the bot stops by itself.

## How it works

ESO addons cannot talk to other programs directly, so Crafter Bridge *draws* what it knows: a thin strip of black and white
cells along the top left edge of the screen, holding your position, camera, target and writ progress. The bot
reads that strip many times a second and steers from it. It waits for what the game actually says instead of
counting seconds, which is why it copes with lag and half-finished writs.

| Path | What is inside |
| --- | --- |
| `run.py` | The starting point |
| `pilot/` | The bot: reading the strip, walking, crafting, switching characters, the panel |
| `addon/CrafterBridge/` | The addon that draws the strip |
| `routes/` | Cities the bot knows |
| `tests/` | Tests and a simulated game |
| `bot/`, `main.py`, `scenerios/` | The old version, which read the screen with OCR |

A few files appear while you use it. `state.json` remembers who is done today and can be deleted at any time.
`exclude.txt` holds the characters you left out, and you can edit it by hand: names without a `#` are skipped.

## Working on the code

The tests play against a simulated game, so ESO does not have to be open:

```shell
py -m unittest              # everything, one after the other
sh tests/check.sh           # the same tests side by side, faster (needs a shell such as Git Bash)
```

Set `LUA_DLL` to the path of a Lua 5.1–5.4 DLL to test the addon code as well; otherwise those tests are skipped.

To try a change in the real game, open ESO and run `py -m tests.live`. It does your writs for real, so F8 is
your friend. It needs `psutil`, and `--reload` loads addon changes first.

<details>
<summary>Running the old OCR version</summary>

`py main.py` starts it. It needs [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) and the
ESOLocation addon.

</details>

## Contributing

Help is very welcome, whether it is a bug report, a fix or a route for another city.

1. Fork the repository and make a branch for your change.
2. Run the tests, and add one if you change how the bot behaves.
3. Open a pull request and say what it does and why. For something big, open an issue first so we can talk it over.

For a bug, please add the `run.log` of the run and the screenshot from `logs/`. Both can show character names, so have
a look before you post them.

You keep the copyright on what you write. By opening a pull request you agree to share it under the license below.

## License

Daily Crafter is free software under the [GNU General Public License v3.0](LICENSE), with two additional terms
in [NOTICE](NOTICE). In short:

- **You can** use it, study it, change it and share it.
- **If you share it**, changed or not, keep the license and the credit, mark what you changed, and make the source
  code available under the same license.
- **You cannot** pass it off as your own work or turn it into a closed source program that you distribute.

This is only a summary; the two files are what counts.

Copyright © 2023–2026 Burak Eren Karasu and contributors

Happy crafting! 🧵
