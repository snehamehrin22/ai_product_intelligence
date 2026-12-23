"""Automated LLM Growth Strategy Reverse-Engineering service powered by SKILL.md."""
import json
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional, Protocol, Tuple, Type, TypeVar

from pydantic import BaseModel, Field, ValidationError

from .config import Settings
from .rpc_repository import GrowthRpcRepository

_T = TypeVar("_T", bound=BaseModel)

_SKILL_PATH = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "growth-strategy-reverse-engineer"
    / "SKILL.md"
)
_BEHAVIORAL_SKILL_PATH = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "behavioral-design-psychology"
    / "SKILL.md"
)
_FRONTMATTER_RE = re.compile(r"^---\s*\n.*?\n---\s*\n", re.DOTALL)
_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)


class JourneyMapItem(BaseModel):
    flow_name: str
    mobbin_flow_id: Optional[str] = None
    user_intent: str = ""
    entry_trigger: str = ""
    actions_decisions: str = ""
    friction_changes: str = ""
    moments_of_value: str = ""
    next_behaviour: str = ""
    business_outcome: str = ""


class GrowthMechanismsSummary(BaseModel):
    acquisition: str = ""
    conversion: str = ""
    activation: str = ""
    engagement: str = ""
    retention: str = ""
    resurrection: str = ""
    expansion: str = ""
    referral: str = ""
    monetization: str = ""


class ExtractedStrategy(BaseModel):
    strategy_name: str = Field(..., min_length=1)
    strategy_type: Literal["growth", "ux", "analytics", "smb_steal"] = "growth"
    ux_evidence: str = ""
    mobbin_flow_id: Optional[str] = None
    mobbin_screen_id: Optional[str] = None
    target_behaviour: str = ""
    trigger: str = ""
    mechanism: str = ""
    customer_value: str = ""
    business_value: str = ""
    growth_lever: str = "activation"
    success_metrics: str = ""
    confidence: Literal["observed", "inferred"] = "observed"
    smb_steal: str = ""


class GrowthLoopItem(BaseModel):
    name: str = Field(..., min_length=1)
    trigger: str = ""
    customer_action: str = ""
    value_delivered: str = ""
    reason_to_return: str = ""
    repeated_action: str = ""
    compounding_business_value: str = ""
    what_sustains_it: str = ""
    what_could_break_it: str = ""
    strengthens_over_time: str = ""


class ScreenPsychologyTag(BaseModel):
    mobbin_screen_id: str = Field(..., min_length=1)
    principle_slug: str = Field(..., min_length=1)
    evidence: str = Field(..., min_length=1)
    confidence: float = Field(0.85, ge=0.0, le=1.0)


class TransferablePlaybook(BaseModel):
    playbook_name: str = Field(..., min_length=1)
    underlying_principle: str = ""
    conditions_required: str = ""
    applicable_industries: List[str] = Field(default_factory=list)
    smb_implementation: str = ""
    customer_data_signals: str = ""
    low_cost_experiment: str = ""


class MissedOpportunity(BaseModel):
    title: str = Field(..., min_length=1)
    opportunity_type: str = ""
    where_observed: str = ""
    hypothesis: str = ""
    recommended_test: str = ""


class GrowthAnalysisOutput(BaseModel):
    growth_system_summary: str = Field(..., min_length=1)
    journey_maps: List[JourneyMapItem] = Field(default_factory=list)
    growth_mechanisms: GrowthMechanismsSummary = Field(default_factory=GrowthMechanismsSummary)
    strategies: List[ExtractedStrategy] = Field(default_factory=list)
    unconventional_mechanisms: List[str] = Field(default_factory=list)
    growth_loops: List[GrowthLoopItem] = Field(default_factory=list)
    psychology_links: List[ScreenPsychologyTag] = Field(default_factory=list)
    transferable_playbooks: List[TransferablePlaybook] = Field(default_factory=list)
    missed_opportunities: List[MissedOpportunity] = Field(default_factory=list)
    report_markdown: str = Field(..., min_length=1)


class BehavioralMechanismItem(BaseModel):
    mechanism_name: str = Field(..., min_length=1)
    lens: str = "cognitive_biases"
    mobbin_flow_id: Optional[str] = None
    mobbin_screen_id: Optional[str] = None
    principle_slug: Optional[str] = None
    observation: str = ""
    target_behavior: str = ""
    psychological_mechanism: str = ""
    why_it_works: str = ""
    design_implementation: str = ""
    context: str = ""
    transferability: str = ""
    evidence_level: Literal["established_science", "speculative"] = "established_science"
    ethics: Literal["user_beneficial", "neutral", "potentially_manipulative"] = "user_beneficial"
    confidence: float = Field(0.85, ge=0.0, le=1.0)


