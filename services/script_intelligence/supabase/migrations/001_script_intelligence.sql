-- Script Intelligence schema (bottom-up pattern discovery & creator profiling)
-- Prefixed with si_ to avoid collisions in the existing Supabase project.
-- All tables enable RLS with explicit service_role access only (no anon/authenticated grants).

-- ---------------------------------------------------------------------------
-- 1. Open-Ended Per-Reel Dissections
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.si_reel_dissections (
    shortcode             TEXT             PRIMARY KEY REFERENCES public.ig_reels(shortcode) ON DELETE CASCADE,
    creator_handle        TEXT             NOT NULL,
    analysis_version      TEXT             NOT NULL DEFAULT 'v1',
    model_used            TEXT             NOT NULL,

    -- Deterministic pacing metrics computed from Whisper segments
    word_count            INTEGER          NOT NULL CHECK (word_count >= 0),
    duration_seconds      DOUBLE PRECISION,
    wpm                   DOUBLE PRECISION,
    avg_sentence_words    DOUBLE PRECISION,
    pause_ratio           DOUBLE PRECISION CHECK (pause_ratio IS NULL OR (pause_ratio >= 0.0 AND pause_ratio <= 1.0)),
    hook_seconds          DOUBLE PRECISION,
    hook_word_count       INTEGER          CHECK (hook_word_count IS NULL OR hook_word_count >= 0),
    first_turn_seconds    DOUBLE PRECISION,

    -- Open-ended Hook observation
    hook_text             TEXT             NOT NULL,
    hook_move             TEXT             NOT NULL,
    hook_formula          TEXT             NOT NULL,
    hook_open_loop        TEXT             NOT NULL DEFAULT '',

    -- Open-ended Body / Storytelling observation
    narrative_shape       TEXT             NOT NULL,
    beats                 JSONB            NOT NULL DEFAULT '[]'::jsonb,
    transition_mechanics  JSONB            NOT NULL DEFAULT '[]'::jsonb,
    storytelling_devices  JSONB            NOT NULL DEFAULT '[]'::jsonb,
    thesis                TEXT             NOT NULL,
    hidden_takeaway       TEXT             NOT NULL DEFAULT '',

    -- Open-ended CTA / Ending observation
    cta_text              TEXT             NOT NULL DEFAULT '',
    cta_move              TEXT             NOT NULL,
    cta_formula           TEXT             NOT NULL DEFAULT '',
    has_explicit_cta      BOOLEAN          NOT NULL DEFAULT false,

    -- Strategic pillar & delivery classification
    primary_pillar        TEXT             NOT NULL CHECK (
        primary_pillar IN ('business_audit', 'app_audit', 'growth_in_the_wild', 'data', 'ai', 'personal', 'other')
    ),
    secondary_pillar      TEXT             CHECK (
        secondary_pillar IS NULL OR secondary_pillar IN ('business_audit', 'app_audit', 'growth_in_the_wild', 'data', 'ai', 'personal', 'other')
    ),
    delivery_style        TEXT             NOT NULL CHECK (
        delivery_style IN ('talking_head', 'voiceover_reflection', 'voiceover_breakdown', 'in_person_walkthrough', 'interview_or_clip', 'unclear')
    ),
    tone_notes            TEXT             NOT NULL DEFAULT '',

    raw_llm_output        JSONB,
    analyzed_at           TIMESTAMPTZ      NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_si_reel_dissections_creator_handle
    ON public.si_reel_dissections (creator_handle);

CREATE INDEX IF NOT EXISTS idx_si_reel_dissections_primary_pillar
    ON public.si_reel_dissections (primary_pillar);

CREATE INDEX IF NOT EXISTS idx_si_reel_dissections_analysis_version
    ON public.si_reel_dissections (analysis_version);

-- ---------------------------------------------------------------------------
-- 2. Pattern Discovery Runs
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.si_pattern_runs (
    id                 UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    scope              TEXT        NOT NULL,
    reel_count         INTEGER     NOT NULL CHECK (reel_count >= 0),
    creator_count      INTEGER     NOT NULL CHECK (creator_count >= 0),
    cheap_model        TEXT        NOT NULL,
    embedding_model    TEXT        NOT NULL,
    frontier_model     TEXT        NOT NULL,
    insights_markdown  TEXT        NOT NULL DEFAULT '',
    summary_stats      JSONB       NOT NULL DEFAULT '{}'::jsonb,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_si_pattern_runs_created_at
    ON public.si_pattern_runs (created_at DESC);

-- ---------------------------------------------------------------------------
-- 3. Discovered Modular Patterns (Hooks, Body Frameworks, CTAs)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.si_patterns (
    id                   UUID             PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id               UUID             NOT NULL REFERENCES public.si_pattern_runs(id) ON DELETE CASCADE,
    dimension            TEXT             NOT NULL CHECK (dimension IN ('hook', 'body_framework', 'cta')),
    name                 TEXT             NOT NULL,
    slug                 TEXT             NOT NULL,
    description          TEXT             NOT NULL,
    template             TEXT             NOT NULL,
    beat_blueprint       JSONB            NOT NULL DEFAULT '[]'::jsonb,
    when_to_use          TEXT             NOT NULL DEFAULT '',
    pillars              JSONB            NOT NULL DEFAULT '[]'::jsonb,
    reel_count           INTEGER          NOT NULL CHECK (reel_count >= 0),
    creator_count        INTEGER          NOT NULL CHECK (creator_count >= 0),
    is_creator_signature BOOLEAN          NOT NULL DEFAULT false,
    median_outlier_ratio DOUBLE PRECISION,
    p75_outlier_ratio    DOUBLE PRECISION,
    avg_duration_seconds DOUBLE PRECISION,
    avg_wpm              DOUBLE PRECISION,
    example_shortcodes   JSONB            NOT NULL DEFAULT '[]'::jsonb,
    member_shortcodes    JSONB            NOT NULL DEFAULT '[]'::jsonb,
    user_status          TEXT             NOT NULL DEFAULT 'discovered' CHECK (
        user_status IN ('discovered', 'approved', 'favorite', 'archived')
    ),
    user_notes           TEXT             NOT NULL DEFAULT '',
    created_at           TIMESTAMPTZ      NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_si_patterns_run_dimension
    ON public.si_patterns (run_id, dimension);

-- ---------------------------------------------------------------------------
-- 4. Creator Profiles (Strategic Pillars & Craft Roles)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.si_creator_profiles (
    creator_handle          TEXT             PRIMARY KEY REFERENCES public.ig_creators(handle) ON DELETE CASCADE,
    primary_pillar          TEXT             NOT NULL,
    secondary_pillars       JSONB            NOT NULL DEFAULT '[]'::jsonb,
    reference_role          TEXT             NOT NULL CHECK (
        reference_role IN ('topic_niche', 'storytelling_craft', 'delivery_voice', 'hybrid')
    ),
    dominant_delivery_style TEXT             NOT NULL DEFAULT 'unclear',
    signature_moves         JSONB            NOT NULL DEFAULT '[]'::jsonb,
    avg_wpm                 DOUBLE PRECISION,
    avg_duration_seconds    DOUBLE PRECISION,
    analyzed_reel_count     INTEGER          NOT NULL DEFAULT 0,
    top_outlier_ratio       DOUBLE PRECISION,
    study_note              TEXT             NOT NULL DEFAULT '',
    updated_at              TIMESTAMPTZ      NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- 5. Security: Enable RLS + explicit service_role grants only
-- ---------------------------------------------------------------------------
ALTER TABLE public.si_reel_dissections ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.si_pattern_runs     ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.si_patterns         ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.si_creator_profiles ENABLE ROW LEVEL SECURITY;

GRANT USAGE ON SCHEMA public TO service_role;
GRANT ALL PRIVILEGES ON TABLE
    public.si_reel_dissections,
    public.si_pattern_runs,
    public.si_patterns,
    public.si_creator_profiles
TO service_role;
