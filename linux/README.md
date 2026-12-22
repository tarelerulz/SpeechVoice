# Oido and Heart for AMD64 Linux

Two separate Debian packages, based on tarelerulz/oido-dictate-deb 0.1.6 and tarelerulz/heart-tts 0.1.5. Built with Ubuntu 22.04 x86-64. Requires glibc 2.35 or later. Target desktops include Debian 12 and Ubuntu 22.04 or later on Intel or AMD x86-64. Debian itself has not been tested. This is a CPU port. Raspberry Pi V3D, QPU, NEON, dot-product and FP16 engines are ARM-specific.

## Install

Download both .deb files and SHA256SUMS to a folder, open a terminal there and run

    sha256sum -c SHA256SUMS
    sudo apt install ./oido-dictate_0.1.6+amd64.2_amd64.deb ./heart-tts_0.1.5+amd64.2_amd64.deb

Install either package on its own by omitting the other filename. These use the same package names as the Pi releases. Run the apps as your normal desktop user. Use a full desktop session with a microphone and sound output. WSL1 without a separate display/audio bridge cannot provide the full desktop experience.

## First launch

Choose Speak (Oido dictation) or Read Aloud in your applications menu. The first launch needs internet. To complete setup ahead of time, run these commands without sudo.

    oido-setup
    heart-fetch-models

Oido uses a private Python environment in ~/.local/share/oido-dictate and models in ~/.cache/oido-dictate/models. It fetches sounddevice and sherpa-onnx from the configured Python package index, Oido models from Lokutor on Hugging Face, and English punctuation weights from k2-fsa on GitHub. Heart downloads both Ampixa models to ~/.local/share/heart-tts/models. Speech weights are checksum checked during setup. Later runs work offline. Setup logs live under ~/.cache/oido-dictate and ~/.cache/heart-tts. To rerun setup use oido-setup --repair or heart-fetch-models --repair.

## Desktop controls

* Speak: click START, click your text field and speak. Pause to finish a phrase. Click STOP to end recording. The CPU engine uses the language model and automatic English punctuation. The floating Speak window is the one from the Pi Debian release. Separate terminal voice-command scripts and Windows hotkeys are outside these packages.
* Read Aloud: select text in another app or copy it, choose heart or heart-nano, pick a speed from 0.75x through 2x and click READ. Click STOP to interrupt playback. Auto keeps the speech server warm on localhost for later sentences. CPU uses a fresh process per sentence. Set HEART_SERVE=off to avoid the local server. For sensitive text, note that one-shot synthesis passes text in process arguments.
* X11 uses xclip and xdotool. On Wayland, direct insertion requires a compositor that supports input-method-v2 or wtype. When typing is blocked, check the clipboard and paste manually. Wayland selection access also varies by compositor. X11 is the best tested option here.
* For the terminal, run oido-speak or read-aloud. Try HEART_SPEED=1.5 HEART_VOICE=heart-nano heart-say "Hello from Linux". Audio playback uses PipeWire, PulseAudio or ALSA.

## Diagnostics

    oido-doctor
    oido-fetch-models check
    heart-tts-doctor
    heart-tts-bench --quick

For removal, run sudo apt remove oido-dictate heart-tts. Per-user downloads are kept.

## Build from source

Extract the source archive to a Linux filesystem, then run

    sudo apt install build-essential git cmake ninja-build libwayland-dev libwayland-bin dpkg-dev
    bash build.sh

The script downloads the pinned tarelerulz/audio.cpp revision into audio.cpp on first build and selects the sanoTTS engine. Use JOBS=2 on older desktops. The resulting packages and hashes appear in dist. Build inputs can be overridden with AUDIO_SOURCE and AUDIO_BUILD for a verified local source tree and matching binaries. Use a clean build directory for a new target.

## Sources and notices

The package port uses GPLv3. See LICENSE, the notices under each usr/share/doc directory and the original notices in ime.xml. The new Wayland helper communicates over private pipes. The native Oido CPU sources are from https://github.com/tarelerulz/oido at 9faede1af86431ea0d5341fd1303e9160c9e0db3. Heart uses https://github.com/tarelerulz/audio.cpp at 497c7f02cd0a941f80b19b7e4f966814b6ce0844 and the upstream heart-tts finishing code. The distribution packages contain the compiled engines and independent upstream notices. The source kit fetches pinned audio.cpp source during the build. Preserve that matching source and its third-party notices alongside any public binary release.

Models retain their publishers' terms. See https://huggingface.co/lokutor-ai/oido-ctc-small-int8 (Lokutor AI, CC BY 4.0), https://huggingface.co/ampixa/sanoTTS and https://github.com/k2-fsa/sherpa-onnx/releases/tag/punctuation-models. The original ARM packaging notices describe ARM package contents. No model weights are bundled in these AMD64 packages.

## Fast2 release (December 19, 2026)

Based on the x86-sse41-faster-kernels branch with oido-fast2.patch from https://github.com/tarelerulz/oido-dictate-deb/releases/tag/freebsd-v0.1.5 applied. The direct speech engine uses 3 threads by default during dictation. Set TASR_THREADS explicitly for a different thread count. The worker keeps models in memory for the recording session. It uses tasr_cli_fast2 when the CPU reports AVX and SSE4.1, with the generic tasr_cli available as a fallback. The reader reuses the native finishing library rather than spawning a helper per sentence. The original helper remains available as a fallback. Same Pi-style launchers and controls. Close the old apps before upgrading and restart the desktop launchers afterwards.

For an explicit generic CPU test run OIDO_CLI=/opt/oido-dictate/bin/tasr_cli oido-speak. The two kernel tests are in oido-src. Build each against oido-src/tinyasr/kernels.c with the same AVX compiler flags as build.sh.