class BehavioralSynthesis(BaseModel):
    behavioral_thesis: str = Field(..., min_length=1)
    behavioral_patterns: List[str] = Field(default_factory=list)
    non_obvious_insights: List[str] = Field(default_factory=list)
    transferable_principles: List[str] = Field(default_factory=list)


class BehavioralAnalysisOutput(BaseModel):
    mechanisms: List[BehavioralMechanismItem] = Field(default_factory=list)
    psychology_links: List[ScreenPsychologyTag] = Field(default_factory=list)
    synthesis: BehavioralSynthesis
    report_markdown: str = Field(..., min_length=1)


class GrowthLLMClient(Protocol):
    """Protocol for structured LLM analysis generation (injectable in tests)."""

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[_T],
        image_urls: Optional[List[str]] = None,
    ) -> _T: ...

    def complete_analysis(
        self,
        system_prompt: str,
        user_prompt: str,
        image_urls: Optional[List[str]] = None,
    ) -> GrowthAnalysisOutput: ...


def _strip_json_fences(raw: str) -> str:
    text = (raw or "").strip()
    match = _CODE_FENCE_RE.match(text)
    if match:
        return match.group(1).strip()
    return text


def _is_transient_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        tok in msg
        for tok in (
            "429",
            "rate limit",
            "quota",
            "resource_exhausted",
            "500",
            "502",
            "503",
            "504",
            "unavailable",
            "timeout",
            "timed out",
            "connection reset",
        )
    )


def _call_with_retry(fn: Callable[[], str], max_attempts: int = 3) -> str:
    for attempt in range(1, max_attempts + 1):
        try:
            return fn()
        except Exception as exc:
            if attempt >= max_attempts or not _is_transient_error(exc):
                raise
            time.sleep(min(10.0, 1.5 * (2 ** (attempt - 1))))
    raise RuntimeError("Unreachable retry exit")


def _validate_json_model(raw_text: str, response_model: Type[_T]) -> _T:
    return response_model.model_validate_json(_strip_json_fences(raw_text))


class OpenAIGrowthClient:
    """OpenAI Chat Completions JSON client (supports optional vision image URLs)."""

    def __init__(self, api_key: str, model: str = "gpt-4.1", max_validation_retries: int = 2) -> None:
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is required for OpenAIGrowthClient")
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key)
        self.model = model
        self._max_validation_retries = max_validation_retries

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[_T],
        image_urls: Optional[List[str]] = None,
    ) -> _T:
        content: Any = user_prompt
        if image_urls:
            parts: List[Dict[str, Any]] = [{"type": "text", "text": user_prompt}]
            for url in image_urls[:12]:
                parts.append({"type": "image_url", "image_url": {"url": url, "detail": "low"}})
            content = parts

        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": content},
        ]

        last_err: Optional[Exception] = None
        for attempt in range(1, self._max_validation_retries + 2):
            def _invoke() -> str:
                resp = self._client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    response_format={"type": "json_object"},
                    temperature=0.25,
                )
                return resp.choices[0].message.content or ""

            raw = _call_with_retry(_invoke)
            try:
                return _validate_json_model(raw, response_model)
            except (ValidationError, ValueError) as exc:
                last_err = exc
                if attempt > self._max_validation_retries:
                    break
                messages.append({"role": "assistant", "content": raw[:6000]})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Your previous JSON failed schema validation: {exc}\n"
                            "Return ONLY a corrected valid JSON object matching the exact schema."
                        ),
                    }
                )
        raise RuntimeError(f"OpenAI {response_model.__name__} failed validation: {last_err}")

    def complete_analysis(
        self,
        system_prompt: str,
        user_prompt: str,
        image_urls: Optional[List[str]] = None,
    ) -> GrowthAnalysisOutput:
        return self.complete_json(system_prompt, user_prompt, GrowthAnalysisOutput, image_urls=image_urls)


