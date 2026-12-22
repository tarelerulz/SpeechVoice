# SpeechVoice

Offline dictation (Oido) and read-aloud (Heart Nano) apps. Both are **test releases**. Both have been tested and work: Windows on a Windows 10 PC, Android on a phone.

| Platform | Download | Source |
|---|---|---|
| Windows 10 x64 | [windows-v1.2.0](https://github.com/tarelerulz/SpeechVoice/releases/tag/windows-v1.2.0) | [windows/](windows/) |
| Android 9+ (ARM64) | [android-v0.4](https://github.com/tarelerulz/SpeechVoice/releases/tag/android-v0.4) | [android/](android/) |

Linux packages are in [oido-dictate-deb](https://github.com/tarelerulz/oido-dictate-deb/releases) and [heart-tts](https://github.com/tarelerulz/heart-tts/releases).

## Speed

FreeBSD and Windows times for Oido and Heart Nano: **[SPEED.md](SPEED.md)**

GPL-3.0. Bundled and downloaded parts keep their own licenses: see [android/notices/NOTICES.md](android/notices/NOTICES.md), [windows/notices](windows/notices) and [windows/README.md](windows/README.md).

The Windows installer does not contain Microsoft's runtime files; setup gets the Visual C++ runtime from Microsoft if it is missing.
