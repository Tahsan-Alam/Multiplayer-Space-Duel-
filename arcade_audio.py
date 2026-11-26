"""Nonblocking playback for the native arcade window."""
import contextlib
from pathlib import Path
import shutil
import subprocess
import sys

if sys.platform == "win32":
    import winsound


class ArcadeAudio:
    def __init__(self):
        self.folder = Path(__file__).resolve().parent / "assets" / "audio"
        self.player = shutil.which("afplay" if sys.platform == "darwin" else "aplay")
        self.process = None
        self.enabled = sys.platform == "win32" or bool(self.player)

    def stop(self):
        if sys.platform == "win32":
            with contextlib.suppress(RuntimeError):
                winsound.PlaySound(None, 0)
        elif self.process and self.process.poll() is None:
            self.process.terminate()
            self.process.wait()

    def toggle(self):
        self.enabled = not self.enabled and (sys.platform == "win32" or bool(self.player))
        if not self.enabled:
            self.stop()

    def play(self, cue):
        if not self.enabled:
            return
        path = str(self.folder / (cue + ".wav"))
        try:
            if sys.platform == "win32":
                winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            else:
                self.stop()
                self.process = subprocess.Popen([self.player, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, RuntimeError):
            self.enabled = False
