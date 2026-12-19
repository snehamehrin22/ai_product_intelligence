-- Multi-reference style blueprints, B-roll library, SFX library, and generated assets cache.
-- Extends existing ve_styles / ve_edit_jobs tables from 001_video_editor.sql.

-- ---------------------------------------------------------------------------
-- 1. Extend ve_styles with multi-reference + audio/SFX profile + playbook md
-- ---------------------------------------------------------------------------
ALTER TABLE public.ve_styles
    ADD COLUMN IF NOT EXISTS source_dropbox_paths JSONB NOT NULL DEFAULT '[]'::jsonb;

ALTER TABLE public.ve_styles
    ADD COLUMN IF NOT EXISTS audio_sfx_profile JSONB NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE public.ve_styles
    ADD COLUMN IF NOT EXISTS guidelines_markdown TEXT NOT NULL DEFAULT '';

-- ---------------------------------------------------------------------------
-- 2. B-Roll Library (user footage first, Higgsfield clips cached for reuse)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.ve_broll_library (
    id                UUID             PRIMARY KEY DEFAULT gen_random_uuid(),
    dropbox_path      TEXT             NOT NULL UNIQUE,
    media_type        TEXT             NOT NULL CHECK (media_type IN ('video', 'image')),
    source            TEXT             NOT NULL DEFAULT 'user' CHECK (source IN ('user', 'higgsfield')),
    duration_seconds  DOUBLE PRECISION,
    description       TEXT             NOT NULL DEFAULT '',
    tags              TEXT[]           NOT NULL DEFAULT '{}'::text[],
    higgsfield_model  TEXT,
    higgsfield_prompt TEXT,
    created_at        TIMESTAMPTZ      NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ve_broll_library_tags
    ON public.ve_broll_library USING GIN (tags);

ALTER TABLE public.ve_broll_library ENABLE ROW LEVEL SECURITY;
GRANT ALL PRIVILEGES ON TABLE public.ve_broll_library TO service_role;

-- ---------------------------------------------------------------------------
-- 3. SFX Library (real .wav/.mp3 samples + cached AI-generated SFX)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.ve_sfx_library (
    id               UUID             PRIMARY KEY DEFAULT gen_random_uuid(),
    kind             TEXT             NOT NULL,
    name             TEXT             NOT NULL,
    dropbox_path     TEXT             NOT NULL UNIQUE,
    source           TEXT             NOT NULL DEFAULT 'user' CHECK (source IN ('user', 'higgsfield', 'elevenlabs')),
    duration_seconds DOUBLE PRECISION,
    prompt           TEXT             NOT NULL DEFAULT '',
    created_at       TIMESTAMPTZ      NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ve_sfx_library_kind
    ON public.ve_sfx_library (kind);

ALTER TABLE public.ve_sfx_library ENABLE ROW LEVEL SECURITY;
GRANT ALL PRIVILEGES ON TABLE public.ve_sfx_library TO service_role;

-- ---------------------------------------------------------------------------
-- 4. Generated Assets Log (Higgsfield / AI provenance & reuse)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.ve_generated_assets (
    id           UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id       UUID        REFERENCES public.ve_edit_jobs(id) ON DELETE SET NULL,
    provider     TEXT        NOT NULL DEFAULT 'higgsfield',
    model        TEXT        NOT NULL,
    media_type   TEXT        NOT NULL CHECK (media_type IN ('image', 'video', 'audio')),
    prompt       TEXT        NOT NULL,
    request_id   TEXT,
    dropbox_path TEXT,
    status       TEXT        NOT NULL DEFAULT 'completed' CHECK (status IN ('queued', 'processing', 'completed', 'failed')),
    error        TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ve_generated_assets_job_id
    ON public.ve_generated_assets (job_id);

ALTER TABLE public.ve_generated_assets ENABLE ROW LEVEL SECURITY;
GRANT ALL PRIVILEGES ON TABLE public.ve_generated_assets TO service_role;

NOTIFY pgrst, 'reload schema';
