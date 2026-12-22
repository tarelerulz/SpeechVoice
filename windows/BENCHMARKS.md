# SpeechVoice 1.2 performance on the Intel Core i5-2500

Measured on this Windows 10 Pro desktop with Ubuntu 22.04 under WSL1. Times in milliseconds, lower is better. The speech input was the repository JFK clip (11 seconds, mono PCM16, 16 kHz). These measurements exclude waiting for a pause, microphone capture and typing.

| Measurement | Previous | Fast2 |
|---|---:|---:|
| Windows Oido recognition only, warm | 759.36 | 140.74 |
| Ubuntu WSL Oido recognition only, warm | 513.23 | 159.07 |
| Windows app recognition with punctuation | 911.46 | 165.41 |
| Windows Heart Nano audio preparation | 344.92 | 139.40 |
| Ubuntu WSL Heart Nano synthesis and finishing | 87.10 | 80.71 |

Recognition only used 3 threads, language model beam 4 and the median of nine interleaved requests on each build with its model loaded. The optimized and baseline engines produced identical raw text on the JFK recording and ten shorter excerpts on both platforms. The two kernel tests passed on both platforms. These are regression checks on one recording, not a general accuracy benchmark.

Windows app rows use the median of seven repeated calls after a first call. Audio preparation covers synthesis, clarity filters, speed adjustment and WAV preparation at 1x without speaker playback. The app now loads models in the background at startup. The WSL voice row uses nine interleaved requests per build at the chunk level with the shared local server, excluding the playback leveler. The Linux old and new samples were byte-identical. The two OS voice tests cover different steps.

Both Windows voices passed all six playback speed checks. The email insertion test used recorded audio and a separate test editor. Actual headset-to-email latency and native Debian desktop behavior have not been measured.
