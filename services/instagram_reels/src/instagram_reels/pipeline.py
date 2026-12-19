"""End-to-end Instagram reel and creator ingestion pipeline."""

from datetime import datetime, timezone
from typing import Callable, Literal, Optional

from openai import OpenAI

from .apify_client import ApifyScraperClient, ScraperClient
from .config import Settings, get_settings
from .media import download_bytes
from .notion_client import NotionAPIClient, NotionSource, normalize_notion_database_id
from .repository import ReelRepository, SupabaseReelRepository
from .schemas import (
    CreatorRecord,
    IngestCreatorResult,
    IngestReelResult,
    NotionSyncResult,
    ReelMetadata,
    ReelRecord,
    extract_shortcode,
    normalize_handle,
)
from .scoring import score_reels
from .storage import DropboxAPIStorage, DropboxStorage, LocalDropboxStorage
from .transcribe import Transcriber, WhisperTranscriber


class ReelIngestionService:
    """Orchestrates scraping, Dropbox download, Whisper transcription, and Supabase storage."""

    def __init__(
        self,
        scraper: ScraperClient,
        transcriber: Transcriber,
        storage: DropboxStorage,
        repo: ReelRepository,
        downloader: Callable[[str], bytes] = download_bytes,
        min_budget_usd: float = 0.50,
        notion: Optional[NotionSource] = None,
        default_notion_database_id: str = "",
    ) -> None:
        self.scraper = scraper
        self.transcriber = transcriber
        self.storage = storage
        self.repo = repo
        self.downloader = downloader
        self.min_budget_usd = min_budget_usd
        self.notion = notion
        self.default_notion_database_id = default_notion_database_id

    def _process_metadata(
        self,
        meta: ReelMetadata,
        outlier_ratio: Optional[float] = None,
    ) -> IngestReelResult:
        """Download video -> save to Dropbox -> transcribe -> upsert ig_reels."""
        dropbox_path: Optional[str] = None
        # Collaborator reels can carry a different ownerUsername than the scanned profile
        self.repo.upsert_creator(CreatorRecord(handle=meta.handle))
        try:
            if not meta.video_url:
                raise ValueError(f"Apify returned no video_url for reel {meta.shortcode}")

            video_bytes = self.downloader(meta.video_url)
            rel_path = self.storage.relative_path(meta.handle, meta.posted_at, meta.shortcode)
            dropbox_path = self.storage.save(rel_path, video_bytes)

            transcript = self.transcriber.transcribe(
                shortcode=meta.shortcode,
                video_bytes=video_bytes,
                audio_url=meta.audio_url,
            )

            record = self.repo.upsert_reel(
                ReelRecord(
                    shortcode=meta.shortcode,
                    creator_handle=meta.handle,
                    url=meta.url,
                    posted_at=meta.posted_at or None,
                    views=meta.views,
                    likes=meta.likes,
                    comments=meta.comments,
                    duration_seconds=meta.duration_seconds,
                    outlier_ratio=outlier_ratio,
                    caption=meta.caption,
                    script=transcript.text,
                    transcript_segments=transcript.segments,
                    transcript_language=transcript.language,
                    dropbox_path=dropbox_path,
                    status="ingested",
                    ingested_at=datetime.now(timezone.utc),
                )
            )
            return IngestReelResult(
                shortcode=meta.shortcode,
                status="ingested",
                dropbox_path=record.dropbox_path,
                reel=record,
            )
        except Exception as exc:  # noqa: BLE001 - isolate per-reel failures
            err = f"{type(exc).__name__}: {exc}"
            try:
                self.repo.upsert_reel(
                    ReelRecord(
                        shortcode=meta.shortcode,
                        creator_handle=meta.handle,
                        url=meta.url,
                        posted_at=meta.posted_at or None,
                        views=meta.views,
                        likes=meta.likes,
                        comments=meta.comments,
                        duration_seconds=meta.duration_seconds,
                        outlier_ratio=outlier_ratio,
                        caption=meta.caption,
                        dropbox_path=dropbox_path,
                        status="failed",
                        error_message=err[:500],
                        ingested_at=datetime.now(timezone.utc),
                    )
                )
            except Exception:  # noqa: BLE001 - never abort creator ingestion if error logging fails
                pass
            return IngestReelResult(
                shortcode=meta.shortcode,
                status="failed",
                dropbox_path=dropbox_path,
                error=err,
            )

    def ingest_reel(self, url: str, force: bool = False) -> IngestReelResult:
        """Ingest one Instagram reel URL into Dropbox and Supabase."""
        shortcode = extract_shortcode(url)
        if not force:
            existing = self.repo.get_reel(shortcode)
            if existing is not None and existing.status == "ingested":
                return IngestReelResult(
                    shortcode=shortcode,
                    status="skipped",
                    dropbox_path=existing.dropbox_path,
                    reel=existing,
                )

        self.scraper.check_budget(self.min_budget_usd)
        meta = self.scraper.fetch_single_reel(url)
        self.repo.upsert_creator(CreatorRecord(handle=meta.handle))
        return self._process_metadata(meta, outlier_ratio=None)

    def ingest_creator(
        self,
        handle: str,
        top_n: int = 5,
        scan_limit: int = 20,
        force: bool = False,
    ) -> IngestCreatorResult:
        """Scrape a creator's recent reels, rank top outliers, and ingest top_n."""
        clean = normalize_handle(handle)
        self.scraper.check_budget(self.min_budget_usd)

        reels = self.scraper.fetch_creator_reels(clean, limit=max(scan_limit, top_n))

        followers: Optional[int] = None
        try:
            profile = self.scraper.fetch_creator_profile(clean)
            raw_followers = profile.get("followersCount")
            followers = int(raw_followers) if raw_followers is not None else None
        except Exception:  # noqa: BLE001 - follower count is supplementary
            followers = None

        now = datetime.now(timezone.utc)
        median_views, scored = score_reels(reels, as_of=now)

        self.repo.upsert_creator(
            CreatorRecord(
                handle=clean,
                followers=followers,
                median_views=median_views,
                last_scraped_at=now,
            )
        )

        selected = scored[:top_n]
        result = IngestCreatorResult(
            handle=clean,
            followers=followers,
            median_views=median_views,
            scanned_count=len(reels),
            selected_count=len(selected),
        )

        for item in selected:
            if not force:
                existing = self.repo.get_reel(item.reel.shortcode)
                if existing is not None and existing.status == "ingested":
                    result.skipped.append(
                        IngestReelResult(
                            shortcode=existing.shortcode,
                            status="skipped",
                            dropbox_path=existing.dropbox_path,
                            reel=existing,
                        )
                    )
                    continue

            outcome = self._process_metadata(item.reel, outlier_ratio=item.outlier_ratio)
            if outcome.status == "ingested":
                result.ingested.append(outcome)
            else:
                result.failed.append(outcome)

        return result

    def sync_from_notion(
        self,
        *,
        database_id: Optional[str] = None,
        mode: Literal["reels", "creators", "both"] = "reels",
        category: Optional[str] = None,
        limit: int = 10,
        top_n: int = 3,
        scan_limit: int = 20,
        force: bool = False,
    ) -> NotionSyncResult:
        """Read-only sync from Notion `Instagram Reference` into Dropbox + Supabase."""
        if self.notion is None:
            raise RuntimeError("NOTION_API_KEY is not configured for Notion sync")

        raw_db = database_id or self.default_notion_database_id
        if not raw_db:
            raise ValueError("database_id or NOTION_REFERENCE_DATABASE_ID is required")
        db_id = normalize_notion_database_id(raw_db)

        rows = self.notion.fetch_reference_rows(db_id, category=category, limit=None)
        result = NotionSyncResult(
            database_id=db_id,
            mode=mode,
            category=category,
            scanned_rows=len(rows),
        )

        if mode in ("reels", "both"):
            seen_codes: set[str] = set()
            processed_reels = 0
            for row in rows:
                if processed_reels >= limit:
                    break
                if not row.link:
                    result.skipped_rows.append(f"{row.title or row.page_id}: empty Link")
                    continue
                try:
                    code = extract_shortcode(row.link)
                except ValueError:
                    result.skipped_rows.append(
                        f"{row.title or row.page_id}: unsupported URL {row.link}"
                    )
                    continue
                if code in seen_codes:
                    continue
                seen_codes.add(code)
                processed_reels += 1

                try:
                    outcome = self.ingest_reel(row.link, force=force)
                except Exception as exc:  # noqa: BLE001 - isolate per-row failures
                    outcome = IngestReelResult(
                        shortcode=code,
                        status="failed",
                        error=f"{type(exc).__name__}: {exc}",
                    )
                if outcome.status == "ingested":
                    result.reels_ingested.append(outcome)
                elif outcome.status == "skipped":
                    result.reels_skipped.append(outcome)
                else:
                    result.reels_failed.append(outcome)

        if mode in ("creators", "both"):
            seen_handles: set[str] = set()
            processed_creators = 0
            for row in rows:
                if processed_creators >= limit:
                    break
                if not row.creator:
                    continue
                try:
                    handle = normalize_handle(row.creator)
                except ValueError:
                    result.skipped_rows.append(
                        f"{row.title or row.page_id}: invalid Creator {row.creator!r}"
                    )
                    continue
                if handle in seen_handles:
                    continue
                seen_handles.add(handle)
                processed_creators += 1

                try:
                    creator_res = self.ingest_creator(
                        handle=handle,
                        top_n=top_n,
                        scan_limit=scan_limit,
                        force=force,
                    )
                    result.creators.append(creator_res)
                except Exception as exc:  # noqa: BLE001 - isolate per-creator failures
                    result.creator_errors.append(f"@{handle}: {type(exc).__name__}: {exc}")

        return result


