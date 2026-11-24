# Jungle Toronto: analytics teardown

Captured 2026-11-24 with `scripts/capture_funnel.py` + `fingerprint_stack.py`. Visitor: fresh,
logged-out, headless Chromium (macOS, 1440x900), **no cookie choice made** (the banner was
never clicked). Post-consent behaviour below is read from the site's public JS, not observed.

Business: single-location boxing / strength / mobility gym at 501 Queen St W, Toronto. Hand-built
site (only `/site.js` and `/meta-pixel.js`), no CMS generator tag. Offers seen: $99 intro offer,
14-day pass ("Intro Pack: 14 Day Unlimited Class & 1 Private Training", Momence item 464071),
boxing workshop, private training, event rental.

## Stack

| Vendor | Evidence | Purpose | Status |
|---|---|---|---|
| Momence | `momence.com` script, `readonly-api.momence.com`, "Book now" links to `momence.com/s/*`, pass at `momence.com/m/464071` | Class schedule widget, booking, checkout (system of record) | Confirmed |
| Google Analytics 4 `G-1CZV9R6V4G` | `data-ga-id` on `/meta-pixel.js` tag | Site analytics | In code; **did not load** without consent |
| Meta Pixel `1875767850251557` | `data-pixel-id` on same tag | Ad measurement | In code; **did not load** without consent |
| Google Fonts | `fonts.googleapis.com` | Typography | Confirmed |
| Stripe, hCaptcha, Google Pay, Sentry | Momence checkout page | Payments, bot check, wallet, errors | Confirmed (Momence's page, not Jungle's) |

Not seen: tag manager, session replay, chat widget, TikTok/LinkedIn pixels, email-capture scripts.

## Consent design (from `/meta-pixel.js` + banner markup)

- Banner offers three choices: **Reject / Analytics only / Accept all**. Choice is stored in
  `localStorage` for 180 days and can be changed via "Cookie settings".
- Nothing loads until a choice is made. GA4 loads on "Analytics only" or "Accept all", with
  consent mode defaults `ad_storage`, `ad_user_data`, `ad_personalization` = denied and Google
  signals off. The Meta Pixel loads only on "Accept all", and consent is revoked if the choice
  changes.
- Observed, no-choice session: **zero** requests to Google Analytics, Google Ads or Meta from
  `jungletoronto.com`; no cookies or localStorage set on the Jungle domain.

## Custom events (from code; not observed because I did not consent)

| Event | Fires on | Notes |
|---|---|---|
| `intro_checkout_click` | click on a link to `momence.com/m/464071` | The 14-day pass checkout |
| `schedule_click` | click on an internal link to `/schedule/` | |
| `intro_video_play` | play on `[data-intro-video]` | |
| Meta `PageView` | page load | "Accept all" only |

These are the only events Jungle sends itself. All three are top-of-funnel clicks. Everything
after the click happens on `momence.com`.

## Growth mechanics visible
- $99 intro offer in the top nav and hero; 14-day pass as the checkout target; a boxing
  workshop and three class categories (mobility / strength / boxing).
- A seasonal Black Friday promotion toggle driven by start/end timestamps in `site.js`.
- The live schedule shows cancelled classes as "Cancelled" rather than hiding them.
- Attribution carry-over: `site.js` copies `utm_*` and `fbclid` from the landing URL onto every
  internal and Momence link, so campaign data follows the visitor to the booking domain.
- Momence stores `lastExternalReferrer` (+ time) in localStorage on its checkout page, so
  Momence has its own referrer record.

## Instrumentation critique
- **Good:** consent-first, minimal stack, no pre-consent tracking from the site itself.
- **Consent doesn't cross domains (observed):** the purchase happens on `momence.com`. In my
  no-choice session that page loaded the Meta Pixel script *with Jungle's pixel ID* and set an
  `_fbp` cookie (90 days) on `.momence.com`. I saw no `facebook.com/tr` event request, and I
  did not check Momence's own consent behaviour. Jungle's banner choice lives in localStorage
  on `jungletoronto.com`, so it cannot govern this page (inferred).
- **Measurement stops at the click:** Jungle's own events end at `intro_checkout_click`.
  Purchase, class booking and repeat visits are not measured on the Jungle side (inferred; I did
  not see what Momence reports back to GA/Meta).
- Consequence (inferred): click-to-purchase and channel-to-repeat-member would need Momence
  data joined with the UTMs.

## What they know about a visitor
- No-choice visitor on `jungletoronto.com`: nothing sent to analytics or ad vendors; Momence's
  schedule API is called (class data loads from `readonly-api.momence.com`).
- On Momence checkout (no choice): `_fbp` (Meta, 90d), Stripe `__stripe_mid` (365d) and
  `__stripe_sid`, Stripe `m` (400d), hCaptcha `hmt_id` (30d), plus the localStorage referrer keys.
- After "Accept all" (from code): GA4 page and click events and Meta page views. Names only; no
  identifiers were collected in this run.

## Not captured
- Anything gated behind a consent choice: GA4 events and Meta traffic were not observed.
- Booking, login and payment steps on Momence (stopped before them).
- Whether Momence forwards purchase events to GA/Meta, and its own consent handling.
- Experiment variants, returning-visitor behaviour, server-side tracking.
