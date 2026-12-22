# Oura Ring: Cross-Platform Growth & Analytics Audit

Audited **2026-12-21** using `tools/app_growth_tracking/` (`web/`, `android/`, `ios/`, `mobbin/`)
and persisted into Supabase schema **`app_growth`** (`apps.slug = 'oura'`).
Raw JSONL captures and screenshots live in `data/` (gitignored).

## 1. Confirmed Stack Across Surfaces

| Surface | Vendor | Category | Evidence | Status | Purpose |
|---|---|---|---|---|---|
| `web` | **OneTrust** | consent | `cdn.cookielaw.org`, `geolocation.onetrust.com`, `OptanonConsent` (365d) | Confirmed | Geo-aware consent banner |
| `web` | **Segment** | analytics | `window.analytics._isOneTrustStub` | Confirmed | Analytics API stubbed behind OneTrust |
| `web` | **Statsig** | experimentation | `prodregistryv2.org`, `statsigStableId` (365d), `localStorage` caches | Confirmed | Pre-consent flags/experiments via anti-adblock domain |
| `web` | **Sentry** | errors | `o4505745533763584`, `o94626` | Confirmed | Error monitoring (two orgs/projects) |
| `web` | **Noibu** | session replay | `cdn.noibu.com` | Confirmed | E-commerce error monitoring + revenue replay |
| `web` | **Datadog RUM** | monitoring/rum | cookie `_dd_s` (session) | Inferred | Real user monitoring session |
| `web` | **Decagon** | ai support | `decagon.ai`, `api.decagon.ai`, WS `socket-prod-us.decagon.ai` | Confirmed | AI customer support concierge |
| `web` | **Klarna** | payments/bnpl | `js.klarna.com`, `x.klarnacdn.net` | Confirmed | 4x installment widget on Ring 5 PDP |
| `web` | **Affirm** | payments/bnpl | `cdn1.affirm.com`, `checkout_continuity_service` (400d) | Confirmed | BNPL financing & continuity |
| `android` | **Segment** | analytics | `api.segment.io/v1/b`, `/v1/m`, `cdn-settings.segment.com` | Confirmed | Pre-login lifecycle analytics (0 TLS errors) |
| `android` | **Firebase Perf / RC** | analytics/mobile | `firebaseremoteconfig.googleapis.com` (`templateVersion=1578`, 20 `fpr_*` keys) | Confirmed | Remote perf config & `fpr_experiment_app_start_ttid` |
| `android` | **Sentry** | errors | `o94626.ingest.sentry.io` | Confirmed | Shared org `o94626` with web & iOS |
| `ios` | **Segment** | analytics | `api.segment.io`, `cdn-settings.segment.com` | Confirmed | Lifecycle, screens, interactions, friction |
| `ios` | **Braze** | messaging/crm | `sdk.iad-02.braze.com` | Confirmed | Session `ss`/`se` durations (`1`, `12`, `30`s) |
| `ios` | **Sentry** | errors | `o94626.ingest.sentry.io` | Confirmed | Shared org `o94626` with web & Android |

## 2. Mobbin Screen ↔ Tracked Event Matrix

Mobbin references are **iOS** (Mobbin indexes `ios` and `web` only; Android screens are aligned to the matching iOS screens).

