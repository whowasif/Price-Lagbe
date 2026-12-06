"""Desktop launcher for Windows and Linux.

Starts Price Lagbe on this computer only (127.0.0.1), opens it in the default
browser and shows a small control window. Closing the window stops Price Lagbe.
Starting it a second time just opens the one that is already running.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

PREFERRED_PORT = int(os.environ.get("PRICE_LAGBE_PORT") or 8741)


def _quiet_streams() -> None:
    # A windowed program on Windows has no console; some libraries still write to it.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")


def _running_instance(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/status", timeout=2) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return "busy" in data
    except Exception:  # noqa: BLE001
        return False


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, port: int):
        import uvicorn

        from app.main import app

        self.port = port
        self.url = f"http://127.0.0.1:{port}/"
        config = uvicorn.Config(
            app, host="127.0.0.1", port=port, log_config=None, loop="asyncio", http="h11",
            ws="none", lifespan="on", access_log=False,
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def start(self, timeout: float = 30.0) -> bool:
        self.thread.start()
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.server.started:
                return True
            if not self.thread.is_alive():
                return False
            time.sleep(0.1)
        return False

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=10)


def _control_window(server: Server, log) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox

    from app import __version__
    from app.logsetup import LOG_DIR
    from app.support import open_folder

    root = tk.Tk()
    root.title("Price Lagbe")
    root.resizable(False, False)
    try:
        from app.paths import resource_path

        icon = resource_path("assets", "icon.png")
        if icon.exists():
            root.iconphoto(True, tk.PhotoImage(file=str(icon)))
    except Exception:  # noqa: BLE001
        pass

    frame = tk.Frame(root, padx=18, pady=14)
    frame.pack()
    tk.Label(frame, text="Price Lagbe is running", font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
    tk.Label(frame, text=f"Version {__version__} · {server.url}", fg="#5f6c7b").pack(anchor="w", pady=(0, 10))

    def open_app():
        webbrowser.open(server.url)

    def open_logs():
        if not open_folder(LOG_DIR):
            messagebox.showinfo("Log folder", f"The log folder is:\n{LOG_DIR}")

    def save_support():
        from app import db as dbmod
        from app.support import build_zip

        path = filedialog.asksaveasfilename(
            title="Save support file",
            defaultextension=".zip",
            initialfile=f"price-lagbe-support-{time.strftime('%Y%m%d-%H%M')}.zip",
            filetypes=[("Zip file", "*.zip")],
        )
        if not path:
            return
        s = dbmod.SessionLocal()
        try:
            with open(path, "wb") as f:
                f.write(build_zip(s))
        finally:
            s.close()
        log.info("support file saved to %s", path)
        messagebox.showinfo("Support file", f"Saved:\n{path}\n\nSend this file for help. It does not contain your access key.")

    def quit_app():
        root.destroy()

    row = tk.Frame(frame)
    row.pack(fill="x")
    tk.Button(row, text="Open Price Lagbe", command=open_app, width=18, bg="#0b6e4f", fg="white").pack(side="left", padx=(0, 6))
    tk.Button(row, text="Open log folder", command=open_logs, width=16).pack(side="left", padx=(0, 6))
    tk.Button(row, text="Save support file", command=save_support, width=16).pack(side="left")
    tk.Label(frame, text="Closing this window stops Price Lagbe.", fg="#5f6c7b").pack(anchor="w", pady=(10, 0))
    tk.Button(frame, text="Quit", command=quit_app, width=10).pack(anchor="e", pady=(6, 0))
    root.protocol("WM_DELETE_WINDOW", quit_app)
    root.mainloop()


def main() -> int:
    _quiet_streams()
    from app.logsetup import setup_logging

    setup_logging()
    log = logging.getLogger("app.desktop")

    if _running_instance(PREFERRED_PORT):
        log.info("already running on port %s — opening it", PREFERRED_PORT)
        webbrowser.open(f"http://127.0.0.1:{PREFERRED_PORT}/")
        return 0

    port = PREFERRED_PORT if _port_free(PREFERRED_PORT) else _free_port()
    from app import __version__

    log.info("desktop start: version %s, port %s, frozen=%s", __version__, port, getattr(sys, "frozen", False))
    from app import notify

    notify.BASE_URL = f"http://127.0.0.1:{port}"
    server = Server(port)
    if not server.start():
        log.error("the local server did not start")
        try:
            import tkinter as tk
            from tkinter import messagebox

            tk.Tk().withdraw()
            messagebox.showerror("Price Lagbe", "Price Lagbe could not start. See the log folder for details.")
        except Exception:  # noqa: BLE001
            print("Price Lagbe could not start. See the log for details.")
        return 1

    if not os.environ.get("PRICE_LAGBE_NO_BROWSER"):
        webbrowser.open(server.url)
    try:
        if os.environ.get("PRICE_LAGBE_HEADLESS"):
            raise RuntimeError("headless")
        _control_window(server, log)
    except Exception as exc:  # noqa: BLE001  (no screen available, e.g. a server)
        log.info("no control window (%s); running until stopped with Ctrl+C", exc)
        print(f"Price Lagbe is running at {server.url} — press Ctrl+C to stop.")
        try:
            while server.thread.is_alive():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
    log.info("desktop stop")
    server.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
