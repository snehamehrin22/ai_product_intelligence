# IKEA Canada (`ikea.com/ca/en`): Web Funnel, Mobbin UX & Behavioral Psychology Audit

Captured **2026-12-25** using `tools/app_growth_tracking/web/` (`inspect_page.py`, `fingerprint_stack.py`, `capture_funnel.py`) — one fresh, logged-out, headless Chromium visitor (macOS, 1440×900), paired with **Mobbin `web` flows/screens** and persisted into Supabase schema **`app_growth`** (`apps.slug = 'ikea'`).
Raw JSONL captures, host logs, storage key lists, and screenshots live in `tools/app_growth_tracking/data/` (gitignored).

- **Storefront walked**: `https://www.ikea.com/ca/en/` (after initial gateway recon at `https://www.ikea.com/`, which auto-selected `IKEA.ca (en)`)
- **Capture files**: `web_www_ikea_com_20261225_130759.jsonl` (41 analytics requests), `.hosts.jsonl` (47 step-host rows across 16 unique hosts), `.storage.json`, and `www.ikea.com.stack.json`
- **Consent posture**: Opened `Cookies settings` and dismissed without clicking **Ok** / **Allow all** (never accepted targeting cookies)

---

## 1. Confirmed & Inferred Stack

| Vendor | Category | Evidence (host / ID / cookie) | Status | Purpose |
|---|---|---|---|---|
| **Server-Side GTM + GA4 (`G-S4EX53B760`)** | analytics / 1P proxy | `sgtm.ikea.com/g/collect`, `www.googletagmanager.com`, cookies `_ga`, `_ga_S4EX53B760` (390d) | Confirmed | First-party proxied GA4 telemetry across homepage, PLP, PDP, cart, IKEA Family |
| **Ketch** | consent (CMP) | `cdn.ketchjs.com`, `global.ketchcdn.com`, cookies `_swb` (400d), `_ketch_consent_v1_` (400d), `_swb_consent_` (7d), `ikea_cookieconsent_ca` (365d) | Confirmed | Consent banner, preference centre, jurisdiction rules |
| **Optimizely** | experimentation | `logx.optimizely.com/v1/events` (14 requests across 4 steps) | Confirmed | A/B testing & experiment event logging |
| **Contentsquare** | session replay / UX analytics | `t.contentsquare.net`, `l.contentsquare.net`, cookies `_cs_c` (395d), `_cs_ex` (30d), `_cs_mk_ga` (session), GA4 param `csMatchingKey` | Confirmed | Behavioral/UX analytics stitched to GA4 via matching key |
| **Sentry** | error monitoring | `o478484.ingest.sentry.io` (project `4506138218659840`), `sentry.io` (projects `6762362` `rotera`, `5553557` `cart`) | Confirmed | Frontend error tracking split by app/micro-frontend (`rotera`, `cart`) |
| **Ingka `episod` / `ikexp`** | experimentation / 1P analytics | cookies `episod_id` (390d), `episod_session_id` (390d), `ikexp_id` (365d), `localStorage` `expt-hasVisited` | Confirmed | First-party browser/session ID and A/B test bucketing |
| **Ingka Search (`SIK`)** | search / listing backend | `sik.search.blue.cdtapps.com`, GA4 `sik_request_duration_category_page` & `usergroup` | Confirmed | Product catalog, PLP listing & search A/B test backend |
| **Ingka Personalization (`p13n`)** | personalization | `p13n-dync-app.ingka.com`, `view_item_list` `rec-pip-recommended-for-you` | Confirmed | Personalized product recommendations across PLP, PDP, cart, Family |
| **Ingka Cart-as-a-Service (`CaaS`)** | commerce / cart | `prod.cart.caas.selling.ingka.com`, cookie `IRMW_CART_COUNT_CA` (30d), `localStorage` `cart-state-ca`, `cart-data-ca` | Confirmed | Headless cart state & add-to-cart API |
| **Ingka Item & Service Offers APIs** | commerce / PDP | `api.salesitem.ingka.com`, `api.serviceoffers.ingka.com` | Confirmed | Product details & service/assembly offers loaded on PDP |
| **Google Maps / Google APIs** | location / store lookup | `maps.googleapis.com`, `www.googleapis.com` (PDP only) | Inferred | Store/delivery availability or address autocomplete |
| **Cloudflare Bot Management** | security / edge | cookie `__cf_bm` on `.www.ikea.com` & `.accounts.ikea.com` (session/short-lived) | Inferred | Edge bot protection (no visible challenge shown) |
| **ISX Chatbot** | support | `localStorage` key `isx-chatbot` | Inferred | Storefront chat assistant state |
| **Onsite Nudge Engine** | engagement | `localStorage` keys `nudge.session.ca`, `nudge.lifetime.ca` | Inferred | Frequency-capped session & lifetime onsite prompts |

