-- UX Psychology knowledge base (106 Growth.Design principles), screen<->psychology links,
-- unified matrix view, and SECURITY INVOKER service_role-only RPCs in public so the
-- Railway FastAPI/MCP service can query/write the private app_growth schema over HTTPS.

-- ---------------------------------------------------------------------------
-- 1. Psychology Principles (Growth.Design 106 Cognitive Biases & Principles)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app_growth.psychology_principles (
    id         UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    number     INTEGER     NOT NULL UNIQUE CHECK (number >= 1),
    slug       TEXT        NOT NULL UNIQUE,
    emoji      TEXT        NOT NULL DEFAULT '',
    name       TEXT        NOT NULL,
    one_liner  TEXT        NOT NULL,
    category   TEXT        NOT NULL CHECK (category IN ('Information', 'Meaning', 'Time', 'Memory')),
    source     TEXT        NOT NULL DEFAULT 'Growth.Design (106 Cognitive Biases & Principles)',
    source_url TEXT        NOT NULL DEFAULT 'https://growth.design/psychology',
    fts        TSVECTOR    GENERATED ALWAYS AS (
        to_tsvector('english', coalesce(name, '') || ' ' || coalesce(one_liner, '') || ' ' || coalesce(category, ''))
    ) STORED,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ag_psych_category
    ON app_growth.psychology_principles (category);

CREATE INDEX IF NOT EXISTS idx_ag_psych_fts
    ON app_growth.psychology_principles USING gin (fts);

-- ---------------------------------------------------------------------------
-- 2. Screen <-> Psychology Links
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app_growth.screen_psychology_links (
    id               UUID             PRIMARY KEY DEFAULT gen_random_uuid(),
    app_id           UUID             NOT NULL REFERENCES app_growth.apps(id) ON DELETE CASCADE,
    mobbin_screen_id UUID             NOT NULL REFERENCES app_growth.mobbin_screens(id) ON DELETE CASCADE,
    principle_id     UUID             NOT NULL REFERENCES app_growth.psychology_principles(id) ON DELETE CASCADE,
    evidence         TEXT             NOT NULL DEFAULT '',
    confidence       DOUBLE PRECISION NOT NULL DEFAULT 0.9 CHECK (confidence >= 0.0 AND confidence <= 1.0),
    created_at       TIMESTAMPTZ      NOT NULL DEFAULT now(),
    UNIQUE (mobbin_screen_id, principle_id)
);

CREATE INDEX IF NOT EXISTS idx_ag_screen_psych_app_id
    ON app_growth.screen_psychology_links (app_id);

CREATE INDEX IF NOT EXISTS idx_ag_screen_psych_screen_id
    ON app_growth.screen_psychology_links (mobbin_screen_id);

CREATE INDEX IF NOT EXISTS idx_ag_screen_psych_principle_id
    ON app_growth.screen_psychology_links (principle_id);

-- ---------------------------------------------------------------------------
-- 3. Unified Screen Growth Matrix View (Mobbin + Events + Psychology)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW app_growth.v_screen_growth_matrix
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
                    'confidence', l.confidence
                ) ORDER BY l.surface, l.vendor_key, l.event_name
            )
            FROM app_growth.screen_event_links l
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
    ) AS psychology_principles
FROM app_growth.mobbin_screens s
JOIN app_growth.apps a ON a.id = s.app_id
LEFT JOIN app_growth.mobbin_flows f ON f.id = s.flow_id
ORDER BY a.slug, f.flow_name NULLS LAST, s.step_order;

-- ---------------------------------------------------------------------------
-- 4. Security on new app_growth objects
-- ---------------------------------------------------------------------------
ALTER TABLE app_growth.psychology_principles   ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_growth.screen_psychology_links ENABLE ROW LEVEL SECURITY;

GRANT ALL PRIVILEGES ON TABLE
    app_growth.psychology_principles,
    app_growth.screen_psychology_links
TO service_role;
GRANT SELECT ON app_growth.v_screen_growth_matrix TO service_role;

