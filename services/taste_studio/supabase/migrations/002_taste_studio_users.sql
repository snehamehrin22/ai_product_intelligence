-- Single-owner username/password authentication table for Taste Studio.

CREATE TABLE IF NOT EXISTS public.ts_users (
    is_owner       BOOLEAN     PRIMARY KEY DEFAULT true CHECK (is_owner),
    username       TEXT        NOT NULL UNIQUE,
    password_salt  TEXT        NOT NULL,
    password_hash  TEXT        NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE public.ts_users ENABLE ROW LEVEL SECURITY;

GRANT ALL PRIVILEGES ON TABLE public.ts_users TO service_role;

NOTIFY pgrst, 'reload schema';