Window globals detected on page load: `dataLayer`, `analyticsQueue`, `analyticsIncognitoQueue`. No Meta, TikTok, LinkedIn, Google Ads, or Afterpay tracking pixels fired during the non-consented run.

---

## 2. Funnel Events by Step (`sgtm.ikea.com/g/collect`, `G-S4EX53B760`)

| Step | Page / Action | Vendor | Events / Hits | Key Properties & Notes |
|---|---|---|---|---|
| `load` | `https://www.ikea.com/ca/en/` | `ga4_proxy [1P]`, `optimizely` | `page_view`, Optimizely ×3 | `content_group1=Homepage`, `site_platform=owfe`, `site_market=ca`, `site_language=en`, `logged_in=false`, `anonymize_ip=true`, `team=analytics`, `csMatchingKey` (redacted), `client_event_id` (redacted), `targeting_cookies` (redacted) |
| `click:Cookies settings` | Opens Ketch Privacy preference centre | — | (no new analytics hits) | Performance & Functional pre-checked ON; Targeting OFF |
| `dismiss` | Escape/close modal | — | (no new analytics hits) | Modal dismissed without accepting targeting |
| `scroll` (homepage) | Scroll down 6 × 900px | `ga4_proxy [1P]`, `optimizely` | `quality_visit`, Optimizely ×4 | `label=time_on_lp_10`, `type=global_tracking` |
| `goto:/offers/limited-time-offers/` | Navigate to Winter Sale PLP | `ga4_proxy [1P]` | `view_item_list` (flushed from Homepage), `page_view`, `usergroup`, `sik_request_duration_category_page` | Homepage flush: `label=deals` (`PrimaryAreaCarousel`). PLP: `content_group1=Offers`, `content_group2=Inspiration`, `product_list_variant=chapter`. **Live search A/B test**: `usergroup` `label=[SIK_NULL_TEST_20261223:B]`, `type=search_backend`, `internal_plp_hits=371`. Perf telemetry: `sikLatency=44`, duration `548`, top 9 `product_ids` |
| `scroll` (PLP) | Scroll down 6 × 900px | `ga4_proxy [1P]` | `scroll` | `percent_scrolled=90` |
| `click:ROSENMANDEL` | Open PDP (`.../rosenmandel-...-20539075/`) | `ga4_proxy [1P]`, `optimizely`, `sentry` | `select_item`, `view_item_list` (flushed from PLP), `page_view`, `view_item`, Optimizely ×1, Sentry ×3 | `select_item`: `label=PLP - List`, `store_availability=no store selected`, `delivery_availability=no zip selected`, `sales_steering_tag=regular`, `commercial_label=last_chance,time_restricted_offer`. PDP `view_item`: `content_group1=Product_Page`, `content_group2=Exploration`, `product_buyable_online=1`, `ratings_value=40`, `number_of_ratings=726`, `ratings_views=1`, `assembly_availability_hit=1`, `commercial_label=last-chance,last_chance,time_restricted_offer` |
| `scroll` (PDP) | Scroll down 6 × 900px | `optimizely` | Optimizely ×5 | (no GA4 `scroll` yet) |
| `click:Add to cart` | Click `Add to cart` | `ga4_proxy [1P]` | `scroll` (`percent_scrolled=90`) | `prod.cart.caas.selling.ingka.com` was hit and `IRMW_CART_COUNT_CA` cookie was written, **but no `add_to_cart` GA4 event fired** |
| `goto:/shoppingcart/` | Navigate to `/ca/en/shoppingcart/` | `ga4_proxy [1P]`, `optimizely`, `sentry` | `view_item_list` (flushed from PDP), `page_view`, Optimizely ×1, Sentry ×9 | Flushed PDP rec carousel: `label=rec-pip-recommended-for-you` (`ProductRecCarousel`), `stock_check_store_id=003` (default store), `postal_code` (redacted). Cart `page_view` has no `content_group1`/`content_group2`. **No `view_cart` event observed** |
| `goto:/ikea-family/benefits/rewards/` | Navigate to IKEA Family rewards | `ga4_proxy [1P]` | `page_view` | `content_group1=Ikea Family`, `content_group2=Retention` |