-- ---------------------------------------------------------------------------
-- 5. Service-role-only SECURITY INVOKER RPCs in public
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.ag_list_apps()
RETURNS JSONB
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = app_growth, public
AS $$
    SELECT COALESCE(
        jsonb_agg(row_to_json(q)::jsonb ORDER BY q.name),
        '[]'::jsonb
    )
    FROM (
        SELECT
            a.id,
            a.slug,
            a.name,
            a.category,
            a.web_url,
            a.webapp_url,
            a.ios_bundle_id,
            a.android_package,
            a.updated_at,
            (SELECT count(*) FROM app_growth.audit_runs r WHERE r.app_id = a.id) AS audit_run_count,
            (SELECT count(*) FROM app_growth.detected_tools t WHERE t.app_id = a.id) AS tool_count,
            (SELECT count(*) FROM app_growth.tracked_events e WHERE e.app_id = a.id) AS event_count,
            (SELECT count(*) FROM app_growth.mobbin_screens s WHERE s.app_id = a.id) AS screen_count,
            (SELECT count(*) FROM app_growth.screen_psychology_links sp WHERE sp.app_id = a.id) AS psychology_link_count,
            (SELECT count(*) FROM app_growth.growth_insights g WHERE g.app_id = a.id) AS insight_count
        FROM app_growth.apps a
    ) q;