class GeminiGrowthClient:
    """Google GenAI (Gemini) JSON client."""

    def __init__(self, api_key: str, model: str = "gemini-2.5-pro", max_validation_retries: int = 2) -> None:
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY / GOOGLE_API_KEY is required for GeminiGrowthClient")
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self.model = model
        self._max_validation_retries = max_validation_retries

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[_T],
        image_urls: Optional[List[str]] = None,
    ) -> _T:
        from google.genai import types

        prompt_text = user_prompt
        if image_urls:
            prompt_text += "\n\nReference image URLs:\n" + "\n".join(image_urls[:12])

        last_err: Optional[Exception] = None
        for attempt in range(1, self._max_validation_retries + 2):
            def _invoke() -> str:
                resp = self._client.models.generate_content(
                    model=self.model,
                    contents=prompt_text,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        response_mime_type="application/json",
                        temperature=0.25,
                    ),
                )
                return resp.text or ""

            raw = _call_with_retry(_invoke)
            try:
                return _validate_json_model(raw, response_model)
            except (ValidationError, ValueError) as exc:
                last_err = exc
                if attempt > self._max_validation_retries:
                    break
                prompt_text = (
                    f"{user_prompt}\n\n"
                    f"PREVIOUS OUTPUT FAILED VALIDATION: {exc}\n"
                    "Return ONLY a corrected valid JSON object matching the exact schema."
                )
        raise RuntimeError(f"Gemini {response_model.__name__} failed validation: {last_err}")

    def complete_analysis(
        self,
        system_prompt: str,
        user_prompt: str,
        image_urls: Optional[List[str]] = None,
    ) -> GrowthAnalysisOutput:
        return self.complete_json(system_prompt, user_prompt, GrowthAnalysisOutput, image_urls=image_urls)


def resolve_llm_client(
    settings: Settings,
    model_override: Optional[str] = None,
) -> Tuple[GrowthLLMClient, str]:
    """Select an LLM provider/model from override, settings, and available API keys."""
    openai_key = settings.openai_api_key.strip()
    gemini_key = settings.effective_gemini_key
    raw = (model_override or settings.default_llm_model or "").strip()

    provider: Optional[str] = None
    model_name: Optional[str] = None
    if raw:
        if ":" in raw:
            p, m = raw.split(":", 1)
            provider = p.strip().lower()
            model_name = m.strip()
        elif raw.lower().startswith("gemini"):
            provider = "gemini"
            model_name = raw
        elif raw.lower().startswith(("gpt-", "o1", "o3", "o4")):
            provider = "openai"
            model_name = raw
        else:
            provider = "openai" if openai_key else "gemini"
            model_name = raw
    elif openai_key:
        provider = "openai"
        model_name = "gpt-4.1"
    elif gemini_key:
        provider = "gemini"
        model_name = "gemini-2.5-pro"

    if provider == "openai":
        if not openai_key:
            raise RuntimeError("OPENAI_API_KEY is not configured on this server.")
        return OpenAIGrowthClient(api_key=openai_key, model=model_name or "gpt-4.1"), f"openai:{model_name or 'gpt-4.1'}"
    if provider == "gemini":
        if not gemini_key:
            raise RuntimeError("GEMINI_API_KEY / GOOGLE_API_KEY is not configured on this server.")
        return GeminiGrowthClient(api_key=gemini_key, model=model_name or "gemini-2.5-pro"), f"gemini:{model_name or 'gemini-2.5-pro'}"
    raise RuntimeError(
        "No LLM API key configured. Set OPENAI_API_KEY or GEMINI_API_KEY on Railway to run growth analysis."
    )


