-- Allow 'notion' as an async job_type in ig_ingest_jobs
ALTER TABLE public.ig_ingest_jobs
    DROP CONSTRAINT IF EXISTS ig_ingest_jobs_job_type_check;

ALTER TABLE public.ig_ingest_jobs
    ADD CONSTRAINT ig_ingest_jobs_job_type_check
    CHECK (job_type IN ('reel', 'creator', 'notion'));
