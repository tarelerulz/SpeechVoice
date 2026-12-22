#!/usr/bin/env python3
"""oido_worker.py: dictation worker for the Pi OS "Speak" window, using Oido (nemo8) instead of Moonshine.

It listens to the microphone, cuts the audio into phrases at pauses, transcribes each phrase with Oido on the CPU or on the
Pi's GPU, and types the text into the focused window. It prints the same tab-separated lines as ~/moonshine-v2/dictate_worker.py,
so the Speak window (stt.py) can run it unchanged:
    READY<TAB>engine    PARTIAL<TAB>text    FINAL<TAB>text    ERROR<TAB>message    STOPPED<TAB>

usage: oido_worker.py ENGINE [--wav clip.wav] [--no-type]
  ENGINE    oido-cpu      tasr_cli (nemo8 + language model, beam 4); the safe choice
            oido-gpu      encoder on the GPU (gpu-port-kit), greedy decoding (can spell stray letters on unusual words)
            oido-gpu-lm   encoder on the GPU, then beam search with the language model (tasr_lmdecode)
            oido-hybrid   like oido-gpu-lm, but a long phrase (>= 4.5 s) with a real pause is cut there: the GPU does the first part
                          while the CPU (cores 1-3, low priority) does the rest at the same time. Pi 4/400 only; any CPU problem
                          falls back to the whole phrase on the GPU. Typically ~35 % faster on long phrases.
  --wav     transcribe a file instead of the microphone (for testing); --no-type prints instead of typing

Layout (everything is found relative to this file, or through environment variables):
  bin/tasr_cli_a72_static, bin/tasr_lmdecode_static   or OIDO_CLI, OIDO_LMDECODE
  models/nemo8.tnm, models/nemo_lm.tlm                or OIDO_MODEL, OIDO_LM
  gpu-port-kit/                                       or OIDO_KIT   (only for the GPU engines)
Other settings: OIDO_MIC (sounddevice input device name or number), OIDO_SILENCE (seconds of quiet that end a phrase, 0.7),
OIDO_THRESH_DB (how far above the room noise speech must be, 10), OIDO_MIN_DB (absolute floor in dBFS, -48).
Not included compared with the author's tmux dictation: punctuation, spoken commands ("new line"), mic muting while reading aloud."""
import glob
import os
import re
import select
import subprocess
import sys
import tempfile
import threading
import time
import wave
from collections import deque

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
RATE = 16000
FRAME = 480                      # 30 ms
SILENCE_S = float(os.environ.get("OIDO_SILENCE", "0.7"))
ABOVE_DB = float(os.environ.get("OIDO_THRESH_DB", "10"))
MIN_DB = float(os.environ.get("OIDO_MIN_DB", "-48"))
PREROLL_S = 0.25
TAIL_S = 0.3                     # quiet kept after the last speech (the model's text shifts a little with the padding; this is a middle value)
MAX_PHRASE_S = 20.0
MIN_PHRASE_S = 0.25

def _has_dotprod():
    """True if this CPU has the ARMv8.2 dot-product instructions (Pi 5 / A76+); False on a Pi 4 (A72)."""
    try:
        with open("/proc/cpuinfo") as f:
            return "asimddp" in f.read()
    except Exception:
        return False


def _pick(dotprod_name, neon_name):
    """Prefer the dotprod build where the CPU supports it and the file is present; else the NEON (A72) build."""
    bindir = os.path.join(HERE, "bin")
    dp = os.path.join(bindir, dotprod_name)
    if _has_dotprod() and os.path.isfile(dp):
        return dp
    return os.path.join(bindir, neon_name)


# Pick the CPU binary by CPU features: dotprod build on a Pi 5 (when shipped),
# NEON build on a Pi 4. Falls back to the NEON build if no dotprod build exists,
# so a Pi 4 never runs dotprod code it cannot execute. Override with OIDO_CLI /
# OIDO_LMDECODE.
CLI = os.environ.get("OIDO_CLI") or os.path.join(HERE,"bin","tasr_cli")
LMDECODE = os.environ.get("OIDO_LMDECODE") or _pick("tasr_lmdecode_dotprod_static", "tasr_lmdecode_static")
MODEL = os.environ.get("OIDO_MODEL", os.path.join(HERE, "models", "nemo8.tnm"))
LM = os.environ.get("OIDO_LM", os.path.join(HERE, "models", "nemo_lm.tlm"))
KIT = os.environ.get("OIDO_KIT", os.path.join(HERE, "gpu-port-kit"))

