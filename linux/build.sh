#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $(dpkg --print-architecture) = amd64 ]]
out=dist
mkdir -p "$out"
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
a=${AUDIO_SOURCE:-$PWD/audio.cpp}
b=${AUDIO_BUILD:-$PWD/audio-build}
if [ ! -d "$a" ]; then
 git init -q "$a"
 git -C "$a" fetch --depth=1 https://github.com/tarelerulz/audio.cpp.git 497c7f02cd0a941f80b19b7e4f966814b6ce0844
 git -C "$a" checkout --detach FETCH_HEAD
fi
if [ ! -x "$b/bin/audiocpp_cli" ] || [ ! -x "$b/bin/audiocpp_server" ]; then
 cmake -S "$a" -B "$b" -G Ninja -DCMAKE_BUILD_TYPE=Release -DAUDIOCPP_MODEL_SET=custom -DAUDIOCPP_MODELS=sanotts -DENGINE_ENABLE_NATIVE_CPU=OFF -DENGINE_ENABLE_OPENMP=ON -DAUDIOCPP_BUILD_NATIVE_MODEL_MANAGER=OFF -DENGINE_ENABLE_CPU_ALL_VARIANTS=OFF -DGGML_AVX=OFF -DGGML_AVX2=OFF -DGGML_FMA=OFF -DGGML_F16C=OFF -DGGML_SSE42=OFF -DGGML_BMI2=OFF -DGGML_LLAMAFILE=OFF -DENGINE_ENABLE_LLAMAFILE=OFF -DBUILD_SHARED_LIBS=OFF -DGGML_CCACHE=OFF -DCMAKE_CXX_FLAGS_RELEASE="-O2 -DNDEBUG"
 ninja -C "$b" -j"${JOBS:-2}" audiocpp_cli audiocpp_server
fi
cp -r heart-tts oido-dictate "$stage/"
h="$stage/heart-tts"; o="$stage/oido-dictate"
hb="$h/opt/heart-tts/build/bin"; ob="$o/opt/oido-dictate/bin"
mkdir -p "$hb" "$ob"
cp "$b/bin/audiocpp_cli" "$b/bin/audiocpp_server" "$hb/"
cp setup.py "$h/usr/bin/heart-fetch-models"
cp setup.py "$o/usr/bin/oido-setup"
cp "$a/LICENSE" "$h/usr/share/doc/heart-tts/audio-LICENSE"
for dep in ggml sentencepiece cJSON cpp-httplib libyaml; do
 for lic in "$a/external/$dep"/{LICENSE*,COPYING*}; do
  if [ -f "$lic" ]; then cp "$lic" "$h/usr/share/doc/heart-tts/$dep-$(basename "$lic")"; fi
 done
done
cp ime.xml "$o/usr/share/doc/oido-dictate/"
g++ -std=c++17 -O3 heart-finish.cpp -o "$hb/heart-finish"
g++ -std=c++17 -O3 -DDSP_ONLY -fPIC -shared heart-finish.cpp -o "$hb/libheart-finish.so"
gcc -O3 -std=gnu11 -pthread -DTASR_NW=8 -ffp-contract=off -Ioido-src/tinyasr/include -Ioido-src/tinyasr oido-src/tasr_cli.c oido-src/tinyasr/{tinyasr,kernels,tinyasr_lm,tasr_nemo,tasr_seg}.c -lm -o "$ob/tasr_cli"
gcc -O3 -mavx -msse4.1 -funroll-loops -std=gnu11 -pthread -DTASR_NW=8 -ffp-contract=off -Ioido-src/tinyasr/include -Ioido-src/tinyasr oido-src/tasr_cli.c oido-src/tinyasr/{tinyasr,kernels,tinyasr_lm,tasr_nemo,tasr_seg}.c -lm -o "$ob/tasr_cli_fast2"
wayland-scanner client-header ime.xml "$stage/ime.h"
wayland-scanner private-code ime.xml "$stage/ime.c"
gcc -O2 -I"$stage" imetype.c "$stage/ime.c" -lwayland-client -o "$ob/imetype"
strip "$hb"/* "$ob"/*
for name in heart-tts oido-dictate; do
 root="$stage/$name"
 gzip -9n "$root"/usr/share/man/man1/*.1
 find "$root" -type d -exec chmod 755 {} +
 find "$root" -type f -exec chmod 644 {} +
 chmod 755 "$root"/usr/bin/* "$root"/DEBIAN/postinst
 if [ "$name" = heart-tts ]; then chmod 755 "$hb"/* "$h/opt/heart-tts/read_worker.sh";else chmod 755 "$ob"/* "$o/usr/lib/oido-dictate/fetch-models.sh";fi
 echo "Installed-Size: $(du -sk "$root" | cut -f1)" >> "$root/DEBIAN/control"
 dpkg-deb -Zxz -z4 --root-owner-group --build "$root" "$out/"
done
(cd dist && sha256sum *.deb > SHA256SUMS)
