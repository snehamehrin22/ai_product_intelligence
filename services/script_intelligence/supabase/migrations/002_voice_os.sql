-- Voice OS schema: personal voice profile, per-pillar dials, and raw->approved samples
-- Prefixed with si_ and locked down with RLS + explicit service_role grants only.

-- ---------------------------------------------------------------------------
-- 1. Voice Profiles
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.si_voice_profiles (
    slug                TEXT        PRIMARY KEY,
    display_name        TEXT        NOT NULL,
    identity_summary    TEXT        NOT NULL,
    core_values         JSONB       NOT NULL DEFAULT '[]'::jsonb,
    speaking_style      JSONB       NOT NULL DEFAULT '{}'::jsonb,
    signature_phrases   JSONB       NOT NULL DEFAULT '[]'::jsonb,
    banned_phrases      JSONB       NOT NULL DEFAULT '[]'::jsonb,
    jargon_translations JSONB       NOT NULL DEFAULT '{}'::jsonb,
    structural_rules    JSONB       NOT NULL DEFAULT '[]'::jsonb,
    pillar_registers    JSONB       NOT NULL DEFAULT '{}'::jsonb,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- 2. Voice Samples (Raw Yap/Draft -> Approved Voice-Aligned Script)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.si_voice_samples (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    profile_slug    TEXT        NOT NULL REFERENCES public.si_voice_profiles(slug) ON DELETE CASCADE,
    sample_key      TEXT        NOT NULL UNIQUE,
    title           TEXT        NOT NULL,
    pillar          TEXT        NOT NULL CHECK (
        pillar IN ('business_audit', 'app_audit', 'growth_in_the_wild', 'data', 'ai', 'personal', 'other')
    ),
    delivery_style  TEXT        NOT NULL CHECK (
        delivery_style IN ('talking_head', 'voiceover_reflection', 'voiceover_breakdown', 'in_person_walkthrough', 'interview_or_clip', 'unclear')
    ),
    raw_input       TEXT        NOT NULL,
    approved_script TEXT        NOT NULL,
    voice_notes     TEXT        NOT NULL DEFAULT '',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_si_voice_samples_profile_pillar
    ON public.si_voice_samples (profile_slug, pillar);

-- ---------------------------------------------------------------------------
-- 3. Security: Enable RLS + explicit service_role grants only
-- ---------------------------------------------------------------------------
ALTER TABLE public.si_voice_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.si_voice_samples  ENABLE ROW LEVEL SECURITY;

GRANT USAGE ON SCHEMA public TO service_role;
GRANT ALL PRIVILEGES ON TABLE
    public.si_voice_profiles,
    public.si_voice_samples
TO service_role;
