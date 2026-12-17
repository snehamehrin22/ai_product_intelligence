"""Automated visual QA over rendered contact sheets."""

import base64
import json
from pathlib import Path
from typing import Protocol

from openai import OpenAI

from .schemas import EditPlan, QAReport


class VisualQAClient(Protocol):
    """Protocol for evaluating rendered frames against IG safe zones & legibility."""

    def review(self, contact_sheet_path: Path, plan: EditPlan) -> QAReport: ...


class OpenAIVisualQAClient:
    """GPT-4o Vision QA inspector for rendered reels."""

    def __init__(self, api_key: str, model: str = "gpt-4o", client: object = None) -> None:
        if client is None and not api_key:
            raise RuntimeError("OPENAI_API_KEY is required for OpenAIVisualQAClient")
        self._client = client or OpenAI(api_key=api_key)
        self.model = model

    def review(self, contact_sheet_path: Path, plan: EditPlan) -> QAReport:
        schema_str = json.dumps(QAReport.model_json_schema())
        system = (
            "You are a quality-assurance editor reviewing a rendered 9:16 Instagram Reel contact sheet.\n"
            "Check for:\n"
            "1. Caption legibility (contrast, size, no mid-word clipping, captions not hidden behind cards).\n"
            "2. Speaker face obstruction (title overlays or captions covering eyes/mouth).\n"
            "3. Instagram Reels safe zones (bottom ~15% and right ~12% have UI buttons).\n"
            "4. Cutaway card composition (clean margins, no warped text).\n"
            "Set `passed: false` ONLY if there is a `high`-severity issue that requires re-rendering.\n"
            f"Return valid JSON strictly matching:\n{schema_str}"
        )
        b64 = base64.b64encode(contact_sheet_path.read_bytes()).decode("ascii")
        resp = self._client.chat.completions.create(  # type: ignore[attr-defined]
            model=self.model,
            response_format={"type": "json_object"},
            temperature=0.1,
            max_tokens=1500,
            messages=[
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(
                                {
                                    "title": plan.title,
                                    "duration_s": plan.total_duration_s,
                                    "caption_style": plan.caption_style.model_dump(),
                                    "card_count": len(plan.cutaway_cards),
                                    "title_overlay_count": len(plan.title_overlays),
                                }
                            ),
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "high"},
                        },
                    ],
                },
            ],
        )
        return QAReport.model_validate(json.loads(resp.choices[0].message.content or "{}"))
