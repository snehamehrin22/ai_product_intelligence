-- Reels hidden from Taste Studio when deleted from library only (keeps ig_reels intact).

CREATE TABLE IF NOT EXISTS public.ts_hidden_reels (
    shortcode  TEXT        PRIMARY KEY REFERENCES public.ig_reels(shortcode) ON DELETE CASCADE,
    hidden_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE public.ts_hidden_reels ENABLE ROW LEVEL SECURITY;

GRANT ALL PRIVILEGES ON TABLE public.ts_hidden_reels TO service_role;

NOTIFY pgrst, 'reload schema';
