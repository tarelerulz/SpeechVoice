#!/usr/bin/env python3
"""Read the highlighted/copied text aloud with sanoTTS via the native
audio.cpp engine, with the clarity tuning ported from the Gentoo
~/bin/read-buffer-aloud.py (gain + noise gate + consonant lift + ffmpeg
syllable-rate leveler). Built for the Pi OS "Read Aloud" toggle window.

2026-11-15: now CHUNKED + PIPELINED like the Gentoo engine, so sound starts
fast on long passages. The text is split into sentences; the first short
clause is synthesized alone so the opening word plays almost at once, while
the rest is synthesized in the background during playback. A playback-speed
argument (atempo, pitch preserved) matches Gentoo's 1.5x default.

Run inside the sanotts venv (needs numpy). Prints GEN / PLAY / DONE /
NOTEXT / ERR status lines for the GUI to show.

Usage: read_heart.py [heart|heart-nano] [speed]
"""
import os
import re
import queue
import subprocess
import sys
import tempfile
import threading
import wave


HERE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(HERE, "build", "bin", "audiocpp_cli")
MODELS = {
    "heart": os.path.join(os.environ.get("HEART_MODELS", os.path.join(os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share")), "heart-tts", "models")), "sanoTTS-heart-GGUF", "heart-f32.gguf"),
    "heart-nano": os.path.join(os.environ.get("HEART_MODELS", os.path.join(os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share")), "heart-tts", "models")), "sanoTTS-heart-nano-GGUF",
                               "heart-nano-f32.gguf"),
}
ESPEAK_LIB = "/lib/x86_64-linux-gnu/libespeak-ng.so.1"
ESPEAK_DATA = "/usr/lib/x86_64-linux-gnu/espeak-ng-data"
HEADSET = "plughw:CARD=Headset,DEV=0"

# Faster heart-nano engines (hand-written). These implement heart-nano ONLY; the
# "heart" voice always uses the audio.cpp engine (CLI) above. Auto-selected per
# what is installed and what hardware is present: GPU variant if a V3D GPU is
# there and the binary exists, else the CPU hn-fast, else audio.cpp.
MODEL_DIRS = {k: os.path.dirname(v) for k, v in MODELS.items()}
HNFAST = os.path.join(HERE, "build", "bin", "hn-fast")
HNFAST_GPU = os.path.join(HERE, "build", "bin", "hn-fast-gpu")
# heart-nano says "don't" oddly (pinched vowel); hn-fast swaps the t for a flap T. HNFAST_DONT_IPA=off disables.
os.environ.setdefault("HNFAST_DONT_IPA", "d\u02c8OnT")


def _has_v3d_gpu():
    import glob
    for uevent in glob.glob("/sys/class/drm/*/device/uevent"):
        try:
            if "v3d" in open(uevent).read().lower():
                return True
        except OSError:
            pass
    return False


_V3D_GPU = _has_v3d_gpu()


def _cpu_features():
    """{'fp16','dotprod'} present on this CPU (from /proc/cpuinfo: asimdhp, asimddp)."""
    have = set()
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("Features"):
                flags = line.split(":", 1)[1].split()
                if "asimdhp" in flags:
                    have.add("fp16")
                if "asimddp" in flags:
                    have.add("dotprod")
                break
    except OSError:
        pass
    return have


_CPU_FEATURES = _cpu_features()


def tier_problem(tier, voice=None):
    """None if this fast tier can run here (for this voice), else a short reason."""
    if tier not in FAST_TIERS:
        return None
    if voice not in (None, "heart-nano") and tier not in _TIER_HEART:
        return "%s is heart-nano only" % tier
    missing = [f for f in _TIER_NEEDS[tier] if f not in _CPU_FEATURES]
    if missing:
        return "this CPU has no %s support (Pi 5 / newer phones do; the Pi 400 does not)" % "+".join(missing)
    return None


# ---- engine choice (0.1.3) ---------------------------------------------------
# HEART_ENGINE (or the word in ~/.config/heart-tts/engine, or heart-say --engine) picks where heart-nano runs:
#   auto      = what is fastest on this machine (today: cpu-neon; the GPU needs less CPU but is not faster)
#   gpu       = decoder on the Raspberry Pi graphics chip (V3D). heart-nano only; falls back to cpu-neon if the
#               GPU files/driver are missing or the GPU does not start
#   cpu-neon  = the CPU (ARM NEON vector code), works on every Pi; exact (max 1 LSB from the old path)
# Opt-in faster CPU tiers (0.1.3, from Google's Antigravity agent, re-checked by Claude; NOT the default, and
# NOT bit-identical: they trade a little accuracy for speed). They need ARMv8.2 CPU features that the Pi 400
# (Cortex-A72) lacks, so there they fall back to cpu-neon; Pi 5 (A76) and recent phones have them:
#   cpu-fp16-pw       = half-precision FMA on the big 1x1 layers          (needs fp16;  ~1.3x heart, ~1.1x nano)
#   cpu-fp16          = half-precision FMA on more layers                 (needs fp16;  ~1.5x heart, ~1.15x nano)
#   cpu-dotprod16     = int8 dot-product, near-lossless                   (needs dotprod; heart-nano only, ~1.1x)
#   cpu-dotprod       = int8 dot-product                                  (needs dotprod; ~1.4x heart, ~1.25x nano)
#   cpu-dotprod-fp16  = dot-product + half-precision                      (needs both;  ~1.6x heart, ~1.3x nano)
# Speed-ups are medians measured on a Pixel 9 (Cortex-A720) standing in for the Pi 5; Pi 5 itself is untested.
# Listening test so far (Tarel, blind): heart-nano, one medium sentence, all tiers sounded the same as cpu-neon.
FAST_TIERS = ("cpu-fp16-pw", "cpu-fp16", "cpu-dotprod16", "cpu-dotprod", "cpu-dotprod-fp16")
ENGINES = ("auto", "cpu")
_TIER_NEEDS = {"cpu-fp16-pw": ("fp16",), "cpu-fp16": ("fp16",), "cpu-dotprod16": ("dotprod",),
               "cpu-dotprod": ("dotprod",), "cpu-dotprod-fp16": ("dotprod", "fp16")}
_TIER_HEART = {"cpu-fp16-pw": "fp16-pw", "cpu-fp16": "fp16", "cpu-dotprod": "dotprod",
               "cpu-dotprod-fp16": "dotprod-fp16"}      # cpu_decoder value for the full heart voice (no dotprod16)
GPU_DIR = os.path.join(HERE, "gpu")
GPU_PLAN = os.path.join(GPU_DIR, "hn-gpu-plan.bin")


def requested_engine():
    e = os.environ.get("HEART_ENGINE", "").strip().lower()
    if not e:
        try:
            e = open(os.path.join(os.path.expanduser("~"), ".config", "heart-tts", "engine")).read().strip().lower()
        except OSError:
            e = ""
    return e if e in ENGINES else "auto"


def gpu_problem():
    """None if the GPU engine can run here, else a short reason."""
    if not _V3D_GPU:
        return "no V3D GPU found"
    if not os.path.exists(HNFAST):
        return "hn-fast not installed"
    for f in ("hn-gpu-plan.bin", "libhngpu.so", "shaders"):
        if not os.path.exists(os.path.join(GPU_DIR, f)):
            return "GPU files missing (" + f + ")"
    import glob
    nodes = glob.glob("/dev/dri/renderD*")
    if not nodes or not any(os.access(n, os.R_OK | os.W_OK) for n in nodes):
        return "no access to /dev/dri/renderD* (add yourself to the 'render' group)"
    return None


_gpu_failed = False
_tier_warned = set()


def chosen_engine(voice):
    return "audio.cpp", ""

def _is_gpu(cmd):
    return "--engine" in cmd[:cmd.index("--text")] and cmd[cmd.index("--engine") + 1] == "gpu"


def gpu_extra_args():
    return ["--engine", "gpu", "--gpu-plan", GPU_PLAN]


def heart_decoder():
    """cpu_decoder session value for the full heart voice: 'neon' or an opt-in tier name (see FAST_TIERS)."""
    want = requested_engine()
    if want in _TIER_HEART and not tier_problem(want, "heart"):
        return _TIER_HEART[want]
    return "default"


def engine_cmd(voice, text, out):
    """Return the argv for the engine chosen for this voice+hardware (see chosen_engine)."""
    eng = chosen_engine(voice)[0]
    if voice == "heart-nano" and (eng in ("gpu", "cpu-neon") or eng in FAST_TIERS):
        bin_ = HNFAST
        return [bin_, "--model", MODEL_DIRS[voice], "--threads", "3",
                "--session-option", "sanotts.espeak_library_path=" + ESPEAK_LIB,
                "--session-option", "sanotts.espeak_data_path=" + ESPEAK_DATA] + (
                    gpu_extra_args() if eng == "gpu" else ["--engine", eng]) + [
                "--text", text, "--out", out]
    return [CLI, "--task", "tts", "--family", "sanotts", "--model", MODELS[voice],
            "--backend", "cpu", "--threads", "3",
            "--session-option", "sanotts.espeak_library_path=" + ESPEAK_LIB,
            "--session-option", "sanotts.espeak_data_path=" + ESPEAK_DATA,
            # NEON decoder (audio.cpp branch sanotts-neon-decoder, shipped as audiocpp_cli since
            # 0.1.2): same sound (max 1 LSB), ~1.5x faster whole heart sentence. HEART_NEON=off = old decoder.
            ] + (["--session-option", "sanotts.cpu_decoder=" + heart_decoder()]
                 if os.environ.get("HEART_NEON", "off").lower() != "off" else []) + [
            "--text", text, "--out", out]


# ---- kept-loaded engines (0.1.2) --------------------------------------------
# A fresh process per sentence spends ~65-100 ms on start/model load/espeak. So the engines stay
# loaded between sentences and between reads: heart-nano via `hn-fast --serve` (unix socket, exits after
# 30 min idle by itself), heart via audiocpp_server (HTTP on localhost, stopped by a small idle
# watchdog). Any failure falls back to the one-process-per-sentence CLI. HEART_SERVE=off disables.
import base64
import json
import socket
import time

SERVER_BIN = os.path.join(HERE, "build", "bin", "audiocpp_server")
SERVER_PORT = int(os.environ.get("HEART_SERVER_PORT", "8098"))
SERVER_URL = "http://127.0.0.1:%d" % SERVER_PORT
CACHE_DIR = os.path.join(os.path.expanduser("~"), ".cache", "heart-tts")
HN_SOCK = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or CACHE_DIR, "heart-tts-hn-fast.sock")
if len(HN_SOCK) > 100:           # AF_UNIX paths are limited to ~108 bytes
    HN_SOCK = "/tmp/heart-tts-%d-hn.sock" % os.getuid()
HN_SOCK_CPU = HN_SOCK
IDLE_SECONDS = 1800
SERVE_ON = requested_engine()=="auto" and os.environ.get("HEART_SERVE", "on").lower() != "off"


def _touch_used():
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(os.path.join(CACHE_DIR, "last-used"), "w"):
            pass
    except OSError:
        pass


def _hn_serve_up():
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.settimeout(1)
        s.connect(HN_SOCK)
        return True
    except OSError:
        return False
    finally:
        s.close()


HN_SOCK_GPU = HN_SOCK.replace(".sock", "-gpu.sock")


def _gpu_launch_env():
    """Env for the kept-loaded GPU hn-fast server.
    QPU (hand-written direct-V3D dma-buf matmuls) is ON by default - ~2x faster than plain
    Vulkan compute and byte-identical output. Set HEART_GPU_QPU=0 to disable it (one v3d/Mesa
    build was seen spinning during init after heavy GPU-reset testing; the escape hatch is here
    in case that recurs). Also pin the Vulkan loader to the V3D (broadcom) driver when several
    ICDs are installed, because hngpu enumerates only one physical device and returns
    VK_INCOMPLETE (-> GPU off, silent CPU fallback) when the loader exposes more than one
    (e.g. V3D + lavapipe on Raspberry Pi OS). The ICD pin is the actual fix for PiOS."""
    env = dict(os.environ)
    env["HNGPU_QPU"] = "0" if os.environ.get("HEART_GPU_QPU", "").strip().lower() in ("0", "false", "no", "off") else "1"
    if not env.get("VK_ICD_FILENAMES"):
        import glob
        icds = glob.glob("/usr/share/vulkan/icd.d/*.json")
        v3d = [j for j in icds if "broadcom" in os.path.basename(j).lower()]
        if v3d and len(icds) > 1:
            env["VK_ICD_FILENAMES"] = v3d[0]
    return env


def synth_hn_served(cmd, text, raw, finish=None):
    """heart-nano through the kept-loaded hn-fast. True = raw wav written."""
    global HN_SOCK
    gpu = _is_gpu(cmd)
    eng = cmd[cmd.index("--engine") + 1] if "--engine" in cmd[:cmd.index("--text")] else "cpu-neon"
    # one kept-loaded server per engine, so switching engines never talks to the wrong one
    sock = HN_SOCK_GPU if gpu else (HN_SOCK_CPU if eng == "cpu-neon" else HN_SOCK_CPU.replace(".sock", "-%s.sock" % eng))
    HN_SOCK = sock
    try:
        if not _hn_serve_up():
            os.makedirs(CACHE_DIR, exist_ok=True)
            try:
                os.unlink(HN_SOCK)
            except OSError:
                pass
            opts = cmd[1:cmd.index("--text")]
            env = _gpu_launch_env() if gpu else None   # QPU on (HEART_GPU_QPU=0 to disable) + pin V3D driver; see _gpu_launch_env
            subprocess.Popen([cmd[0]] + opts + ["--serve", HN_SOCK], env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
            for _ in range(150):
                if os.path.exists(HN_SOCK):
                    break
                time.sleep(0.02)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
            c.settimeout(120)
            c.connect(HN_SOCK)
            c.sendall("\0".join((text, raw, "") + ((finish,) if finish else ())).encode())
            c.shutdown(socket.SHUT_WR)
            reply = b""
            while chunk := c.recv(4096):
                reply += chunk
        ok = reply.strip() in (b"ok", b"ok finished") and os.path.exists(raw)
        if ok and reply.strip() == b"ok finished":
            _last_finished[raw] = True
        return ok
    except OSError:
        return False


_DECODER_PORT_OFFSET = {"neon": 0, "fp16-pw": 1, "fp16": 2, "dotprod": 3, "dotprod-fp16": 4}


def _server_url():
    # one kept-loaded heart server per decoder choice (port = base + offset), so switching engines never reuses the wrong one
    return "http://127.0.0.1:%d" % (SERVER_PORT + _DECODER_PORT_OFFSET.get(heart_decoder(), 0))


def _server_up():
    import urllib.request
    try:
        urllib.request.urlopen(_server_url() + "/health", timeout=1).read()
        return True
    except Exception:
        return False


def _server_start():
    if not os.path.exists(SERVER_BIN):
        return False
    os.makedirs(CACHE_DIR, exist_ok=True)
    opts = {"sanotts.espeak_library_path": ESPEAK_LIB, "sanotts.espeak_data_path": ESPEAK_DATA}
    conf = {"host": "127.0.0.1", "port": SERVER_PORT + _DECODER_PORT_OFFSET.get(heart_decoder(), 0), "backend": "cpu", "threads": 3,
            "lazy_load": False,
            "models": [{"id": v, "family": "sanotts", "path": MODEL_DIRS[v], "task": "tts",
                        "mode": "offline", "session_options": opts} for v in MODELS]}
    cpath = os.path.join(CACHE_DIR, "server-%s.json" % heart_decoder())
    with open(cpath, "w") as f:
        json.dump(conf, f)
    log = open(os.path.join(CACHE_DIR, "server.log"), "ab")
    proc = subprocess.Popen([SERVER_BIN, "--config", cpath, "--no-ui"], stdin=subprocess.DEVNULL,
                            stdout=log, stderr=log, start_new_session=True)
    used = os.path.join(CACHE_DIR, "last-used")
    # idle watchdog: stop the server after IDLE_SECONDS without a request
    subprocess.Popen(["sh", "-c",
                      'while kill -0 %d 2>/dev/null; do sleep 60; '
                      'm=$(stat -c %%Y "%s" 2>/dev/null || echo 0); '
                      '[ $(( $(date +%%s) - m )) -gt %d ] && kill %d && break; done'
                      % (proc.pid, used, IDLE_SECONDS, proc.pid)],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    for _ in range(300):
        if _server_up():
            return True
        if proc.poll() is not None:
            return False
        time.sleep(0.1)
    return False


def synth_heart_served(voice, text, raw):
    """Full heart (or nano) through the kept-loaded audiocpp_server. True = raw wav written."""
    import urllib.request
    try:
        if not _server_up() and not _server_start():
            return False
        body = json.dumps({"model": voice, "request": {"text": text}}).encode()
        req = urllib.request.Request(_server_url() + "/v1/tasks/run", data=body,
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=120) as r:
            audio = json.loads(r.read())["audio"]
        with open(raw, "wb") as f:
            f.write(base64.b64decode(audio))
        return True
    except Exception:
        return False


_last_finished = {}


def synth_raw(text, raw, finish=None):
    """Raw engine wav for one chunk: kept-loaded engine first, else a one-off process."""
    global _gpu_failed
    # a straight apostrophe inside a word is split by the engine ("don't" -> "don-tee"); the curly one is not
    text = re.sub(r"(?<=[^\W\d_])'(?=[^\W\d_])", "\u2019", text)
    cmd = engine_cmd(VOICE, text, raw)
    if SERVE_ON:
        _touch_used()
        if os.path.basename(cmd[0]) == "hn-fast":
            if synth_hn_served(cmd, text, raw, finish):
                return True
            if _is_gpu(cmd):         # GPU server failed: use the CPU engine from now on
                _gpu_failed = True
                sys.stderr.write("heart-tts: GPU engine failed; using cpu-neon\n")
                cmd = engine_cmd(VOICE, text, raw)
                if synth_hn_served(cmd, text, raw, finish):
                    return True
        elif os.path.basename(cmd[0]).startswith("audiocpp_cli"):
            if synth_heart_served(VOICE, text, raw):
                return True
    if os.path.basename(cmd[0]) == "hn-fast" and _is_gpu(cmd):   # one-off process cannot use the GPU plan
        cmd = [c for c in cmd if c not in ("--gpu-plan", GPU_PLAN)]
        cmd[cmd.index("--engine") + 1] = "cpu-neon"
    if finish and os.path.basename(cmd[0]) == "hn-fast":
        cmd = cmd + ["--finish", finish]
        ok = subprocess.run(cmd, capture_output=True, text=True).returncode == 0 and os.path.exists(raw)
        if ok:
            _last_finished[raw] = True
        return ok
    return subprocess.run(cmd, capture_output=True, text=True).returncode == 0 and os.path.exists(raw)

HEART_RATE = 24000
HEART_GAIN = 3.0                 # raw heart is ~3x quieter than Piper
CONSONANT_HF_HZ = 3500.0
CONSONANT_HF_SHARE = 0.30

VOICE = sys.argv[1] if len(sys.argv) > 1 else "heart"
if VOICE not in MODELS:
    VOICE = "heart"
# Playback speed (pitch-preserving, applied via ffmpeg atempo). 1.0 = normal.
SPEED = 1.0
if len(sys.argv) > 2:
    try:
        SPEED = float(sys.argv[2])
    except ValueError:
        SPEED = 1.0
SPEED = min(2.0, max(0.5, SPEED))
# heart-nano: weaker consonants get +6 dB (vs +4), plus a +3 dB shelf >3 kHz.
CONSONANT_DB = 6.0 if VOICE == "heart-nano" else 4.0
GATE_DB = -40.0
LEVELER = ("acompressor=threshold=-26dB:ratio=2.5:attack=2:release=30:"
           "knee=6:makeup=11dB")
if VOICE == "heart-nano":
    LEVELER = "highshelf=f=3000:g=3," + LEVELER

# ---- chunking (ported from Gentoo ~/bin/read-buffer-aloud.py) --------------
SENTENCE_END = re.compile(r"(?<=[.!?:;])\s+|\n\s*\n")
MIN_CHUNK_CHARS = 40
CLAUSE_BREAK = re.compile(r"[,—–]\s+|\s+-\s+")
GROUP_CHARS = 560


def split_sentences(text):
    pieces = [p.strip() for p in SENTENCE_END.split(text) if p and p.strip()]
    chunks, carry = [], ""
    for piece in pieces:
        carry = (carry + " " + piece).strip() if carry else piece
        if len(carry) >= MIN_CHUNK_CHARS:
            chunks.append(carry)
            carry = ""
    if carry:
        chunks.append(carry)
    return chunks


def split_first_clause(chunks):
    """Carve the first chunk's opening clause off so audio starts fast."""
    if not chunks:
        return chunks
    match = CLAUSE_BREAK.search(chunks[0])
    if not match:
        return chunks
    head, tail = chunks[0][:match.end()].strip(), chunks[0][match.end():].strip()
    if len(head.split()) < 2 or len(tail) < 12:
        return chunks
    return [head, tail] + chunks[1:]


def group_sentences(chunks):
    """Glue sentences into <=GROUP_CHARS requests, keeping chunk 0 short."""
    if GROUP_CHARS <= 0 or len(chunks) < 3:
        return chunks
    out = [chunks[0]]
    for piece in chunks[1:]:
        if len(out[-1]) + 1 + len(piece) <= GROUP_CHARS and len(out) > 1:
            out[-1] = out[-1] + " " + piece
        else:
            out.append(piece)
    return out


def make_chunks(text):
    chunks = group_sentences(split_first_clause(split_sentences(text)))
    return chunks or [text]


def out(tag, txt=""):
    sys.stdout.write(tag + ("\t" + txt if txt else "") + "\n")
    sys.stdout.flush()


def get_text():
    # A CLI launcher can pass the text via $HEART_TEXT; otherwise read the
    # highlighted (primary) selection or the clipboard, as the GUI does.
    env = os.environ.get("HEART_TEXT")
    if env and env.strip():
        return env.strip()
    commands = [["wl-paste","-p","-n"],["wl-paste","-n"]] if os.environ.get("WAYLAND_DISPLAY") else []
    if os.environ.get("DISPLAY"):
        commands += [["xclip","-selection",s,"-o"] for s in ("primary","clipboard")]
    for args in commands:
        try:
            t = subprocess.run(args, capture_output=True, text=True).stdout.strip()
            if t:
                return t
        except Exception:
            pass
    return ""


# ---- DSP ported verbatim from ~/bin/read-buffer-aloud.py -------------------
def _speech_rms(samples):
    import numpy as np   # lazy: ~270 ms to import, only needed when the native finish is unavailable
    loud = np.abs(samples) > 0.03 * max(float(np.abs(samples).max()), 1.0)
    values = samples[loud] if loud.any() else samples
    return float(np.sqrt(np.mean(values.astype(np.float64) ** 2)))


def lift_consonants(samples, boost_db, frame=0.01, smooth=0.015):
    import numpy as np   # lazy: ~270 ms to import, only needed when the native finish is unavailable
    hop = int(frame * HEART_RATE)
    n = samples.size // hop
    if n == 0:
        return samples
    fr = samples[:n * hop].reshape(n, hop)
    rms = np.sqrt(np.mean(fr.astype(np.float64) ** 2, axis=1))
    power = np.abs(np.fft.rfft(fr * np.hanning(hop), axis=1)) ** 2
    freqs = np.fft.rfftfreq(hop, 1 / HEART_RATE)
    share = power[:, freqs >= CONSONANT_HF_HZ].sum(axis=1) / np.maximum(power.sum(axis=1), 1e-9)
    consonant = (share >= CONSONANT_HF_SHARE) & (rms > rms.max() * 10 ** (-40 / 20))
    env = np.repeat(np.where(consonant, 10 ** (boost_db / 20), 1.0).astype(np.float32), hop)
    env = np.concatenate([env, np.full(samples.size - env.size, env[-1], dtype=np.float32)])
    width = max(1, int(smooth * HEART_RATE))
    env = np.convolve(env, np.ones(width, dtype=np.float32) / width, mode="same")
    lifted = samples * env
    lifted *= _speech_rms(samples) / max(_speech_rms(lifted), 1.0)
    peak = float(np.abs(lifted).max())
    return lifted * (32000 / peak) if peak > 32000 else lifted


def gate_noise(samples, threshold_db, hold=0.06, frame=0.01):
    import numpy as np   # lazy: ~270 ms to import, only needed when the native finish is unavailable
    hop = int(frame * HEART_RATE)
    n = samples.size // hop
    if n == 0:
        return samples
    rms = np.sqrt(np.mean(samples[:n * hop].reshape(n, hop).astype(np.float64) ** 2, axis=1))
    keep = rms > rms.max() * 10 ** (threshold_db / 20)
    h = int(round(hold / frame))
    keep = np.convolve(keep.astype(int), np.ones(2 * h + 1, dtype=int), mode="same") > 0
    env = np.repeat(keep.astype(np.float32), hop)
    env = np.concatenate([env, np.full(samples.size - env.size, env[-1], dtype=np.float32)])
    fade = int(0.005 * HEART_RATE)
    env = np.convolve(env, np.ones(fade, dtype=np.float32) / fade, mode="same")
    return samples * env


def heart_finish(pcm):
    import numpy as np   # lazy: ~270 ms to import, only needed when the native finish is unavailable
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    if samples.size == 0:
        raise RuntimeError("heart produced no audio")
    gain = min(HEART_GAIN, 32000.0 / max(float(np.abs(samples).max()), 1.0))
    samples = samples * gain
    samples = gate_noise(samples, GATE_DB)
    samples = lift_consonants(samples, CONSONANT_DB)
    return samples.astype(np.int16).tobytes()



# ---- fast finish + streaming leveler (0.1.2) ---------------------------------
# heart-nano: hn-fast applies gain/gate/consonant lift itself (--finish spec, also per request when kept
# loaded); heart: the small C++ heart-finish binary. numpy stays as the fallback. HEART_NATIVE_FINISH=off
# forces numpy. The leveler (ffmpeg) now runs as ONE long-lived process fed with every chunk (see Stream):
# no per-chunk ffmpeg start (~60-80 ms) and the first sound no longer waits for it.
HEART_FINISH_BIN = os.path.join(HERE, "build", "bin", "heart-finish")
NATIVE_FINISH = os.environ.get("HEART_NATIVE_FINISH", "on").lower() != "off"


def _fnum(v):
    return "none" if v is None else repr(float(v))


def finish_spec():
    return ",".join((repr(float(HEART_GAIN)), _fnum(GATE_DB), _fnum(CONSONANT_DB),
                     repr(float(CONSONANT_HF_HZ)), repr(float(CONSONANT_HF_SHARE))))


_cached_dsp = None
def local_finish(pcm):
    global _cached_dsp
    import ctypes as c
    if _cached_dsp is None:
        fn=c.CDLL(os.path.join(HERE,"build","bin","libheart-finish.so")).heart_dsp
        fn.argtypes=(c.c_void_p,c.c_size_t,c.c_double,c.c_double,c.c_double)
        fn.restype=c.c_int
        _cached_dsp=fn
    buf=c.create_string_buffer(pcm,len(pcm))
    if _cached_dsp(buf,len(pcm)//2,HEART_GAIN,GATE_DB,CONSONANT_DB):raise RuntimeError("Heart DSP failed")
    return buf.raw

def chunk_pcm(text, idx, tmp):
    """Synthesize one chunk -> finished 24 kHz s16 mono bytes (no leveler, no file left behind)."""
    raw = os.path.join(tmp, "raw%d.wav" % idx)
    if not synth_raw(text, raw, finish_spec() if NATIVE_FINISH else None):
        raise RuntimeError("engine failed on chunk %d" % idx)
    finished = _last_finished.pop(raw, False)
    with wave.open(raw, "rb") as w:
        pcm = w.readframes(w.getnframes())
    try:
        os.remove(raw)
    except OSError:
        pass
    if finished:
        return pcm
    if NATIVE_FINISH and os.path.exists(HEART_FINISH_BIN):
        try:
            try:
                return local_finish(pcm)
            except (OSError,AttributeError,RuntimeError,TypeError):
                pass
            done = subprocess.run([HEART_FINISH_BIN, repr(float(HEART_GAIN)), _fnum(GATE_DB), _fnum(CONSONANT_DB)],
                                  input=pcm, capture_output=True, check=True, timeout=20)
            if done.stdout:
                return done.stdout
        except Exception:
            pass
    return heart_finish(pcm)


def _leveler_af():
    af = LEVELER
    if abs(SPEED - 1.0) > 1e-3:
        af = af + (",atempo=%.3f" % SPEED)
    return af


def _player_cmd():
    import shutil
    forced = os.environ.get("HEART_PLAYER_CMD")      # test hook: raw s16le 24 kHz mono on stdin
    if forced:
        return ["sh", "-c", forced]
    if shutil.which("pw-play") and os.path.exists(os.path.join(os.environ.get("XDG_RUNTIME_DIR","/nonexistent"),"pipewire-0")):
        return ["pw-play", "--raw", "--rate", str(HEART_RATE), "--channels", "1", "--format", "s16", "-"]
    if shutil.which("pacat") and (os.environ.get("PULSE_SERVER") or os.path.exists(os.path.join(os.environ.get("XDG_RUNTIME_DIR","/nonexistent"),"pulse/native"))):
        return ["pacat","--playback","--raw","--format=s16le","--rate=24000","--channels=1"]
    if shutil.which("aplay"):
        return ["aplay", "-q", "-t", "raw", "-f", "S16_LE", "-r", str(HEART_RATE), "-c", "1", "-"]
    return None


class Stream:
    """ffmpeg (leveler + speed) piped into the player, kept running for the whole reading."""

    def __init__(self):
        self.ff = self.player = None
        cmd = _player_cmd()
        if cmd is None or os.environ.get("HEART_STREAM", "on").lower() == "off":
            return
        try:
            self.player = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL)
            self.ff = subprocess.Popen(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "s16le", "-ar", str(HEART_RATE),
                 "-ac", "1", "-i", "pipe:0", "-af", _leveler_af(), "-f", "s16le", "-ar", str(HEART_RATE),
                 "-ac", "1", "pipe:1"],
                stdin=subprocess.PIPE, stdout=self.player.stdin, stderr=subprocess.DEVNULL)
            self.player.stdin.close()
        except OSError:
            self.close(kill=True)
            self.ff = None

    def ok(self):
        return self.ff is not None and self.ff.poll() is None and self.player.poll() is None

    def write(self, pcm):
        self.ff.stdin.write(pcm)
        self.ff.stdin.flush()

    def close(self, kill=False):
        for proc in (self.ff, self.player):
            if proc is None:
                continue
            try:
                if kill:
                    proc.kill()
                else:
                    if proc is self.ff and proc.stdin:
                        proc.stdin.close()
                    proc.wait()
            except Exception:
                pass

def _pcm_to_played_wav(pcm, tmp):
    """Leveled, speed-adjusted wav for finished PCM (the non-streaming path's last steps)."""
    fin = os.path.join(tmp, "sfin%d.wav" % int(time.time() * 1000))
    lev = fin[:-4] + "-lev.wav"
    with wave.open(fin, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(HEART_RATE)
        w.writeframes(pcm)
    subprocess.run(["ffmpeg", "-y", "-i", fin, "-af", _leveler_af(), lev], capture_output=True)
    if os.path.exists(lev):
        os.remove(fin)
        return lev
    return fin


def synth_chunk(text, idx, tmp):
    """Synthesize one chunk -> finished, leveled, speed-adjusted wav path.

    Raises RuntimeError on engine failure so the caller can report ERR.
    """
    raw = os.path.join(tmp, "raw%d.wav" % idx)
    fin = os.path.join(tmp, "fin%d.wav" % idx)
    lev = os.path.join(tmp, "lev%d.wav" % idx)
    if not synth_raw(text, raw):
        raise RuntimeError("engine failed on chunk %d" % idx)

    with wave.open(raw, "rb") as w:
        pcm = w.readframes(w.getnframes())
    finished = heart_finish(pcm)
    with wave.open(fin, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(HEART_RATE)
        w.writeframes(finished)

    af = LEVELER
    if abs(SPEED - 1.0) > 1e-3:
        af = af + (",atempo=%.3f" % SPEED)
    subprocess.run(["ffmpeg", "-y", "-i", fin, "-af", af, lev],
                   capture_output=True)
    play = lev if os.path.exists(lev) else fin
    for f in (raw, (fin if play != fin else None)):
        if f:
            try:
                os.remove(f)
            except OSError:
                pass
    return play


def main():
    text = get_text()
    if not text:
        out("NOTEXT")
        return 2
    out("GEN")
    chunks = make_chunks(text)
    tmp = tempfile.mkdtemp(prefix="read-heart-")

    # Producer synthesizes chunks in order, at most 2 ahead of playback
    # (bounded queue), so a long reading never fills the disk. The consumer
    # (this thread) plays each wav as it arrives -- so while chunk N plays,
    # chunk N+1 is already being made.
    ready = queue.Queue(maxsize=2)
    DONE, FAIL = object(), object()

    # Streaming leveler: one ffmpeg + player for the whole reading (started now, so it is up before the
    # first chunk is ready). Chunks are then raw finished PCM; otherwise the old per-chunk wav path.
    stream = Stream()
    use_stream = stream.ok()

    def producer():
        for i, ch in enumerate(chunks):
            try:
                item = chunk_pcm(ch, i, tmp) if use_stream else synth_chunk(ch, i, tmp)
            except Exception:
                ready.put(FAIL)
                return
            ready.put(item)
        ready.put(DONE)

    threading.Thread(target=producer, daemon=True).start()

    played = False
    try:
        while True:
            item = ready.get()
            if item is DONE:
                break
            if item is FAIL:
                if not played:
                    out("ERR")
                    return 1
                break                       # partial read; stop cleanly
            if isinstance(item, bytes):
                if not played:
                    out("PLAY")
                    played = True
                try:
                    stream.write(item)
                    continue
                except (BrokenPipeError, OSError, ValueError):
                    # player/ffmpeg died (e.g. no raw playback): finish this and later chunks the old way
                    stream.close(kill=True)
                    item = _pcm_to_played_wav(item, tmp)
            if not played:
                out("PLAY")
                played = True
            for _cmd in (["pw-play", item],
                         ["aplay", "-D", HEADSET, item],
                         ["aplay", item]):
                try:
                    if subprocess.run(_cmd, capture_output=True).returncode == 0:
                        break
                except FileNotFoundError:
                    continue
            try:
                os.remove(item)
            except OSError:
                pass
        if use_stream:
            stream.close()
        out("DONE")
        return 0
    finally:
        stream.close(kill=True)
        for f in os.listdir(tmp) if os.path.isdir(tmp) else []:
            try:
                os.remove(os.path.join(tmp, f))
            except OSError:
                pass
        try:
            os.rmdir(tmp)
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main())
