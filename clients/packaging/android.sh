#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
sdk="${ANDROID_HOME:-$HOME/Android/Sdk}"
tools="$sdk/build-tools/${BUILD_TOOLS:-36.0.0}"
android="$sdk/platforms/${ANDROID_PLATFORM:-android-37.2}/android.jar"
out="$PWD/dist/clients/AgentHub-4.3.0-Android.apk"
mkdir -p .audit/packages
b=$(mktemp -d "$PWD/.audit/packages/apk-XXXXXX")
mkdir -p "$b/classes" dist/clients
"$tools/aapt2" compile --dir clients/android/res -o "$b/res.zip"
"$tools/aapt2" link -o "$b/resources.apk" -I "$android" --manifest clients/android/AndroidManifest.xml "$b/res.zip"
javac -encoding UTF-8 -source 8 -target 8 -bootclasspath "$tools/core-lambda-stubs.jar:$android" -d "$b/classes" clients/android/src/org/example/agenthub/MainActivity.java
jar cf "$b/program.jar" -C "$b/classes" .
"$tools/d8" --min-api 26 --lib "$android" --output "$b" "$b/program.jar"
(cd "$b"; zip -q resources.apk classes.dex)
"$tools/zipalign" -f -p 4 "$b/resources.apk" "$b/aligned.apk"
umask 077
store="$HOME/Documents/credentials/agent-hub-android-signing"
mkdir -p -m 700 "$store"
if ! test -e "$store/release.p12";then
 test ! -f "$store/release.pass"
 openssl rand -hex 32 >"$store/release.pass"
 keytool -genkeypair -storetype PKCS12 -keystore "$store/release.p12" -alias agenthub -storepass:file "$store/release.pass" -keyalg RSA -keysize 3072 -validity 10000 -dname "CN=Agent Hub Android"
fi
"$tools/apksigner" sign --ks "$store/release.p12" --ks-pass "file:$store/release.pass" --ks-key-alias agenthub --v4-signing-enabled false --out "$out" "$b/aligned.apk"
"$tools/zipalign" -c 4 "$out"
"$tools/apksigner" verify --verbose --print-certs "$out" | head -12
chmod 644 "$out"
