-- Cloud Video Editor schema
-- Prefixed with ve_ to avoid collisions in an existing Supabase project.

-- ---------------------------------------------------------------------------
-- 1. Reference Styles
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ve_styles (
    id                         UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name                       TEXT        NOT NULL UNIQUE,
    reference_dropbox_path     TEXT        NOT NULL,
    reference_reel_shortcode   TEXT,
    content_hash               TEXT        NOT NULL,
    style_spec                 JSONB       NOT NULL,
    contact_sheet_dropbox_path TEXT,
    created_at                 TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at                 TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ve_styles_content_hash
    ON ve_styles (content_hash);

CREATE INDEX IF NOT EXISTS idx_ve_styles_created_at
    ON ve_styles (created_at DESC);

-- ---------------------------------------------------------------------------
-- 2. Async Video Edit & Revision Jobs
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ve_edit_jobs (
    id                         UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    style_id                   UUID        REFERENCES ve_styles(id) ON DELETE SET NULL,
    parent_job_id              UUID        REFERENCES ve_edit_jobs(id) ON DELETE SET NULL,
    raw_dropbox_paths          JSONB       NOT NULL DEFAULT '[]'::jsonb,
    broll_dropbox_paths        JSONB       NOT NULL DEFAULT '[]'::jsonb,
    instructions               TEXT        NOT NULL DEFAULT '',
    render_backend             TEXT        NOT NULL DEFAULT 'remotion' CHECK (render_backend IN ('remotion', 'ffmpeg')),
    export_capcut_draft        BOOLEAN     NOT NULL DEFAULT false,
    status                     TEXT        NOT NULL DEFAULT 'queued' CHECK (
        status IN ('queued', 'analyzing', 'planning', 'generating_assets', 'rendering', 'qa', 'completed', 'failed')
    ),
    stage_message              TEXT        NOT NULL DEFAULT '',
    raw_transcript             JSONB,
    edit_plan                  JSONB,
    qa_report                  JSONB,
    output_dropbox_path        TEXT,
    contact_sheet_dropbox_path TEXT,
    capcut_draft_dropbox_path  TEXT,
    error                      TEXT,
    created_at                 TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at                 TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at               TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_ve_edit_jobs_status_created_at
    ON ve_edit_jobs (status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_ve_edit_jobs_style_id
    ON ve_edit_jobs (style_id);

CREATE INDEX IF NOT EXISTS idx_ve_edit_jobs_parent_job_id
    ON ve_edit_jobs (parent_job_id);

-- ---------------------------------------------------------------------------
-- 3. Security & Permissions for Supabase service_role
-- ---------------------------------------------------------------------------
ALTER TABLE ve_styles ENABLE ROW LEVEL SECURITY;
ALTER TABLE ve_edit_jobs ENABLE ROW LEVEL SECURITY;

GRANT USAGE ON SCHEMA public TO service_role;
GRANT ALL PRIVILEGES ON TABLE public.ve_styles, public.ve_edit_jobs TO service_role;
