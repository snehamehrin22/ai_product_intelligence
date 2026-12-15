-- Instagram Reels ingestion schema
-- Prefixed with ig_ to avoid collisions in an existing Supabase project.

-- ---------------------------------------------------------------------------
-- 1. Creators
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ig_creators (
    handle          TEXT             PRIMARY KEY,
    followers       BIGINT,
    median_views    DOUBLE PRECISION,
    last_scraped_at TIMESTAMPTZ,
    created_at      TIMESTAMPTZ      NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- 2. Reels & Whisper Scripts
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ig_reels (
    shortcode           TEXT             PRIMARY KEY,
    creator_handle      TEXT             NOT NULL REFERENCES ig_creators(handle) ON DELETE CASCADE,
    url                 TEXT             NOT NULL,
    posted_at           TIMESTAMPTZ,
    views               BIGINT           NOT NULL CHECK (views >= 0),
    likes               BIGINT,
    comments            BIGINT,
    duration_seconds    DOUBLE PRECISION,
    outlier_ratio       DOUBLE PRECISION,
    caption             TEXT             NOT NULL DEFAULT '',
    script              TEXT,
    transcript_segments JSONB            NOT NULL DEFAULT '[]'::jsonb,
    transcript_language TEXT,
    dropbox_path        TEXT,
    status              TEXT             NOT NULL CHECK (status IN ('ingested', 'failed')),
    error_message       TEXT,
    ingested_at         TIMESTAMPTZ      NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ig_reels_creator_handle
    ON ig_reels (creator_handle);

CREATE INDEX IF NOT EXISTS idx_ig_reels_outlier_ratio
    ON ig_reels (outlier_ratio DESC NULLS LAST);

CREATE INDEX IF NOT EXISTS idx_ig_reels_fts
    ON ig_reels USING GIN (
        to_tsvector('english', coalesce(script, '') || ' ' || coalesce(caption, ''))
    );

-- ---------------------------------------------------------------------------
-- 3. Async Ingestion Jobs
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ig_ingest_jobs (
    id           UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    job_type     TEXT        NOT NULL CHECK (job_type IN ('reel', 'creator')),
    target       TEXT        NOT NULL,
    status       TEXT        NOT NULL CHECK (status IN ('queued', 'running', 'completed', 'failed')),
    result       JSONB,
    error        TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_ig_ingest_jobs_created_at
    ON ig_ingest_jobs (created_at DESC);

-- ---------------------------------------------------------------------------
-- 4. Permissions for Supabase service_role
-- ---------------------------------------------------------------------------
GRANT USAGE ON SCHEMA public TO service_role;
GRANT ALL PRIVILEGES ON TABLE public.ig_creators, public.ig_reels, public.ig_ingest_jobs TO service_role;
