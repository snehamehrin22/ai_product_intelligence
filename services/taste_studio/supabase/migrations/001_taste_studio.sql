-- Taste Studio schema: media assets, pause-annotated moments, exports, taste profiles,
-- private Storage bucket, dual pgvector HNSW indexes, and hybrid search RPC.

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

-- ---------------------------------------------------------------------------
-- 1. Private Storage Bucket for Keyframes, 3-Frame Strips & Thumbnails
-- ---------------------------------------------------------------------------
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
    'taste-studio-media',
    'taste-studio-media',
    false,
    15728640,
    ARRAY['image/webp', 'image/jpeg', 'image/png']
)
ON CONFLICT (id) DO NOTHING;

-- ---------------------------------------------------------------------------
-- 2. Assets (videos & images from ig_reels, Dropbox, or direct uploads)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.ts_assets (
    id                      UUID                  PRIMARY KEY DEFAULT gen_random_uuid(),
    source_type             TEXT                  NOT NULL CHECK (source_type IN ('ig_reel', 'dropbox_file', 'upload')),
    ig_shortcode            TEXT                  UNIQUE REFERENCES public.ig_reels(shortcode) ON DELETE SET NULL,
    media_type              TEXT                  NOT NULL CHECK (media_type IN ('video', 'image')),
    title                   TEXT                  NOT NULL,
    creator_handle          TEXT,
    dropbox_path            TEXT                  NOT NULL UNIQUE,
    content_hash            TEXT,
    thumbnail_storage_path  TEXT,
    duration_seconds        DOUBLE PRECISION,
    width                   INTEGER,
    height                  INTEGER,
    transcript_segments     JSONB                 NOT NULL DEFAULT '[]'::jsonb,
    scene_cuts              JSONB                 NOT NULL DEFAULT '[]'::jsonb,
    overall_note            TEXT                  NOT NULL DEFAULT '',
    review_status           TEXT                  NOT NULL DEFAULT 'unreviewed' CHECK (
                                review_status IN ('unreviewed', 'saved', 'indexing', 'indexed', 'failed')
                            ),
    review_error            TEXT,
    visual_embedding        extensions.vector(1024),
    taste_embedding         extensions.vector(1536),
    created_at              TIMESTAMPTZ           NOT NULL DEFAULT now(),
    updated_at              TIMESTAMPTZ           NOT NULL DEFAULT now(),
    reviewed_at             TIMESTAMPTZ
);

