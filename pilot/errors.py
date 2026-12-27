class Stopped(Exception):
    """The user asked the bot to stop."""


class BridgeLost(Exception):
    """The addon strip cannot be read."""


class InputBlocked(Exception):
    """The game does not react to simulated input."""


class NavigationError(Exception):
    """A point on the route could not be reached."""
    final = False


class StepFailed(Exception):
    """A stop did not produce the expected result. `final` means trying again is pointless."""

    def __init__(self, reason, final=False):
        super().__init__(reason)
        self.final = final
