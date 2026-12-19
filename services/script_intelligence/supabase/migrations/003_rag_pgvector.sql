-- Hybrid RAG layer: pgvector embeddings, tone_mode/goal metadata, pattern<->reel links,
-- empirical co-occurrence, and SECURITY INVOKER Hybrid RAG RPC functions.

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

-- ---------------------------------------------------------------------------
-- 1. Enrich si_reel_dissections
-- ---------------------------------------------------------------------------
ALTER TABLE public.si_reel_dissections
    ADD COLUMN IF NOT EXISTS tone_mode TEXT CHECK (
        tone_mode IS NULL OR tone_mode IN (
            'personal_reflective',
            'conversational_storyteller',
            'calm_authoritative',
            'over_the_shoulder_demo',
            'playful_trojan_horse'
        )
    ),
    ADD COLUMN IF NOT EXISTS goal TEXT CHECK (
        goal IS NULL OR goal IN ('reach', 'outreach_audit', 'authority', 'connection')
    ),
    ADD COLUMN IF NOT EXISTS hook_pattern_id UUID REFERENCES public.si_patterns(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS body_pattern_id UUID REFERENCES public.si_patterns(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS cta_pattern_id UUID REFERENCES public.si_patterns(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS embedding extensions.vector(1536);

CREATE INDEX IF NOT EXISTS idx_si_reel_dissections_tone_mode
    ON public.si_reel_dissections (tone_mode);
CREATE INDEX IF NOT EXISTS idx_si_reel_dissections_hook_pattern_id
    ON public.si_reel_dissections (hook_pattern_id);
CREATE INDEX IF NOT EXISTS idx_si_reel_dissections_body_pattern_id
    ON public.si_reel_dissections (body_pattern_id);
CREATE INDEX IF NOT EXISTS idx_si_reel_dissections_cta_pattern_id
    ON public.si_reel_dissections (cta_pattern_id);
CREATE INDEX IF NOT EXISTS idx_si_reel_dissections_embedding_hnsw
    ON public.si_reel_dissections USING hnsw (embedding extensions.vector_cosine_ops);

-- ---------------------------------------------------------------------------
-- 2. Enrich si_patterns
-- ---------------------------------------------------------------------------
ALTER TABLE public.si_patterns
    ADD COLUMN IF NOT EXISTS tone_modes JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS delivery_styles JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS goals JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS best_paired_with JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS embedding extensions.vector(1536);

CREATE INDEX IF NOT EXISTS idx_si_patterns_embedding_hnsw
    ON public.si_patterns USING hnsw (embedding extensions.vector_cosine_ops);

-- ---------------------------------------------------------------------------
-- 3. Enrich Voice OS tables
-- ---------------------------------------------------------------------------
ALTER TABLE public.si_voice_profiles
    ADD COLUMN IF NOT EXISTS tone_modes JSONB NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE public.si_voice_samples
    ADD COLUMN IF NOT EXISTS tone_mode TEXT CHECK (
        tone_mode IS NULL OR tone_mode IN (
            'personal_reflective',
            'conversational_storyteller',
            'calm_authoritative',
            'over_the_shoulder_demo',
            'playful_trojan_horse'
        )
    ),
    ADD COLUMN IF NOT EXISTS embedding extensions.vector(1536);

CREATE INDEX IF NOT EXISTS idx_si_voice_samples_embedding_hnsw
    ON public.si_voice_samples USING hnsw (embedding extensions.vector_cosine_ops);

-- ---------------------------------------------------------------------------
-- 4. Hybrid RAG RPC Functions (SECURITY INVOKER, service_role only)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.match_script_patterns(
    query_embedding extensions.vector(1536),
    p_run_id UUID,
    p_dimension TEXT DEFAULT NULL,
    p_pillar TEXT DEFAULT NULL,
    p_tone_mode TEXT DEFAULT NULL,
    match_count INTEGER DEFAULT 5
)
RETURNS TABLE (
    id UUID,
    run_id UUID,
    dimension TEXT,
    name TEXT,
    slug TEXT,
    description TEXT,
    template TEXT,
    beat_blueprint JSONB,
    when_to_use TEXT,
    pillars JSONB,
    tone_modes JSONB,
    delivery_styles JSONB,
    goals JSONB,
    best_paired_with JSONB,
    reel_count INTEGER,
    creator_count INTEGER,
    median_outlier_ratio DOUBLE PRECISION,
    avg_duration_seconds DOUBLE PRECISION,
    avg_wpm DOUBLE PRECISION,
    example_shortcodes JSONB,
    similarity DOUBLE PRECISION,
    hybrid_score DOUBLE PRECISION
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public, extensions
AS $$
    SELECT
        p.id,
        p.run_id,
        p.dimension,
        p.name,
        p.slug,
        p.description,
        p.template,
        p.beat_blueprint,
        p.when_to_use,
        p.pillars,
        p.tone_modes,
        p.delivery_styles,
        p.goals,
        p.best_paired_with,
        p.reel_count,
        p.creator_count,
        p.median_outlier_ratio,
        p.avg_duration_seconds,
        p.avg_wpm,
        p.example_shortcodes,
        (1.0 - (p.embedding <=> query_embedding))::double precision AS similarity,
        (
            0.75 * (1.0 - (p.embedding <=> query_embedding))
            + 0.25 * LEAST(LN(GREATEST(COALESCE(p.median_outlier_ratio, 1.0), 1.0) + 1.0) / 3.0, 1.0)
        )::double precision AS hybrid_score
    FROM public.si_patterns p
    WHERE p.run_id = p_run_id
      AND p.embedding IS NOT NULL
      AND (p_dimension IS NULL OR p.dimension = p_dimension)
      AND (p_pillar IS NULL OR p.pillars ? p_pillar)
      AND (p_tone_mode IS NULL OR p.tone_modes ? p_tone_mode)
    ORDER BY hybrid_score DESC
    LIMIT match_count;
$$;

CREATE OR REPLACE FUNCTION public.match_reference_reels(
    query_embedding extensions.vector(1536),
    p_pillar TEXT DEFAULT NULL,
    p_tone_mode TEXT DEFAULT NULL,
    p_delivery_style TEXT DEFAULT NULL,
    p_min_outlier DOUBLE PRECISION DEFAULT 1.5,
    match_count INTEGER DEFAULT 5
)
RETURNS TABLE (
    shortcode TEXT,
    creator_handle TEXT,
    url TEXT,
    outlier_ratio DOUBLE PRECISION,
    views BIGINT,
    duration_seconds DOUBLE PRECISION,
    wpm DOUBLE PRECISION,
    primary_pillar TEXT,
    tone_mode TEXT,
    delivery_style TEXT,
    goal TEXT,
    hook_text TEXT,
    hook_move TEXT,
    narrative_shape TEXT,
    cta_text TEXT,
    cta_move TEXT,
    tone_notes TEXT,
    script TEXT,
    dropbox_path TEXT,
    similarity DOUBLE PRECISION,
    hybrid_score DOUBLE PRECISION
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public, extensions
AS $$
    SELECT
        d.shortcode,
        d.creator_handle,
        r.url,
        r.outlier_ratio,
        r.views,
        d.duration_seconds,
        d.wpm,
        d.primary_pillar,
        d.tone_mode,
        d.delivery_style,
        d.goal,
        d.hook_text,
        d.hook_move,
        d.narrative_shape,
        d.cta_text,
        d.cta_move,
        d.tone_notes,
        r.script,
        r.dropbox_path,
        (1.0 - (d.embedding <=> query_embedding))::double precision AS similarity,
        (
            0.70 * (1.0 - (d.embedding <=> query_embedding))
            + 0.30 * LEAST(LN(GREATEST(COALESCE(r.outlier_ratio, 1.0), 1.0) + 1.0) / 4.0, 1.0)
        )::double precision AS hybrid_score
    FROM public.si_reel_dissections d
    JOIN public.ig_reels r ON r.shortcode = d.shortcode
    WHERE d.embedding IS NOT NULL
      AND (p_pillar IS NULL OR d.primary_pillar = p_pillar OR d.secondary_pillar = p_pillar)
      AND (p_tone_mode IS NULL OR d.tone_mode = p_tone_mode)
      AND (p_delivery_style IS NULL OR d.delivery_style = p_delivery_style)
      AND (p_min_outlier IS NULL OR COALESCE(r.outlier_ratio, 0) >= p_min_outlier)
    ORDER BY hybrid_score DESC
    LIMIT match_count;
$$;

CREATE OR REPLACE FUNCTION public.match_voice_samples(
    query_embedding extensions.vector(1536),
    p_profile_slug TEXT DEFAULT 'sneha',
    p_pillar TEXT DEFAULT NULL,
    p_tone_mode TEXT DEFAULT NULL,
    match_count INTEGER DEFAULT 3
)
RETURNS TABLE (
    sample_key TEXT,
    title TEXT,
    pillar TEXT,
    tone_mode TEXT,
    delivery_style TEXT,
    voice_notes TEXT,
    approved_script TEXT,
    similarity DOUBLE PRECISION,
    hybrid_score DOUBLE PRECISION
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public, extensions
AS $$
    SELECT
        s.sample_key,
        s.title,
        s.pillar,
        s.tone_mode,
        s.delivery_style,
        s.voice_notes,
        s.approved_script,
        (1.0 - (s.embedding <=> query_embedding))::double precision AS similarity,
        (
            (1.0 - (s.embedding <=> query_embedding))
            + CASE WHEN p_pillar IS NOT NULL AND s.pillar = p_pillar THEN 0.10 ELSE 0.0 END
            + CASE WHEN p_tone_mode IS NOT NULL AND s.tone_mode = p_tone_mode THEN 0.10 ELSE 0.0 END
        )::double precision AS hybrid_score
    FROM public.si_voice_samples s
    WHERE s.profile_slug = p_profile_slug
      AND s.embedding IS NOT NULL
    ORDER BY hybrid_score DESC
    LIMIT match_count;
$$;

REVOKE ALL ON FUNCTION public.match_script_patterns(extensions.vector(1536), UUID, TEXT, TEXT, TEXT, INTEGER) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.match_reference_reels(extensions.vector(1536), TEXT, TEXT, TEXT, DOUBLE PRECISION, INTEGER) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.match_voice_samples(extensions.vector(1536), TEXT, TEXT, TEXT, INTEGER) FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION public.match_script_patterns(extensions.vector(1536), UUID, TEXT, TEXT, TEXT, INTEGER) TO service_role;
GRANT EXECUTE ON FUNCTION public.match_reference_reels(extensions.vector(1536), TEXT, TEXT, TEXT, DOUBLE PRECISION, INTEGER) TO service_role;
GRANT EXECUTE ON FUNCTION public.match_voice_samples(extensions.vector(1536), TEXT, TEXT, TEXT, INTEGER) TO service_role;
