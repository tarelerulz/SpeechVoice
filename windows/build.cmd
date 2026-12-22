@echo off
setlocal
cd /d "%~dp0"
if not exist build mkdir build
copy /y downloads.txt build\ >nul
cd build
set "FW=%windir%\Microsoft.NET\Framework64\v4.0.30319"
"%FW%\csc.exe" /nologo /target:winexe /r:System.IO.Compression.dll,System.IO.Compression.FileSystem.dll /out:Fetch.exe ..\Fetch.cs || exit /b 1
start "" /wait Fetch.exe build
if errorlevel 1 exit /b 1
set "PATH=%CD%\cc\bin;%PATH%"
if not exist app\engine mkdir app\engine
if not exist app\voice mkdir app\voice
copy /y ..\src\voice\config.json app\voice\ >nul
set "S=..\src\tinyasr"
clang -O3 -DTASR_NW=8 -std=gnu11 -ffp-contract=off -I%S%/include -I%S% -include ../src/compat.h ../src/tasr_cli.c %S%/tinyasr.c %S%/kernels.c %S%/tinyasr_lm.c %S%/tasr_nemo.c %S%/tasr_seg.c -pthread -static -o app/oido.exe || exit /b 1
clang -mavx -msse4.1 -funroll-loops -O3 -DTASR_NW=8 -std=gnu11 -ffp-contract=off -I%S%/include -I%S% -include ../src/compat.h ../src/tasr_cli.c %S%/tinyasr.c %S%/kernels.c %S%/tinyasr_lm.c %S%/tasr_nemo.c %S%/tasr_seg.c -pthread -static -o app/oido-fast2.exe || exit /b 1
clang++ -I. -std=gnu++17 -O3 -static -municode ../src/voice.cpp audiocpp.lib -o app/engine/voice.exe || exit /b 1
clang -I. ../src/punct.c sherpa-onnx-c-api.lib -o app/engine/punct.exe || exit /b 1
clang++ -O3 -static ../src/heart-finish.cpp -o app/engine/finish.exe || exit /b 1
"%FW%\csc.exe" /nologo /target:winexe /platform:x64 /lib:%FW%\WPF /r:netstandard.dll,UIAutomationClient.dll,UIAutomationTypes.dll,WindowsBase.dll,payload\NAudio.Core.dll,payload\NAudio.WinMM.dll /out:app\SpeechVoice.exe ..\src\Speech.cs ..\src\Commands.cs ..\src\Desktop.cs ..\src\Fast.cs || exit /b 1
if "%1"=="helpers" exit /b 0
ISCC.exe /Q ..\web.iss
exit /b %errorlevel%