def load_skill_system_prompt() -> str:
    """Load the growth-strategy-reverse-engineer SKILL.md and append the JSON output contract."""
    skill_md = _SKILL_PATH.read_text(encoding="utf-8")
    body = _FRONTMATTER_RE.sub("", skill_md).strip()
    schema_hint = """

# Output Format Contract (Strict JSON)

Return ONLY a single valid JSON object (no markdown fences, no commentary outside JSON) with these exact top-level keys:
- `growth_system_summary`: string — concise executive map of the product's overall growth system.
- `journey_maps`: list of objects `{flow_name, mobbin_flow_id, user_intent, entry_trigger, actions_decisions, friction_changes, moments_of_value, next_behaviour, business_outcome}`
- `growth_mechanisms`: object `{acquisition, conversion, activation, engagement, retention, resurrection, expansion, referral, monetization}`
- `strategies`: list of objects `{strategy_name, strategy_type ("growth"|"ux"|"analytics"|"smb_steal"), ux_evidence, mobbin_flow_id, mobbin_screen_id, target_behaviour, trigger, mechanism, customer_value, business_value, growth_lever, success_metrics, confidence ("observed"|"inferred"), smb_steal}`
- `unconventional_mechanisms`: list of strings
- `growth_loops`: list of objects `{name, trigger, customer_action, value_delivered, reason_to_return, repeated_action, compounding_business_value, what_sustains_it, what_could_break_it, strengthens_over_time}`
- `psychology_links`: list of objects `{mobbin_screen_id, principle_slug, evidence, confidence (0.0-1.0)}`
- `transferable_playbooks`: list of objects `{playbook_name, underlying_principle, conditions_required, applicable_industries (list of strings), smb_implementation, customer_data_signals, low_cost_experiment}`
- `missed_opportunities`: list of objects `{title, opportunity_type, where_observed, hypothesis, recommended_test}`
- `report_markdown`: string — polished, complete markdown report containing all 6 Final Deliverables (growth system map, comprehensive strategy table, unconventional mechanisms, growth loops, transferable SMB playbooks, missed opportunities) citing real Mobbin URLs from the input.

Critical accuracy rules:
- Use ONLY exact `mobbin_flow_id`, `mobbin_screen_id`, and `principle_slug` values supplied in the input data; use `null` if none directly applies. Never invent IDs or slugs.
- Only add `psychology_links` for screens where supplied UI elements/notes clearly support the principle (do NOT force psychology tags onto blank flow-step placeholders without preview details).
- Clearly separate observed facts (`confidence: "observed"`) from inferred strategic hypotheses (`confidence: "inferred"`).
"""
    return body + schema_hint


def load_behavioral_skill_system_prompt() -> str:
    """Load the behavioral-design-psychology SKILL.md and append the JSON output contract."""
    skill_md = _BEHAVIORAL_SKILL_PATH.read_text(encoding="utf-8")
    body = _FRONTMATTER_RE.sub("", skill_md).strip()
    schema_hint = """

# Output Format Contract (Strict JSON)

Return ONLY a single valid JSON object (no markdown fences, no commentary outside JSON) with these exact top-level keys:
- `mechanisms`: list of objects `{mechanism_name, lens, mobbin_flow_id, mobbin_screen_id, principle_slug, observation, target_behavior, psychological_mechanism, why_it_works, design_implementation, context, transferability, evidence_level ("established_science"|"speculative"), ethics ("user_beneficial"|"neutral"|"potentially_manipulative"), confidence (0.0-1.0)}`
  - Use concise snake_case `lens` values such as: `cognitive_biases`, `motivation`, `decision_architecture`, `habit_formation`, `social_psychology`, `emotional_design`, `perceived_value`, `behavioral_friction`, `temporal_psychology`, `identity`.
- `psychology_links`: list of objects `{mobbin_screen_id, principle_slug, evidence, confidence (0.0-1.0)}`
- `synthesis`: object `{behavioral_thesis (string), behavioral_patterns (list of strings), non_obvious_insights (list of strings), transferable_principles (list of strings)}`
- `report_markdown`: string — polished, in-depth markdown report covering each behavioral mechanism (all 7 fields), sequencing across flows, ethics distinction (user-beneficial vs potentially manipulative), and the full Final Synthesis (behavioral thesis, behavioral patterns, non-obvious insights, transferable principles), citing real Mobbin URLs from the input.

Critical accuracy rules:
- Ground mechanisms in the supplied Growth.Design 106 UX psychology principles catalog. Use ONLY exact `mobbin_flow_id`, `mobbin_screen_id`, and `principle_slug` values supplied in the input data; use `null` if none directly applies. Never invent IDs or slugs.
- Only add `psychology_links` for screens where supplied UI elements/notes clearly support the principle (do NOT force psychology tags onto blank flow-step placeholders without preview details).
- Prioritize depth over quantity. Distinguish `established_science` from `speculative` interpretations and flag `potentially_manipulative` vs `user_beneficial` patterns honestly.
"""
    return body + schema_hint


