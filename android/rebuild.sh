#!/bin/bash
# Build on Linux x86-64 with Android NDK r27d at ./ndk or set ANDROID_NDK_HOME.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d ndk ];then ln -s "$ANDROID_NDK_HOME" ndk;fi
fetch(){
  if [ ! -f "$1" ];then curl -q -fLsS --retry 2 --proto '=https' "$3" -o "$1"; fi
  echo "$2  $1" | sha256sum -c -
}
mkdir -p assets lib/arm64-v8a
fetch es.tar.gz bb4338102ff3b49a81423da8a1a158b420124b055b60fa76cfb4b18677130a23 https://github.com/espeak-ng/espeak-ng/archive/refs/tags/1.52.0.tar.gz
fetch r8.jar badba8e0fd96dc9f41f53a0686f20fc08f1172a9816461fec13b6635b7c883fa https://storage.googleapis.com/r8-releases/raw/8.7.18/r8.jar
fetch punct.bz2 f173fd0253aba5a2258816a72dc2789e34f9a7ac27d29994e347adb9bdfe7305 https://github.com/k2-fsa/sherpa-onnx/releases/download/v2.0.4/sherpa-onnx-v2.0.4-android.tar.bz2
fetch model.bz2 9f5e5a72c7d2829635bd074fce92b6bbd5b78da8a52e7ad8ed1be933f366b99d https://github.com/k2-fsa/sherpa-onnx/releases/download/punctuation-models/sherpa-onnx-online-punct-en-2024-08-06.tar.bz2
hf=https://huggingface.co/lokutor-ai/oido-ctc-small-int8/resolve/4c623e538808cd50c0599eb3918dc0043548ba59
fetch assets/nemo8.tnm 452e332e21f46f161e383a1f26f36294785b2782cb3252928841dd7e6480c68b "$hf/nemo8.tnm"
fetch assets/nemo_lm.tlm 00f174f83ad70d865301304fd51897839c542d6f887f8e93e4e1b83938566a1f "$hf/nemo_lm.tlm"
fetch heart-nano-f32.gguf 9e9fddfc10c26e89f080c548be4778f191a3fb0ba877f35e05baf67da42f7476 https://huggingface.co/ampixa/sanoTTS/resolve/31d020e2232c142360cfd30ee3cf52b1e045ec81/gguf/heart-nano-f32.gguf
python3 weights.py
tar xjf model.bz2
cp sherpa-onnx-online-punct-en-2024-08-06/{model.int8.onnx,bpe.vocab} assets/
tar xjf punct.bz2 ./jniLibs/arm64-v8a
cp jniLibs/arm64-v8a/{libonnxruntime,libsherpa-onnx-c-api}.so lib/arm64-v8a/
tar xzf es.tar.gz
sed -i '/^if (SONIC_LIB AND SONIC_INC)/,/^endif()/d' espeak-ng-1.52.0/cmake/deps.cmake
opt="-GNinja -S espeak-ng-1.52.0 -DUSE_LIBSONIC=OFF -DUSE_ASYNC=OFF -DUSE_SPEECHPLAYER=OFF -DUSE_LIBPCAUDIO=OFF"
cmake $opt -B es-host
ninja -C es-host -j2
mkdir -p assets/espeak-ng-data/lang/gmw
cp es-host/espeak-ng-data/{en_dict,intonations,phondata,phonindex,phontab} assets/espeak-ng-data/
cp es-host/espeak-ng-data/lang/gmw/en{,-US} assets/espeak-ng-data/lang/gmw/
cmake $opt -B es-phone -DCMAKE_TOOLCHAIN_FILE=$PWD/ndk/build/cmake/android.toolchain.cmake -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-28 -DANDROID_SUPPORT_FLEXIBLE_PAGE_SIZES=ON -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=ON
ninja -C es-phone -j2 espeak-ng
bash native.sh phone
bash package.sh