# Punctuation + truecasing (sherpa-onnx online-punct, run in the ~/sherpa venv
# because the moonshine venv this worker runs in has no sherpa_onnx). Falls back
# to plain capitalization if the model or venv is missing. OIDO_PUNCT=0 turns it off.
SHERPA_PY = os.environ.get("OIDO_PUNCT_PY", os.path.expanduser("~/sherpa/bin/python"))
PUNCT_SERVER = os.path.join(HERE, "punct_server.py")
USE_PUNCT = os.environ.get("OIDO_PUNCT", "1").strip() not in ("0", "", "no", "false")

# Live partial text while you speak (GPU engines only): the in-progress phrase is
# re-decoded every OIDO_PARTIAL_EVERY seconds and shown (not typed) in the Speak
# window. OIDO_PARTIALS=0 turns it off. One GPU_LOCK serializes every GPU call so
# the partial thread and the main thread never hit the GPU server at once.
GPU_LOCK = threading.Lock()
PARTIALS = os.environ.get("OIDO_PARTIALS", "1").strip() not in ("0", "", "no", "false")
PARTIAL_EVERY_S = float(os.environ.get("OIDO_PARTIAL_EVERY", "0.6"))


def out(tag, text=""):
    sys.stdout.write(tag + "\t" + (text or "").replace("\n", " ") + "\n")
    sys.stdout.flush()


# ------------------------------------------------------------------ engines
class CpuEngine:
    """One reusable fast2 process per recording session, serialized for partial results."""
    name = "oido-cpu"
    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None
        self.exe = CLI
        if not os.environ.get('OIDO_CLI'):
            try:
                with open('/proc/cpuinfo') as fp:
                    flags = next(row for row in fp if row.startswith('flags')).split()
                if 'avx' in flags and 'sse4_1' in flags and os.access(CLI+'_fast2',os.X_OK):
                    self.exe = CLI+'_fast2'
            except (OSError, StopIteration):
                pass
        for p in (self.exe, MODEL, LM):
            if not os.path.isfile(p): raise FileNotFoundError(p)
        self.start()

    def start(self):
        env=os.environ.copy()
        env.setdefault("TASR_THREADS","3")
        self.proc=subprocess.Popen([self.exe,MODEL,"--lm",LM,"--beam","4","--serve"],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1,env=env)

    def transcribe(self,pcm):
        with self.lock,tempfile.NamedTemporaryFile(suffix=".wav",dir="/dev/shm" if os.access("/dev/shm",os.W_OK) else None) as f:
            with wave.open(f.name,"wb") as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(RATE)
                w.writeframes(pcm.astype("<i2").tobytes())
            for attempt in range(2):
                try:
                    if self.proc is None or self.proc.poll() is not None:self.start()
                    self.proc.stdin.write(f.name+"\n")
                    self.proc.stdin.flush()
                    if not select.select([self.proc.stdout],[],[],30)[0]:raise TimeoutError("Oido timed out")
                    line=self.proc.stdout.readline()
                    if not line.startswith(f.name+"\t"):raise OSError("Oido worker stopped unexpectedly")
                    return line.split("\t",1)[1].strip()
                except OSError:
                    self.stop()
                    if attempt:raise
                    self.exe=CLI
        return ""

    def stop(self):
        if self.proc:
            p=self.proc
            self.proc=None
            if p.poll() is None:p.terminate()
            try:p.wait(timeout=1)
            except subprocess.TimeoutExpired:p.kill();p.wait()
            p.stdout.close()
            try:p.stdin.close()
            except OSError:pass

    def close(self):
        with self.lock:self.stop()


class GpuEngine:
    """Encoder on the GPU through gpu-port-kit; with lm=True the scores go through tasr_lmdecode (beam search with the LM).
    A phrase the GPU fails on is transcribed on the CPU instead, so dictation keeps going."""

    def __init__(self, lm):
        self.name = "oido-gpu-lm" if lm else "oido-gpu"
        if not os.path.isdir(KIT):
            raise FileNotFoundError(KIT)
        for p in (MODEL, CLI):
            if not os.path.isfile(p):
                raise FileNotFoundError(p)
        os.environ.setdefault("GPUPORT_SPEECH_APP", os.path.join(KIT, "port"))   # kit looks for nemo_ref.py in ~/speech-app/port otherwise (missing on a clean install)
        os.environ.setdefault("GPUPORT_ASM", "1")            # hand-written matmul kernels (needs tools/exec_hybrid)
        os.environ["GPUPORT_MODEL"] = MODEL
        if lm:
            for p in (LM, LMDECODE):
                if not os.path.isfile(p):
                    raise FileNotFoundError(p)
            os.environ["GPUPORT_LM"], os.environ["GPUPORT_LMDECODE"] = LM, LMDECODE
        sys.path.insert(0, KIT)
        from gpuport.nemo8 import Nemo8Encoder
        self.enc = Nemo8Encoder().start()
        self.cpu = CpuEngine()

    def transcribe(self, pcm):
        try:
            return self.enc.transcribe(pcm).strip()
        except Exception as e:
            out("ERROR", "GPU failed, CPU for this phrase: %s" % e)
            return self.cpu.transcribe(pcm)

    def close(self):
        try:
            self.enc.close()
        except Exception:
            pass