### Live Canada Shopping Cart Verification (`data/ikea_cart.png`)
A follow-up screenshot check (`PDP` → scroll → `Add to cart` → wait 5s → `/ca/en/shoppingcart/`) confirmed **why** `add_to_cart` never fired and why `/shoppingcart/` triggered 8 Sentry requests (`sentry_client=cart`):
- **Cart error toast**: Top-right banner displayed `"Something went wrong. Please refresh the page and try again."` with a **Refresh** button.
- **Empty cart state**: Rendered `"Your shopping cart is empty"` with iconic blue **FRAKTA** bag imagery, primary **Log in** button (`"Have an account? Log in to view products you may have added on a different device."`), and secondary **Add by article number** button.
- **Auto-assigned location**: Header automatically populated **`IKEA Richmond`** / **`V6G3E2`** (explaining `stock_check_store_id=003` in telemetry), plus a prominent **Financial services** header link.
- **Feedback & legacy link quirk**: Page exposed a 5-point inline CSAT bar (`Very dissatisfied` → `Very satisfied`) and a footer `Purchase history` link carrying a stale hardcoded `_ga=` query string.

---

## 3. Mobbin Web Screen ↔ Tracked Event ↔ UX Psychology Matrix

Mobbin references are **Web** (matched directly to the live `ikea.com` storefront). Note: Mobbin screenshots reflect IKEA US historical captures (e.g., Emeryville, CA store / `BINTJE` pot / Winter Sale banner) and complement our live IKEA Canada screenshots.

