"""Does the writs on one character after the other."""
from .errors import BridgeLost, NavigationError, StepFailed
from .protocol import CRAFTS, WRIT_NONE
from .roster import MIN_LEVEL
from .route import MAX_OFF_ROUTE, Route
from .runner import Runner
from .status import AWAY, overview

FAILURES_IN_A_ROW = 3
LOGOUT_PATIENCE = (25, 45, 45)     # s for each try; the countdown seen live took 12


class Switcher:
    """Logs out and picks another character.

    The addon is not running outside the world. There the load screens in the log of the game
    tell where it is, and the arrow keys and Enter of the character list do the rest.
    """

    def __init__(self, game):
        self.game = game

    def _wait(self, event, timeout):
        deadline = self.game.now() + timeout
        while self.game.now() < deadline:
            if event in self.game.loading():
                return True
            self.game.sleep(0.1)
        return False

    def log_out(self, ensure_hud):
        for patience in LOGOUT_PATIENCE:
            ensure_hud()
            self.game.doing = "log out"
            self.game.loading()     # forget older ones
            self.game.tap("enter")
            self.game.sleep(0.4)
            self.game.type_text("/logout")
            self.game.tap("enter")
            if self._leaving(patience):
                break
        else:
            raise StepFailed("logging out did not work")
        self.game.frame = None
        self.game.doing = "wait for the character list"
        if not self._wait("hide", 90):
            raise StepFailed("the character list did not come up")
        self.game.sleep(1.5)

    def _leaving(self, patience):
        """Outside of towns the game counts down first; asking again would start that over."""
        begun = self.game.now()
        deadline = begun + patience
        while self.game.now() < min(deadline, begun + 180):
            if "show" in self.game.loading():
                return True
            state = self.game.peek()
            if state and state.logging_out:
                self.game.doing = "wait for the logout countdown"
            if state is None or state.logging_out:      # None: the player is in another window
                deadline = max(deadline, self.game.now() + 10)
            self.game.sleep(0.1)
        return False

    def enter(self, up=0, down=0):
        """Move the selection, which starts at the character played last, and enter the world."""
        self.game.doing = "pick the character: " + (", ".join(
            f"{times} x {key}" for key, times in (("up", up), ("down", down)) if times) or "same one")
        for key, times in (("up", up), ("down", down)):
            for _ in range(times):
                self.game.tap(key)
                self.game.sleep(0.15)
        self.game.sleep(0.5)
        self.game.loading()
        self.game.tap("enter")
        if not self._wait("show", 30):
            raise StepFailed("the selected character did not start to load")
        self.game.doing = "wait for the load screen"
        if not self._wait("hide", 180):
            raise StepFailed("loading the character took too long")
        deadline = self.game.now() + 30
        while self.game.now() < deadline:
            state = self.game.peek()
            if state and state.character:
                return state
            waiting = self.game.now()
            self.game.wait_front()      # the player may be in another window
            deadline += self.game.now() - waiting
            self.game.sleep(0.1)
        raise BridgeLost("CrafterBridge strip not found after the login")