class HybridTail:
    """Resident CPU engine (tasr_cli --serve, nice 19, cores 1-3) that transcribes the tail of a long phrase while the GPU does the head.
    Cut rule and timing constants were measured on a Pi 400 (GPU 800 MHz, hand-written QPU kernels); see hybrid/README.md in the oido repo."""
    MIN_S = float(os.environ.get("OIDO_HYBRID_MIN", "4.5"))        # shorter phrases stay GPU-only
    RATIO = float(os.environ.get("OIDO_HYBRID_RATIO", "0.05"))     # cut only where 100 ms energy <= RATIO x the phrase's speech level
    LO = float(os.environ.get("OIDO_HYBRID_LO", "0.28"))           # cut window as a fraction of the phrase
    HI = float(os.environ.get("OIDO_HYBRID_HI", "0.70"))
    # GPU time (ms) for N seconds of audio: a staircase at 64-frame (2.56 s) blocks
    GPU_PTS = [(0, 95), (2.56, 128), (2.57, 180), (5.12, 238), (5.13, 295), (7.68, 385), (7.69, 420), (10.24, 460), (10.25, 535),
               (15, 775), (19, 1080)]

    def __init__(self, use_lm=True):
        self.use_lm, self.p, self.lock, self.dead = use_lm, None, threading.Lock(), False
        threading.Thread(target=self._start, daemon=True).start()     # load the model while the first phrase is spoken

    def _start(self):
        try:
            cmd = ["nice", "-n", "19", "taskset", "-c", "1,2,3", CLI, MODEL]
            if self.use_lm:
                cmd += ["--lm", LM]
            cmd += ["--serve"]
            env = {**os.environ, "TASR_THREADS": "3", "OMP_NUM_THREADS": "3"}
            self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        except Exception as e:
            self.dead = True
            sys.stderr.write("hybrid: CPU engine failed to start, GPU only: %s\n" % e)

    def split(self, pcm):
        """Cut index (samples) or None: the quiet 100 ms window that balances estimated GPU head and CPU tail times; None if there
        is no real pause or the estimated gain is under 10 %."""
        n = len(pcm)
        if self.dead or self.p is None or self.p.poll() is not None or n < int(self.MIN_S * RATE):
            return None
        xs, ys = [q[0] for q in self.GPU_PTS], [q[1] for q in self.GPU_PTS]
        gpu_ms = lambda sec: float(np.interp(sec, xs, ys))
        a = np.abs(pcm.astype(np.float32)); c = np.concatenate([[0.0], np.cumsum(a)]); w = RATE // 10
        st = np.arange(0, n - w, 160); e_all = (c[st + w] - c[st]) / w
        thr = max(30.0, self.RATIO * float(np.percentile(e_all, 70)))
        best = None
        for s0 in range(int(self.LO * n), int(self.HI * n), 160):
            if (c[s0 + w] - c[s0]) / w > thr:
                continue
            cut = s0 + w // 2
            t = max(1.09 * gpu_ms(cut / RATE), 33.0 * (n - cut) / RATE + 4.0) + 10.0     # CPU tail ~33 ms per second of audio
            if best is None or t < best[0]:
                best = (t, cut)
        if best is None or best[0] > 0.9 * gpu_ms(n / RATE):
            return None
        return int(best[1])

    def tail(self, pcm_tail):
        """Text of the tail via the CPU engine, or None on any problem (the caller then redoes the phrase on the GPU)."""
        with self.lock:
            try:
                with tempfile.NamedTemporaryFile(suffix=".wav", dir="/dev/shm" if os.path.isdir("/dev/shm") else None) as f:
                    with wave.open(f.name, "wb") as w:
                        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
                        w.writeframes(pcm_tail.astype("<i2").tobytes())
                    self.p.stdin.write(f.name + "\n"); self.p.stdin.flush()
                    res = {}
                    def rd():
                        res["l"] = self.p.stdout.readline()
                    th = threading.Thread(target=rd, daemon=True); th.start(); th.join(5.0)
                    if th.is_alive() or not res.get("l"):
                        raise RuntimeError("CPU engine did not answer")
                    return res["l"].rstrip("\n").split("\t")[-1].strip()
            except Exception as e:
                sys.stderr.write("hybrid: CPU tail failed (%s); GPU only from now on\n" % e)
                self.dead = True
                try:
                    self.p.kill()
                except Exception:
                    pass
                return None

    def close(self):
        try:
            if self.p is not None:
                self.p.stdin.close(); self.p.wait(timeout=5)
        except Exception:
            pass


