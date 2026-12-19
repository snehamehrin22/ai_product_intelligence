-- 3-layer visual/editing/topic reference index for Instagram reels.
-- Layer 1: visual_format, audio_format
-- Layer 2: editing_patterns, caption_style, setting, ffmpeg pacing telemetry, editing_notes
-- Layer 3: primary_pillar, topic_tags, topic_summary (+ joined si_reel_dissections hooks/theses)

CREATE TABLE IF NOT EXISTS public.ig_reel_visual_tags (
    shortcode             TEXT             PRIMARY KEY REFERENCES public.ig_reels(shortcode) ON DELETE CASCADE,
    visual_format         TEXT             NOT NULL CHECK (visual_format IN (
                              'talking_head',
                              'voiceover_broll',
                              'talking_head_with_broll',
                              'green_screen',
                              'screen_recording',
                              'walkthrough_vlog',
                              'text_on_broll',
                              'interview_or_clip'
                          )),
    audio_format          TEXT             NOT NULL CHECK (audio_format IN (
                              'direct_to_camera',
                              'voiceover',
                              'music_text_only',
                              'dialogue',
                              'mixed'
                          )),
    editing_patterns      TEXT[]           NOT NULL DEFAULT '{}'::text[],
    caption_style         TEXT             NOT NULL DEFAULT 'none' CHECK (caption_style IN (
                              'word_by_word_pop',
                              'phrase_captions',
                              'minimal_clean',
                              'editorial_headline_cards',
                              'kinetic_typography',
                              'none'
                          )),
    setting               TEXT             NOT NULL DEFAULT 'other' CHECK (setting IN (
                              'desk_studio',
                              'standing_mic',
                              'walking_outdoor',
                              'car',
                              'cafe_or_venue',
                              'broll_only',
                              'screen_only',
                              'other'
                          )),
    avg_shot_seconds      DOUBLE PRECISION,
    cuts_per_minute       DOUBLE PRECISION,
    shot_count            INTEGER,
    editing_notes         TEXT             NOT NULL DEFAULT '',
    primary_pillar        TEXT             NOT NULL DEFAULT 'other' CHECK (primary_pillar IN (
                              'ai',
                              'business_audit',
                              'app_audit',
                              'growth_in_the_wild',
                              'personal',
                              'data',
                              'other'
                          )),
    topic_tags            TEXT[]           NOT NULL DEFAULT '{}'::text[],
    topic_summary         TEXT             NOT NULL DEFAULT '',
    reference_tier        TEXT             CHECK (reference_tier IN ('gold', 'silver', 'archive')),
    user_notes            TEXT             NOT NULL DEFAULT '',
    classification_source TEXT             NOT NULL DEFAULT 'vision_auto' CHECK (classification_source IN (
                              'vision_auto',
                              'manual'
                          )),
    model_used            TEXT,
    classified_at         TIMESTAMPTZ      NOT NULL DEFAULT now(),
    updated_at            TIMESTAMPTZ      NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ig_reel_visual_tags_visual_format
    ON public.ig_reel_visual_tags (visual_format);

CREATE INDEX IF NOT EXISTS idx_ig_reel_visual_tags_primary_pillar
    ON public.ig_reel_visual_tags (primary_pillar);

CREATE INDEX IF NOT EXISTS idx_ig_reel_visual_tags_reference_tier
    ON public.ig_reel_visual_tags (reference_tier)
    WHERE reference_tier IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_ig_reel_visual_tags_avg_shot_seconds
    ON public.ig_reel_visual_tags (avg_shot_seconds);

CREATE INDEX IF NOT EXISTS idx_ig_reel_visual_tags_editing_patterns
    ON public.ig_reel_visual_tags USING GIN (editing_patterns);

CREATE INDEX IF NOT EXISTS idx_ig_reel_visual_tags_topic_tags
    ON public.ig_reel_visual_tags USING GIN (topic_tags);

ALTER TABLE public.ig_reel_visual_tags ENABLE ROW LEVEL SECURITY;

GRANT ALL PRIVILEGES ON TABLE public.ig_reel_visual_tags TO service_role;

CREATE OR REPLACE VIEW public.ig_reference_library
WITH (security_invoker = true) AS
SELECT
    r.shortcode,
    r.creator_handle,
    r.url,
    r.posted_at,
    r.views,
    r.likes,
    r.comments,
    r.duration_seconds,
    r.outlier_ratio,
    r.caption,
    r.script,
    r.dropbox_path,
    r.ingested_at,
    v.visual_format,
    v.audio_format,
    v.editing_patterns,
    v.caption_style,
    v.setting,
    v.avg_shot_seconds,
    v.cuts_per_minute,
    v.shot_count,
    v.editing_notes,
    COALESCE(v.primary_pillar, d.primary_pillar) AS primary_pillar,
    d.secondary_pillar,
    v.topic_tags,
    v.topic_summary,
    d.hook_move,
    d.hook_formula,
    d.hook_text,
    d.narrative_shape,
    d.thesis,
    v.reference_tier,
    v.user_notes,
    v.classification_source,
    v.classified_at
FROM public.ig_reels r
LEFT JOIN public.ig_reel_visual_tags v ON v.shortcode = r.shortcode
LEFT JOIN public.si_reel_dissections d ON d.shortcode = r.shortcode
WHERE r.status = 'ingested';

GRANT SELECT ON public.ig_reference_library TO service_role;

NOTIFY pgrst, 'reload schema';