class Session:
    def __init__(self, game, route_file, roster, log=lambda text: None,
                 notify=lambda text, level="info": None, evidence_dir=None, limit=None, logout=False,
                 progress=lambda rows: None):
        self.game, self.route_file, self.roster = game, route_file, roster
        self.log, self.notify, self.evidence_dir = log, notify, evidence_dir
        self.progress = progress
        self.limit, self.logout = limit, logout
        self.switcher = Switcher(game)
        self.who, self.failures = 0, 0
        try:
            self.route = Route.load(route_file)
            self.zone = self.route.zone
        except NavigationError:     # known once a character stands in the right place
            self.zone, self.route = None, None
        self.results = {}       # character key -> what is left over, craft -> reason

    def report(self, who=None):
        """Tell the panel how far everybody is; `who` is the one at work."""
        self.progress(overview(self.roster, self.results, who, self.zone, self.near))

    def run(self):
        """Returns character name -> what is left over, craft -> reason."""
        self.roster.load()
        self.report()
        logins = 0
        state = self.begin()
        while True:
            if state:
                self.who = state.character
                if self.who not in self.results:
                    self.report(self.who)
                    left = self.results[self.who] = self.work(state)
                    self.report()
                    if AWAY not in left:    # parked elsewhere says nothing about the others
                        self.failures = self.failures + 1 if left else 0
                if self.finished():
                    break
                self.log("logging out")
                self.notify("Next character")
                self.switcher.log_out(self.runner().ensure_hud)
            if not self.roster.load():
                raise StepFailed("CrafterBridge saved no character list; run install_addon.py and restart ESO")
            place = self.following()
            if place is None:
                here = self.roster.find(self.who)
                if here and here.level >= MIN_LEVEL and not self.logout:
                    self.switcher.enter()
                return self.summary()
            logins += 1
            if logins > 2 * len(self.roster.characters):
                raise StepFailed("the character list keeps changing")
            target = self.roster.at(place)
            name = target.name if target else f"number {place + 1} in the list"
            self.log(f"next: {name}")
            self.notify(f"Next: {name}")
            self.report(target and target.key)
            at = self.roster.place(self.who)
            if at is None:      # count from the top, the list does not wrap around
                state = self.switcher.enter(up=len(self.roster.characters) - 1, down=place)
            else:
                state = self.switcher.enter(up=max(0, at - place), down=max(0, place - at))
            if target and target.key != state.character:
                self.log(f"the list was sorted anew, this is {self.roster.name(state.character)}")
            self.roster.learn(state.character, place)
        if self.logout:
            self.switcher.log_out(self.runner().ensure_hud)
        return self.summary()

    def begin(self):
        """State of the character in the world, or None on the character list."""
        self.game.wait_front()
        if not self.game.on_character_list():
            return self.game.state()
        self.log("starting from the character list")
        self.game.sleep(1.5)
        return None

    def finished(self):
        if len(self.results) == self.limit:
            return True
        if self.failures >= FAILURES_IN_A_ROW:
            self.log(f"stopping, {self.failures} characters in a row had problems")
            return True
        return bool(self.roster.characters) and self.following() is None

    def runner(self):
        return Runner(self.game, self.route_file, self.log, self.notify, self.evidence_dir)

    def following(self):
        return self.roster.following(self.who, self.results, self.zone, self.near)

    def near(self, pos):
        return not self.route or self.route.distance(pos) <= MAX_OFF_ROUTE

    def work(self, state):
        """The writs of the character that is in the world; returns what is left over."""
        name, idle = self.roster.name(self.who), not any(state.writs)
        self.log(f"== {name}")
        lost = None
        try:
            route = Route.load(self.route_file, state)
            self.zone, self.route = state.zone, route       # also tells who else is close to it
            route.path(state.pos, route.stops[0].pos)       # fails if too far away
        except NavigationError as problem:
            lost = problem
        character = self.roster.find(self.who)
        reason = character and self.limit != 1 and self.roster.reason_to_skip(character)
        if reason and (idle or self.roster.is_excluded(character)):
            self.log(f"nothing to do here: {reason}")
            return {}
        if idle and not state.certified:
            self.log("no crafting certification, so there are no daily writs")
            return {}
        if lost:
            self.log(f"skipped: {lost}")
            return {AWAY: str(lost)}
        try:
            left = self.runner().run()
        except (NavigationError, StepFailed) as problem:
            self.log(f"skipped: {problem}")
            return {0: str(problem)}
        if not left and self.game.state().writs[1:] == (WRIT_NONE,) * 7:
            self.roster.mark_done(self.who)
        return left

    def summary(self):
        result = {self.roster.name(key): left for key, left in self.results.items()}
        for name, left in result.items():
            self.log(f"{name}: " + ("; ".join(f"{CRAFTS.get(c, 'skipped')}: {why}" for c, why in left.items())
                                    or "nothing left"))
        return result
