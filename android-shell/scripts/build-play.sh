#!/bin/bash
# Build the existing Google Play listing, keeping its original Java activity.
set -euo pipefail
cd "$(dirname "$0")/.."
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
export JYOTISH_PLAY_BUILD=1
test -f keystore/key.properties || { echo "Play upload keystore configuration is missing."; exit 1; }
test -x node_modules/.bin/cap || { echo "Run npm ci in android-shell first."; exit 1; }
restore_local_assets() {
  JYOTISH_PLAY_BUILD=0 node_modules/.bin/cap copy android >/dev/null
}
trap restore_local_assets EXIT
node_modules/.bin/cap sync android
(cd android && ./gradlew assembleRelease bundleRelease testReleaseUnitTest --no-daemon)
aab=android/app/build/outputs/bundle/release/app-release.aab
apk=android/app/build/outputs/apk/release/app-release.apk
node - "$aab" "$apk" <<'JS'
const {execFileSync} = require("node:child_process");
for (const file of process.argv.slice(2)) {
  const prefix = file.endsWith(".aab") ? "base/" : "";
  const cfg = JSON.parse(execFileSync("unzip", ["-p", file, prefix+"assets/capacitor.config.json"]));
  if (cfg.appId !== "com.jyotishai.chat" || cfg.server?.url !== "https://jyotish-ai-kr02.onrender.com")
    throw Error("Unexpected Play configuration");
}
JS
jarsigner -verify "$aab" | grep 'jar verified'
echo "Signed Play release: $aab"
