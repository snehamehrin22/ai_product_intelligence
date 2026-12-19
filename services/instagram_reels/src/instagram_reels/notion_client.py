"""Read-only Notion API client for querying the `Instagram Reference` database."""

import re
import uuid
from typing import Any, Dict, List, Optional, Protocol

import httpx

from .schemas import NotionReferenceRow

_UUID_RE = re.compile(
    r"([0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12})"
)


def normalize_notion_database_id(raw: str) -> str:
    """Extract and format a Notion database UUID from a raw ID or Notion URL."""
    cleaned = raw.strip().split("?")[0].split("#")[0]
    match = _UUID_RE.search(cleaned)
    if not match:
        raise ValueError(f"invalid Notion database ID or URL: {raw!r}")
    return str(uuid.UUID(match.group(1)))


def _plain_text(prop: Optional[Dict[str, Any]], key: str) -> str:
    if not isinstance(prop, dict):
        return ""
    items = prop.get(key)
    if not isinstance(items, list):
        return ""
    return "".join(str(item.get("plain_text", "") or "") for item in items if isinstance(item, dict)).strip()


def _parse_page_row(page: Dict[str, Any]) -> NotionReferenceRow:
    props: Dict[str, Any] = page.get("properties") or {}
    title = _plain_text(props.get("Title"), "title") or _plain_text(props.get("Name"), "title")

    link_prop = props.get("Link") or {}
    link_val = link_prop.get("url") if isinstance(link_prop, dict) else None
    link = str(link_val).strip() if link_val else None

    creator_prop = props.get("Creator") or {}
    creator_raw = _plain_text(creator_prop, "rich_text")
    if not creator_raw and isinstance(creator_prop, dict) and creator_prop.get("url"):
        creator_raw = str(creator_prop["url"]).strip()
    creator = creator_raw or None

    cat_prop = props.get("Category") or {}
    cat_select = cat_prop.get("select") if isinstance(cat_prop, dict) else None
    category = str(cat_select.get("name")).strip() if isinstance(cat_select, dict) and cat_select.get("name") else None

    summary = _plain_text(props.get("Summary"), "rich_text")

    return NotionReferenceRow(
        page_id=str(page.get("id", "")),
        title=title,
        link=link,
        creator=creator,
        category=category,
        summary=summary,
    )


class NotionSource(Protocol):
    """Protocol for reading reference rows from Notion (never writes back)."""

    def fetch_reference_rows(
        self,
        database_id: str,
        category: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[NotionReferenceRow]: ...


class NotionAPIClient:
    """Official Notion REST API v1 read-only client (`POST /v1/databases/{id}/query`)."""

    BASE_URL = "https://api.notion.com/v1"
    NOTION_VERSION = "2022-06-28"

    def __init__(
        self,
        api_key: str,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        if not api_key and http_client is None:
            raise RuntimeError("NOTION_API_KEY is required for NotionAPIClient")
        self.api_key = api_key
        self._http_client = http_client

    def _query_once(
        self,
        client: httpx.Client,
        db_id: str,
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        resp = client.post(
            f"{self.BASE_URL}/databases/{db_id}/query",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Notion-Version": self.NOTION_VERSION,
                "Content-Type": "application/json",
            },
            json=payload,
        )
        resp.raise_for_status()
        return resp.json()

    def fetch_reference_rows(
        self,
        database_id: str,
        category: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[NotionReferenceRow]:
        db_id = normalize_notion_database_id(database_id)
        rows: List[NotionReferenceRow] = []
        cursor: Optional[str] = None

        def _run_loop(client: httpx.Client) -> None:
            nonlocal cursor
            while True:
                remaining = (limit - len(rows)) if limit is not None else 100
                if remaining <= 0:
                    break
                payload: Dict[str, Any] = {"page_size": min(100, remaining)}
                if category:
                    payload["filter"] = {
                        "property": "Category",
                        "select": {"equals": category},
                    }
                if cursor:
                    payload["start_cursor"] = cursor

                data = self._query_once(client, db_id, payload)
                for page in data.get("results") or []:
                    rows.append(_parse_page_row(page))
                    if limit is not None and len(rows) >= limit:
                        return

                if not data.get("has_more") or not data.get("next_cursor"):
                    return
                cursor = str(data["next_cursor"])

        if self._http_client is not None:
            _run_loop(self._http_client)
        else:
            with httpx.Client(timeout=30.0) as client:
                _run_loop(client)

        return rows
