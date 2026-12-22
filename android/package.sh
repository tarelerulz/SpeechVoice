#!/bin/bash
set -euo pipefail
sdk=/usr/lib/android-sdk/platforms/android-23/android.jar
mkdir -p res/drawable dex classes bundle/assets
cp voice.xml res/drawable/
cp -r assets/{espeak-ng-data,nano.bin,nemo8.tnm,nemo_lm.tlm,model.int8.onnx,bpe.vocab} bundle/assets/
javac -encoding UTF-8 --release 8 -classpath "$sdk" -d classes Main.java
java -Xmx640m -cp r8.jar com.android.tools.r8.D8 --min-api 28 --lib "$sdk" --output dex classes/net/tarelerulz/speechvoice/*.class
aapt package -f -I "$sdk" -M AndroidManifest.xml -S res -A bundle/assets -F raw.apk
(cd dex; zip -q ../raw.apk classes.dex)
zip -q raw.apk lib/arm64-v8a/*.so
zipalign -f 4 raw.apk aligned.apk
umask 077
if [ ! -f test-key.jks ];then
 openssl rand -hex 24 > keypass
 keytool -genkeypair -keystore test-key.jks -storepass:file keypass -keypass:file keypass -alias speechvoice -keyalg RSA -keysize 3072 -validity 3650 -dname "CN=SpeechVoice Personal Test" -storetype PKCS12
fi
apksigner sign --ks test-key.jks --ks-key-alias speechvoice --ks-pass file:keypass --out SpeechVoice.apk aligned.apk
apksigner verify --verbose SpeechVoice.apk
aapt dump badging SpeechVoice.apk | grep -E '^(package:|uses-permission:|sdkVersion|targetSdk|launchable-activity|native-code)'
ls -lh SpeechVoice.apk

