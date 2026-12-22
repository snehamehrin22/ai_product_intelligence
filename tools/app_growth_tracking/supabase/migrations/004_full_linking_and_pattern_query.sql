-- Full relational linking across apps -> mobbin_flows -> mobbin_screens -> audit_runs
-- -> tracked_events (full payload) / detected_tools / growth_insights (growth|ux|analytics|smb_steal)
-- -> screen_psychology_links, plus auto-linking on ingest and cross-app ag_query_patterns RPC.

-- ---------------------------------------------------------------------------
-- 1. Schema Upgrades
-- ---------------------------------------------------------------------------
ALTER TABLE app_growth.audit_runs
    DROP CONSTRAINT IF EXISTS audit_runs_surface_check;

ALTER TABLE app_growth.audit_runs
    ADD CONSTRAINT audit_runs_surface_check
    CHECK (surface IN ('web', 'webapp', 'android', 'ios', 'mobbin'));

ALTER TABLE app_growth.tracked_events
    ADD COLUMN IF NOT EXISTS mobbin_screen_id UUID REFERENCES app_growth.mobbin_screens(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_ag_tracked_events_mobbin_screen_id
    ON app_growth.tracked_events (mobbin_screen_id);

ALTER TABLE app_growth.screen_event_links
    ADD COLUMN IF NOT EXISTS tracked_event_id UUID REFERENCES app_growth.tracked_events(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_ag_screen_event_links_tracked_event_id
    ON app_growth.screen_event_links (tracked_event_id);

ALTER TABLE app_growth.growth_insights
    ADD COLUMN IF NOT EXISTS strategy_type TEXT NOT NULL DEFAULT 'growth',
    ADD COLUMN IF NOT EXISTS audit_run_id UUID REFERENCES app_growth.audit_runs(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS flow_id UUID REFERENCES app_growth.mobbin_flows(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS mobbin_screen_id UUID REFERENCES app_growth.mobbin_screens(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS smb_steal TEXT NOT NULL DEFAULT '';

ALTER TABLE app_growth.growth_insights
    DROP CONSTRAINT IF EXISTS growth_insights_strategy_type_check;

ALTER TABLE app_growth.growth_insights
    ADD CONSTRAINT growth_insights_strategy_type_check
    CHECK (strategy_type IN ('growth', 'ux', 'analytics', 'smb_steal'));

CREATE INDEX IF NOT EXISTS idx_ag_growth_insights_strategy_type
    ON app_growth.growth_insights (strategy_type);
CREATE INDEX IF NOT EXISTS idx_ag_growth_insights_audit_run_id
    ON app_growth.growth_insights (audit_run_id);
CREATE INDEX IF NOT EXISTS idx_ag_growth_insights_flow_id
    ON app_growth.growth_insights (flow_id);
CREATE INDEX IF NOT EXISTS idx_ag_growth_insights_mobbin_screen_id
    ON app_growth.growth_insights (mobbin_screen_id);

ALTER TABLE app_growth.screen_psychology_links
    ADD COLUMN IF NOT EXISTS audit_run_id UUID REFERENCES app_growth.audit_runs(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_ag_screen_psych_audit_run_id
    ON app_growth.screen_psychology_links (audit_run_id);

-- ---------------------------------------------------------------------------
-- 2. Backfill existing Oura rows
-- ---------------------------------------------------------------------------
UPDATE app_growth.screen_event_links l
SET tracked_event_id = (
    SELECT e.id
    FROM app_growth.tracked_events e
    WHERE e.app_id = l.app_id
      AND e.surface = l.surface
      AND e.vendor_key = l.vendor_key
      AND e.event_name = l.event_name
    ORDER BY e.captured_at DESC
    LIMIT 1
)
WHERE l.tracked_event_id IS NULL;

UPDATE app_growth.tracked_events e
SET mobbin_screen_id = (
    SELECT l.mobbin_screen_id
    FROM app_growth.screen_event_links l
    WHERE l.tracked_event_id = e.id
    ORDER BY l.confidence DESC, l.created_at ASC
    LIMIT 1
)
WHERE e.mobbin_screen_id IS NULL
  AND EXISTS (
      SELECT 1 FROM app_growth.screen_event_links l WHERE l.tracked_event_id = e.id
  );

UPDATE app_growth.growth_insights
SET strategy_type = CASE
    WHEN category IN ('privacy', 'experimentation', 'analytics') THEN 'analytics'
    ELSE 'growth'
END;

UPDATE app_growth.growth_insights g
SET audit_run_id = (
    SELECT r.id
    FROM app_growth.audit_runs r
    WHERE r.app_id = g.app_id
      AND r.surface = g.surface
    ORDER BY r.captured_at DESC
    LIMIT 1
)
WHERE g.audit_run_id IS NULL
  AND g.surface IN ('web', 'webapp', 'android', 'ios', 'mobbin');

UPDATE app_growth.growth_insights g
SET mobbin_screen_id = s.id,
    flow_id = s.flow_id,
    smb_steal = 'Pre-select your annual/retainer plan, show a 3-step billing timeline right above the CTA, and add "Cancel anytime" next to the button.'
FROM app_growth.mobbin_screens s
JOIN app_growth.apps a ON a.id = s.app_id
WHERE g.app_id = a.id
  AND a.slug = 'oura'
  AND g.title = 'In-app webview paywall avoids app store fees'
  AND s.screen_slug = 'paywall_membership_annual';

UPDATE app_growth.growth_insights g
SET mobbin_screen_id = s.id,
    flow_id = s.flow_id,
    smb_steal = 'Don''t pitch high-ticket add-ons to cold visitors — tuck your VIP upsell inside the client portal, confirmation page, or 2nd-visit email.'
FROM app_growth.mobbin_screens s
JOIN app_growth.apps a ON a.id = s.app_id
WHERE g.app_id = a.id
  AND a.slug = 'oura'
  AND g.title = 'Layered ARPU stack: Hardware -> Membership -> $69/yr Labs Care'
  AND s.screen_slug = 'upsell_oura_labs_care';

UPDATE app_growth.growth_insights g
SET smb_steal = 'Anchor with your flagship offer, pre-select a low-friction starter step (free sizing/consult), and offer split-pay at checkout.'
FROM app_growth.apps a
WHERE g.app_id = a.id
  AND a.slug = 'oura'
  AND g.title = 'Ring 5 anchor pricing + pre-selected Free Sizing Kit + BNPL';

-- ---------------------------------------------------------------------------
-- 3. Views (security_invoker = true)
-- ---------------------------------------------------------------------------
DROP VIEW IF EXISTS app_growth.v_pattern_library;
DROP VIEW IF EXISTS app_growth.v_screen_growth_matrix;

CREATE VIEW app_growth.v_screen_growth_matrix
WITH (security_invoker = true)
AS
SELECT
    a.slug                  AS app_slug,
    a.name                  AS app_name,
    f.flow_name,
    s.step_order,
    s.screen_slug,
    s.screen_title,
    s.mobbin_url,
    s.growth_tactics,
    COALESCE(
        (
            SELECT jsonb_agg(
                jsonb_build_object(
                    'surface', l.surface,
                    'vendor_key', l.vendor_key,
                    'event_name', l.event_name,
                    'match_method', l.match_method,
                    'confidence', l.confidence,
                    'tracked_event_id', l.tracked_event_id,
                    'properties', COALESCE(e.properties, '{}'::jsonb),
                    'endpoint_url', COALESCE(e.endpoint_url, ''),
                    'http_status', e.http_status,
                    'response_summary', e.response_summary
                ) ORDER BY l.surface, l.vendor_key, l.event_name
            )
            FROM app_growth.screen_event_links l
            LEFT JOIN app_growth.tracked_events e ON e.id = l.tracked_event_id
            WHERE l.mobbin_screen_id = s.id
        ),
        '[]'::jsonb
    ) AS linked_events,
    COALESCE(
        (
            SELECT jsonb_agg(
                jsonb_build_object(
                    'number', p.number,
                    'slug', p.slug,
                    'name', p.name,
                    'category', p.category,
                    'evidence', sp.evidence,
                    'confidence', sp.confidence
                ) ORDER BY p.number
            )
            FROM app_growth.screen_psychology_links sp
            JOIN app_growth.psychology_principles p ON p.id = sp.principle_id
            WHERE sp.mobbin_screen_id = s.id
        ),
        '[]'::jsonb
    ) AS psychology_principles,
    COALESCE(
        (
            SELECT jsonb_agg(
                jsonb_build_object(
                    'id', g.id,
                    'strategy_type', g.strategy_type,
                    'category', g.category,
                    'title', g.title,
                    'evidence', g.evidence,
                    'smb_steal', g.smb_steal,
                    'fact_status', g.fact_status
                ) ORDER BY g.strategy_type, g.category, g.title
            )
            FROM app_growth.growth_insights g
            WHERE g.mobbin_screen_id = s.id
               OR (g.mobbin_screen_id IS NULL AND s.flow_id IS NOT NULL AND g.flow_id = s.flow_id)
        ),
        '[]'::jsonb
    ) AS linked_strategies
FROM app_growth.mobbin_screens s
JOIN app_growth.apps a ON a.id = s.app_id
LEFT JOIN app_growth.mobbin_flows f ON f.id = s.flow_id
ORDER BY a.slug, f.flow_name NULLS LAST, s.step_order;

CREATE VIEW app_growth.v_pattern_library
WITH (security_invoker = true)
AS
SELECT
    a.id            AS app_id,
    a.slug          AS app_slug,
    a.name          AS app_name,
    a.category      AS app_category,
    f.id            AS flow_id,
    f.mobbin_flow_id,
    f.flow_name,
    s.id            AS screen_id,
    s.mobbin_screen_id,
    s.platform      AS screen_platform,
    s.step_order,
    s.screen_slug,
    s.screen_title,
    s.mobbin_url,
    s.ui_elements,
    s.growth_tactics,
    m.linked_events,
    m.psychology_principles,
    m.linked_strategies,
    COALESCE(
        (
            SELECT jsonb_agg(
                jsonb_build_object(
                    'surface', t.surface,
                    'vendor_key', t.vendor_key,
                    'vendor_name', t.vendor_name,
                    'category', t.category
                ) ORDER BY t.surface, t.vendor_name
            )
            FROM app_growth.detected_tools t
            WHERE t.app_id = a.id
        ),
        '[]'::jsonb
    ) AS app_tools
FROM app_growth.mobbin_screens s
JOIN app_growth.apps a ON a.id = s.app_id
LEFT JOIN app_growth.mobbin_flows f ON f.id = s.flow_id
JOIN app_growth.v_screen_growth_matrix m
  ON m.app_slug = a.slug AND m.screen_slug = s.screen_slug AND m.mobbin_url = s.mobbin_url
ORDER BY a.slug, f.flow_name NULLS LAST, s.step_order;

GRANT SELECT ON app_growth.v_screen_growth_matrix, app_growth.v_pattern_library TO service_role;

-- ---------------------------------------------------------------------------
-- 4. Upgraded RPCs + Cross-App ag_query_patterns RPC (SECURITY INVOKER)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.ag_get_app_audit(p_slug TEXT)
RETURNS JSONB
LANGUAGE plpgsql
STABLE
SECURITY INVOKER
SET search_path = app_growth, public
AS $$
DECLARE
    v_app_id UUID;
BEGIN
    SELECT id INTO v_app_id FROM app_growth.apps WHERE slug = p_slug;
    IF v_app_id IS NULL THEN
        RETURN NULL;
    END IF;

    RETURN jsonb_build_object(
        'app', (SELECT to_jsonb(a) FROM app_growth.apps a WHERE a.id = v_app_id),
        'audit_runs', COALESCE((
            SELECT jsonb_agg(to_jsonb(r) ORDER BY r.captured_at DESC)
            FROM app_growth.audit_runs r WHERE r.app_id = v_app_id
        ), '[]'::jsonb),
        'detected_tools', COALESCE((
            SELECT jsonb_agg(to_jsonb(t) ORDER BY t.surface, t.category, t.vendor_name)
            FROM app_growth.detected_tools t WHERE t.app_id = v_app_id
        ), '[]'::jsonb),
        'tracked_events', COALESCE((
            SELECT jsonb_agg(
                to_jsonb(e) || jsonb_build_object(
                    'screen_slug', s.screen_slug,
                    'screen_title', s.screen_title
                )
                ORDER BY e.surface, e.step_label, e.vendor_key, e.event_name
            )
            FROM app_growth.tracked_events e
            LEFT JOIN app_growth.mobbin_screens s ON s.id = e.mobbin_screen_id
            WHERE e.app_id = v_app_id
        ), '[]'::jsonb),
        'mobbin_flows', COALESCE((
            SELECT jsonb_agg(to_jsonb(f) ORDER BY f.flow_name)
            FROM app_growth.mobbin_flows f WHERE f.app_id = v_app_id
        ), '[]'::jsonb),
        'mobbin_screens', COALESCE((
            SELECT jsonb_agg(to_jsonb(s) ORDER BY s.step_order, s.screen_slug)
            FROM app_growth.mobbin_screens s WHERE s.app_id = v_app_id
        ), '[]'::jsonb),
        'screen_event_links', COALESCE((
            SELECT jsonb_agg(
                to_jsonb(l) || jsonb_build_object(
                    'screen_slug', s.screen_slug,
                    'screen_title', s.screen_title,
                    'event_properties', COALESCE(e.properties, '{}'::jsonb),
                    'endpoint_url', COALESCE(e.endpoint_url, ''),
                    'http_status', e.http_status,
                    'response_summary', e.response_summary
                )
                ORDER BY s.step_order, l.surface, l.event_name
            )
            FROM app_growth.screen_event_links l
            JOIN app_growth.mobbin_screens s ON s.id = l.mobbin_screen_id
            LEFT JOIN app_growth.tracked_events e ON e.id = l.tracked_event_id
            WHERE l.app_id = v_app_id
        ), '[]'::jsonb),
        'screen_psychology_links', COALESCE((
            SELECT jsonb_agg(
                jsonb_build_object(
                    'id', sp.id,
                    'mobbin_screen_id', sp.mobbin_screen_id,
                    'audit_run_id', sp.audit_run_id,
                    'screen_title', s.screen_title,
                    'screen_slug', s.screen_slug,
                    'principle_number', p.number,
                    'principle_slug', p.slug,
                    'principle_name', p.name,
                    'principle_category', p.category,
                    'one_liner', p.one_liner,
                    'evidence', sp.evidence,
                    'confidence', sp.confidence
                ) ORDER BY s.step_order, p.number
            )
            FROM app_growth.screen_psychology_links sp
            JOIN app_growth.mobbin_screens s ON s.id = sp.mobbin_screen_id
            JOIN app_growth.psychology_principles p ON p.id = sp.principle_id
            WHERE sp.app_id = v_app_id
        ), '[]'::jsonb),
        'growth_insights', COALESCE((
            SELECT jsonb_agg(
                to_jsonb(g) || jsonb_build_object(
                    'flow_name', f.flow_name,
                    'screen_slug', s.screen_slug,
                    'screen_title', s.screen_title
                )
                ORDER BY g.strategy_type, g.surface, g.category, g.title
            )
            FROM app_growth.growth_insights g
            LEFT JOIN app_growth.mobbin_flows f ON f.id = g.flow_id
            LEFT JOIN app_growth.mobbin_screens s ON s.id = g.mobbin_screen_id
            WHERE g.app_id = v_app_id
        ), '[]'::jsonb),
        'audit_reports', COALESCE((
            SELECT jsonb_agg(to_jsonb(rp) ORDER BY rp.updated_at DESC)
            FROM app_growth.audit_reports rp WHERE rp.app_id = v_app_id
        ), '[]'::jsonb)
    );
END;
$$;

CREATE OR REPLACE FUNCTION public.ag_save_audit_bundle(p_payload JSONB)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = app_growth, public
AS $$
DECLARE
    v_app             JSONB := p_payload->'app';
    v_run             JSONB := p_payload->'audit_run';
    v_app_id          UUID;
    v_run_id          UUID;
    v_elem            JSONB;
    v_flow_id         UUID;
    v_screen_id       UUID;
    v_event_id        UUID;
    v_princ_id        UUID;
    v_step_label      TEXT;
    v_surface         TEXT;
    v_tools_n         INTEGER := 0;
    v_events_n        INTEGER := 0;
    v_auto_links_n    INTEGER := 0;
    v_flows_n         INTEGER := 0;
    v_screens_n       INTEGER := 0;
    v_evlinks_n       INTEGER := 0;
    v_psych_n         INTEGER := 0;
    v_insights_n      INTEGER := 0;
    v_reports_n       INTEGER := 0;
    v_skipped_ev_n    INTEGER := 0;
    v_skipped_psych_n INTEGER := 0;
BEGIN
    IF v_app IS NULL OR NULLIF(v_app->>'slug', '') IS NULL THEN
        RAISE EXCEPTION 'payload.app.slug is required';
    END IF;

    INSERT INTO app_growth.apps (
        slug, name, category, web_url, webapp_url, ios_bundle_id, android_package, notes
    ) VALUES (
        v_app->>'slug',
        coalesce(NULLIF(v_app->>'name', ''), v_app->>'slug'),
        coalesce(v_app->>'category', ''),
        v_app->>'web_url',
        v_app->>'webapp_url',
        v_app->>'ios_bundle_id',
        v_app->>'android_package',
        coalesce(v_app->>'notes', '')
    )
    ON CONFLICT (slug) DO UPDATE SET
        name            = coalesce(NULLIF(EXCLUDED.name, ''), app_growth.apps.name),
        category        = CASE WHEN EXCLUDED.category <> '' THEN EXCLUDED.category ELSE app_growth.apps.category END,
        web_url         = coalesce(EXCLUDED.web_url, app_growth.apps.web_url),
        webapp_url      = coalesce(EXCLUDED.webapp_url, app_growth.apps.webapp_url),
        ios_bundle_id   = coalesce(EXCLUDED.ios_bundle_id, app_growth.apps.ios_bundle_id),
        android_package = coalesce(EXCLUDED.android_package, app_growth.apps.android_package),
        notes           = CASE WHEN EXCLUDED.notes <> '' THEN EXCLUDED.notes ELSE app_growth.apps.notes END,
        updated_at      = now()
    RETURNING id INTO v_app_id;

    IF v_run IS NOT NULL AND v_run <> 'null'::jsonb THEN
        INSERT INTO app_growth.audit_runs (
            app_id, surface, auth_state, consent_state, app_version,
            build_number, device_profile, summary_markdown, storage_audit
        ) VALUES (
            v_app_id,
            v_run->>'surface',
            coalesce(NULLIF(v_run->>'auth_state', ''), 'logged_out'),
            coalesce(NULLIF(v_run->>'consent_state', ''), 'declined'),
            v_run->>'app_version',
            v_run->>'build_number',
            coalesce(v_run->>'device_profile', ''),
            coalesce(v_run->>'summary_markdown', ''),
            coalesce(v_run->'storage_audit', '{}'::jsonb)
        )
        RETURNING id INTO v_run_id;
    END IF;

    IF jsonb_typeof(p_payload->'detected_tools') = 'array' THEN
        FOR v_elem IN SELECT * FROM jsonb_array_elements(p_payload->'detected_tools') LOOP
            INSERT INTO app_growth.detected_tools (
                app_id, audit_run_id, surface, vendor_key, vendor_name,
                category, confidence, evidence, tls_status, purpose
            ) VALUES (
                v_app_id,
                v_run_id,
                coalesce(v_elem->>'surface', v_run->>'surface', 'web'),
                v_elem->>'vendor_key',
                coalesce(NULLIF(v_elem->>'vendor_name', ''), v_elem->>'vendor_key'),
                coalesce(NULLIF(v_elem->>'category', ''), 'analytics'),
                coalesce(NULLIF(v_elem->>'confidence', ''), 'confirmed'),
                coalesce(v_elem->>'evidence', ''),
                coalesce(NULLIF(v_elem->>'tls_status', ''), 'ok'),
                coalesce(v_elem->>'purpose', '')
            )
            ON CONFLICT (app_id, surface, vendor_key) DO UPDATE SET
                audit_run_id = coalesce(EXCLUDED.audit_run_id, app_growth.detected_tools.audit_run_id),
                vendor_name  = EXCLUDED.vendor_name,
                category     = EXCLUDED.category,
                confidence   = EXCLUDED.confidence,
                evidence     = EXCLUDED.evidence,
                tls_status   = EXCLUDED.tls_status,
                purpose      = EXCLUDED.purpose;
            v_tools_n := v_tools_n + 1;
        END LOOP;
    END IF;

    IF jsonb_typeof(p_payload->'mobbin_flows') = 'array' THEN
        FOR v_elem IN SELECT * FROM jsonb_array_elements(p_payload->'mobbin_flows') LOOP
            INSERT INTO app_growth.mobbin_flows (
                app_id, mobbin_flow_id, platform, flow_name, mobbin_url,
                screen_count, growth_notes, metadata
            ) VALUES (
                v_app_id,
                v_elem->>'mobbin_flow_id',
                coalesce(NULLIF(v_elem->>'platform', ''), 'ios'),
                v_elem->>'flow_name',
                v_elem->>'mobbin_url',
                coalesce((v_elem->>'screen_count')::integer, 0),
                coalesce(v_elem->>'growth_notes', ''),
                coalesce(v_elem->'metadata', '{}'::jsonb)
            )
            ON CONFLICT (mobbin_flow_id) DO UPDATE SET
                flow_name    = EXCLUDED.flow_name,
                mobbin_url   = EXCLUDED.mobbin_url,
                screen_count = EXCLUDED.screen_count,
                growth_notes = EXCLUDED.growth_notes,
                metadata     = EXCLUDED.metadata;
            v_flows_n := v_flows_n + 1;
        END LOOP;
    END IF;

    IF jsonb_typeof(p_payload->'mobbin_screens') = 'array' THEN
        FOR v_elem IN SELECT * FROM jsonb_array_elements(p_payload->'mobbin_screens') LOOP
            v_flow_id := NULL;
            IF NULLIF(v_elem->>'mobbin_flow_id', '') IS NOT NULL THEN
                SELECT id INTO v_flow_id FROM app_growth.mobbin_flows
                WHERE mobbin_flow_id = v_elem->>'mobbin_flow_id';
            END IF;

            INSERT INTO app_growth.mobbin_screens (
                app_id, flow_id, mobbin_screen_id, platform, step_order,
                screen_slug, screen_title, mobbin_url, ui_elements, growth_tactics, notes
            ) VALUES (
                v_app_id,
                v_flow_id,
                v_elem->>'mobbin_screen_id',
                coalesce(NULLIF(v_elem->>'platform', ''), 'ios'),
                coalesce((v_elem->>'step_order')::integer, 0),
                v_elem->>'screen_slug',
                v_elem->>'screen_title',
                v_elem->>'mobbin_url',
                coalesce(v_elem->'ui_elements', '[]'::jsonb),
                coalesce(v_elem->'growth_tactics', '[]'::jsonb),
                coalesce(v_elem->>'notes', '')
            )
            ON CONFLICT (mobbin_screen_id) DO UPDATE SET
                flow_id        = coalesce(EXCLUDED.flow_id, app_growth.mobbin_screens.flow_id),
                screen_slug    = EXCLUDED.screen_slug,
                screen_title   = EXCLUDED.screen_title,
                mobbin_url     = EXCLUDED.mobbin_url,
                ui_elements    = EXCLUDED.ui_elements,
                growth_tactics = EXCLUDED.growth_tactics,
                notes          = EXCLUDED.notes;
            v_screens_n := v_screens_n + 1;
        END LOOP;
    END IF;

    IF jsonb_typeof(p_payload->'tracked_events') = 'array' THEN
        FOR v_elem IN SELECT * FROM jsonb_array_elements(p_payload->'tracked_events') LOOP
            v_surface := coalesce(v_elem->>'surface', v_run->>'surface', 'web');
            v_step_label := coalesce(NULLIF(v_elem->>'step_label', ''), 'unmarked');
            v_screen_id := NULL;
            IF NULLIF(v_elem->>'mobbin_screen_id', '') IS NOT NULL THEN
                SELECT id INTO v_screen_id FROM app_growth.mobbin_screens
                WHERE mobbin_screen_id = v_elem->>'mobbin_screen_id' AND app_id = v_app_id;
            END IF;
            IF v_screen_id IS NULL THEN
                SELECT id INTO v_screen_id FROM app_growth.mobbin_screens
                WHERE app_id = v_app_id AND lower(screen_slug) = lower(v_step_label)
                LIMIT 1;
            END IF;

            INSERT INTO app_growth.tracked_events (
                app_id, audit_run_id, mobbin_screen_id, surface, step_label, vendor_key, event_name,
                properties, http_method, http_status, endpoint_url,
                is_first_party_proxy, response_summary, event_ts
            ) VALUES (
                v_app_id,
                v_run_id,
                v_screen_id,
                v_surface,
                v_step_label,
                v_elem->>'vendor_key',
                v_elem->>'event_name',
                coalesce(v_elem->'properties', '{}'::jsonb),
                coalesce(NULLIF(v_elem->>'http_method', ''), 'POST'),
                CASE WHEN v_elem->>'http_status' ~ '^\d+$' THEN (v_elem->>'http_status')::integer ELSE NULL END,
                coalesce(v_elem->>'endpoint_url', ''),
                coalesce((v_elem->>'is_first_party_proxy')::boolean, false),
                CASE WHEN v_elem->'response_summary' = 'null'::jsonb THEN NULL ELSE v_elem->'response_summary' END,
                CASE
                    WHEN NULLIF(v_elem->>'event_ts', '') IS NULL THEN NULL
                    WHEN v_elem->>'event_ts' ~ '^\d+(\.\d+)?$' THEN to_timestamp((v_elem->>'event_ts')::double precision)
                    ELSE (v_elem->>'event_ts')::timestamptz
                END
            )
            RETURNING id INTO v_event_id;
            v_events_n := v_events_n + 1;

            IF v_screen_id IS NOT NULL THEN
                INSERT INTO app_growth.screen_event_links (
                    app_id, mobbin_screen_id, tracked_event_id, surface, step_label,
                    vendor_key, event_name, match_method, confidence, growth_takeaway
                ) VALUES (
                    v_app_id,
                    v_screen_id,
                    v_event_id,
                    v_surface,
                    v_step_label,
                    v_elem->>'vendor_key',
                    v_elem->>'event_name',
                    'exact_step_label',
                    1.0,
                    ''
                )
                ON CONFLICT (mobbin_screen_id, surface, vendor_key, event_name) DO UPDATE SET
                    tracked_event_id = EXCLUDED.tracked_event_id,
                    step_label       = EXCLUDED.step_label,
                    match_method     = EXCLUDED.match_method,
                    confidence       = GREATEST(app_growth.screen_event_links.confidence, EXCLUDED.confidence);
                v_auto_links_n := v_auto_links_n + 1;
            END IF;
        END LOOP;
    END IF;

    IF jsonb_typeof(p_payload->'screen_event_links') = 'array' THEN
        FOR v_elem IN SELECT * FROM jsonb_array_elements(p_payload->'screen_event_links') LOOP
            SELECT id INTO v_screen_id FROM app_growth.mobbin_screens
            WHERE mobbin_screen_id = v_elem->>'mobbin_screen_id' AND app_id = v_app_id;
            IF v_screen_id IS NULL THEN
                v_skipped_ev_n := v_skipped_ev_n + 1;
                CONTINUE;
            END IF;

            v_event_id := NULL;
            IF NULLIF(v_elem->>'tracked_event_id', '') IS NOT NULL
               AND (v_elem->>'tracked_event_id') ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
                v_event_id := (v_elem->>'tracked_event_id')::uuid;
            END IF;
            IF v_event_id IS NULL THEN
                SELECT id INTO v_event_id
                FROM app_growth.tracked_events
                WHERE app_id = v_app_id
                  AND surface = v_elem->>'surface'
                  AND vendor_key = v_elem->>'vendor_key'
                  AND event_name = v_elem->>'event_name'
                ORDER BY captured_at DESC
                LIMIT 1;
            END IF;

            INSERT INTO app_growth.screen_event_links (
                app_id, mobbin_screen_id, tracked_event_id, surface, step_label, vendor_key,
                event_name, match_method, confidence, growth_takeaway
            ) VALUES (
                v_app_id,
                v_screen_id,
                v_event_id,
                v_elem->>'surface',
                coalesce(v_elem->>'step_label', ''),
                v_elem->>'vendor_key',
                v_elem->>'event_name',
                coalesce(NULLIF(v_elem->>'match_method', ''), 'manual'),
                coalesce((v_elem->>'confidence')::double precision, 0.9),
                coalesce(v_elem->>'growth_takeaway', '')
            )
            ON CONFLICT (mobbin_screen_id, surface, vendor_key, event_name) DO UPDATE SET
                tracked_event_id = coalesce(EXCLUDED.tracked_event_id, app_growth.screen_event_links.tracked_event_id),
                step_label       = EXCLUDED.step_label,
                match_method     = EXCLUDED.match_method,
                confidence       = EXCLUDED.confidence,
                growth_takeaway  = EXCLUDED.growth_takeaway;

            IF v_event_id IS NOT NULL THEN
                UPDATE app_growth.tracked_events
                SET mobbin_screen_id = v_screen_id
                WHERE id = v_event_id AND mobbin_screen_id IS NULL;
            END IF;
            v_evlinks_n := v_evlinks_n + 1;
        END LOOP;
    END IF;

    IF jsonb_typeof(p_payload->'screen_psychology_links') = 'array' THEN
        FOR v_elem IN SELECT * FROM jsonb_array_elements(p_payload->'screen_psychology_links') LOOP
            SELECT id INTO v_screen_id FROM app_growth.mobbin_screens
            WHERE mobbin_screen_id = v_elem->>'mobbin_screen_id' AND app_id = v_app_id;
            v_princ_id := NULL;
            IF NULLIF(v_elem->>'principle_slug', '') IS NOT NULL THEN
                SELECT id INTO v_princ_id FROM app_growth.psychology_principles
                WHERE slug = v_elem->>'principle_slug';
            ELSIF v_elem->>'principle_number' ~ '^\d+$' THEN
                SELECT id INTO v_princ_id FROM app_growth.psychology_principles
                WHERE number = (v_elem->>'principle_number')::integer;
            END IF;
            IF v_screen_id IS NULL OR v_princ_id IS NULL THEN
                v_skipped_psych_n := v_skipped_psych_n + 1;
                CONTINUE;
            END IF;

            INSERT INTO app_growth.screen_psychology_links (
                app_id, mobbin_screen_id, principle_id, audit_run_id, evidence, confidence
            ) VALUES (
                v_app_id,
                v_screen_id,
                v_princ_id,
                v_run_id,
                coalesce(v_elem->>'evidence', ''),
                coalesce((v_elem->>'confidence')::double precision, 0.9)
            )
            ON CONFLICT (mobbin_screen_id, principle_id) DO UPDATE SET
                audit_run_id = coalesce(EXCLUDED.audit_run_id, app_growth.screen_psychology_links.audit_run_id),
                evidence     = EXCLUDED.evidence,
                confidence   = EXCLUDED.confidence;
            v_psych_n := v_psych_n + 1;
        END LOOP;
    END IF;

    IF jsonb_typeof(p_payload->'growth_insights') = 'array' THEN
        FOR v_elem IN SELECT * FROM jsonb_array_elements(p_payload->'growth_insights') LOOP
            v_flow_id := NULL;
            v_screen_id := NULL;
            IF NULLIF(v_elem->>'mobbin_flow_id', '') IS NOT NULL THEN
                SELECT id INTO v_flow_id FROM app_growth.mobbin_flows
                WHERE mobbin_flow_id = v_elem->>'mobbin_flow_id' AND app_id = v_app_id;
            END IF;
            IF NULLIF(v_elem->>'mobbin_screen_id', '') IS NOT NULL THEN
                SELECT id, flow_id INTO v_screen_id, v_flow_id FROM app_growth.mobbin_screens
                WHERE mobbin_screen_id = v_elem->>'mobbin_screen_id' AND app_id = v_app_id;
                IF v_flow_id IS NULL AND NULLIF(v_elem->>'mobbin_flow_id', '') IS NOT NULL THEN
                    SELECT id INTO v_flow_id FROM app_growth.mobbin_flows
                    WHERE mobbin_flow_id = v_elem->>'mobbin_flow_id' AND app_id = v_app_id;
                END IF;
            END IF;

            INSERT INTO app_growth.growth_insights (
                app_id, audit_run_id, flow_id, mobbin_screen_id, surface,
                strategy_type, category, title, evidence, smb_steal, fact_status
            ) VALUES (
                v_app_id,
                v_run_id,
                v_flow_id,
                v_screen_id,
                coalesce(NULLIF(v_elem->>'surface', ''), 'cross_platform'),
                coalesce(NULLIF(v_elem->>'strategy_type', ''), 'growth'),
                coalesce(NULLIF(v_elem->>'category', ''), 'growth'),
                v_elem->>'title',
                coalesce(v_elem->>'evidence', ''),
                coalesce(v_elem->>'smb_steal', ''),
                coalesce(NULLIF(v_elem->>'fact_status', ''), 'fact')
            )
            ON CONFLICT (app_id, surface, title) DO UPDATE SET
                audit_run_id     = coalesce(EXCLUDED.audit_run_id, app_growth.growth_insights.audit_run_id),
                flow_id          = coalesce(EXCLUDED.flow_id, app_growth.growth_insights.flow_id),
                mobbin_screen_id = coalesce(EXCLUDED.mobbin_screen_id, app_growth.growth_insights.mobbin_screen_id),
                strategy_type    = EXCLUDED.strategy_type,
                category         = EXCLUDED.category,
                evidence         = EXCLUDED.evidence,
                smb_steal        = CASE WHEN EXCLUDED.smb_steal <> '' THEN EXCLUDED.smb_steal ELSE app_growth.growth_insights.smb_steal END,
                fact_status      = EXCLUDED.fact_status;
            v_insights_n := v_insights_n + 1;
        END LOOP;
    END IF;

    IF jsonb_typeof(p_payload->'audit_reports') = 'array' THEN
        FOR v_elem IN SELECT * FROM jsonb_array_elements(p_payload->'audit_reports') LOOP
            INSERT INTO app_growth.audit_reports (
                app_id, report_type, title, markdown, sources
            ) VALUES (
                v_app_id,
                coalesce(NULLIF(v_elem->>'report_type', ''), 'full_teardown'),
                v_elem->>'title',
                coalesce(v_elem->>'markdown', ''),
                coalesce(v_elem->'sources', '[]'::jsonb)
            )
            ON CONFLICT (app_id, report_type) DO UPDATE SET
                title      = EXCLUDED.title,
                markdown   = EXCLUDED.markdown,
                sources    = EXCLUDED.sources,
                updated_at = now();
            v_reports_n := v_reports_n + 1;
        END LOOP;
    END IF;

    RETURN jsonb_build_object(
        'app_id', v_app_id,
        'audit_run_id', v_run_id,
        'counts', jsonb_build_object(
            'detected_tools', v_tools_n,
            'tracked_events', v_events_n,
            'auto_linked_events', v_auto_links_n,
            'mobbin_flows', v_flows_n,
            'mobbin_screens', v_screens_n,
            'screen_event_links', v_evlinks_n,
            'screen_psychology_links', v_psych_n,
            'growth_insights', v_insights_n,
            'audit_reports', v_reports_n
        ),
        'skipped', jsonb_build_object(
            'screen_event_links', v_skipped_ev_n,
            'screen_psychology_links', v_skipped_psych_n
        )
    );
END;
$$;

CREATE OR REPLACE FUNCTION public.ag_query_patterns(
    p_query TEXT DEFAULT NULL,
    p_app_slug TEXT DEFAULT NULL,
    p_tool TEXT DEFAULT NULL,
    p_psychology TEXT DEFAULT NULL,
    p_strategy_type TEXT DEFAULT NULL,
    p_event_name TEXT DEFAULT NULL,
    p_surface TEXT DEFAULT NULL,
    p_limit INTEGER DEFAULT 25
)
RETURNS JSONB
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = app_growth, public
AS $$
    WITH params AS (
        SELECT
            NULLIF(lower(btrim(coalesce(p_query, ''))), '') AS q,
            NULLIF(lower(btrim(coalesce(p_app_slug, ''))), '') AS app_slug,
            NULLIF(lower(btrim(coalesce(p_tool, ''))), '') AS tool,
            NULLIF(lower(btrim(coalesce(p_psychology, ''))), '') AS psych,
            NULLIF(lower(btrim(coalesce(p_strategy_type, ''))), '') AS stype,
            NULLIF(lower(btrim(coalesce(p_event_name, ''))), '') AS ev,
            NULLIF(lower(btrim(coalesce(p_surface, ''))), '') AS surf,
            LEAST(GREATEST(coalesce(p_limit, 25), 1), 100) AS lim
    ),
    screens AS (
        SELECT pl.*
        FROM app_growth.v_pattern_library pl, params p
        WHERE (p.app_slug IS NULL OR lower(pl.app_slug) = p.app_slug)
          AND (p.tool IS NULL OR EXISTS (
              SELECT 1 FROM jsonb_array_elements(pl.app_tools) t
              WHERE lower(coalesce(t->>'vendor_key', '')) LIKE '%' || p.tool || '%'
                 OR lower(coalesce(t->>'vendor_name', '')) LIKE '%' || p.tool || '%'
          ))
          AND (p.psych IS NULL OR EXISTS (
              SELECT 1 FROM jsonb_array_elements(pl.psychology_principles) pr
              WHERE lower(coalesce(pr->>'slug', '')) LIKE '%' || p.psych || '%'
                 OR lower(coalesce(pr->>'name', '')) LIKE '%' || p.psych || '%'
                 OR lower(coalesce(pr->>'category', '')) = p.psych
          ))
          AND (p.ev IS NULL OR EXISTS (
              SELECT 1 FROM jsonb_array_elements(pl.linked_events) e
              WHERE lower(coalesce(e->>'event_name', '')) LIKE '%' || p.ev || '%'
          ))
          AND (p.surf IS NULL OR lower(pl.screen_platform) = p.surf OR EXISTS (
              SELECT 1 FROM jsonb_array_elements(pl.linked_events) e
              WHERE lower(coalesce(e->>'surface', '')) = p.surf
          ))
          AND (p.stype IS NULL OR EXISTS (
              SELECT 1 FROM jsonb_array_elements(pl.linked_strategies) g
              WHERE lower(coalesce(g->>'strategy_type', '')) = p.stype
          ))
          AND (p.q IS NULL
              OR lower(pl.screen_title) LIKE '%' || p.q || '%'
              OR lower(coalesce(pl.flow_name, '')) LIKE '%' || p.q || '%'
              OR lower(pl.screen_slug) LIKE '%' || p.q || '%'
              OR lower(pl.growth_tactics::text) LIKE '%' || p.q || '%'
              OR lower(pl.psychology_principles::text) LIKE '%' || p.q || '%'
              OR lower(pl.linked_events::text) LIKE '%' || p.q || '%'
              OR lower(pl.linked_strategies::text) LIKE '%' || p.q || '%'
          )
        ORDER BY pl.app_slug, pl.flow_name NULLS LAST, pl.step_order
        LIMIT (SELECT lim FROM params)
    ),
    strategies AS (
        SELECT
            a.slug AS app_slug,
            a.name AS app_name,
            g.id,
            g.surface,
            g.strategy_type,
            g.category,
            g.title,
            g.evidence,
            g.smb_steal,
            g.fact_status,
            f.flow_name,
            s.screen_slug,
            s.screen_title
        FROM app_growth.growth_insights g
        JOIN app_growth.apps a ON a.id = g.app_id
        LEFT JOIN app_growth.mobbin_flows f ON f.id = g.flow_id
        LEFT JOIN app_growth.mobbin_screens s ON s.id = g.mobbin_screen_id
        CROSS JOIN params p
        WHERE (p.app_slug IS NULL OR lower(a.slug) = p.app_slug)
          AND (p.stype IS NULL OR lower(g.strategy_type) = p.stype)
          AND (p.surf IS NULL OR lower(g.surface) = p.surf)
          AND (p.q IS NULL
              OR lower(g.title) LIKE '%' || p.q || '%'
              OR lower(g.evidence) LIKE '%' || p.q || '%'
              OR lower(g.smb_steal) LIKE '%' || p.q || '%'
              OR lower(g.category) LIKE '%' || p.q || '%'
          )
        ORDER BY a.slug, g.strategy_type, g.category, g.title
        LIMIT (SELECT lim FROM params)
    ),
    tools AS (
        SELECT
            a.slug AS app_slug,
            a.name AS app_name,
            t.surface,
            t.vendor_key,
            t.vendor_name,
            t.category,
            t.confidence,
            t.evidence,
            t.tls_status,
            t.purpose
        FROM app_growth.detected_tools t
        JOIN app_growth.apps a ON a.id = t.app_id
        CROSS JOIN params p
        WHERE (p.app_slug IS NULL OR lower(a.slug) = p.app_slug)
          AND (p.surf IS NULL OR lower(t.surface) = p.surf)
          AND (p.tool IS NULL
              OR lower(t.vendor_key) LIKE '%' || p.tool || '%'
              OR lower(t.vendor_name) LIKE '%' || p.tool || '%'
          )
          AND (p.q IS NULL
              OR lower(t.vendor_name) LIKE '%' || p.q || '%'
              OR lower(t.category) LIKE '%' || p.q || '%'
              OR lower(t.purpose) LIKE '%' || p.q || '%'
          )
        ORDER BY a.slug, t.surface, t.vendor_name
        LIMIT (SELECT lim FROM params)
    )
    SELECT jsonb_build_object(
        'apps', COALESCE((
            SELECT jsonb_agg(DISTINCT jsonb_build_object('slug', slug, 'name', name))
            FROM (
                SELECT app_slug AS slug, app_name AS name FROM screens
                UNION
                SELECT app_slug, app_name FROM strategies
                UNION
                SELECT app_slug, app_name FROM tools
            ) u
        ), '[]'::jsonb),
        'screens', COALESCE((SELECT jsonb_agg(to_jsonb(s)) FROM screens s), '[]'::jsonb),
        'strategies', COALESCE((SELECT jsonb_agg(to_jsonb(g)) FROM strategies g), '[]'::jsonb),
        'tools', COALESCE((SELECT jsonb_agg(to_jsonb(t)) FROM tools t), '[]'::jsonb)
    );
$$;

REVOKE ALL ON FUNCTION public.ag_get_app_audit(TEXT) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.ag_save_audit_bundle(JSONB) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.ag_query_patterns(TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, INTEGER) FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION public.ag_get_app_audit(TEXT) TO service_role;
GRANT EXECUTE ON FUNCTION public.ag_save_audit_bundle(JSONB) TO service_role;
GRANT EXECUTE ON FUNCTION public.ag_query_patterns(TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, INTEGER) TO service_role;
