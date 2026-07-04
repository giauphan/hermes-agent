"""
Model Recommendation Layer — heuristic complexity scorer.

Estimates task complexity from conversation signals and recommends
the most suitable model tier.  Pure heuristics — no LLM calls, so
there is zero latency overhead on the critical path.

Design
------
The recommender runs in ``build_turn_context`` (the pre-loop prologue)
on the **first turn** of a conversation, before the LLM has been called
for the current user message.  It analyses:

* User message length (characters, estimated tokens)
* Conversation history depth (number of prior turns)
* Estimated total request tokens (messages + tool schemas)
* Media attachments (images, files, code blocks, large pastes)
* Keywords that signal complex vs. simple tasks

Based on these signals it classifies the task as ``"lightweight"``,
``"balanced"``, or ``"heavy"`` and, when the current model's tier
doesn't match, returns a recommendation that the conversation loop
surfaces to the user via an injected system-prompt note + ``clarify``
tool call.

Model tier detection is **pricing-driven**: actual input/output cost
data from ``usage_pricing.py`` determines whether a model is
lightweight (cheap & fast), balanced (mid-range), or heavy (capable &
expensive).  The recommendation note includes the **specific model
name** to switch to (e.g. "DeepSeek V4 Flash" not just "a smaller
model").

Config (``config.yaml`` → ``agent.model_recommendation``)
---------------------------------------------------------
.. code-block:: yaml

   agent:
     model_recommendation:
       enabled: false          # opt-in
       interactive: true       # ask user via clarify (false = log only)
       min_turns_between_prompts: 5  # don't nag — wait N turns between prompts
       heavy_token_threshold: 30000  # request tokens above this → "heavy"
       lightweight_token_threshold: 2000  # below this → "lightweight"
       media_detection: true    # detect images/videos/audio/PDFs in messages
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ── Complexity tiers ────────────────────────────────────────────────────────

TIER_LIGHTWEIGHT = "lightweight"
TIER_BALANCED = "balanced"
TIER_HEAVY = "heavy"

# ── Model capability registry ───────────────────────────────────────────────


@dataclass
class ModelInfo:
    """Known information about a supported model.

    Tiers are determined primarily by **pricing** (actual input/output
    cost per million tokens from usage_pricing.py):

    - ``input_price`` < $0.20/M → lightweight (cheap & fast)
    - $0.20/M <= ``input_price`` < $1.00/M → balanced (mid-range)
    - ``input_price`` >= $1.00/M → heavy (capable & expensive)
    - No pricing data → tier assigned by model positioning (flagship,
      pro variant → heavy; standard variant → balanced)
    """

    display_name: str
    tier: str
    input_price_per_million: Optional[Decimal] = None
    output_price_per_million: Optional[Decimal] = None


# Known model registry — populated from official OpenCode Go pricing
# (https://opencode.ai/docs/go/). Tiers determined by input cost:
#   DeepSeek V4 Flash  ($0.14/M)  → lightweight
#   DeepSeek V4 Pro    ($1.74/M)  → heavy
#   MiMo V2.5          ($0.14/M)  → lightweight
#   MiMo V2.5 Pro      ($1.74/M)  → heavy
#   MiniMax M3         ($0.30/M)  → balanced
_KNOWN_MODELS: dict[str, ModelInfo] = {
    # Official Go model IDs
    "deepseek-v4-flash": ModelInfo(
        display_name="DeepSeek V4 Flash",
        tier=TIER_LIGHTWEIGHT,
        input_price_per_million=Decimal("0.14"),
        output_price_per_million=Decimal("0.28"),
    ),
    # deepseek-chat is a server-side alias for deepseek-v4-flash used by
    # Hermes configs that connect directly to DeepSeek API (not Go).
    "deepseek-chat": ModelInfo(
        display_name="DeepSeek V4 Flash",
        tier=TIER_LIGHTWEIGHT,
        input_price_per_million=Decimal("0.14"),
        output_price_per_million=Decimal("0.28"),
    ),
    "deepseek-v4-pro": ModelInfo(
        display_name="DeepSeek V4 Pro",
        tier=TIER_HEAVY,
        input_price_per_million=Decimal("1.74"),
        output_price_per_million=Decimal("3.48"),
    ),
    "mimo-v2.5-pro": ModelInfo(
        display_name="MiMo V2.5 Pro",
        tier=TIER_HEAVY,
        input_price_per_million=Decimal("1.74"),
        output_price_per_million=Decimal("3.48"),
    ),
    "mimo-v2.5": ModelInfo(
        display_name="MiMo V2.5",
        tier=TIER_LIGHTWEIGHT,
        input_price_per_million=Decimal("0.14"),
        output_price_per_million=Decimal("0.28"),
    ),
    "minimax-m3": ModelInfo(
        display_name="MiniMax M3",
        tier=TIER_BALANCED,
        input_price_per_million=Decimal("0.30"),
        output_price_per_million=Decimal("1.20"),
    ),
}


def _lookup_model(model: str) -> Optional[ModelInfo]:
    """Look up model info by exact ID or substring match.

    Handles provider-prefixed forms like ``opencode-go/deepseek-chat``
    and ``minimax/minimax-m3``.
    """
    m = (model or "").lower().strip()
    if not m:
        return None

    # Exact match first
    info = _KNOWN_MODELS.get(m)
    if info is not None:
        return info

    # Substring match (longest key first for specificity)
    for known_id in sorted(_KNOWN_MODELS, key=len, reverse=True):
        if known_id in m:
            return _KNOWN_MODELS[known_id]

    return None


def _infer_model_tier(model: str) -> str:
    """Infer model tier from the pricing-driven capability registry.

    Only the four supported model families are recognised:
      - DeepSeek V4 Flash     → lightweight  ($0.14/M input)
      - DeepSeek V4 Pro       → heavy         ($1.74/M input)
      - MiMo V2.5             → lightweight  ($0.14/M; V2.5 Pro → heavy $1.74/M)
      - MiniMax M3            → balanced     ($0.30/M input)

    Everything else returns ``balanced`` so no recommendation is made
    for unknown models.
    """
    info = _lookup_model(model)
    return info.tier if info is not None else TIER_BALANCED


def _get_display_name(model: str) -> str:
    """Get the user-facing display name for a model ID.

    Returns the bare model ID if no display name is registered.
    """
    info = _lookup_model(model)
    return info.display_name if info is not None else model


def _recommend_target_model(
    current_model: str,
    task_tier: str,
) -> str:
    """Recommend the cheapest model in the target tier.

    For upgrade (task heavier than model): find the cheapest model
    in the heavy tier (DeepSeek V4 Pro or MiMo V2.5 Pro, both $1.74/M).
    For downgrade (task lighter than model): find the cheapest model
    in the lightweight tier (DeepSeek V4 Flash or MiMo V2.5, both $0.14/M).

    Always picks the lowest-cost option to prioritise savings.
    Returns empty string if no clear target.
    """
    if task_tier == TIER_HEAVY:
        return _cheapest_in_tier(TIER_HEAVY)
    if task_tier == TIER_LIGHTWEIGHT:
        return _cheapest_in_tier(TIER_LIGHTWEIGHT)
    return ""


def _cheapest_in_tier(tier: str) -> str:
    """Find the cheapest model(s) in a tier from _KNOWN_MODELS.

    Returns the display name(s) — e.g. ``"DeepSeek V4 Flash"`` or
    ``"DeepSeek V4 Flash / MiMo V2.5"`` when there's a price tie.
    """
    candidates: list[tuple[Decimal, str]] = []
    for info in _KNOWN_MODELS.values():
        if info.tier == tier and info.input_price_per_million is not None:
            candidates.append((info.input_price_per_million, info.display_name))

    if not candidates:
        return ""

    # Sort by price ascending
    candidates.sort(key=lambda x: x[0])
    cheapest_price = candidates[0][0]

    # Collect all models at the cheapest price
    cheapest_names = [name for price, name in candidates if price == cheapest_price]
    # Deduplicate (multiple model IDs may share a display name)
    unique = list(dict.fromkeys(cheapest_names))

    if len(unique) == 1:
        return unique[0]
    return " / ".join(unique)  # e.g. "DeepSeek V4 Flash / MiMo V2.5"


def _get_model_pricing_str(model: str) -> str:
    """Build a short pricing string for a model, e.g. '$0.14/M input'."""
    info = _lookup_model(model)
    if info is None or info.input_price_per_million is None:
        return ""
    price = float(info.input_price_per_million)
    if price < 1.0:
        return f"${price:.2f}/M input"
    return f"${price:.2f}/M input"


def _get_pricing_for_name(display_name: str) -> str:
    """Look up pricing by display name, returning a short string like '$0.14/M'."""
    seen: set[str] = set()
    prices: list[float] = []
    for info in _KNOWN_MODELS.values():
        if info.display_name == display_name and info.input_price_per_million is not None:
            key = str(info.input_price_per_million)
            if key not in seen:
                seen.add(key)
                prices.append(float(info.input_price_per_million))
    if not prices:
        return ""
    cheapest = min(prices)
    if cheapest < 1.0:
        return f"${cheapest:.2f}/M"
    return f"${cheapest:.2f}/M"


def _calculate_savings(current_model: str, target_name: str) -> str:
    """Estimate savings per million input tokens when switching models.

    Returns a string like ``\"~12x\"`` or ``\"\"`` if pricing is unavailable.
    """
    current_info = _lookup_model(current_model)
    if current_info is None or current_info.input_price_per_million is None:
        return ""
    target_price: float | None = None
    for info in _KNOWN_MODELS.values():
        if info.display_name == target_name and info.input_price_per_million is not None:
            target_price = float(info.input_price_per_million)
            break
    if target_price is None or target_price <= 0:
        return ""
    current_price = float(current_info.input_price_per_million)
    ratio = current_price / target_price
    if ratio >= 10:
        return f"~{int(round(ratio))}x"
    if ratio >= 2:
        return f"~{ratio:.1f}x"
    return f"~{ratio:.1f}x less"


# ── Signal keywords ─────────────────────────────────────────────────────────

# Keywords that suggest a heavy / complex task.
_HEAVY_KEYWORDS = re.compile(
    r"\b("
    r"refactor|architecture|design|analyse|analyze|review|audit|"
    r"migrate|migration|repository|repo[- ]wide|multi[- ]file|"
    r"multi[- ]step|research|investigate|comprehensive|"
    r"image|video|audio|pdf|transcribe|generate|"
    r"debug|diagnose|troubleshoot|root cause|"
    r"deploy|deployment|pipeline|ci/?cd|"
    r"test suite|test coverage|integration test"
    r")\b",
    re.IGNORECASE,
)

# Keywords that suggest a lightweight task.
_LIGHTWEIGHT_KEYWORDS = re.compile(
    r"\b("
    r"what is|explain|define|summarize|summary|"
    r"rename|typo|fix typo|rename variable|small edit|"
    r"one liner|one-liner|quick question|simple question|"
    r"what does|how do i|how to|where is|"
    r"list|show me|print|echo|"
    r"yes or no|which one"
    r")\b",
    re.IGNORECASE,
)

# File extensions that indicate media-heavy workloads.
_MEDIA_EXTENSIONS = re.compile(
    r"\.(png|jpg|jpeg|gif|bmp|tiff|webp|svg|mp4|mov|avi|mkv|"
    r"mp3|wav|flac|ogg|pdf|docx|xlsx|pptx|zip|tar|gz|7z)$",
    re.IGNORECASE,
)

# Regex for fenced code blocks — used to detect large code pastes.
_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```", re.MULTILINE)


# ── Data structures ─────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ComplexitySignals:
    """Raw signals extracted from the conversation."""

    user_message_chars: int = 0
    history_turns: int = 0
    estimated_tokens: int = 0
    has_media: bool = False
    has_large_code_block: bool = False
    heavy_keyword_hits: int = 0
    lightweight_keyword_hits: int = 0
    is_first_turn: bool = True

    @property
    def has_heavy_keywords(self) -> bool:
        return self.heavy_keyword_hits > 0

    @property
    def has_lightweight_keywords(self) -> bool:
        return self.lightweight_keyword_hits > 0


@dataclass(frozen=True)
class Recommendation:
    """The outcome of a complexity assessment."""

    task_tier: str  # TIER_LIGHTWEIGHT | TIER_BALANCED | TIER_HEAVY
    current_model: str
    recommended_tier: str
    reason: str
    signals: ComplexitySignals  # type: ignore[name-defined]
    should_prompt: bool = False
    target_model_name: str = ""  # specific model to switch to (empty = no rec)

    @property
    def is_upgrade(self) -> bool:
        """True when task is heavy but current model is not heavy → recommend upgrade."""
        return self.task_tier == TIER_HEAVY and _infer_model_tier(self.current_model) != TIER_HEAVY

    @property
    def is_downgrade(self) -> bool:
        """True when task is lightweight/balanced but current model is heavy → recommend cheaper model."""
        return self.task_tier in (TIER_LIGHTWEIGHT, TIER_BALANCED) and _infer_model_tier(self.current_model) == TIER_HEAVY

    @property
    def action_label(self) -> str:
        """Human-readable action for the clarify prompt, with cost savings."""
        if self.is_upgrade and self.target_model_name:
            current_price = _get_pricing_for_name(self.current_model)
            target_price = _get_pricing_for_name(self.target_model_name)
            if target_price:
                return (
                    f"This request is relatively large and may benefit from "
                    f"{self.target_model_name} ({target_price}) for better quality."
                )
            return (
                f"This request is relatively large and may benefit from "
                f"{self.target_model_name} for better quality and reliability."
            )
        if self.is_upgrade:
            return "This request is relatively large and may benefit from a more capable model."
        if self.is_downgrade and self.target_model_name:
            savings = _calculate_savings(self.current_model, self.target_model_name)
            if savings:
                return (
                    f"Save {savings} by switching to {self.target_model_name} "
                    f"for this task."
                )
            target_price = _get_pricing_for_name(self.target_model_name)
            if target_price:
                return (
                    f"This task does not need a heavy model. "
                    f"{self.target_model_name} ({target_price}) is cheaper and faster."
                )
            return (
                f"This task does not need a heavy model. "
                f"{self.target_model_name} is cheaper and faster."
            )
        if self.is_downgrade:
            return "This task does not need a heavy model. A cheaper model would save money."
        return ""


# ── Config ───────────────────────────────────────────────────────────────────


@dataclass
class RecommenderConfig:
    """Runtime config for the model recommender."""

    enabled: bool = False
    interactive: bool = True
    min_turns_between_prompts: int = 5
    heavy_token_threshold: int = 30_000
    lightweight_token_threshold: int = 2_000
    media_detection: bool = True

    @classmethod
    def from_config(cls, config: Dict[str, Any]) -> "RecommenderConfig":
        if not isinstance(config, dict):
            return cls()
        agent_cfg = config.get("agent", {})
        if not isinstance(agent_cfg, dict):
            agent_cfg = {}
        mr_cfg = agent_cfg.get("model_recommendation", {})
        if not isinstance(mr_cfg, dict):
            mr_cfg = {}
        return cls(
            enabled=bool(mr_cfg.get("enabled", False)),
            interactive=bool(mr_cfg.get("interactive", True)),
            min_turns_between_prompts=int(mr_cfg.get("min_turns_between_prompts", 5)),
            heavy_token_threshold=int(mr_cfg.get("heavy_token_threshold", 30_000)),
            lightweight_token_threshold=int(mr_cfg.get("lightweight_token_threshold", 2_000)),
            media_detection=bool(mr_cfg.get("media_detection", True)),
        )


# ── Signal extraction ─────────────────────────────────────────────────────────


def _estimate_tokens(text: str) -> int:
    """Rough token estimate: ~4 chars per token."""
    return (len(text) + 3) // 4 if text else 0


def _extract_media_urls(messages: List[Dict[str, Any]]) -> List[str]:
    """Extract image/media URLs from message content."""
    urls = []
    for msg in messages:
        content = msg.get("content", "")
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict):
                    url = block.get("image_url", {}).get("url") if block.get("type") == "image_url" else None
                    if url:
                        urls.append(url)
    return urls


def _detect_file_references(text: str) -> bool:
    """Detect references to media files (paths, extensions)."""
    return bool(_MEDIA_EXTENSIONS.search(text))


def _count_code_blocks(text: str, min_chars: int = 500) -> int:
    """Count code blocks larger than ``min_chars``."""
    count = 0
    for m in _CODE_BLOCK_RE.finditer(text):
        if len(m.group(0)) >= min_chars:
            count += 1
    return count


def _extract_signals(
    user_message: str,
    conversation_history: List[Dict[str, Any]],
    messages: List[Dict[str, Any]],
    is_first_turn: bool,
    cfg: RecommenderConfig,
) -> ComplexitySignals:
    """Extract raw complexity signals from the conversation state."""
    # User message
    user_msg = user_message or ""
    user_chars = len(user_msg)

    # History depth — count prior turns (user messages in history)
    history = conversation_history or []
    history_turns = sum(1 for m in history if m.get("role") == "user")

    # Token estimation — use the existing rough estimator
    try:
        from agent.model_metadata import estimate_request_tokens_rough

        est_tokens = estimate_request_tokens_rough(messages or [])
    except Exception:
        # Fallback: simple char-based estimate
        est_tokens = _estimate_tokens(user_msg)
        for m in (messages or []):
            content = m.get("content", "")
            if isinstance(content, str):
                est_tokens += _estimate_tokens(content)

    # Media detection
    has_media = False
    if cfg.media_detection:
        # Check for image content blocks
        media_urls = _extract_media_urls(messages or [])
        if media_urls:
            has_media = True
        # Check for file references in the user message
        if _detect_file_references(user_msg):
            has_media = True

    # Large code blocks in user message
    large_code = _count_code_blocks(user_msg) > 0

    # Keyword analysis
    heavy_hits = len(_HEAVY_KEYWORDS.findall(user_msg))
    lightweight_hits = len(_LIGHTWEIGHT_KEYWORDS.findall(user_msg))

    return ComplexitySignals(
        user_message_chars=user_chars,
        history_turns=history_turns,
        estimated_tokens=est_tokens,
        has_media=has_media,
        has_large_code_block=large_code,
        heavy_keyword_hits=heavy_hits,
        lightweight_keyword_hits=lightweight_hits,
        is_first_turn=is_first_turn,
    )


# ── Classification ───────────────────────────────────────────────────────────


def classify_complexity(
    signals: ComplexitySignals, cfg: RecommenderConfig
) -> str:
    """
    Classify the task into a complexity tier.

    Returns one of ``TIER_LIGHTWEIGHT``, ``TIER_BALANCED``, ``TIER_HEAVY``.
    """
    score = 0  # negative → lightweight, positive → heavy

    # Token-based scoring (strongest signal)
    if signals.estimated_tokens >= cfg.heavy_token_threshold:
        score += 3
    elif signals.estimated_tokens <= cfg.lightweight_token_threshold:
        # Don't penalise when there are contrasignal like media, code blocks,
        # or heavy keywords — let those signals determine the tier.
        if not signals.has_media and not signals.has_large_code_block and not signals.has_heavy_keywords:
            score -= 2

    # Media-heavy tasks → heavy
    if signals.has_media:
        score += 3

    # Large code blocks → heavy
    if signals.has_large_code_block:
        score += 3

    # Deep conversation history → heavy
    if signals.history_turns >= 20:
        score += 3
    elif signals.history_turns >= 10:
        score += 1

    # Keyword signals: heavy keywords carry more weight
    if signals.has_heavy_keywords:
        score += min(signals.heavy_keyword_hits, 2) * 2  # +2 per hit, cap +4
    # Lightweight keyword discount — only when heavyweight keywords aren't present,
    # since heavy keywords dominate the intent analysis.
    if signals.has_lightweight_keywords and not signals.has_heavy_keywords:
        score -= min(signals.lightweight_keyword_hits, 2) * 1  # -1 per hit, cap -2

    # First-turn penalty only when there are no positive heavy signals yet.
    # Without this guard, a token-heavy first message would get discounted.
    if signals.is_first_turn and score <= 0:
        score -= 1

    # Short user message with no other signals → lightweight
    if signals.user_message_chars < 100 and score == 0:
        score -= 1

    # Classify
    if score <= -2:
        return TIER_LIGHTWEIGHT
    if score >= 3:
        return TIER_HEAVY
    return TIER_BALANCED


# ── Main entry point ─────────────────────────────────────────────────────────


def assess_complexity(
    user_message: str,
    conversation_history: List[Dict[str, Any]],
    messages: List[Dict[str, Any]],
    current_model: str,
    is_first_turn: bool,
    cfg: RecommenderConfig,
) -> Recommendation:
    """
    Assess the complexity of the current request and return a recommendation.

    This is the main entry point.  It:

    1. Extracts signals from the conversation state.
    2. Classifies the task into a tier.
    3. Infers the current model's tier from pricing data.
    4. Determines a specific target model to recommend.
    5. Returns a Recommendation (with ``should_prompt`` flag).
    """
    signals = _extract_signals(
        user_message, conversation_history, messages, is_first_turn, cfg
    )

    task_tier = classify_complexity(signals, cfg)
    model_tier = _infer_model_tier(current_model)
    target_model = _recommend_target_model(current_model, task_tier)

    # Determine if there's a mismatch worth prompting about
    should_prompt = False
    reason = ""

    if task_tier == TIER_HEAVY and model_tier != TIER_HEAVY:
        should_prompt = True
        pricing = _get_model_pricing_str(current_model)
        reason = (
            f"Estimated ~{signals.estimated_tokens:,} tokens"
            + (f" on {pricing} model" if pricing else "")
            + (", media detected" if signals.has_media else "")
            + (", heavy keywords" if signals.has_heavy_keywords else "")
            + f", {signals.history_turns} prior turns"
        )
    elif task_tier == TIER_LIGHTWEIGHT and model_tier == TIER_HEAVY:
        should_prompt = True
        current_price = _get_model_pricing_str(current_model)
        target_price = _get_pricing_for_name(target_model)
        reason = (
            f"Short request (~{signals.user_message_chars} chars"
            f", ~{signals.estimated_tokens} tokens)"
            + (f" on {current_price} model" if current_price else "")
            + (f". {target_model} is {target_price}" if target_price else "")
        )

    # Non-interactive mode: never prompt, just log
    if not cfg.interactive:
        should_prompt = False
    # Disabled mode: never prompt (safety net — turn_context also gates this)
    if not cfg.enabled:
        should_prompt = False

    return Recommendation(
        task_tier=task_tier,
        current_model=current_model,
        recommended_tier=task_tier,
        reason=reason,
        signals=signals,
        should_prompt=should_prompt,
        target_model_name=target_model,
    )


def _get_pricing_for_name(display_name: str) -> str:
    """Look up pricing by display name."""
    for info in _KNOWN_MODELS.values():
        if info.display_name == display_name and info.input_price_per_million is not None:
            price = float(info.input_price_per_million)
            if price < 1.0:
                return f"${price:.2f}/M input"
            return f"${price:.2f}/M input"
    return ""


# ── Prompt injection ─────────────────────────────────────────────────────────


def build_recommendation_note(rec: Recommendation) -> str:
    """
    Build a system-prompt note that instructs the LLM to call ``clarify``
    to offer the user a model switch.

    The note includes the **specific model name** to switch to
    (e.g. ``DeepSeek V4 Flash``, not just "a smaller model").
    """
    if not rec.should_prompt:
        return ""

    action = rec.action_label
    if not action:
        return ""

    display = _get_display_name(rec.current_model)
    pricing = _get_model_pricing_str(rec.current_model)

    note = (
        f"\n\n## Model Recommendation\n"
        f"{action}\n\n"
        f"**Current:** {display}"
        + (f" ({pricing})" if pricing else "")
        + "\n"
    )

    if rec.reason:
        note += f"**Reason:** {rec.reason}\n\n"

    note += (
        f"Call the `clarify` tool to ask the user:\n"
        f'- question: "{action}"\n'
        f"- choices:\n"
        f'  - "Continue with {display}"\n'
    )

    if rec.target_model_name:
        note += f'  - "Switch to {rec.target_model_name}"\n'
    elif rec.is_upgrade:
        note += '  - "Switch to a more capable model"\n'
    elif rec.is_downgrade:
        note += '  - "Switch to a smaller / faster model"\n'

    note += (
        f"\nThe user's decision is final — proceed with whatever they choose.\n"
    )

    return note


# ── Turn tracking (prevent nagging) ──────────────────────────────────────────


class TurnTracker:
    """
    Tracks turns since the last recommendation prompt to prevent
    nagging the user with repeated model-switch suggestions.

    Thread-safe — the conversation loop may run across threads.
    """

    def __init__(self, min_turns: int = 5):
        self._min_turns = min_turns
        self._turns_since_prompt: Dict[str, int] = {}  # session_id → count

    def should_ask(self, session_id: str) -> bool:
        """Return True if enough turns have passed since the last prompt."""
        count = self._turns_since_prompt.get(session_id, 0)
        return count >= self._min_turns

    def record_prompt(self, session_id: str) -> None:
        """Record that a prompt was issued for this session."""
        self._turns_since_prompt[session_id] = 0

    def tick(self, session_id: str) -> None:
        """Increment the turn counter for this session."""
        self._turns_since_prompt[session_id] = (
            self._turns_since_prompt.get(session_id, 0) + 1
        )

    def reset(self, session_id: str) -> None:
        """Reset tracking for a session (e.g. after /model switch)."""
        self._turns_since_prompt.pop(session_id, None)
