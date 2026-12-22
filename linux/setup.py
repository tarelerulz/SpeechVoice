#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import hashlib, sys, os, shutil, subprocess, tempfile, threading, queue, fcntl
heart = Path(sys.argv[0]).name.startswith('heart')
name = 'heart-tts' if heart else 'oido-dictate'
home=Path.home()
data=Path(os.getenv('XDG_DATA_HOME',home/'.local/share'))/name
cache=Path(os.getenv('XDG_CACHE_HOME',home/'.cache'))/name
data.mkdir(parents=True,exist_ok=True)
cache.mkdir(parents=True,exist_ok=True)
python=data/'venv/bin/python'
target=Path(os.getenv('HEART_MODELS',data/'models'))
models=Path(os.getenv('OIDO_MODELS_DIR',cache/'models'))
if Path('/var/lib/oido-dictate/models/nemo8.tnm').is_file(): models=Path('/var/lib/oido-dictate/models')
nano=target/'sanoTTS-heart-nano-GGUF'
full=target/'sanoTTS-heart-GGUF'
rev='https://huggingface.co/ampixa/sanoTTS/resolve/31d020e2232c142360cfd30ee3cf52b1e045ec81/gguf/'
weights=[
 (nano/'heart-nano-f32.gguf','heart-nano-f32.gguf','9e9fddfc10c26e89f080c548be4778f191a3fb0ba877f35e05baf67da42f7476'),
 (full/'heart-f32.gguf','heart/heart-f32.gguf','b2096b1931f7a3ee238e1fc7794502ec6e10a33f0848fd05bb2c1ee90cb9398c'),
 (full/'config.json','heart/config.json','0b3ffed9db2975352d662b4648006e1e6dfde9892bd30dcac6feA3D013607dd6'.lower())]
def valid(p,h):return p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==h
def ready():
 if heart:return (nano/'config.json').is_file() and all(valid(p,h) for p,u,h in weights)
 return python.exists() and (data/('ready-'+sys.implementation.cache_tag)).exists() and all((models/n).is_file() for n in ('nemo8.tnm','nemo_lm.tlm','sherpa-onnx-online-punct-en/model.int8.onnx','sherpa-onnx-online-punct-en/bpe.vocab'))
def run(*args,**kw):
 with (cache/'setup.log').open('a') as f:
  subprocess.run(args,check=True,stdout=f,stderr=subprocess.STDOUT,**kw)
def setup():
 with (data/'.setup.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  if heart:
   for path,remote,h in weights:
    path.parent.mkdir(exist_ok=True,parents=True)
    if valid(path,h):continue
    tmp=path.with_suffix('.part')
    run('curl','-q','--proto','=https','-fLsS','--retry','3','-o',tmp,rev+remote)
    if not valid(tmp,h):raise ValueError('Checksum mismatch: '+remote)
    tmp.replace(path)
   shutil.copyfile('/opt/heart-tts/nano-config.json',nano/'config.json')
  else:
   tag=data/('ready-'+sys.implementation.cache_tag)
   if not python.exists() or not tag.exists() or "--repair" in sys.argv:
    run(sys.executable,'-m','venv','--system-site-packages',data/'venv')
    run(python,'-m','pip','install','--disable-pip-version-check','--only-binary=:all:','sounddevice==0.5.6','sherpa-onnx==2.0.4')
    run(python,'-c','import sounddevice, sherpa_onnx, numpy')
    tag.touch()
   run('/usr/lib/oido-dictate/fetch-models.sh','cpu',env=dict(os.environ,OIDO_MODELS_DIR=str(models)))
  if not ready():raise RuntimeError('Incomplete setup')
if ready() and '--repair' not in sys.argv:sys.exit()
if '--gui' not in sys.argv:
 print('Preparing',name,'using publisher downloads. Log:',cache/'setup.log')
 setup()
else:
 import tkinter as tk
 from tkinter import messagebox,ttk
 q=queue.Queue()
 root=tk.Tk()
 root.title('Read Aloud' if heart else 'Speak')
 root.configure(bg='#1e1e24')
 tk.Label(root,text='Preparing '+('Heart voices' if heart else 'Oido dictation')+'…\nDownloading files for offline use.',fg='white',bg='#1e1e24',padx=32,pady=16).pack()
 progress=ttk.Progressbar(root,mode='indeterminate')
 progress.pack(fill='x',padx=20,pady=12)
 progress.start()
 def worker():
  try:setup();q.put(None)
  except Exception as exc:q.put(str(exc))
 def check():
  if q.empty():root.after(100,check);return
  error=q.get()
  if error:messagebox.showerror('Setup failed',error+'\nSee '+str(cache/'setup.log'))
  root.destroy()
 threading.Thread(target=worker,daemon=True).start()
 root.after(100,check)
 root.mainloop()
 sys.exit(0 if ready() else 1)

