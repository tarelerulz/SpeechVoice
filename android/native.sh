#!/bin/bash
set -e
mode=$1
android=$PWD/ndk/toolchains/llvm/prebuilt/linux-x86_64/bin
if [ "$mode" = test ];then
 cc=aarch64-linux-gnu-gcc; cxx=aarch64-linux-gnu-g++; opts=-DTEST
else
 cc=$android/aarch64-linux-android28-clang; cxx=$android/aarch64-linux-android28-clang++; opts=""
fi
mkdir -p obj-$mode
obj=obj-$mode
common="-I native/tinyasr/include -I native/tinyasr -O3 -std=gnu11 -fPIC -DTASR_NW=8 -ffp-contract=off"
$cc $common -c native/hncpu2.c -o $obj/hn.o
$cc $common -march=armv8.2-a+fp16 -c native/half.c -o $obj/half.o
$cc $common -march=armv8.2-a+dotprod -c native/dot.c -o $obj/dot.o
$cxx -std=c++20 -O3 -Inative/tinyasr/include -Inative/tinyasr -fPIC $opts -c native/bridge.cpp -o $obj/bridge.o
if [ "$mode" = phone ];then
 $cc -O2 -shared -fPIC -Wl,-z,max-page-size=16384 -Wl,-soname,libchip.so native/chip.c -o lib/arm64-v8a/libchip.so
fi
for variant in speech speechdot;do
 flags=""
 if [ "$variant" = speechdot ];then flags="-march=armv8.2-a+dotprod -funroll-loops";fi
 for file in native/tinyasr/{tinyasr,kernels,tinyasr_lm,tasr_nemo,tasr_seg}.c;do
   $cc $common $flags -c "$file" -o "$obj/$(basename "$file").o"
 done
 if [ "$mode" = test ];then
    $cxx $obj/*.o -pthread -ldl -o armcheck-$variant
    qemu-aarch64 -cpu max -L /usr/aarch64-linux-gnu ./armcheck-$variant
 else
    $cxx -shared -static-libstdc++ -Wl,-z,max-page-size=16384 -Wl,--no-undefined -Wl,-soname,lib$variant.so $obj/*.o -Llib/arm64-v8a -lsherpa-onnx-c-api -ldl -lm -o lib/arm64-v8a/lib$variant.so
    $android/llvm-strip lib/arm64-v8a/lib$variant.so
 fi
done
if [ "$mode" = phone ];then
 cp -L es-phone/src/libespeak-ng/libespeak-ng.so lib/arm64-v8a/libespeak-ng.so
 $android/llvm-strip lib/arm64-v8a/libespeak-ng.so
fi