class HybridEngine(GpuEngine):
    """oido-gpu-lm plus the CPU tail split for long phrases. Live partials stay GPU-only (they are short and not typed)."""

    def __init__(self):
        if _has_dotprod():
            raise RuntimeError("oido-hybrid is tuned for the Pi 4/400 (V3D 4.2 GPU + A72 cores); use oido-gpu-lm here")
        if os.environ.get("GPUPORT_SPIN") is None:       # a performance governor already holds the clock up; don't burn a core doing it
            try:
                pol = glob.glob("/sys/devices/system/cpu/cpufreq/policy*/scaling_governor")
                if pol and all(open(g).read().strip() == "performance" for g in pol):
                    os.environ["GPUPORT_SPIN"] = "0"
            except OSError:
                pass
        super().__init__(lm=True)
        self.name = "oido-hybrid"
        self.hybrid = HybridTail(use_lm=True)

    def transcribe_partial(self, pcm):
        return GpuEngine.transcribe(self, pcm)

    def transcribe(self, pcm):
        try:
            cut = self.hybrid.split(pcm)
            if cut is None:
                return self.enc.transcribe(pcm).strip()
            res = {}
            th = threading.Thread(target=lambda: res.setdefault("t", self.hybrid.tail(pcm[cut:])), daemon=True)
            th.start()
            head = self.enc.transcribe(pcm[:cut]).strip()
            th.join(6.0)
            if res.get("t") is None:
                return self.enc.transcribe(pcm).strip()
            return (head + " " + res["t"]).strip()
        except Exception as e:
            out("ERROR", "GPU failed, CPU for this phrase: %s" % e)
            return self.cpu.transcribe(pcm)

    def close(self):
        self.hybrid.close()
        super().close()


class Punctuator:
    """Resident punct_server.py in the sherpa venv: one phrase of plain words in,
    the same words punctuated and capitalized out. Any failure disables it for the
    session and the rule-based fallback_tidy() takes over, so dictation never stops."""

    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()
        self.ok = False
        if not (USE_PUNCT and os.path.isfile(SHERPA_PY) and os.path.isfile(PUNCT_SERVER)):
            return
        try:
            self.proc = subprocess.Popen(
                [SHERPA_PY, PUNCT_SERVER],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, bufsize=1,
            )
            deadline = time.time() + float(os.environ.get("OIDO_PUNCT_WAIT", "30"))
            while time.time() < deadline and self.proc.poll() is None:
                r, _, _ = select.select([self.proc.stderr], [], [], max(0.1, deadline - time.time()))
                if not r:
                    continue
                msg = self.proc.stderr.readline()
                if "READY" in msg:
                    self.ok = True
                    break
                if "failed" in msg or msg == "":
                    break
        except Exception as e:
            out("ERROR", "punctuation off (%s); using plain capitalization" % e)
        if not self.ok:
            self._kill()
            out("ERROR", "punctuation model unavailable; using plain capitalization")

    def punctuate(self, text):
        """Return punctuated text, or None to fall back. Thread-safe."""
        if not self.ok or not text.strip():
            return None
        with self.lock:
            if not self.ok:
                return None
            try:
                self.proc.stdin.write(text.replace("\n", " ") + "\n")
                self.proc.stdin.flush()
                r, _, _ = select.select([self.proc.stdout], [], [], float(os.environ.get("OIDO_PUNCT_TIMEOUT", "4")))
                if not r:
                    raise TimeoutError("no reply")
                line = self.proc.stdout.readline()
                if line == "":
                    raise RuntimeError("server exited")
                return line.rstrip("\n")
            except Exception as e:
                self.ok = False
                self._kill()
                out("ERROR", "punctuation off (%s); using plain capitalization" % e)
                return None

    def _kill(self):
        try:
            if self.proc:
                self.proc.kill()
        except Exception:
            pass

    def close(self):
        self._kill()


