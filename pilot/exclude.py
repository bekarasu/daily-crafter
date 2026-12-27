"""exclude.txt: the characters the bot leaves alone.

It has a line for every character; those without a "#" in front are excluded. The panel changes it
with a click, and it can be edited by hand at any time.
"""
import threading
from pathlib import Path

HEAD = """# Characters the bot leaves alone, one name per line.
# Click a name on the panel, or delete the "#" in front of it here and save.

"""
_BLANK = "\ufeff \t\r\n"
_writing = threading.Lock()     # the panel and the bot are different threads


def _name(line):
    return line.strip(_BLANK + "#")


class ExcludeList:
    def __init__(self, file):
        self.file = Path(file)
        self._names, self._read = {}, None

    def _lines(self):
        # Bytes that are not UTF-8 survive a change.
        return self.file.read_bytes().decode("utf-8", "surrogateescape").splitlines(keepends=True)

    def names(self):
        """Everybody excluded right now: name in lower case -> name as written."""
        try:
            stat = self.file.stat()
            version = (stat.st_mtime_ns, stat.st_size)
            if version != self._read:
                names = [_name(line) for line in self._lines() if not line.lstrip(_BLANK).startswith("#")]
                self._names = {name.casefold(): name.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
                               for name in names if name}
                self._read = version
        except FileNotFoundError:
            self._names, self._read = {}, None
        except OSError:         # an editor is saving it
            pass
        return self._names

    def __contains__(self, name):
        return name.casefold() in self.names()

    def toggle(self, name):
        """Exclude somebody, or take them back."""
        with _writing:
            sign = "#" if name in self else ""
            lines = self._lines() if self.file.exists() else [HEAD]
            found = False
            for i, line in enumerate(lines):
                if _name(line).casefold() == name.casefold():
                    lines[i] = sign + _name(line) + line[len(line.rstrip("\r\n")):]
                    found = True
            if not found:
                lines += ["" if lines[-1:] and lines[-1].endswith("\n") else "\n", sign + name + "\n"]
            self._write(lines)

    def add(self, names):
        """List characters that are not in the file yet, without excluding them."""
        with _writing:
            lines = self._lines() if self.file.exists() else []
            listed = {_name(line).casefold() for line in lines}
            new = [f"#{name}\n" for name in names if name.casefold() not in listed]
            if new:
                gap = "\n" if lines and not lines[-1].endswith("\n") else ""
                self._write((lines + [gap] if lines else [HEAD]) + new)

    def _write(self, lines):
        self.file.write_bytes("".join(lines).encode("utf-8", "surrogateescape"))
        self._read = None
