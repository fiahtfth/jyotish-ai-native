# Jyotish AI

## Layout
- `backend/` FastAPI. `frontend/` Next.js static export, served by the backend.
- `android-shell/` Capacitor wrapper. It loads the live site (`server.url`), so web
  changes reach the Android app without a new build. Only shell changes need one.
- `store-listing/` store text and data-safety answers.

## Checks
- Backend: `cd backend && .venv/bin/python -m pytest tests/ -x -q` (about 75 s; 29 skips are the dormant calibration tests).
- Frontend: `cd frontend && npm run lint && npm run build`. The build rewrites tracked
  files in `frontend/out`; restore them with `git checkout -- frontend/out` (Render builds its own).
- `rg` is not installed on this machine; use `grep`.

## Deploy
- Pushing `pyjhora-runtime-removal` to the `native` remote auto-deploys to Render
  (service `srv-dc9728ec6qcc7382jmsg`). `/api/health` reports the deployed `revision`.
- Production database is Neon Postgres (Frankfurt); the connection string is in the
  Render service env (`JYOTISH_DATABASE_URL`) and in this machine's shell history —
  it is intentionally NOT in `backend/.env`.
- Render API key is in `~/.render/cli.yaml`. WARNING: `PUT /v1/services/{id}/env-vars`
  REPLACES the entire env-var set (it is not a merge/upsert). Always GET the current
  list first and include every existing variable, or you will wipe the JWT secret,
  database URL and API keys, and the next deploy will crash-loop with
  `JYOTISH_JWT_SECRET is not set`. Backup copies of all secrets are in `backend/.env`.
- Changing env vars restarts instances but does not rebuild; `NEXT_PUBLIC_*` values
  are baked into the frontend at build time, so after changing them trigger a manual
  deploy (`POST /v1/services/{id}/deploys` with `{}`).
- Render runtime logs: `GET /v1/logs?ownerId=tea-dc96ljem5s73a3upsg&resource=<service-id>&startTime=<RFC3339>`
  (ownerId is required).
- The old free Render Postgres is no longer used by the app.

## Android release
- `export ANDROID_HOME=$HOME/Library/Android/sdk`
- After changing `capacitor.config.ts`, `www/` or plugins: `cd android-shell && npx cap sync android`.
- Build: `cd android-shell/android && ./gradlew assembleRelease bundleRelease --no-daemon`
  → `app/build/outputs/bundle/release/app-release.aab` and `apk/release/app-release.apk`.
- Bump `versionCode` in `android/app/build.gradle` for every store upload.
- Signing needs `android-shell/keystore/` (gitignored; no other copy exists).
- Emulator: AVD `jyotish_test` (Android 15). `avdmanager` from Homebrew cannot see this SDK,
  so the AVD was written by hand in `~/.android/avd/`. Start with
  `$ANDROID_HOME/emulator/emulator -avd jyotish_test -no-window -no-audio`.
- The injected Capacitor bridge exists only on the `server.url` origin, not on
  `allowNavigation` hosts. The web app calls plugins through `window.Capacitor.nativePromise`
  (`frontend/src/lib/native.ts`).