class PartialWorker(threading.Thread):
    """Shows live text while you speak. The main loop hands it a snapshot of the
    in-progress phrase; it re-decodes on the GPU (under GPU_LOCK, so it never
    overlaps the final decode) and emits PARTIAL text. Partials are shown in the
    Speak window, never typed. Only the most recent snapshot is kept, so it
    self-throttles if decoding falls behind."""

    def __init__(self, eng, punct):
        super().__init__(daemon=True)
        self.eng = eng
        self.punct = punct
        self.cv = threading.Condition()
        self.pending = None
        self.stopped = False

    def submit(self, pcm):
        with self.cv:
            self.pending = pcm
            self.cv.notify()

    def shutdown(self):
        with self.cv:
            self.stopped = True
            self.cv.notify()

    def run(self):
        while True:
            with self.cv:
                while self.pending is None and not self.stopped:
                    self.cv.wait()
                if self.stopped:
                    return
                pcm, self.pending = self.pending, None
            try:
                with GPU_LOCK:
                    txt = getattr(self.eng, "transcribe_partial", self.eng.transcribe)(pcm)
            except Exception:
                continue
            if txt and txt.strip():
                out("PARTIAL", finish(txt, self.punct, final=False))


# ------------------------------------------------------------------ phrase detection
def db(x):
    return 10.0 * np.log10(float(np.mean(x.astype(np.float64) ** 2)) + 1e-12) - 90.3   # dBFS of int16 samples


class Segmenter:
    """Energy-based pause detector: speech = louder than the room noise by ABOVE_DB (and above MIN_DB)."""

    def __init__(self):
        self.noise = deque(maxlen=100)          # about 3 s of frame levels
        self.pre = deque(maxlen=int(PREROLL_S * RATE / FRAME))
        self.buf, self.speaking, self.quiet, self.loud = [], False, 0, 0

    def floor(self):
        return float(np.percentile(self.noise, 20)) if len(self.noise) > 10 else -60.0

    def feed(self, frame):
        """frame: FRAME int16 samples. Returns a finished phrase (int16 array) or None."""
        level = db(frame)
        is_speech = level > max(self.floor() + ABOVE_DB, MIN_DB)
        if not self.speaking:
            self.noise.append(level)
            self.pre.append(frame)
            self.loud = self.loud + 1 if is_speech else 0
            if self.loud >= 3:                   # 90 ms of speech starts a phrase
                self.speaking, self.quiet = True, 0
                self.buf = list(self.pre)
            return None
        self.buf.append(frame)
        self.quiet = 0 if is_speech else self.quiet + 1
        n = len(self.buf) * FRAME / RATE
        if self.quiet * FRAME / RATE >= SILENCE_S or n >= MAX_PHRASE_S:
            drop = max(0, self.quiet - int(TAIL_S * RATE / FRAME))          # keep only TAIL_S of the closing quiet
            pcm = np.concatenate(self.buf[:len(self.buf) - drop])
            speech = len(pcm) / RATE - min(self.quiet, int(TAIL_S * RATE / FRAME)) * FRAME / RATE
            self.buf, self.speaking, self.loud = [], False, 0
            self.pre.clear()
            return pcm if speech >= MIN_PHRASE_S else None
        return None


# Punctuation. With the sherpa punct model (through a Punctuator) the text comes
# back capitalized and punctuated and we only add the sentence-ending period;
# without it we fall back to plain capitalization. Each phrase is one pause-
# delimited utterance. Set OIDO_AUTO_PERIOD=0 to turn the trailing period off.
AUTO_PERIOD = os.environ.get("OIDO_AUTO_PERIOD", "1").strip() not in ("0", "", "no", "false")
TERMINAL = ".?!:,;\"')]}"


def add_terminal(text):
    if AUTO_PERIOD and text and text[-1] not in TERMINAL:
        text += "."
    return text


def fallback_tidy(text):
    text = re.sub(r"\bi\b", "I", text)
    text = re.sub(r"\bi('(?:m|ll|ve|d))\b", lambda m: "I" + m.group(1), text)
    text = text[:1].upper() + text[1:]
    return add_terminal(text)


