-- Dedicated app_growth schema for cross-platform growth & analytics audits
-- Ties web, webapp, android, and ios telemetry to Mobbin screens & flows.
-- Security: private schema, RLS enabled on every table, service_role access only.

CREATE SCHEMA IF NOT EXISTS app_growth;

-- ---------------------------------------------------------------------------
-- 1. Apps
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app_growth.apps (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    slug            TEXT        NOT NULL UNIQUE,
    name            TEXT        NOT NULL,
    category        TEXT        NOT NULL DEFAULT '',
    web_url         TEXT,
    webapp_url      TEXT,
    ios_bundle_id   TEXT,
    android_package TEXT,
    notes           TEXT        NOT NULL DEFAULT '',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- 2. Audit Runs (one row per app + surface capture session)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app_growth.audit_runs (
    id               UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    app_id           UUID        NOT NULL REFERENCES app_growth.apps(id) ON DELETE CASCADE,
    surface          TEXT        NOT NULL CHECK (surface IN ('web', 'webapp', 'android', 'ios')),
    auth_state       TEXT        NOT NULL DEFAULT 'logged_out' CHECK (auth_state IN ('logged_out', 'logged_in', 'mixed')),
    consent_state    TEXT        NOT NULL DEFAULT 'declined' CHECK (consent_state IN ('declined', 'accepted', 'not_applicable')),
    app_version      TEXT,
    build_number     TEXT,
    device_profile   TEXT        NOT NULL DEFAULT '',
    summary_markdown TEXT        NOT NULL DEFAULT '',
    storage_audit    JSONB       NOT NULL DEFAULT '{}'::jsonb,
    captured_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ag_audit_runs_app_surface
    ON app_growth.audit_runs (app_id, surface, captured_at DESC);

-- ---------------------------------------------------------------------------
-- 3. Detected Tools / SDKs
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app_growth.detected_tools (
    id           UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    app_id       UUID        NOT NULL REFERENCES app_growth.apps(id) ON DELETE CASCADE,
    audit_run_id UUID        REFERENCES app_growth.audit_runs(id) ON DELETE SET NULL,
    surface      TEXT        NOT NULL CHECK (surface IN ('web', 'webapp', 'android', 'ios')),
    vendor_key   TEXT        NOT NULL,
    vendor_name  TEXT        NOT NULL,
    category     TEXT        NOT NULL,
    confidence   TEXT        NOT NULL DEFAULT 'confirmed' CHECK (confidence IN ('confirmed', 'inferred')),
    evidence     TEXT        NOT NULL DEFAULT '',
    tls_status   TEXT        NOT NULL DEFAULT 'ok' CHECK (tls_status IN ('ok', 'tls_failed', 'ignored', 'websocket', 'privacy_report')),
    purpose      TEXT        NOT NULL DEFAULT '',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (app_id, surface, vendor_key)
);

CREATE INDEX IF NOT EXISTS idx_ag_detected_tools_app_id
    ON app_growth.detected_tools (app_id);

CREATE INDEX IF NOT EXISTS idx_ag_detected_tools_audit_run_id
    ON app_growth.detected_tools (audit_run_id);

-- ---------------------------------------------------------------------------
-- 4. Tracked Events (redacted runtime events across web / webapp / mobile)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app_growth.tracked_events (
    id                   UUID             PRIMARY KEY DEFAULT gen_random_uuid(),
    app_id               UUID             NOT NULL REFERENCES app_growth.apps(id) ON DELETE CASCADE,
    audit_run_id         UUID             REFERENCES app_growth.audit_runs(id) ON DELETE CASCADE,
    surface              TEXT             NOT NULL CHECK (surface IN ('web', 'webapp', 'android', 'ios')),
    step_label           TEXT             NOT NULL DEFAULT 'unmarked',
    vendor_key           TEXT             NOT NULL,
    event_name           TEXT             NOT NULL,
    properties           JSONB            NOT NULL DEFAULT '{}'::jsonb,
    http_method          TEXT             NOT NULL DEFAULT 'POST',
    http_status          INTEGER,
    endpoint_url         TEXT             NOT NULL DEFAULT '',
    is_first_party_proxy BOOLEAN          NOT NULL DEFAULT false,
    response_summary     JSONB,
    event_ts             TIMESTAMPTZ,
    captured_at          TIMESTAMPTZ      NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ag_tracked_events_app_surface
    ON app_growth.tracked_events (app_id, surface, step_label);

CREATE INDEX IF NOT EXISTS idx_ag_tracked_events_audit_run_id
    ON app_growth.tracked_events (audit_run_id);

CREATE INDEX IF NOT EXISTS idx_ag_tracked_events_vendor_event
    ON app_growth.tracked_events (vendor_key, event_name);

-- ---------------------------------------------------------------------------
-- 5. Mobbin Flows
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app_growth.mobbin_flows (
    id             UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    app_id         UUID        NOT NULL REFERENCES app_growth.apps(id) ON DELETE CASCADE,
    mobbin_flow_id TEXT        NOT NULL UNIQUE,
    platform       TEXT        NOT NULL CHECK (platform IN ('ios', 'web')),
    flow_name      TEXT        NOT NULL,
    mobbin_url     TEXT        NOT NULL,
    screen_count   INTEGER     NOT NULL DEFAULT 0 CHECK (screen_count >= 0),
    growth_notes   TEXT        NOT NULL DEFAULT '',
    metadata       JSONB       NOT NULL DEFAULT '{}'::jsonb,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ag_mobbin_flows_app_id
    ON app_growth.mobbin_flows (app_id);

-- ---------------------------------------------------------------------------
-- 6. Mobbin Screens
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app_growth.mobbin_screens (
    id               UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    app_id           UUID        NOT NULL REFERENCES app_growth.apps(id) ON DELETE CASCADE,
    flow_id          UUID        REFERENCES app_growth.mobbin_flows(id) ON DELETE SET NULL,
    mobbin_screen_id TEXT        NOT NULL UNIQUE,
    platform         TEXT        NOT NULL CHECK (platform IN ('ios', 'web')),
    step_order       INTEGER     NOT NULL DEFAULT 0,
    screen_slug      TEXT        NOT NULL,
    screen_title     TEXT        NOT NULL,
    mobbin_url       TEXT        NOT NULL,
    ui_elements      JSONB       NOT NULL DEFAULT '[]'::jsonb,
    growth_tactics   JSONB       NOT NULL DEFAULT '[]'::jsonb,
    notes            TEXT        NOT NULL DEFAULT '',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ag_mobbin_screens_app_slug
    ON app_growth.mobbin_screens (app_id, screen_slug);

CREATE INDEX IF NOT EXISTS idx_ag_mobbin_screens_flow_id
    ON app_growth.mobbin_screens (flow_id, step_order);

-- ---------------------------------------------------------------------------
-- 7. Screen <-> Event Links
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app_growth.screen_event_links (
    id               UUID             PRIMARY KEY DEFAULT gen_random_uuid(),
    app_id           UUID             NOT NULL REFERENCES app_growth.apps(id) ON DELETE CASCADE,
    mobbin_screen_id UUID             NOT NULL REFERENCES app_growth.mobbin_screens(id) ON DELETE CASCADE,
    surface          TEXT             NOT NULL CHECK (surface IN ('web', 'webapp', 'android', 'ios')),
    step_label       TEXT             NOT NULL,
    vendor_key       TEXT             NOT NULL,
    event_name       TEXT             NOT NULL,
    match_method     TEXT             NOT NULL CHECK (match_method IN ('exact_step_label', 'screen_name_match', 'manual')),
    confidence       DOUBLE PRECISION NOT NULL CHECK (confidence >= 0.0 AND confidence <= 1.0),
    growth_takeaway  TEXT             NOT NULL DEFAULT '',
    created_at       TIMESTAMPTZ      NOT NULL DEFAULT now(),
    UNIQUE (mobbin_screen_id, surface, vendor_key, event_name)
);

CREATE INDEX IF NOT EXISTS idx_ag_screen_event_links_app_id
    ON app_growth.screen_event_links (app_id);

CREATE INDEX IF NOT EXISTS idx_ag_screen_event_links_screen_id
    ON app_growth.screen_event_links (mobbin_screen_id);

-- ---------------------------------------------------------------------------
-- 8. Growth Insights (synthesized teardowns & hypotheses)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app_growth.growth_insights (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    app_id      UUID        NOT NULL REFERENCES app_growth.apps(id) ON DELETE CASCADE,
    surface     TEXT        NOT NULL CHECK (surface IN ('web', 'webapp', 'android', 'ios', 'cross_platform')),
    category    TEXT        NOT NULL,
    title       TEXT        NOT NULL,
    evidence    TEXT        NOT NULL,
    fact_status TEXT        NOT NULL DEFAULT 'fact' CHECK (fact_status IN ('fact', 'inferred')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ag_growth_insights_app_id
    ON app_growth.growth_insights (app_id);

-- ---------------------------------------------------------------------------
-- 9. Unified Screen <-> Event Matrix View (security_invoker = true)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW app_growth.v_screen_event_matrix
WITH (security_invoker = true)
AS
SELECT
    a.slug              AS app_slug,
    a.name              AS app_name,
    f.flow_name,
    f.platform          AS mobbin_platform,
    s.step_order,
    s.screen_slug,
    s.screen_title,
    s.mobbin_url,
    s.growth_tactics,
    l.surface,
    l.step_label,
    l.vendor_key,
    l.event_name,
    l.match_method,
    l.confidence,
    l.growth_takeaway
FROM app_growth.mobbin_screens s
JOIN app_growth.apps a ON a.id = s.app_id
LEFT JOIN app_growth.mobbin_flows f ON f.id = s.flow_id
LEFT JOIN app_growth.screen_event_links l ON l.mobbin_screen_id = s.id
ORDER BY a.slug, f.flow_name NULLS LAST, s.step_order, l.surface, l.event_name;

-- ---------------------------------------------------------------------------
-- 10. Security: Private schema, RLS enabled on all tables, service_role only
-- ---------------------------------------------------------------------------
ALTER TABLE app_growth.apps               ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_growth.audit_runs         ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_growth.detected_tools     ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_growth.tracked_events     ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_growth.mobbin_flows       ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_growth.mobbin_screens     ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_growth.screen_event_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_growth.growth_insights    ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON SCHEMA app_growth FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA app_growth TO service_role;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA app_growth TO service_role;
GRANT SELECT ON app_growth.v_screen_event_matrix TO service_role;