$$;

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
            SELECT jsonb_agg(to_jsonb(e) ORDER BY e.surface, e.step_label, e.vendor_key, e.event_name)
            FROM app_growth.tracked_events e WHERE e.app_id = v_app_id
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
            SELECT jsonb_agg(to_jsonb(l) ORDER BY l.surface, l.event_name)
            FROM app_growth.screen_event_links l WHERE l.app_id = v_app_id
        ), '[]'::jsonb),
        'screen_psychology_links', COALESCE((
            SELECT jsonb_agg(
                jsonb_build_object(
                    'id', sp.id,
                    'mobbin_screen_id', sp.mobbin_screen_id,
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
            SELECT jsonb_agg(to_jsonb(g) ORDER BY g.surface, g.category, g.title)
            FROM app_growth.growth_insights g WHERE g.app_id = v_app_id
        ), '[]'::jsonb)
    );
END;
$$;

CREATE OR REPLACE FUNCTION public.ag_search_psychology(
    p_query TEXT DEFAULT NULL,
    p_category TEXT DEFAULT NULL,
    p_limit INTEGER DEFAULT 20
)
RETURNS JSONB
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = app_growth, public
AS $$
    WITH ranked AS (
        SELECT
            p.id,
            p.number,
            p.slug,
            p.emoji,
            p.name,
            p.one_liner,
            p.category,
            p.source,
            p.source_url,
            CASE
                WHEN NULLIF(btrim(coalesce(p_query, '')), '') IS NULL THEN 1.0
                WHEN p.fts @@ websearch_to_tsquery('english', p_query)
                    THEN ts_rank(p.fts, websearch_to_tsquery('english', p_query)) + 0.5
                WHEN p.name ILIKE '%' || btrim(p_query) || '%' THEN 0.4
                WHEN p.one_liner ILIKE '%' || btrim(p_query) || '%' THEN 0.25
                ELSE 0.0
            END AS score
        FROM app_growth.psychology_principles p
        WHERE (p_category IS NULL OR lower(p.category) = lower(p_category))
          AND (
              NULLIF(btrim(coalesce(p_query, '')), '') IS NULL
              OR p.fts @@ websearch_to_tsquery('english', p_query)
              OR p.name ILIKE '%' || btrim(p_query) || '%'
              OR p.one_liner ILIKE '%' || btrim(p_query) || '%'
              OR p.slug ILIKE '%' || btrim(p_query) || '%'
          )
        ORDER BY score DESC, p.number ASC
        LIMIT LEAST(GREATEST(coalesce(p_limit, 20), 1), 106)
    )
    SELECT COALESCE(
        jsonb_agg(
            jsonb_build_object(
                'id', id,
                'number', number,
                'slug', slug,
                'emoji', emoji,
                'name', name,
                'one_liner', one_liner,
                'category', category,
                'source', source,
                'source_url', source_url
            ) ORDER BY score DESC, number ASC
        ),
        '[]'::jsonb
    )
    FROM ranked;
$$;

CREATE OR REPLACE FUNCTION public.ag_save_audit_bundle(p_payload JSONB)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = app_growth, public
AS $$
DECLARE
    v_app        JSONB := p_payload->'app';
    v_run        JSONB := p_payload->'audit_run';
    v_app_id     UUID;
    v_run_id     UUID;
    v_elem       JSONB;
    v_flow_id    UUID;
    v_screen_id  UUID;
    v_princ_id   UUID;
    v_tools_n    INTEGER := 0;
    v_events_n   INTEGER := 0;
    v_flows_n    INTEGER := 0;
    v_screens_n  INTEGER := 0;
    v_evlinks_n  INTEGER := 0;
    v_psych_n    INTEGER := 0;
    v_insights_n INTEGER := 0;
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

    IF jsonb_typeof(p_payload->'tracked_events') = 'array' THEN
        FOR v_elem IN SELECT * FROM jsonb_array_elements(p_payload->'tracked_events') LOOP
            INSERT INTO app_growth.tracked_events (
                app_id, audit_run_id, surface, step_label, vendor_key, event_name,
                properties, http_method, http_status, endpoint_url,
                is_first_party_proxy, response_summary, event_ts
            ) VALUES (
                v_app_id,
                v_run_id,
                coalesce(v_elem->>'surface', v_run->>'surface', 'web'),
                coalesce(NULLIF(v_elem->>'step_label', ''), 'unmarked'),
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
            );
            v_events_n := v_events_n + 1;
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

    IF jsonb_typeof(p_payload->'screen_event_links') = 'array' THEN
        FOR v_elem IN SELECT * FROM jsonb_array_elements(p_payload->'screen_event_links') LOOP
            SELECT id INTO v_screen_id FROM app_growth.mobbin_screens
            WHERE mobbin_screen_id = v_elem->>'mobbin_screen_id' AND app_id = v_app_id;
            IF v_screen_id IS NULL THEN
                CONTINUE;
            END IF;

            INSERT INTO app_growth.screen_event_links (
                app_id, mobbin_screen_id, surface, step_label, vendor_key,
                event_name, match_method, confidence, growth_takeaway
            ) VALUES (
                v_app_id,
                v_screen_id,
                v_elem->>'surface',
                coalesce(v_elem->>'step_label', ''),
                v_elem->>'vendor_key',
                v_elem->>'event_name',
                coalesce(NULLIF(v_elem->>'match_method', ''), 'manual'),
                coalesce((v_elem->>'confidence')::double precision, 0.9),
                coalesce(v_elem->>'growth_takeaway', '')
            )
            ON CONFLICT (mobbin_screen_id, surface, vendor_key, event_name) DO UPDATE SET
                step_label      = EXCLUDED.step_label,
                match_method    = EXCLUDED.match_method,
                confidence      = EXCLUDED.confidence,
                growth_takeaway = EXCLUDED.growth_takeaway;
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
                CONTINUE;
            END IF;

            INSERT INTO app_growth.screen_psychology_links (
                app_id, mobbin_screen_id, principle_id, evidence, confidence
            ) VALUES (
                v_app_id,
                v_screen_id,
                v_princ_id,
                coalesce(v_elem->>'evidence', ''),
                coalesce((v_elem->>'confidence')::double precision, 0.9)
            )
            ON CONFLICT (mobbin_screen_id, principle_id) DO UPDATE SET
                evidence   = EXCLUDED.evidence,
                confidence = EXCLUDED.confidence;
            v_psych_n := v_psych_n + 1;
        END LOOP;
    END IF;

    IF jsonb_typeof(p_payload->'growth_insights') = 'array' THEN
        FOR v_elem IN SELECT * FROM jsonb_array_elements(p_payload->'growth_insights') LOOP
            INSERT INTO app_growth.growth_insights (
                app_id, surface, category, title, evidence, fact_status
            ) VALUES (
                v_app_id,
                coalesce(NULLIF(v_elem->>'surface', ''), 'cross_platform'),
                coalesce(NULLIF(v_elem->>'category', ''), 'growth'),
                v_elem->>'title',
                coalesce(v_elem->>'evidence', ''),
                coalesce(NULLIF(v_elem->>'fact_status', ''), 'fact')
            );
            v_insights_n := v_insights_n + 1;
        END LOOP;
    END IF;

    RETURN jsonb_build_object(
        'app_id', v_app_id,
        'audit_run_id', v_run_id,
        'counts', jsonb_build_object(
            'detected_tools', v_tools_n,
            'tracked_events', v_events_n,
            'mobbin_flows', v_flows_n,
            'mobbin_screens', v_screens_n,
            'screen_event_links', v_evlinks_n,
            'screen_psychology_links', v_psych_n,
            'growth_insights', v_insights_n
        )
    );
END;
$$;

REVOKE ALL ON FUNCTION public.ag_list_apps() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.ag_get_app_audit(TEXT) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.ag_search_psychology(TEXT, TEXT, INTEGER) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.ag_save_audit_bundle(JSONB) FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION public.ag_list_apps() TO service_role;
GRANT EXECUTE ON FUNCTION public.ag_get_app_audit(TEXT) TO service_role;
GRANT EXECUTE ON FUNCTION public.ag_search_psychology(TEXT, TEXT, INTEGER) TO service_role;
GRANT EXECUTE ON FUNCTION public.ag_save_audit_bundle(JSONB) TO service_role;
