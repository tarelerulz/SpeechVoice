# SpeechVoice for Android — personal test build 0.4

ARM64 only. Android 9+ with a Pixel 9 as the intended test device. No network access. Oido is the English dictation engine. Heart Nano reads the selection or all text. Share plain text from another app or copy a transcript out. No keyboard, background service or system-wide hotkeys. Recordings are limited to 60 seconds per tap and are processed in memory. Switching apps stops recording or playback. Save text you wish to keep before leaving.

Build on Linux x86-64 in a clean directory. Install OpenJDK 17, aapt, apksigner, android-sdk-platform-23, zipalign, zip, openssl, bzip2, curl, Python 3, cmake, ninja-build and build-essential. Set ANDROID_NDK_HOME to Android NDK r27d. Run bash rebuild.sh. It downloads dependencies and models and creates a fresh local signing key for test builds. Never commit the key, password, downloaded archive cache or extracted models. A build signed by another key requires uninstalling the original app first. Use a clean Linux environment with normal ELF support. The WSL1 host used for testing needed its NDK clang driver invoked through the Linux dynamic linker.

GPLv3 test port. Includes Oido sources from https://github.com/tarelerulz/oido and a CPU-only adaptation of https://github.com/tarelerulz/hn-fast using JNI, a repacked FP32 tensor file and changed seed generation. Refer to notices and LICENSE. Models by Lokutor AI https://huggingface.co/lokutor-ai/oido-ctc-small-int8 (CC BY 4.0, unchanged model files, https://creativecommons.org/licenses/by/4.0/) and Ampixa https://huggingface.co/ampixa/sanoTTS (Heart Nano FP32, repacked). Pronunciation uses eSpeak NG 1.52.0. Punctuation uses sherpa-onnx 2.0.4, ONNX Runtime and the English online punctuation model. Exact dependencies are in rebuild.sh. The APK bundles these resources for private testing. Review upstream terms and corresponding-source and attribution requirements before public release.

Version 0.2 normalizes English apostrophes between letters only in voice input and preloads the Oido and Heart Nano models on the serial speech worker. ARM emulation tested both apostrophe styles and the JFK recording. The APK is signed with the same local test key as 0.1. The signing key is not included. Hardware testing on a Pixel is still needed.

## Version 0.3.0 • Pixel 9 engine test

Install the APK over 0.2 with the same test signer. No runtime downloads. The microphone permission is only for Dictate. The app selects the DOTPROD Oido build if ARM ASIMDDP is present, otherwise it loads the baseline NEON build. Oido uses three threads and the language model. The recognition timer starts after recording stops and includes punctuation. The first use may include loading the punctuation model. The Android result is not directly comparable to the 56 ms Linux VM benchmark.

Tap the engine name under Heart Nano to choose a supported mode. Selection persists. Playback rate is independent. These are Android implementations of the named Linux tiers. The public hn-fast source had a mode setter but did not dispatch to optimized paths. This port changes the decoder in hncpu2.c and adds half.c and dot.c. Numeric output may differ.

* cpu-neon (default) retains the original FP32 path.
* cpu-fp16-pw uses FP16 for the decoder pointwise layers.
* cpu-fp16 also uses FP16 in the paired magnitude/phase head.
* cpu-dotprod16 uses signed 8-bit dot products with a second residual plane for improved precision in the paired head.
* cpu-dotprod uses a quantized paired head with NEON pointwise layers.
* cpu-dotprod-fp16 combines the quantized head and FP16 pointwise layers.

Compare runs a built-in sentence silently with one warm-up per mode, rotating the order for three timed runs. It shows median synthesis milliseconds and speed relative to NEON. Lower times are better. Tap Copy to keep the results. Repeat on a cool phone and listen at 1x before choosing an engine. This benchmark includes text handling, synthesis, native finishing and delivery of PCM to Java. It excludes Android playback. Both ARM Oido variants and all six synthesis paths were exercised in QEMU, not on physical hardware. Do not treat emulator timing as Pixel timing.

For the optional ARM Linux test, install qemu-user and g++-aarch64-linux-gnu. Provide assets/sample.raw (16 kHz signed 16-bit mono little-endian speech) and a matching ARM64 Linux espeak-ng library under es-arm/src/libespeak-ng before running bash native.sh test. Neither is needed to build the APK.

## Version 0.4.0 • Native clarity

Clarity is enabled by default. Turn it off beside Heart Nano for the sound used by version 0.3. The app saves the setting. Both settings use the original gain, gate, consonant lift and peak handling. The new native processing follows the 24 kHz mono PCM stage for all six engines and precedes Android playback speed control. It never processes microphone input. The Compare test follows the same switch.

The C++ filter in native/clarity.h applies a 3 kHz high shelf (+3 dB, Q 0.5) and RMS soft-knee compression (threshold -26 dB, 2.5:1 ratio, 2 ms attack, 30 ms release, knee factor 6, +11 dB makeup). It preserves filter state between chunks in one reading and resets on the next reading. It uses floating-point intermediate samples to avoid clipping between filters, so output need not be bit-identical to FFmpeg. No FFmpeg binary is included. The output may be louder. Start at a comfortable low playback volume.