| Flow | Step | Mobbin Screen | Growth Tactics Observed | Surface | Tracked Events | Match |
|---|---|---|---|---|---|---|
| Onboarding | 1 | [Oura Splash](https://mobbin.com/flows/2daad675-0e15-482d-87fb-0c59ec00e946?tab=screens&utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | Minimalist luxury framing | `android` | `segment:Application Installed`, `segment:Application Opened`, `firebase:fireperf_remote_config_fetch` | `screen_name_match` / `manual` |
| Onboarding | 5 | [Create an Oura account](https://mobbin.com/flows/2daad675-0e15-482d-87fb-0c59ec00e946?tab=screens&utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | Unified login/signup (no fork), email typo confirmation | `android` | `segment:Application Opened` (`from_background=True`), hits `moi.ouraring.com` | `screen_name_match` |
| Onboarding | 8 | [Connect your Oura Ring](https://mobbin.com/flows/2daad675-0e15-482d-87fb-0c59ec00e946?tab=screens&utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | Persistent `"No Oura Ring yet?"` non-owner link | `ios` | `segment:Ring Trouble Connecting Toast Shown` | `manual` |
| Oura Advisor | 1 | [Home / Today](https://mobbin.com/screens/f6c46e74-427e-4197-9d63-03ed1f42a114?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | Top horizontal shortcut row, floating `+` sparkle CTA | `ios` | `segment:Home` (`homeScreenMode=overnight`), `segment:Shortcut Tapped` (`position=1`, `category=readiness`), `segment:Vitals`, `segment:My Health`, `segment:Plus Button Clicked` | `screen_name_match` / `manual` |
| Oura Advisor | 6 | [Oura Advisor Chat](https://mobbin.com/flows/beead824-7246-495e-84c2-e193283867a4?tab=screens&utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | Cold-start prompt chips, thumbs feedback | `ios` | Routes to `aicoach.ouraring.com` (SNI) | — |
| Oura Labs | 3 | [Get care from doctors ($69/yr)](https://mobbin.com/screens/a69e0bbf-3dee-43cc-90fb-d0b7d97c4ccc?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | Exclusivity badge (`"only for Oura Labs members"`), physician avatars | — | (not captured — behind Labs membership) | — |
| Oura Labs | 4 | [Select a membership (`signup.ouraring.com`)](https://mobbin.com/screens/932c11b4-6022-4d41-bf72-b2d08b66b42f?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | Pre-selected Annual (`Most Convenient`), 3-step trial timeline, **in-app webview** | — | (not captured — behind post-auth paywall) | — |

## 3. Key Growth & Instrumentation Insights

- **Facts**
  - **Strict web consent gating**: `window.analytics._isOneTrustStub` and empty `dataLayer` when declining optional cookies via **Accept Necessary**.
  - **Anti-adblock experimentation**: Statsig runs on initial load via `prodregistryv2.org` with a 365-day `statsigStableId` cookie even without marketing consent.
  - **Explicit HIPAA separation tag**: Every captured iOS Segment event carries **`isHipaa=False`**.
  - **Web → App fee avoidance & anchoring**: The Mobbin paywall renders **`signup.ouraring.com`** inside an iOS webview with **Annual pre-selected** (`Most Convenient`) and a 3-step free-trial timeline.
  - **Ring 5 web PDP mechanics**: Silver/Black anchored down CA\$529 → CA\$399 while premium finishes stay CA\$529; **Free Sizing Kit** pre-selected; **Klarna** (`4 payments of $99.75`) directly beneath **Add to Cart**; **Natural Cycles** free trial banner at top.
  - **Layered ARPU stack**: Hardware → Membership (CA\$7.99/mo or annual) → **$69/yr physician chat** upsell for Oura Labs members.
  - **Zero TLS pinning on mobile SDKs**: Both Android 13 emulator (`43` host rows, `0` `tls_failed`) and iOS (`api.segment.io`, `sdk.iad-02.braze.com`, `o94626.ingest.sentry.io`) decrypted cleanly.
- **Inferred**
  - **Braze initializes post-auth**: Braze fired `ss`/`se` on logged-in iOS but did not fire during fresh pre-login Android launch.
  - **`moi.ouraring.com`** handles identity/email lookup when tapping **Start** on Android.

## 4. Querying in Supabase (`app_growth` schema)

```sql
-- Unified Mobbin screen <-> event matrix
SELECT flow_name, step_order, screen_title, surface, vendor_key, event_name, confidence
FROM app_growth.v_screen_event_matrix
WHERE app_slug = 'oura';

-- Detected tool stack across all surfaces
SELECT surface, vendor_name, category, confidence, tls_status
FROM app_growth.detected_tools t
JOIN app_growth.apps a ON a.id = t.app_id
WHERE a.slug = 'oura'
ORDER BY surface, category;
```

## 5. Not Captured
- Consented web Segment / GTM / ad-pixel events (declined cookies).
- Logged-in `cloud.ouraring.com` webapp (`webapp/capture_webapp.py https://cloud.ouraring.com --profile oura_web`).
- Post-login Android onboarding, paywall (`signup.ouraring.com`), and Oura Labs doctor upsell.
- Server-side events (Segment server-side, Conversions API).