def build_storage(settings: Settings) -> DropboxStorage:
    """Construct local or API Dropbox storage from settings."""
    if settings.dropbox_mode == "api":
        return DropboxAPIStorage(
            app_key=settings.dropbox_app_key,
            app_secret=settings.dropbox_app_secret,
            refresh_token=settings.dropbox_refresh_token,
            root_path=settings.dropbox_root_path,
        )
    return LocalDropboxStorage(local_root=settings.dropbox_local_root)


def build_service(settings: Optional[Settings] = None) -> ReelIngestionService:
    """Build a live ReelIngestionService from environment settings."""
    cfg = settings or get_settings()
    if not cfg.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is required")

    scraper = ApifyScraperClient(cfg.apify_api_key)
    transcriber = WhisperTranscriber(
        client=OpenAI(api_key=cfg.openai_api_key),
        model=cfg.whisper_model,
    )
    storage = build_storage(cfg)
    repo = SupabaseReelRepository(cfg.supabase_url, cfg.supabase_service_role_key)
    notion = NotionAPIClient(cfg.notion_api_key) if cfg.notion_api_key else None
    return ReelIngestionService(
        scraper=scraper,
        transcriber=transcriber,
        storage=storage,
        repo=repo,
        min_budget_usd=cfg.min_apify_budget_usd,
        notion=notion,
        default_notion_database_id=cfg.notion_reference_database_id,
    )
