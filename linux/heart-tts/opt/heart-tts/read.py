#!/usr/bin/env python3
"""Tiny floating "Read Aloud" window for AMD64 Linux (X11/Wayland).

Highlight (or copy) text in any app, click READ, and it is spoken aloud
through your headset with the Heart voice engine.

Launched by ~/read.sh. Runs on system python3 (for tkinter); the speech
engine runs as a subprocess.
"""
import os
import signal
import subprocess
import threading
import queue
import tkinter as tk
from tkinter import font as tkfont

HOME = os.path.expanduser("~")
# Prefer a worker shipped beside this file (the packaged install), then an
# explicit override, else the dev copy under ~/sanotts.
_HERE = os.path.dirname(os.path.abspath(__file__))
WORKER = (os.environ.get("HEART_WORKER")
          or (os.path.join(_HERE, "read_worker.sh")
              if os.path.exists(os.path.join(_HERE, "read_worker.sh"))
              else os.path.join(HOME, "sanotts", "read_worker.sh")))
# Native audio.cpp engine: both voices are far faster than real-time on the
# Pi (heart ~20x, heart-nano ~57x). heart is the preferred voice (better
# sound); heart-nano is smaller/faster. Clarity tuning is in read_heart.py.
VOICES = ["heart", "heart-nano"]
ENGINES = ["auto", "cpu"]
ENGINE_FILE = os.path.join(os.path.expanduser("~"), ".config", "heart-tts", "engine")


def _saved_engine():
    try:
        e = open(ENGINE_FILE).read().strip()
        return e if e in ENGINES else "auto"
    except OSError:
        return "auto"
SPEEDS = ["0.75", "1.0", "1.25", "1.5", "1.75", "2.0"]  # playback speed (pitch kept)

ENV = dict(os.environ)

ENV.setdefault("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid())


class App:
    def __init__(self, root):
        self.root = root
        self.proc = None
        self.q = queue.Queue()
        self.voice = tk.StringVar(value=VOICES[0])
        self.engine = tk.StringVar(value=os.environ.get("HEART_ENGINE") if os.environ.get("HEART_ENGINE") in ENGINES else _saved_engine())
        self.speed = tk.StringVar(value="1.5")  # Gentoo's default readback pace

        root.title("Read Aloud")
        root.minsize(400,118)
        root.geometry("+%d+218" % max(0,root.winfo_screenwidth()-470))
        root.resizable(True, True)
        root.attributes("-topmost", True)
        root.configure(bg="#1e1e24")
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        big = tkfont.Font(family="DejaVu Sans", size=15, weight="bold")

        self.btn = tk.Button(
            root, text="▶  READ", font=big, command=self.toggle,
            bg="#3b5bdb", fg="white", activebackground="#3b5bdb",
            activeforeground="white", relief="flat", bd=0, height=2,
        )
        self.btn.pack(fill="x", padx=8, pady=(8, 4))

        bar = tk.Frame(root, bg="#1e1e24")
        bar.pack(fill="x", padx=8)
        tk.Label(bar, text="voice", bg="#1e1e24", fg="#9aa0a6").pack(side="left")
        om = tk.OptionMenu(bar, self.voice, *VOICES)
        om.configure(bg="#2a2a33", fg="white", highlightthickness=0,
                     activebackground="#2a2a33", relief="flat")
        om["menu"].configure(bg="#2a2a33", fg="white")
        om.pack(side="left", padx=4)

        tk.Label(bar, text="engine", bg="#1e1e24", fg="#9aa0a6").pack(side="left")
        em = tk.OptionMenu(bar, self.engine, *ENGINES, command=self.save_engine)
        em.configure(bg="#2a2a33", fg="white", highlightthickness=0,
                     activebackground="#2a2a33", relief="flat")
        em["menu"].configure(bg="#2a2a33", fg="white")
        em.pack(side="left", padx=4)

        tk.Label(bar, text="speed", bg="#1e1e24", fg="#9aa0a6").pack(side="left")
        sm = tk.OptionMenu(bar, self.speed, *SPEEDS)
        sm.configure(bg="#2a2a33", fg="white", highlightthickness=0,
                     activebackground="#2a2a33", relief="flat")
        sm["menu"].configure(bg="#2a2a33", fg="white")
        sm.pack(side="left", padx=4)

        self.status = tk.Label(
            root, text="highlight text anywhere, then click READ",
            bg="#1e1e24", fg="#9aa0a6", anchor="w", justify="left",
            wraplength=384,
        )
        self.status.pack(fill="x", padx=8, pady=(4, 8))

        self.root.after(120, self.drain)

    def toggle(self):
        if self.proc is None:
            self.start()
        else:
            self.stop()  # acts as STOP while speaking

    def save_engine(self, *_):
        try:
            os.makedirs(os.path.dirname(ENGINE_FILE), exist_ok=True)
            with open(ENGINE_FILE, "w") as f:
                f.write(self.engine.get() + "\n")
        except OSError:
            pass

    def start(self):
        try:
            self.proc = subprocess.Popen(
                ["bash", WORKER, self.voice.get(), self.speed.get()],
                env=dict(ENV, HEART_ENGINE=self.engine.get()), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, start_new_session=True,
            )
        except Exception as e:
            self.set_status("could not start: %s" % e)
            return
        threading.Thread(target=self.reader, args=(self.proc,), daemon=True).start()
        self.btn.configure(text="■  STOP", bg="#b3261e",
                           activebackground="#b3261e")
        self.set_status("working…", "#8ab4f8")

    def stop(self):
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                os.killpg(os.getpgid(p.pid), signal.SIGTERM)
            except Exception:
                pass
        self.reset_button()
        self.set_status("highlight text anywhere, then click READ")

    def reset_button(self):
        self.btn.configure(text="▶  READ", bg="#3b5bdb",
                           activebackground="#3b5bdb")

    def reader(self, p):
        for line in p.stdout:
            self.q.put(line.strip())
        self.q.put("__EXIT__")

    def drain(self):
        try:
            while True:
                self.handle(self.q.get_nowait())
        except queue.Empty:
            pass
        self.root.after(120, self.drain)

    def handle(self, line):
        if line == "__EXIT__":
            self.proc = None
            self.reset_button()
            return
        if line == "NOTEXT":
            self.set_status("nothing highlighted — select some text first",
                            "#f28b82")
        elif line == "GEN":
            self.set_status("generating speech…", "#8ab4f8")
        elif line == "PLAY":
            self.set_status("playing — (click STOP to cut it off)", "#81c995")
        elif line == "ERR":
            self.set_status("engine error — try again", "#f28b82")
        elif line == "DONE":
            self.set_status("done — highlight more text and click READ")

    def set_status(self, text, color="#9aa0a6"):
        self.status.configure(text=text, fg=color)

    def on_close(self):
        # Close must never be blocked by an error in stop() -- otherwise the
        # window won't go away when you hit the X.
        try:
            self.stop()
        except Exception:
            pass
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()

