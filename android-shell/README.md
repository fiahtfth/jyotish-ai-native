# Jyotish AI Android shell

Capacitor Android wrapper for the live web app at
`https://jyotish-ai-kr02.onrender.com`. This directory is independent of the
Next.js frontend build and is not used by the Render web deployment.

## Google Play closed test

Run `./scripts/build-play.sh` after installing dependencies and configuring the existing upload keystore. It syncs the Capacitor assets and builds **com.jyotishai.chat** with its own Play version number. Keep the Java activity namespace at com.jyotishai.app. Confirm the same upload certificate as the last Play release, an unused higher version code, and the BILLING permission before upload. A sideloaded copy cannot open checkout. See [billing setup](../docs/PLAY_BILLING.md).

## Local build for the separate com.jyotishai.app distribution

1. Install the Android SDK and set `ANDROID_HOME`.
2. Run `npm ci`.
3. Run `npx cap sync android`.
4. Create the gitignored signing files:
   - `keystore/upload.keystore`
   - `keystore/key.properties`

   `key.properties` uses this format:

   ```properties
   storeFile=../keystore/upload.keystore
   storePassword=...
   keyAlias=upload
   keyPassword=...
   ```

5. Build the signed release bundle:

   ```sh
   cd android
   ./gradlew bundleRelease
   ```

The resulting bundle is `android/app/build/outputs/bundle/release/app-release.aab`.

## Icons and splash screens

Regenerate the programmatic brand assets with:

```sh
python3 scripts/generate_icons.py
```

The 512 px Play Console source image is `branding/play-store-icon.png`.