def finish(text, punct=None, final=True):
    """Clean up a transcript. final=True ends it with a period; partials don't."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return ""
    p = punct.punctuate(text) if punct is not None else None
    if p is not None:
        p = p.strip()
        return add_terminal(p) if final else p
    t = fallback_tidy(text)
    return t if final else t.rstrip(".")


# ------------------------------------------------------------------ main
def main():
    args = sys.argv[1:]
    engine_name = args[0] if args and not args[0].startswith("--") else "oido-cpu"
    wav = args[args.index("--wav") + 1] if "--wav" in args else None
    typing = "--no-type" not in args
    try:
        if engine_name == "oido-cpu":
            eng = CpuEngine()
        elif engine_name in ("oido-gpu", "oido-gpu-lm"):
            eng = GpuEngine(lm=engine_name == "oido-gpu-lm")
        elif engine_name == "oido-hybrid":
            eng = HybridEngine()
        else:
            raise ValueError("unknown engine %r (oido-cpu, oido-gpu, oido-gpu-lm, oido-hybrid)" % engine_name)
    except Exception as e:
        out("ERROR", "cannot start %s: %s" % (engine_name, e))
        return 1
    send_text = None
    if typing:
        # Shared text injector: prefer the dev copy, else the one shipped beside
        # this worker (/opt/oido-dictate/inject.py) so it loads on a clean install.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        sys.path.insert(0, HERE)
        from inject import send_text

    punct = Punctuator()

    def handle(pcm):
        t0 = time.time()
        try:
            with GPU_LOCK:
                raw = eng.transcribe(pcm)
            text = finish(raw, punct, final=True)
        except Exception as e:
            out("ERROR", str(e))
            return
        if text:
            if send_text:
                send_text(text)
            out("FINAL", text)
        sys.stderr.write("[%s] %.1f s speech -> %.2f s\n" % (eng.name, len(pcm) / RATE, time.time() - t0))

    seg = Segmenter()
    pw = None
    if PARTIALS and isinstance(eng, GpuEngine):
        pw = PartialWorker(eng, punct)
        pw.start()
    out("READY", eng.name)
    try:
        if wav:
            with wave.open(wav) as w:
                if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
                    raise SystemExit("need 16 kHz mono 16-bit wav")
                x = np.frombuffer(w.readframes(w.getnframes()), "<i2")
            x = np.concatenate([x, np.zeros(int(1.5 * RATE), np.int16)])     # trailing quiet ends the last phrase
            for i in range(0, len(x) - FRAME + 1, FRAME):
                phrase = seg.feed(x[i:i + FRAME])
                if phrase is not None:
                    handle(phrase)
        else:
            import sounddevice as sd
            dev = os.environ.get("OIDO_MIC")
            if dev and dev.isdigit():
                dev = int(dev)
            # Open the mic. The usual failure here is "no input device": on a
            # PipeWire system a USB headset stuck in the "Pro Audio" profile hides
            # its microphone from ALSA/PortAudio, so there is nothing to open.
            try:
                stream = sd.InputStream(samplerate=RATE, channels=1, dtype="int16",
                                        blocksize=FRAME, device=dev or None)
            except Exception as e:
                try:
                    ins = [d["name"] for d in sd.query_devices()
                           if d["max_input_channels"] > 0]
                except Exception:
                    ins = []
                if not ins:
                    out("ERROR", "no microphone found. Plug one in. If you use a USB "
                        "headset on PipeWire it may be stuck in 'Pro Audio' profile, which "
                        "hides the mic: run  wpctl status  then  wpctl set-profile <card-id> 1")
                else:
                    out("ERROR", "cannot open microphone (%s). Set OIDO_MIC to one of: %s"
                        % (e, ", ".join(ins)))
                return 1
            last_partial = 0.0
            with stream:
                while True:
                    data, _ = stream.read(FRAME)
                    was = seg.speaking
                    phrase = seg.feed(data[:, 0].copy())
                    if seg.speaking and not was:
                        out("PARTIAL", "hearing youâ€¦")
                    if phrase is not None:
                        handle(phrase)
                        last_partial = 0.0
                    elif pw is not None and seg.speaking and seg.buf:
                        now = time.time()
                        if now - last_partial >= PARTIAL_EVERY_S and len(seg.buf) * FRAME / RATE >= 0.4:
                            pw.submit(np.concatenate(seg.buf).copy())
                            last_partial = now
    except KeyboardInterrupt:
        pass
    finally:
        if pw is not None:
            pw.shutdown()
        punct.close()
        eng.close()
        out("STOPPED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
