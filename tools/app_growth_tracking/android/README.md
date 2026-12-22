# Android (Sandboxed Android 13 Emulator)

Isolated Pixel 6 Android 13 (API 33) emulator (`funnel_capture`) with `mitmproxy` installed as a system CA cert — never touches your personal phone.

```bash
# Run from tools/app_growth_tracking/
android/proxy.sh oura                               # boots emulator + mitmproxy (:8080)
android/proxy.sh oura --upload --auth-state logged_in  # auto-uploads to Railway/Supabase on Ctrl+C
android/mark.sh "onboarding_01_welcome"             # second terminal: label Mobbin screens
python core/show_events.py data/android_oura_*.jsonl --hosts
```

Install APKs by drag & drop or `~/Library/Android/sdk/platform-tools/adb install <app>.apk` (split APK bundles: `adb install-multiple base.apk split_config.arm64_v8a.apk ...`).
For pinned core APIs, pass `--ignore <host>`. One-time cert installer: `android/setup_cert.sh`.
