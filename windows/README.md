# SpeechVoice for Windows 10 x64

Offline dictation with Oido and playback with Heart and Heart Nano. Windows 10 22H2 x64 is the test target. Setup requires .NET Framework 4.8, Windows curl and tar and an internet connection. The web build uses a separate app folder. Keep one copy open at a time. The app does not save your transcript when the window closes. Local process arguments can contain text.

* Ctrl+Shift+F8 toggles dictation in a supported text field. Keep focus there. Press Commands for examples.
* Ctrl+Shift+F9 reads the selection or stops playback. Use Read clipboard if an app does not expose its selection.

## Build from a clean source checkout

On 64-bit Windows, install Inno Setup 6.7.3 with ISCC.exe on PATH. Run build.cmd from a short writable path. The build uses Windows .NET Framework csc, curl and tar. Fetch.cs retrieves a verified LLVM-MinGW compiler, Sherpa header and import library, archive reader and NAudio dependencies. The developer downloads the compiler, not the end user. The output is build/SpeechVoice-Web-1.2.0.exe. Never publish the build directory. Rebuild from a fresh checkout when changing dependencies.

## Included code

The proposed Windows application and installer source license is GPL-3.0-only, without warranty (LICENSE). Upstream notices and terms remain in force. The release includes corresponding Windows and native helper source, setup scripts and the pinned SHA-256 manifest. The setup engine is Inno Setup by Jordan Russell and Martijn Laan, used under its own license. The compiled native helpers include compiler support code. See notices for LLVM exceptions, MinGW runtime terms and winpthreads.

* Oido CPU sources from https://github.com/tarelerulz/oido/tree/9faede1af86431ea0d5341fd1303e9160c9e0db3 (Lokutor and contributors, GPLv3). Applied the FreeBSD 0.1.5 oido-fast2.patch for AMD64. The Windows port uses compat.h and build.cmd. No model files are included.
* Heart finishing code from https://github.com/tarelerulz/heart-tts/tree/84f071670bc31d0c2eba565b91caf7887af5d2d2 (Tarel, GPLv3), changed 2026-12-18 to use binary files on Windows. Heart Nano architecture metadata in src/voice/config.json comes from the v0.1.5 package, Ampixa sanoTTS. Original packaging notices refer to upstream releases, not the contents of this one.

## Downloaded separately

See downloads.txt for exact locations and digests. Each item retains its own terms. Build-only inputs include LLVM-MinGW, Sherpa C API header and import library. Setup skips the toolchain. Microsoft runtime prerequisites are proprietary. The audio.cpp upstream ZIP includes Microsoft DLLs. The client extracts only the C API engine, CLI, GGML libraries, license and model specifications. Microsoft runtimes are taken from the system or official Microsoft installer.

* https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files and https://dotnet.microsoft.com/en-us/download/dotnet-framework/net48
* https://huggingface.co/lokutor-ai/oido-ctc-small-int8 by Lokutor AI, English acoustic and LM files unchanged, CC BY 4.0 https://creativecommons.org/licenses/by/4.0/
* https://huggingface.co/ampixa/sanoTTS by Ampixa, GPLv3 project, Heart and Heart Nano weights. Consult publisher terms for specific models and uses.
* https://github.com/k2-fsa/sherpa-onnx (Apache 2.0), ONNX Runtime (MIT) and https://github.com/k2-fsa/sherpa-onnx/releases/tag/punctuation-models for the English punctuation model. Verify model terms separately from engine terms.
* https://github.com/0xShug0/audio.cpp (Apache 2.0), https://github.com/espeak-ng/espeak-ng (GPLv3 or later) via espeakng-loader, https://ffmpeg.org/legal.html (GPL-enabled FFmpeg build via imageio-ffmpeg).
* https://github.com/naudio/NAudio (2.2.1 Core and WinMM, MIT), https://github.com/icsharpcode/SharpZipLib (1.4.2, MIT), https://github.com/mstorsjo/llvm-mingw (build only).

## Publishing checklist

Confirm your right to license the Windows contributions and the metadata. Review the exact upstream model and binary terms, including automatic downloads and any third-party notices. Keep the complete source for the installer version available alongside any binaries at no extra charge. Do not upload an installed tree, cache, earlier offline installer or portable archive. Test missing prerequisites on a clean machine. This is a technical release candidate, not legal certification.

## Version 1.2.0

Oido fast2 uses three threads and an AVX/SSE4.1 worker on supported processors. A baseline worker is included. Oido, Sherpa punctuation and audio.cpp now use per-app workers with private pipes that exit when SpeechVoice closes. No local HTTP service is required. The Windows GUI includes microphone selection, live level indication and a targeted email button.

Fast2 patch https://github.com/tarelerulz/oido-dictate-deb/releases/tag/freebsd-v0.1.5
Changes made 2026-12-18 include the Windows host adaptations, the local Heart DSP worker, persistent recognition, and the published fast2 patch. The model and audio.cpp downloads retain their original terms. Close older instances before starting.
