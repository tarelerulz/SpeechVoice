# Speed: FreeBSD and Windows

Both were measured on the same PC (Intel Core i5-2500). All times are in milliseconds (ms); lower is better.

## Oido

| Oido dictation: speech to text, 11 s clip, 3 threads, model already loaded | Time |
|---|---:|
| FreeBSD 15 (package 0.1.5) | **138 ms** |
| Windows 10 (SpeechVoice 1.2.0) | **141 ms** |
| Windows 10 app, with punctuation added | 165 ms |

## Heart Nano

| Heart Nano on FreeBSD 15 (engine in packages 0.1.3 to 0.1.5) | Audio made | 4 threads | 1 thread |
|---|---:|---:|---:|
| Short sentence | 3.3 s | **29 ms** | 34 ms |
| Sentence | 6.9 s | **41 ms** | 49 ms |
| Paragraph | 15.5 s | **74 ms** | 84 ms |
| Long text | 42.6 s | **166 ms** | 196 ms |

| Heart Nano on Windows 10 (SpeechVoice 1.2.0) | Time |
|---|---:|
| Audio made ready to play (voice, clarity filters, speed) | **139 ms** |

The Windows and FreeBSD Heart Nano times are **not comparable**: they time different steps and different text.

## Oido word accuracy (FreeBSD)

| 40 sentences, 447 words | Words wrong | Sentences with no mistakes |
|---|---:|---:|
| With the language model | 27 (about 6 in 100) | 24 |
| Without it | 21 (about 5 in 100) | 29 |

The FreeBSD engine gave the **same text as the Raspberry Pi 400** on all 40 sentences, both ways. The sentences are computer-made speech, so this does not test a real voice, a microphone, pause cutting or punctuation. Windows and Android were not tested. (2026-12-22)

## How these were measured

* FreeBSD Oido: median, language model beam 4, the JFK sample clip (11 s). 2026-12-17.
* FreeBSD Heart Nano: whole program run including model loading, 15 interleaved runs, 2026-12-15. Measured on the engine build that went into the packages.
* Windows: median with models loaded, same JFK clip for Oido. Full notes: [windows/BENCHMARKS.md](windows/BENCHMARKS.md).
* Not included: waiting for you to stop talking, the microphone, typing, or speaker playback.

Raspberry Pi and phone numbers: [oido BENCHMARKS.md](https://github.com/tarelerulz/oido/blob/main/BENCHMARKS.md) and [heart-tts](https://github.com/tarelerulz/heart-tts#readme).