def _build_user_prompt(
    bundle: Dict[str, Any],
    psych_catalog: List[Dict[str, Any]],
    *,
    flow_ids: Optional[List[str]] = None,
    extra_context: Optional[str] = None,
) -> Tuple[str, set[str], set[str], List[str]]:
    app = bundle.get("app") or {}
    flows = list(bundle.get("mobbin_flows") or [])
    screens = list(bundle.get("mobbin_screens") or [])
    if flow_ids:
        wanted = set(flow_ids)
        flows = [f for f in flows if f.get("mobbin_flow_id") in wanted]
        flow_uuids = {f.get("id") for f in flows if f.get("id")}
        screens = [
            s
            for s in screens
            if s.get("flow_id") in flow_uuids or s.get("mobbin_flow_id") in wanted
        ]

    flow_uuid_to_mobbin = {f["id"]: f["mobbin_flow_id"] for f in flows if f.get("id") and f.get("mobbin_flow_id")}
    valid_flow_ids = {f["mobbin_flow_id"] for f in flows if f.get("mobbin_flow_id")}
    valid_screen_ids = {s["mobbin_screen_id"] for s in screens if s.get("mobbin_screen_id")}

    # Prioritize inspected screens (those with UI elements or growth tactics), then sample flow steps up to 60 total.
    rich_screens = [s for s in screens if s.get("ui_elements") or s.get("growth_tactics")]
    other_screens = [s for s in screens if not (s.get("ui_elements") or s.get("growth_tactics"))]
    selected_screens = (rich_screens + other_screens)[:60]

    sources: List[str] = []
    if app.get("web_url"):
        sources.append(app["web_url"])
    for f in flows:
        if f.get("mobbin_url"):
            sources.append(f["mobbin_url"])
    for s in rich_screens:
        if s.get("mobbin_url"):
            sources.append(s["mobbin_url"])
    sources = list(dict.fromkeys(sources))

    tools_compact = [
        {
            "surface": t.get("surface"),
            "vendor": t.get("vendor_name") or t.get("vendor_key"),
            "category": t.get("category"),
            "purpose": t.get("purpose"),
        }
        for t in (bundle.get("detected_tools") or [])[:30]
    ]
    events_compact = [
        {
            "surface": e.get("surface"),
            "step_label": e.get("step_label"),
            "vendor": e.get("vendor_key"),
            "event_name": e.get("event_name"),
            "properties": e.get("properties") or {},
        }
        for e in (bundle.get("tracked_events") or [])[:40]
    ]
    flows_compact = [
        {
            "mobbin_flow_id": f.get("mobbin_flow_id"),
            "flow_name": f.get("flow_name"),
            "platform": f.get("platform"),
            "screen_count": f.get("screen_count"),
            "growth_notes": f.get("growth_notes"),
            "mobbin_url": f.get("mobbin_url"),
        }
        for f in flows
    ]
    screens_compact = [
        {
            "mobbin_screen_id": s.get("mobbin_screen_id"),
            "mobbin_flow_id": s.get("mobbin_flow_id") or flow_uuid_to_mobbin.get(s.get("flow_id")),
            "step_order": s.get("step_order"),
            "screen_slug": s.get("screen_slug"),
            "screen_title": s.get("screen_title"),
            "mobbin_url": s.get("mobbin_url"),
            "ui_elements": s.get("ui_elements") or [],
            "growth_tactics": s.get("growth_tactics") or [],
            "notes": s.get("notes") or "",
        }
        for s in selected_screens
    ]
    psych_compact = [
        f"{p.get('slug')}: {p.get('name')} ({p.get('category')}) — {p.get('one_liner')}"
        for p in psych_catalog
        if p.get("slug")
    ]

    sections = [
        f"## Target Product\n{json.dumps({'slug': app.get('slug'), 'name': app.get('name'), 'category': app.get('category'), 'web_url': app.get('web_url')}, ensure_ascii=False)}",
        f"## Mobbin Flows ({len(flows_compact)})\n{json.dumps(flows_compact, ensure_ascii=False)}",
        f"## Mobbin Screens ({len(screens_compact)} of {len(screens)}; inspected screens prioritized)\n{json.dumps(screens_compact, ensure_ascii=False)}",
        f"## Detected Analytics/Growth Tools ({len(tools_compact)})\n{json.dumps(tools_compact, ensure_ascii=False)}",
        f"## Tracked Events ({len(events_compact)})\n{json.dumps(events_compact, ensure_ascii=False)}",
    ]
    if extra_context and extra_context.strip():
        sections.append(f"## Additional Researcher Context\n{extra_context.strip()}")
    sections.append(
        "## Growth.Design 106 UX Psychology Principles Catalog (valid `principle_slug` values)\n"
        + "\n".join(psych_compact)
    )
    return "\n\n".join(sections), valid_flow_ids, valid_screen_ids, sources