| Flow | Step | Mobbin Screen | Tracked Events (`web`) | UX Psychology Principles | Evidence & Growth Tactics |
|---|---|---|---|---|---|
| *(standalone)* | 1 | [Homepage Winter Sale Hero & Visual Photo Search](https://mobbin.com/screens/473141f8-0572-4bd1-8543-850c8bee1be8?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | `ga4_proxy:page_view`, `ga4_proxy:quality_visit`, `ga4_proxy:view_item_list`, `optimizely:v1_events` | **Visual Anchors**, **Curiosity Gap**, **Nudge** | High-contrast Winter Sale hero paired with camera-icon visual search drawer containing 4 clickable starter room photos (eliminating cold-start upload friction) |
| [Browse a collection](https://mobbin.com/flows/b497782e-2ee7-4563-ac01-e5253c289b87?tab=screens&utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | 1 | [IKEA Collections Directory](https://mobbin.com/screens/a9be5eac-0195-488e-b6b0-8dd7e93cbc88?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | — | **Scarcity**, **Storytelling Effect**, **Picture Superiority Effect** | Editorial lifestyle tiles framing collections as limited-edition seasonal stories ("Gather around", "limited edition items") |
| [Browse a collection](https://mobbin.com/flows/b497782e-2ee7-4563-ac01-e5253c289b87?tab=screens&utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | 5 | [Collection Favorites Carousel & Quick Add](https://mobbin.com/screens/d30b8713-7ab1-4f95-96c2-538f8fde2ce2?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | — | **Spark Effect**, **Framing** | Horizontal carousel pairing `New` tags, `$6.99`–`$19.99` anchor prices, and one-click blue add-to-bag buttons beside wishlist hearts |
| [Product detail](https://mobbin.com/flows/7f9a30df-b1c3-43c7-b3df-1cdc696f84d1?tab=screens&utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | 1 | [Category PLP Grid with Filters & Stock](https://mobbin.com/screens/ce3493f9-c18b-4eff-8a89-7433d685dd94?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | `ga4_proxy:page_view`, `ga4_proxy:usergroup`, `ga4_proxy:sik_request_duration_category_page`, `ga4_proxy:view_item_list`, `ga4_proxy:select_item`, `ga4_proxy:scroll` | **Hick's Law**, **Anchoring Bias**, **Social Proof**, **Availability Heuristic** | `Sort` / `In stock` / `Compare` chips narrow choices; yellow price highlight (`$0.79`), star ratings + counts, and live delivery/store stock dots per card |
| [Adding products to cart](https://mobbin.com/flows/5f105065-5067-4f3b-987e-dfb0b1f85e01?tab=screens&utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | 1 | [PDP Hero, Price Anchor & Fulfillment Matrix](https://mobbin.com/screens/8b5f01e5-378a-4ddc-b5ee-c82237bc2ba7?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | `ga4_proxy:page_view`, `ga4_proxy:view_item`, `optimizely:v1_events` | **Anchoring Bias**, **Scarcity**, **Social Proof**, **Hyperbolic Discounting**, **Visual Hierarchy** | Live CA PDP stacks `Now or Never` badge, `$44.99 → $19.99` (55% off), 726 reviews, Afterpay BNPL pill, and `Complete with` (`VIDGA` `$54.00`); Mobbin US PDP adds `View in 3D` and 3-way fulfillment matrix (`Delivery` / `Pick Up` / `In store`) |
| [Product detail](https://mobbin.com/flows/7f9a30df-b1c3-43c7-b3df-1cdc696f84d1?tab=screens&utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | 4 | [PDP Related Products & Sticky IKEA Family Card](https://mobbin.com/screens/11c22276-5c26-4bd2-a34e-a855a2e8adac?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | `ga4_proxy:view_item_list` | **Scarcity**, **Framing** | `Last chance to buy` + `Out of stock at store` scarcity labels paired with sticky right-rail **IKEA Family benefits** (`Get 5% off in-store`) |
| [Product detail](https://mobbin.com/flows/7f9a30df-b1c3-43c7-b3df-1cdc696f84d1?tab=screens&utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | 6 | [PDP "Goes Well With" Cross-Sell Carousel](https://mobbin.com/screens/0ee7429b-9883-4d8e-946d-be0c61061a66?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | `ga4_proxy:view_item_list` | **Pseudo-Set Framing**, **Spark Effect** | Complementary items (`Goes well with` / `Complete with` tabs) framed as completing a room set with one-click bag+ icons |
| [Adding products to cart](https://mobbin.com/flows/5f105065-5067-4f3b-987e-dfb0b1f85e01?tab=screens&utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | 2 | [Shopping Bag (Delivery vs Pick Up & Trust Signals)](https://mobbin.com/screens/b56a74de-c98d-446e-964b-c9e20118f652?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | `ga4_proxy:page_view`, `sentry:error_or_envelope`, `optimizely:v1_events` | **Loss Aversion**, **Authority Bias**, **Hyperbolic Discounting**, **Delighters** | `365 days to change your mind`, `Secure shopping with SSL data encryption`, `Financing options are available`, `Book TaskRabbit assembly` upsell, and plush bear `"Hej! I can help."` chat launcher |
| [Checking out](https://mobbin.com/flows/a1c9df98-40e0-4e8a-acf0-d0f9bbc3cc1a?tab=screens&utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | 5 | [Checkout Step 1 — Pick Up Options & 3-Step Accordion](https://mobbin.com/screens/52520141-753d-4b2a-bf06-638c444ac8a7?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | *(not captured — past checkout wall)* | **Default Bias**, **Progressive Disclosure**, **Chunking** | Pre-selects **`$0.00 Collect at store`** above `$4.00 Local pick up location`; chunks checkout into 3 collapsed numbered steps (`1` Pickup, `2` Your information, `3` Payment) |
| [Checking out](https://mobbin.com/flows/a1c9df98-40e0-4e8a-acf0-d0f9bbc3cc1a?tab=screens&utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | 16 | [Order Confirmation & Immediate NPS Survey](https://mobbin.com/screens/983c0e1a-2cbe-427b-b06b-7f4b091e872c?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | *(not captured — past checkout wall)* | **Peak-End Rule**, **Commitment & Consistency** | `Add to calendar` button locks in the Click & Collect slot; inline `0–10` NPS survey captures sentiment at the moment of peak completion relief |

---

## 4. Behavioral Design & Psychology Synthesis

- **Behavioral thesis**: IKEA systematically engineers **low-risk momentum around high-friction physical goods**. Every stage separates emotional desire (editorial storytelling, photo search, bold red/yellow discount anchors) from logistical anxiety (live store stock, 365-day returns, SSL badges, pre-selected `$0.00` Click & Collect, Afterpay/financing).
- **Recurring behavioral patterns**:
  - **Layered anchoring + scarcity**: Crossed-out reference prices (`$44.99 → $19.99`) sit beside dual scarcity signals (`Now or Never` + fixed campaign dates + `while supply lasts`).
  - **Micro-stepped commitment (Spark Effect)**: One-click blue add-to-bag buttons live directly on carousels, PLPs, and `"Complete with"` modules so users commit before evaluating full specs.
  - **Risk-neutralization pairing**: Every purchase threshold (PDP and bag) pairs an AOV lever (`VIDGA` `$54` cross-sell, TaskRabbit assembly, financing) with a reversal cue (`365 days to change your mind`, SSL security, Québec repair/parts notice).
  - **Consent asymmetry**: Global gateway offers equal **Accept | Reject | Cookie settings** pills, whereas IKEA Canada hides non-acceptance behind **Cookies settings** with Performance & Functional pre-checked ON — exploiting **Default Bias**.
- **Non-obvious insights**:
  - The `"Complete with"` cross-sell recommends a `$54.00` track set directly above `Add to cart` on a `$19.99` curtain — using the low anchor price to make the 2.7× accessory feel like the "necessary" companion.
  - Even on a `$0.79` pot in the Mobbin checkout flow, IKEA surfaces `Financing options`, `TaskRabbit assembly`, and `365 days to change your mind` — running uniform trust/AOV templates regardless of ticket size.
  - Search backend latency (`sikLatency=44`) and experiment bucketing (`SIK_NULL_TEST_20261223:B`) are logged right alongside e-commerce events in GA4, closing the loop between infra speed and conversion.
- **Transferable SMB steals**:
  1. **Zero-cold-start visual/guided search**: Always offer 3–4 clickable sample cards/photos inside search or upload drawers.
  2. **Default to the lowest-friction free option**: Pre-select free pickup/starter tier and collapse checkout into 3 numbered steps.
  3. **Peak-end confirmation loop**: Put an `Add to calendar` button + 1-click NPS/rating scale right on the order confirmation screen.
  4. **Accessory cross-sell above the fold**: Place a single tabbed `"Complete with"` card directly above `Add to cart` with its own quick-add icon.

---

## 5. Instrumentation Critique & Observations

- **Facts**
  - **Production serialization bug**: Every `view_item_list` and `select_item` payload sends `k2categoryPath~v2[object Object],[object Object],[object Object]` instead of category name strings.
  - **Duplicate commercial label formatting**: PDP `view_item` sends `k5commercial_label~v5last-chance,last_chance,time_restricted_offer`.
  - **First-party GA4 proxying & pre-consent firing**: `sgtm.ikea.com` fires immediately on load before any banner click, consistent with Performance cookies being pre-checked ON on IKEA Canada. `targeting_cookies` status is passed as a param on every hit, and `anonymize_ip=true` is set.
  - **Flush-on-navigation batching**: `view_item_list` beacons (`deals`, `PLP - List`, `rec-pip-recommended-for-you`) frequently flushed during transition to the *next* URL.
  - **Live cart failure confirmed**: `/shoppingcart/` rendered an empty cart + `"Something went wrong"` toast, explaining the 8 Sentry requests (`sentry_client=cart`) and absence of `add_to_cart` / `view_cart` GA4 events in headless mode.
  - **Stale hardcoded `_ga=` parameter** in the footer `Purchase history` link and missing `content_group1`/`content_group2` on `/shoppingcart/` `page_view`.
  - **Light non-consented pixel weight**: Zero Meta, TikTok, LinkedIn, Google Ads, or Afterpay tracking scripts fired.
- **Inferred**
  - `sendSelectContent-20539075` in `localStorage` likely deduplicates product-click telemetry client-side (`20539075` is the `ROSENMANDEL` article ID).
  - `cie-token-library.silent-authentication.ca` likely supports silent SSO checks against `accounts.ikea.com`.

---

## 6. What They Know About the Visitor (names & lifetimes only)

- **Context & behavior**: `user_agent`, `site_language`, `site_market`, `site_platform=owfe`, `logged_in=false`, `stock_check_store_id=003` (`IKEA Richmond`), `postal_code` (redacted), `ikea_geo` (session), scroll depth (`percent_scrolled=90`), dwell milestone (`quality_visit` / `time_on_lp_10`), recently viewed products (`ikeaRecentlyViewedProductIds`, `ikeaBrowserHistory`), A/B bucket (`SIK_NULL_TEST_20261223:B`), nudge counters (`nudge.session.ca`, `nudge.lifetime.ca`).
- **Cookies**: `_ga` / `_ga_S4EX53B760` (390d), `episod_id` / `episod_session_id` (390d), `_cs_c` (395d), `_cs_ex` (30d), `_cs_mk_ga` (session), `_swb` / `_ketch_consent_v1_` (400d), `_swb_consent_` (7d), `ikea_cookieconsent_ca` (365d), `ikexp_id` (365d), `nav_state` (365d), `IRMW_CART_COUNT_CA` (30d), `_nfw` / `ikea_geo` / `__cf_bm` (session / <1d).
- **Cross-tool stitching**: Contentsquare (`t.contentsquare.net`, `l.contentsquare.net`) is stitched to GA4 via `csMatchingKey` / `_cs_mk_ga`. No cross-site ad sync occurred in this non-consented session.

---

## 7. Querying in Supabase (`app_growth` schema)

```sql
-- Unified Mobbin screen <-> event <-> psychology <-> strategy matrix
SELECT flow_name, step_order, screen_title, linked_events, psychology_principles, linked_strategies
FROM app_growth.v_screen_growth_matrix
WHERE app_slug = 'ikea';

-- Cross-app pattern library search
SELECT app_name, screen_title, mobbin_url, psychology_principles
FROM app_growth.v_pattern_library
WHERE app_slug = 'ikea';

-- Detected tool stack
SELECT surface, vendor_name, category, confidence, evidence
FROM app_growth.detected_tools t
JOIN app_growth.apps a ON a.id = t.app_id
WHERE a.slug = 'ikea'
ORDER BY surface, category, vendor_name;
```

---

## 8. Not Captured

- **Targeting-consented traffic**: Ad pixels (Meta, Google Ads, TikTok, Pinterest) that may load after enabling Targeting cookies.
- **Populated cart, checkout, login, and payment funnel**: Headless `/shoppingcart/` hit a cart API error toast; checkout & order confirmation are documented via Mobbin web references only.
- **Server-side destinations**: Downstream events forwarded from `sgtm.ikea.com`.
- **Mobile apps & other locales**: IKEA iOS/Android apps and EU/US storefronts.
- **Optimizely & Sentry request bodies**: Logged as request-only rows (`core/vendors.py` does not parse POST payloads for these two vendors).
