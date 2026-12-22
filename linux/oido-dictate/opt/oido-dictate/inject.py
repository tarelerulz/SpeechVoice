"""Shared text injector for dictation (dictate.py / dictate_worker.py / oido_worker.py).

Default method is IME: text is handed to a small Wayland input-method daemon
(~/ime-dictate/imetype) which commits it through the compositor's official
text-input channel -- the same path an on-screen keyboard or language input uses.
It lands instantly in any app that speaks text-input (mousepad, geany, Firefox,
Chromium with --enable-wayland-ime), with no key simulation and no clipboard, so
Gmail is as fast as a plain editor. For a window that doesn't speak text-input
(e.g. an XWayland app), the daemon automatically falls back to typing, so
dictation still works everywhere.

Override with DICTATE_METHOD:
  ime    (default) commit via the input-method daemon (+ auto type-fallback)
  type   always type key-by-key with wtype (works in any focused window)
  paste  clipboard + Ctrl+V (fast in web apps/editors, not terminals)
Other knobs: DICTATE_TYPE_DELAY_MS (typing delay, default 6),
  DICTATE_PASTE_KEYS (paste chord), DICTATE_RESTORE_CLIP=0 (don't restore clipboard).
"""
import errno
import os
import subprocess
import time

METHOD = os.environ.get("DICTATE_METHOD", "ime").strip().lower()
PASTE_KEYS = os.environ.get("DICTATE_PASTE_KEYS", "ctrl+v").strip().lower()
TYPE_DELAY = os.environ.get("DICTATE_TYPE_DELAY_MS", "6").strip() or "6"
RESTORE_CLIP = os.environ.get("DICTATE_RESTORE_CLIP", "1").strip() not in (
    "0", "", "no", "false", "off")

_client = None
def _ime(payload):
    global _client
    import select
    try:
        if _client is None or _client.poll() is not None:
            _client=subprocess.Popen([os.path.join(os.path.dirname(__file__),"bin","imetype")],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        _client.stdin.write(payload.replace("\n"," ")+"\n")
        _client.stdin.flush()
        if select.select([_client.stdout],[],[],1)[0]:
            if _client.stdout.readline().strip()=="sent":return
        else:
            _client.kill()
    except OSError:pass
    _type(payload)

def _type(payload):
    if subprocess.run(["wtype","-d",TYPE_DELAY,"--",payload]).returncode:
        subprocess.run(["wl-copy"],input=payload,text=True)
        print("ERROR\tTyping unavailable on this compositor. Paste with Ctrl+V.",flush=True)


def _paste_argv():
    parts = [p for p in PASTE_KEYS.split("+") if p]
    mods, key = parts[:-1], (parts[-1] if parts else "v")
    argv = ["wtype"]
    for m in mods:
        argv += ["-M", m]
    argv += ["-k", key]
    for m in reversed(mods):
        argv += ["-m", m]
    return argv


_PASTE_ARGV = _paste_argv()


def _paste(payload):
    saved = None
    had = False
    if RESTORE_CLIP:
        try:
            p = subprocess.run(["wl-paste", "-n"], capture_output=True, timeout=1)
            if p.returncode == 0:
                had, saved = True, p.stdout
        except Exception:
            pass
    subprocess.run(["wl-copy"], input=payload, text=True, check=False)
    time.sleep(0.05)
    subprocess.run(_PASTE_ARGV, check=False)
    if RESTORE_CLIP:
        time.sleep(0.18)
        try:
            if had:
                subprocess.run(["wl-copy"], input=saved, check=False)
            else:
                subprocess.run(["wl-copy", "--clear"], check=False)
        except Exception:
            pass


# ---------------------------------------------------------------- entry point
def send_text(text):
    """Inject a finished sentence (plus a trailing space) into the focused window."""
    text = (text or "").strip()
    if not text:
        return
    payload = text + " "
    if not os.environ.get("WAYLAND_DISPLAY") and os.environ.get("DISPLAY"):
        subprocess.run(["xdotool","type","--clearmodifiers","--delay",TYPE_DELAY,"--",payload],check=True)
        return
    if METHOD == "type":
        _type(payload)
    elif METHOD == "paste":
        _paste(payload)
    else:
        _ime(payload)