def analyze_app_growth(
    repo: GrowthRpcRepository,
    app_slug: str,
    *,
    settings: Settings,
    llm_client: Optional[GrowthLLMClient] = None,
    model: Optional[str] = None,
    flow_ids: Optional[List[str]] = None,
    extra_context: Optional[str] = None,
    image_urls: Optional[List[str]] = None,
    save_to_supabase: bool = True,
) -> Dict[str, Any]:
    """Run the 7-part SKILL.md growth analysis on an app stored in Supabase and optionally persist results."""
    bundle = repo.get_app_audit(app_slug)
    if not bundle:
        raise LookupError(f"App {app_slug!r} not found in app_growth.")

    if not (bundle.get("mobbin_flows") or bundle.get("mobbin_screens") or bundle.get("tracked_events")):
        raise ValueError(
            f"App {app_slug!r} has no Mobbin flows, screens, or tracked events to analyze yet."
        )

    if llm_client is None:
        client, model_label = resolve_llm_client(settings, model_override=model)
    else:
        client = llm_client
        model_label = model or "injected-fake"

    psych_catalog = repo.search_psychology(limit=106)
    valid_psych_slugs = {p.get("slug") for p in psych_catalog if p.get("slug")}

    system_prompt = load_skill_system_prompt()
    user_prompt, valid_flow_ids, valid_screen_ids, sources = _build_user_prompt(
        bundle,
        psych_catalog,
        flow_ids=flow_ids,
        extra_context=extra_context,
    )

    analysis = client.complete_json(
        system_prompt,
        user_prompt,
        GrowthAnalysisOutput,
        image_urls=image_urls,
    )

    # Filter IDs strictly to real DB values so Supabase skipped counts stay 0
    insights_payload: List[Dict[str, Any]] = []
    for st in analysis.strategies:
        flow_id = st.mobbin_flow_id if st.mobbin_flow_id in valid_flow_ids else None
        screen_id = st.mobbin_screen_id if st.mobbin_screen_id in valid_screen_ids else None
        evidence_parts = [
            f"UX evidence: {st.ux_evidence}" if st.ux_evidence else "",
            f"Target behaviour: {st.target_behaviour}" if st.target_behaviour else "",
            f"Trigger: {st.trigger}" if st.trigger else "",
            f"Mechanism: {st.mechanism}" if st.mechanism else "",
            f"Customer value: {st.customer_value}" if st.customer_value else "",
            f"Business value: {st.business_value}" if st.business_value else "",
            f"Success metrics: {st.success_metrics}" if st.success_metrics else "",
        ]
        insights_payload.append(
            {
                "surface": "cross_platform",
                "strategy_type": st.strategy_type,
                "category": (st.growth_lever or "growth").lower().strip()[:40],
                "title": st.strategy_name.strip(),
                "evidence": " | ".join(p for p in evidence_parts if p),
                "mobbin_flow_id": flow_id,
                "mobbin_screen_id": screen_id,
                "smb_steal": st.smb_steal.strip(),
                "fact_status": "fact" if st.confidence == "observed" else "inferred",
            }
        )

    for pb in analysis.transferable_playbooks:
        industries = ", ".join(pb.applicable_industries)
        evidence_parts = [
            f"Principle: {pb.underlying_principle}" if pb.underlying_principle else "",
            f"Conditions: {pb.conditions_required}" if pb.conditions_required else "",
            f"Industries: {industries}" if industries else "",
            f"Data signals: {pb.customer_data_signals}" if pb.customer_data_signals else "",
            f"Low-cost experiment: {pb.low_cost_experiment}" if pb.low_cost_experiment else "",
        ]
        insights_payload.append(
            {
                "surface": "cross_platform",
                "strategy_type": "smb_steal",
                "category": "playbook",
                "title": pb.playbook_name.strip(),
                "evidence": " | ".join(p for p in evidence_parts if p),
                "smb_steal": pb.smb_implementation.strip(),
                "fact_status": "inferred",
            }
        )

    psych_payload: List[Dict[str, Any]] = [
        {
            "mobbin_screen_id": tag.mobbin_screen_id,
            "principle_slug": tag.principle_slug,
            "evidence": tag.evidence.strip(),
            "confidence": tag.confidence,
        }
        for tag in analysis.psychology_links
        if tag.mobbin_screen_id in valid_screen_ids and tag.principle_slug in valid_psych_slugs
    ]

    app_info = bundle.get("app") or {}
    saved = None
    if save_to_supabase:
        save_payload = {
            "app": {
                "slug": app_slug,
                "name": app_info.get("name") or app_slug,
            },
            "audit_run": {
                "surface": "mobbin",
                "auth_state": "mixed",
                "consent_state": "not_applicable",
                "device_profile": f"LLM Growth Strategist ({model_label})",
                "summary_markdown": analysis.growth_system_summary,
                "storage_audit": {
                    "model": model_label,
                    "journey_maps": [j.model_dump() for j in analysis.journey_maps],
                    "growth_mechanisms": analysis.growth_mechanisms.model_dump(),
                    "unconventional_mechanisms": analysis.unconventional_mechanisms,
                    "growth_loops": [lp.model_dump() for lp in analysis.growth_loops],
                    "transferable_playbooks": [p.model_dump() for p in analysis.transferable_playbooks],
                    "missed_opportunities": [m.model_dump() for m in analysis.missed_opportunities],
                },
            },
            "growth_insights": insights_payload,
            "screen_psychology_links": psych_payload,
            "audit_reports": [
                {
                    "report_type": "full_teardown",
                    "title": f"{app_info.get('name') or app_slug} — Growth Strategy & Behavioural Design Teardown",
                    "markdown": analysis.report_markdown,
                    "sources": sources,
                }
            ],
        }
        saved = repo.save_audit_bundle(save_payload)

    return {
        "app_slug": app_slug,
        "model": model_label,
        "saved": saved,
        "counts_extracted": {
            "journey_maps": len(analysis.journey_maps),
            "strategies": len(analysis.strategies),
            "unconventional_mechanisms": len(analysis.unconventional_mechanisms),
            "growth_loops": len(analysis.growth_loops),
            "psychology_links": len(psych_payload),
            "transferable_playbooks": len(analysis.transferable_playbooks),
            "missed_opportunities": len(analysis.missed_opportunities),
        },
        "analysis": analysis.model_dump(),
    }


