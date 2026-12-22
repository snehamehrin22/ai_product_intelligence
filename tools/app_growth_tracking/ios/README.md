# iOS (iPhone Proxy + App Privacy Report)

Prefer a dedicated spare iPhone if capturing frequently. On a daily iPhone, keep the `mitmproxy` profile installed and toggle **Wi-Fi Proxy** + **Certificate Trust Settings** ON only during capture sessions (AirDrop `~/.mitmproxy/mitmproxy-ca-cert.pem` instead of `mitm.it` if Safari fails).

```bash
# Live capture (from tools/app_growth_tracking/)
ios/proxy.sh oura --ignore api.ouraring.com
ios/mark.sh "home_today"
python core/show_events.py data/ios_oura_*.jsonl --hosts

# Zero-proxy fallback for fully pinned apps
python ios/import_privacy_report.py ~/Downloads/App_Privacy_Report_*.ndjson --app oura
```