-- ---------------------------------------------------------------------------
-- 3. Moments (timestamped pause annotations & image pins)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.ts_moments (
    id                      UUID                  PRIMARY KEY DEFAULT gen_random_uuid(),
    asset_id                UUID                  NOT NULL REFERENCES public.ts_assets(id) ON DELETE CASCADE,
    start_seconds           DOUBLE PRECISION      NOT NULL CHECK (start_seconds >= 0),
    end_seconds             DOUBLE PRECISION      NOT NULL CHECK (end_seconds >= start_seconds),
    pause_seconds           DOUBLE PRECISION      NOT NULL CHECK (pause_seconds >= 0),
    pin_x                   DOUBLE PRECISION      CHECK (pin_x IS NULL OR (pin_x >= 0 AND pin_x <= 1)),
    pin_y                   DOUBLE PRECISION      CHECK (pin_y IS NULL OR (pin_y >= 0 AND pin_y <= 1)),
    note_text               TEXT                  NOT NULL DEFAULT '',
    voice_transcript        TEXT,
    aspects                 TEXT[]                NOT NULL DEFAULT '{}'::text[],
    transcript_excerpt      TEXT                  NOT NULL DEFAULT '',
    ai_visual_breakdown     JSONB                 NOT NULL DEFAULT '{}'::jsonb,
    keyframe_storage_path   TEXT,
    strip_storage_path      TEXT,
    exported_dropbox_path   TEXT,
    indexing_status         TEXT                  NOT NULL DEFAULT 'pending' CHECK (
                                indexing_status IN ('pending', 'indexing', 'indexed', 'failed')
                            ),
    indexing_error          TEXT,
    visual_embedding        extensions.vector(1024),
    taste_embedding         extensions.vector(1536),
    created_at              TIMESTAMPTZ           NOT NULL DEFAULT now(),
    updated_at              TIMESTAMPTZ           NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- 4. Exported Reference Clips
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.ts_exports (
    id                      UUID                  PRIMARY KEY DEFAULT gen_random_uuid(),
    moment_id               UUID                  REFERENCES public.ts_moments(id) ON DELETE SET NULL,
    asset_id                UUID                  NOT NULL REFERENCES public.ts_assets(id) ON DELETE CASCADE,
    export_format           TEXT                  NOT NULL CHECK (export_format IN ('mp4', 'mp3', 'jpg')),
    primary_aspect          TEXT                  NOT NULL DEFAULT 'general',
    dropbox_path            TEXT                  NOT NULL,
    sidecar_dropbox_path    TEXT,
    file_size_bytes         BIGINT,
    created_at              TIMESTAMPTZ           NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- 5. Synthesized Taste Profiles
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.ts_taste_profiles (
    id                      UUID                  PRIMARY KEY DEFAULT gen_random_uuid(),
    scope                   TEXT                  NOT NULL DEFAULT 'all',
    summary_md              TEXT                  NOT NULL,
    rules                   JSONB                 NOT NULL DEFAULT '[]'::jsonb,
    moment_count            INTEGER               NOT NULL DEFAULT 0,
    model_used              TEXT,
    created_at              TIMESTAMPTZ           NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- 6. Indexes (B-tree, GIN, HNSW cosine)
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_ts_assets_source_type
    ON public.ts_assets (source_type);
CREATE INDEX IF NOT EXISTS idx_ts_assets_review_status
    ON public.ts_assets (review_status);
CREATE INDEX IF NOT EXISTS idx_ts_assets_creator_handle
    ON public.ts_assets (creator_handle);
CREATE INDEX IF NOT EXISTS idx_ts_assets_updated_at
    ON public.ts_assets (updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_ts_moments_asset_start
    ON public.ts_moments (asset_id, start_seconds);
CREATE INDEX IF NOT EXISTS idx_ts_moments_indexing_status
    ON public.ts_moments (indexing_status);
CREATE INDEX IF NOT EXISTS idx_ts_moments_aspects
    ON public.ts_moments USING GIN (aspects);

CREATE INDEX IF NOT EXISTS idx_ts_exports_asset_id
    ON public.ts_exports (asset_id);
CREATE INDEX IF NOT EXISTS idx_ts_exports_moment_id
    ON public.ts_exports (moment_id);
CREATE INDEX IF NOT EXISTS idx_ts_exports_created_at
    ON public.ts_exports (created_at DESC);

CREATE INDEX IF NOT EXISTS idx_ts_taste_profiles_scope_created
    ON public.ts_taste_profiles (scope, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_ts_assets_visual_embedding_hnsw
    ON public.ts_assets USING hnsw (visual_embedding extensions.vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_ts_assets_taste_embedding_hnsw
    ON public.ts_assets USING hnsw (taste_embedding extensions.vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_ts_moments_visual_embedding_hnsw
    ON public.ts_moments USING hnsw (visual_embedding extensions.vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_ts_moments_taste_embedding_hnsw
    ON public.ts_moments USING hnsw (taste_embedding extensions.vector_cosine_ops);

-- ---------------------------------------------------------------------------
-- 7. Row-Level Security & service_role Grants
-- ---------------------------------------------------------------------------
ALTER TABLE public.ts_assets ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ts_moments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ts_exports ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ts_taste_profiles ENABLE ROW LEVEL SECURITY;

GRANT ALL PRIVILEGES ON TABLE
    public.ts_assets,
    public.ts_moments,
    public.ts_exports,
    public.ts_taste_profiles
TO service_role;

-- ---------------------------------------------------------------------------
-- 8. Hybrid Search RPC: match_taste_moments
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.match_taste_moments(
    query_taste_embedding extensions.vector(1536) DEFAULT NULL,
    query_visual_embedding extensions.vector(1024) DEFAULT NULL,
    p_aspects TEXT[] DEFAULT NULL,
    p_media_type TEXT DEFAULT NULL,
    p_asset_id UUID DEFAULT NULL,
    taste_weight DOUBLE PRECISION DEFAULT 0.6,
    visual_weight DOUBLE PRECISION DEFAULT 0.4,
    match_count INTEGER DEFAULT 20
)
RETURNS TABLE (
    id UUID,
    asset_id UUID,
    asset_title TEXT,
    asset_media_type TEXT,
    creator_handle TEXT,
    ig_shortcode TEXT,
    dropbox_path TEXT,
    start_seconds DOUBLE PRECISION,
    end_seconds DOUBLE PRECISION,
    pause_seconds DOUBLE PRECISION,
    pin_x DOUBLE PRECISION,
    pin_y DOUBLE PRECISION,
    note_text TEXT,
    voice_transcript TEXT,
    aspects TEXT[],
    transcript_excerpt TEXT,
    ai_visual_breakdown JSONB,
    keyframe_storage_path TEXT,
    exported_dropbox_path TEXT,
    indexing_status TEXT,
    created_at TIMESTAMPTZ,
    taste_similarity DOUBLE PRECISION,
    visual_similarity DOUBLE PRECISION,
    similarity DOUBLE PRECISION
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public, extensions
AS $$
    WITH scored AS (
        SELECT
            m.id,
            m.asset_id,
            a.title AS asset_title,
            a.media_type AS asset_media_type,
            a.creator_handle,
            a.ig_shortcode,
            a.dropbox_path,
            m.start_seconds,
            m.end_seconds,
            m.pause_seconds,
            m.pin_x,
            m.pin_y,
            m.note_text,
            m.voice_transcript,
            m.aspects,
            m.transcript_excerpt,
            m.ai_visual_breakdown,
            m.keyframe_storage_path,
            m.exported_dropbox_path,
            m.indexing_status,
            m.created_at,
            CASE
                WHEN query_taste_embedding IS NOT NULL AND m.taste_embedding IS NOT NULL
                    THEN (1.0 - (m.taste_embedding <=> query_taste_embedding))::double precision
                ELSE NULL
            END AS taste_similarity,
            CASE
                WHEN query_visual_embedding IS NOT NULL AND m.visual_embedding IS NOT NULL
                    THEN (1.0 - (m.visual_embedding <=> query_visual_embedding))::double precision
                ELSE NULL
            END AS visual_similarity
        FROM public.ts_moments m
        JOIN public.ts_assets a ON a.id = m.asset_id
        WHERE (p_aspects IS NULL OR array_length(p_aspects, 1) IS NULL OR m.aspects && p_aspects)
          AND (p_media_type IS NULL OR a.media_type = p_media_type)
          AND (p_asset_id IS NULL OR m.asset_id = p_asset_id)
          AND (
              (query_taste_embedding IS NULL AND query_visual_embedding IS NULL)
              OR (query_taste_embedding IS NOT NULL AND m.taste_embedding IS NOT NULL)
              OR (query_visual_embedding IS NOT NULL AND m.visual_embedding IS NOT NULL)
          )
    )
    SELECT
        s.id,
        s.asset_id,
        s.asset_title,
        s.asset_media_type,
        s.creator_handle,
        s.ig_shortcode,
        s.dropbox_path,
        s.start_seconds,
        s.end_seconds,
        s.pause_seconds,
        s.pin_x,
        s.pin_y,
        s.note_text,
        s.voice_transcript,
        s.aspects,
        s.transcript_excerpt,
        s.ai_visual_breakdown,
        s.keyframe_storage_path,
        s.exported_dropbox_path,
        s.indexing_status,
        s.created_at,
        s.taste_similarity,
        s.visual_similarity,
        CASE
            WHEN s.taste_similarity IS NOT NULL AND s.visual_similarity IS NOT NULL
                THEN (
                    (taste_weight * s.taste_similarity + visual_weight * s.visual_similarity)
                    / NULLIF(taste_weight + visual_weight, 0)
                )::double precision
            WHEN s.taste_similarity IS NOT NULL
                THEN s.taste_similarity
            WHEN s.visual_similarity IS NOT NULL
                THEN s.visual_similarity
            ELSE 1.0::double precision
        END AS similarity
    FROM scored s
    ORDER BY
        CASE
            WHEN query_taste_embedding IS NULL AND query_visual_embedding IS NULL THEN 0
            ELSE 1
        END DESC,
        similarity DESC NULLS LAST,
        s.created_at DESC
    LIMIT match_count;
$$;

REVOKE ALL ON FUNCTION public.match_taste_moments(
    extensions.vector(1536),
    extensions.vector(1024),
    TEXT[],
    TEXT,
    UUID,
    DOUBLE PRECISION,
    DOUBLE PRECISION,
    INTEGER
) FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION public.match_taste_moments(
    extensions.vector(1536),
    extensions.vector(1024),
    TEXT[],
    TEXT,
    UUID,
    DOUBLE PRECISION,
    DOUBLE PRECISION,
    INTEGER
) TO service_role;

NOTIFY pgrst, 'reload schema';
