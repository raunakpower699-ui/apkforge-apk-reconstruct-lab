# Android client

Kotlin, Jetpack Compose, minSdk 26, target/compileSdk 34.

> **Not compiled.** The sandbox this was built in has no JDK, Android SDK or Gradle,
> so the APK was never built and the app was never run on a device. The backend, by
> contrast, was executed and tested. Treat the Kotlin as reviewed source that needs
> its first `./gradlew assembleDebug` on a machine with the Android toolchain.

## Build

```bash
cd android
./gradlew assembleDebug          # needs JDK 17 + Android SDK 34
./gradlew installDebug
```

Set the server URL in the app's Settings screen, or change `DEFAULT_BASE_URL` in
`app/build.gradle.kts`. Cleartext HTTP is allowed only for `10.0.2.2`, `localhost`
and `127.0.0.1` (see `res/xml/network_security_config.xml`); everything else must be
HTTPS.

## Structure

```
app/src/main/java/lab/reconstruct/app/
  LabApplication.kt        Application + WorkManager configuration
  MainActivity.kt          Compose host
  core/                    container (manual DI), settings (DataStore), SAF helpers, formatters
  data/api/                Retrofit interface, DTOs, client with auth interceptor + refresh
  data/auth/               token vault (Android Keystore, AES-GCM) and auth repository
  data/local/              Room: uploads, jobs, downloads
  data/repo/               upload, job and download repositories
  work/                    UploadWorker, DownloadWorker, notifications
  ui/                      theme, components, view model, navigation, 12 screens
```

## Screens

| # | Screen | What it does |
| --- | --- | --- |
| 1 | Home | Select APK; backend/storage/queue status read from `/system/status`; unfinished uploads. |
| 2 | APK details | Filename, size, modified, MIME, SHA-256 (computed on device), package/version when readable. |
| 3 | Uploads | All transfers with parts, bytes and pause/resume. |
| 4 | Upload details | One transfer: verified chunks, chunk size, last activity, sync/pause/resume/delete. |
| 5 | Jobs | Server job queue with live stage and progress. |
| 6 | Job details | Stage, progress, package, hashes, warnings, errors, retry/delete. |
| 7 | Live log | Incremental log tail from `/jobs/{id}/logs?after_seq=`. |
| 8 | Result | Package, sizes, recovered counts, rebuild state, download/report/tree/log. |
| 9 | File tree | Browses the generated ZIP through `/jobs/{id}/tree`, with a primary Download ZIP action. |
| 10 | Download | Destination picker, resumable transfer, SHA-256 verification result. |
| 11 | Projects (history) | Locally cached job history. |
| 12 | Settings | Base URL, connection probe, chunk size, unmetered-only, sign out. |

Plus a sign-in gate, because every upload and job belongs to an account.

## Upload behaviour

- Picks files with the Storage Access Framework (`OpenDocument`), so no broad storage
  permission is requested. `takePersistableUriPermission` keeps the grant alive for
  the worker.
- SHA-256 of the whole file is computed once, streaming, before upload starts.
- The transfer runs in a `CoroutineWorker` with a foreground notification, a network
  constraint and exponential backoff.
- On start it asks the server which parts already exist and sends only the missing
  ones, so a 10 GB upload that died at 9 GB resumes with the last chunk, not from zero.
- Each chunk is read with a bounded seek-and-read, hashed, and posted; one chunk of
  RAM total, and no second copy of the APK on disk.
- Progress in the notification is bytes actually acknowledged by the server, with
  speed and ETA computed from the transfer so far.

## Download behaviour

- Destination chosen with `CreateDocument`; bytes are written straight there.
- Resume uses the on-disk size and an HTTP `Range` request; `206` appends,
  `200` restarts, `416` triggers verification of what is already there.
- After completion the file is re-read once to verify SHA-256 against
  `X-Content-SHA256`; the result is shown as `Download verified` or `Checksum failed`.

## Accessibility and design

- Charcoal surfaces, warm off-white type, one muted amber accent, restrained green
  and red states. No gradients, no emoji navigation.
- Status is never colour-only: every status is a text label paired with a dot, and
  the pill carries a content description.
- Minimum 48 dp touch targets, semantic headings, monospace for hashes, and layouts
  that survive rotation (`configChanges` declared, all state in the view model).

## Known gaps

- Package name / version on the APK details screen only appear when the picker
  supplies a real filesystem path, because `PackageManager.getPackageArchiveInfo`
  cannot read a `content://` URI. The screen says "not readable locally" otherwise.
- The report is shown as JSON through the log view rather than a rendered document.
- No unit tests yet on the Android side; the backend contract is covered by
  `backend/tests/test_api.py`.
