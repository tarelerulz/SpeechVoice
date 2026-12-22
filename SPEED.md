# All the numbers

Times are in milliseconds (ms). **Lower is faster.**

## At a glance

| Build | Oido: ~11 s of speech to text | Heart Nano: make a ~7 s sentence |
|---|---:|---:|
| Android phone, Linux terminal (Pixel 9) | 56 ms (a) | 46 ms (b) |
| FreeBSD PC | **138 ms** | **41 ms** |
| Windows 10, same PC | 141 ms | (c) |
| Linux on the same PC, under Windows (WSL1) | 159 ms | (d) |
| Raspberry Pi 400 | 308 ms | 50 ms |
| SpeechVoice Android app | not timed | not timed |
| Linux installed directly on a PC | not timed | not timed |

The PC is an Intel Core i5-2500. Oido times are with the model already loaded and leave out the wait to see you stopped talking.

* (a) A 10 s recording, not the 11 s one.
* (b) A 6.6 s sentence, not the same text as FreeBSD and the Pi.
* (c) Measured differently: 139 ms to get audio ready, including clarity filters and speed change.
* (d) Measured differently: 81 ms for synthesis and finishing of one chunk.

## Heart Nano in detail (whole program run, including loading)

FreeBSD and Pi 400 used the same four texts.

| Text | FreeBSD, 4 threads | FreeBSD, 1 thread | Pi 400, 4 threads | Pi 400, 1 thread |
|---|---:|---:|---:|---:|
| Short sentence | 29 ms | 34 ms | 39 ms | 52 ms |
| Sentence | 41 ms | 49 ms | 50 ms | 78 ms |
| Paragraph | 74 ms | 84 ms | 82 ms | 136 ms |
| Long text | 166 ms | 196 ms | 162 ms | 320 ms |

Phone (Linux terminal), its own texts:

| Text | 4 cores | 1 core |
|---|---:|---:|
| Short sentence | 39 ms | 31 ms |
| Sentence (6.6 s of sound) | 46 ms | 32 ms |
| Long text (71 s of sound) | 105 ms | 169 ms |

The Pi and phone rows use the [hn-fast](https://github.com/tarelerulz/hn-fast) build. FreeBSD uses the engine in heart-tts packages 0.1.3 to 0.1.5.

## Oido word accuracy

| 40 sentences, 447 words | Words wrong | Sentences with no mistakes |
|---|---:|---:|
| With the language model | 27 (about 6 in 100) | 24 |
| Without it | 21 (about 5 in 100) | 29 |

FreeBSD gave the **same text as the Pi 400** on all 40 sentences, both ways. The sentences are computer-made speech, so this does not test a real voice, a microphone, pause cutting or punctuation. Windows and Android were not tested.

## How and when

* FreeBSD: Oido 2026-12-17; Heart Nano 2026-12-15 (15 interleaved runs); word test 2026-12-22.
* Windows and WSL1: Codex, 2026-12-19. Details: [windows/BENCHMARKS.md](windows/BENCHMARKS.md).
* Pi 400: Oido 2026-12-22 (same clip and method as FreeBSD); Heart Nano 2026-11-25.
* Phone: Oido 2026-11-24; Heart Nano 2026-11-27.

More Pi results (graphics chip, older builds): [oido BENCHMARKS.md](https://github.com/tarelerulz/oido/blob/main/BENCHMARKS.md).