def _dedupe_psych_links(
    links: List[Dict[str, Any]],
    valid_screen_ids: set[str],
    valid_psych_slugs: set[str],
) -> List[Dict[str, Any]]:
    """Deduplicate (mobbin_screen_id, principle_slug) pairs, keeping highest confidence."""
    best: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for item in links:
        screen_id = item.get("mobbin_screen_id")
        slug = item.get("principle_slug")
        evidence = (item.get("evidence") or "").strip()
        if not screen_id or not slug or not evidence:
            continue
        if screen_id not in valid_screen_ids or slug not in valid_psych_slugs:
            continue
        key = (screen_id, slug)
        conf = float(item.get("confidence", 0.85))
        prev = best.get(key)
        if prev is None or conf > float(prev["confidence"]):
            best[key] = {
                "mobbin_screen_id": screen_id,
                "principle_slug": slug,
                "evidence": evidence,
                "confidence": conf,
            }
    return list(best.values())


def analyze_app_psychology(
    repo: GrowthRpcRepository,
    app_slug: str,
    *,
    settings: Settings,
    llm_client: Optional[GrowthLLMClient] = None,
    model: Optional[str] = None,
    flow_ids: Optional[List[str]] = None,
    extra_context: Optional[str] = None,
    image_urls: Optional[List[str]] = None,
    save_to_supabase: bool = True,
) -> Dict[str, Any]:
    """Run the Behavioral Design & Psychology Extraction LLM skill and persist into existing app_growth tables."""
    bundle = repo.get_app_audit(app_slug)
    if not bundle:
        raise LookupError(f"App {app_slug!r} not found in app_growth.")

    if not (bundle.get("mobbin_flows") or bundle.get("mobbin_screens") or bundle.get("tracked_events")):
        raise ValueError(
            f"App {app_slug!r} has no Mobbin flows, screens, or tracked events to analyze yet."
        )

    if llm_client is None:
        client, model_label = resolve_llm_client(settings, model_override=model)
    else:
        client = llm_client
        model_label = model or "injected-fake"

    psych_catalog = repo.search_psychology(limit=106)
    valid_psych_slugs = {p.get("slug") for p in psych_catalog if p.get("slug")}

    system_prompt = load_behavioral_skill_system_prompt()
    user_prompt, valid_flow_ids, valid_screen_ids, sources = _build_user_prompt(
        bundle,
        psych_catalog,
        flow_ids=flow_ids,
        extra_context=extra_context,
    )

    analysis = client.complete_json(
        system_prompt,
        user_prompt,
        BehavioralAnalysisOutput,
        image_urls=image_urls,
    )

    insights_payload: List[Dict[str, Any]] = []
    candidate_links: List[Dict[str, Any]] = [
        {
            "mobbin_screen_id": tag.mobbin_screen_id,
            "principle_slug": tag.principle_slug,
            "evidence": tag.evidence,
            "confidence": tag.confidence,
        }
        for tag in analysis.psychology_links
    ]

    for mech in analysis.mechanisms:
        flow_id = mech.mobbin_flow_id if mech.mobbin_flow_id in valid_flow_ids else None
        screen_id = mech.mobbin_screen_id if mech.mobbin_screen_id in valid_screen_ids else None
        principle_slug = mech.principle_slug if mech.principle_slug in valid_psych_slugs else None

        evidence_parts = [
            f"Observation: {mech.observation}" if mech.observation else "",
            f"Target behavior: {mech.target_behavior}" if mech.target_behavior else "",
            f"Psychological mechanism: {mech.psychological_mechanism}" if mech.psychological_mechanism else "",
            f"Principle slug: {principle_slug}" if principle_slug else "",
            f"Why it works: {mech.why_it_works}" if mech.why_it_works else "",
            f"Design implementation: {mech.design_implementation}" if mech.design_implementation else "",
            f"Context: {mech.context}" if mech.context else "",
            f"Ethics: {mech.ethics}" if mech.ethics else "",
        ]
        insights_payload.append(
            {
                "surface": "cross_platform",
                "strategy_type": "ux",
                "category": (mech.lens or "psychology").lower().strip()[:40],
                "title": mech.mechanism_name.strip(),
                "evidence": " | ".join(p for p in evidence_parts if p),
                "mobbin_flow_id": flow_id,
                "mobbin_screen_id": screen_id,
                "smb_steal": mech.transferability.strip(),
                "fact_status": "fact" if mech.evidence_level == "established_science" else "inferred",
            }
        )

        if screen_id and principle_slug:
            candidate_links.append(
                {
                    "mobbin_screen_id": screen_id,
                    "principle_slug": principle_slug,
                    "evidence": (mech.observation or mech.design_implementation or mech.mechanism_name).strip(),
                    "confidence": mech.confidence,
                }
            )

    psych_payload = _dedupe_psych_links(candidate_links, valid_screen_ids, valid_psych_slugs)

    app_info = bundle.get("app") or {}
    saved = None
    if save_to_supabase:
        save_payload = {
            "app": {
                "slug": app_slug,
                "name": app_info.get("name") or app_slug,
            },
            "audit_run": {
                "surface": "mobbin",
                "auth_state": "mixed",
                "consent_state": "not_applicable",
                "device_profile": f"LLM Behavioral Psychologist ({model_label})",
                "summary_markdown": analysis.synthesis.behavioral_thesis,
                "storage_audit": {
                    "model": model_label,
                    "analysis_type": "behavioral_design_psychology",
                    "mechanisms": [m.model_dump() for m in analysis.mechanisms],
                    "synthesis": analysis.synthesis.model_dump(),
                },
            },
            "growth_insights": insights_payload,
            "screen_psychology_links": psych_payload,
            "audit_reports": [
                {
                    "report_type": "mobbin_psychology",
                    "title": f"{app_info.get('name') or app_slug} — Behavioral Design & Psychology Analysis",
                    "markdown": analysis.report_markdown,
                    "sources": sources,
                }
            ],
        }
        saved = repo.save_audit_bundle(save_payload)

    return {
        "app_slug": app_slug,
        "model": model_label,
        "saved": saved,
        "counts_extracted": {
            "mechanisms": len(analysis.mechanisms),
            "psychology_links": len(psych_payload),
            "behavioral_patterns": len(analysis.synthesis.behavioral_patterns),
            "non_obvious_insights": len(analysis.synthesis.non_obvious_insights),
            "transferable_principles": len(analysis.synthesis.transferable_principles),
        },
        "analysis": analysis.model_dump(),
    }
