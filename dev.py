"""Execute dev.py no ambiente virtual para recarregar o dock ao salvar."""

import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import time
from ctypes import wintypes

from taskbar import WindowsTaskbar


def main():
    dock = Path(__file__).with_name("dock.py")
    env = os.environ.copy()
    env["PINGODOCK_DEV"] = "1"
    env["PYTHONPATH"] = sysconfig.get_path("purelib")
    # Use o Python base para que terminate() encerre o próprio dock no Windows.
    python = Path(sys._base_executable).with_name("python.exe")
    logs = dock.parent / ".venv" / "dev-data"
    logs.mkdir(parents=True, exist_ok=True)
    child = None
    loaded_source = None
    previous_source = None
    started_at = 0.0
    retry_at = 0.0
    failures = 0
    taskbar = WindowsTaskbar()
    taskbar.user32.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
    taskbar.user32.FindWindowW.restype = wintypes.HWND

    with (logs / "reload.log").open("ab", buffering=0) as log:
        def record(message):
            log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {message}\n".encode("utf-8"))

        try:
            while True:
                now = time.monotonic()
                if child is not None and (code := child.poll()) is not None:
                    record(f"Dock PID {child.pid} exited with code {code} (0x{code & 0xffffffff:08X})")
                    if code == 0:
                        return
                    failures = 1 if now - started_at >= 60 else failures + 1
                    retry_at = now + min(12, 2 ** min(failures - 1, 4))
                    child = None

                try:
                    source = dock.read_bytes()
                except OSError:
                    source = None
                stable = source is not None and source == previous_source
                source_changed = stable and source != loaded_source
                if source_changed or (stable and child is None and now >= retry_at):
                    if child is not None and child.poll() is None:
                        record(f"Reloading Dock PID {child.pid} after a source change")
                        child.terminate()
                        child.wait()
                    if source_changed:
                        failures = 0
                    child = subprocess.Popen(
                        [str(python), "-X", "faulthandler", str(dock)], cwd=dock.parent, env=env,
                        stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                    started_at = now
                    record(f"Started Dock PID {child.pid}")
                    loaded_source = source
                previous_source = source
                bar = taskbar.user32.FindWindowW(None, "Pingo Dock Dev — Barra superior")
                if child is not None and child.poll() is None and bar:
                    taskbar.hide()
                else:
                    taskbar.restore()
                time.sleep(0.35)
        finally:
            taskbar.restore()
            if child is not None and child.poll() is None:
                child.terminate()
                child.wait()


if __name__ == "__main__":
    main()
