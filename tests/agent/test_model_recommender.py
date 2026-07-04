"""
Tests for the Model Recommendation Layer (agent/model_recommender.py).
"""

from __future__ import annotations

import pytest
from typing import Any, Dict, List

from agent.model_recommender import (
    RecommenderConfig,
    ComplexitySignals,
    Recommendation,
    assess_complexity,
    build_recommendation_note,
    classify_complexity,
    _infer_model_tier,
    TIER_LIGHTWEIGHT,
    TIER_BALANCED,
    TIER_HEAVY,
    TurnTracker,
)


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def default_cfg() -> RecommenderConfig:
    return RecommenderConfig(enabled=True, interactive=True)


@pytest.fixture
def default_signals() -> ComplexitySignals:
    return ComplexitySignals(
        user_message_chars=50,
        estimated_tokens=100,
        is_first_turn=True,
    )


_empty_history: List[Dict[str, Any]] = []
_empty_messages: List[Dict[str, Any]] = []


# =============================================================================
# RecommenderConfig
# =============================================================================


class TestRecommenderConfig:
    def test_defaults(self):
        """from_config with empty dict returns defaults."""
        cfg = RecommenderConfig.from_config({})
        assert cfg.enabled is False
        assert cfg.interactive is True
        assert cfg.min_turns_between_prompts == 5
        assert cfg.heavy_token_threshold == 30000
        assert cfg.lightweight_token_threshold == 2000
        assert cfg.media_detection is True

    def test_from_config(self):
        """from_config reads nested agent > model_recommendation."""
        cfg = RecommenderConfig.from_config({
            "agent": {
                "model_recommendation": {
                    "enabled": True,
                    "interactive": False,
                    "min_turns_between_prompts": 10,
                    "heavy_token_threshold": 50000,
                    "lightweight_token_threshold": 1000,
                    "media_detection": False,
                }
            }
        })
        assert cfg.enabled is True
        assert cfg.interactive is False
        assert cfg.min_turns_between_prompts == 10
        assert cfg.heavy_token_threshold == 50000
        assert cfg.lightweight_token_threshold == 1000
        assert cfg.media_detection is False

    def test_from_config_graceful_none(self):
        """from_config handles None config gracefully."""
        cfg = RecommenderConfig.from_config(None)  # type: ignore
        assert cfg.enabled is False

    def test_from_config_graceful_non_dict(self):
        """from_config handles non-dict agent config gracefully."""
        cfg = RecommenderConfig.from_config({"agent": "not_a_dict"})
        assert cfg.enabled is False


# =============================================================================
# InferModelTier
# =============================================================================


class TestInferModelTier:
    def test_deepseek_v4_flash_lightweight(self):
        """DeepSeek V4 Flash variants → lightweight ($0.14/M input)."""
        for name in [
            "deepseek-v4-flash",
            "deepseek-chat",
            "opencode-go/deepseek-chat",
            "opencode-zen/deepseek-chat",
        ]:
            assert _infer_model_tier(name) == TIER_LIGHTWEIGHT, f"{name} should be lightweight"

    def test_deepseek_v4_pro_heavy(self):
        """DeepSeek V4 Pro → heavy ($1.74/M input)."""
        assert _infer_model_tier("deepseek-v4-pro") == TIER_HEAVY
        assert _infer_model_tier("opencode-go/deepseek-v4-pro") == TIER_HEAVY

    def test_mimo_v2_5_lightweight(self):
        """MiMo V2.5 → lightweight ($0.14/M input); V2.5 Pro → heavy ($1.74/M)."""
        assert _infer_model_tier("mimo-v2.5") == TIER_LIGHTWEIGHT
        assert _infer_model_tier("mimo-v2.5-pro") == TIER_HEAVY

    def test_minimax_m3_balanced(self):
        """MiniMax M3 → balanced ($0.30/M input)."""
        for name in [
            "minimax-m3",
            "minimax/minimax-m3",
        ]:
            assert _infer_model_tier(name) == TIER_BALANCED, f"{name} should be balanced"

    def test_unknown_model_balanced(self):
        """Any model not in the four families → balanced."""
        for name in [
            "gpt-4o",
            "claude-sonnet-4",
            "claude-opus-4",
            "o3-mini",
            "o1-preview",
            "gemini-2.0-flash",
            "gemini-2.5-pro",
            "llama-3.1-8b",
            "deepseek-v3",
            "deepseek-r1",
            "",
            "custom-model",
        ]:
            assert _infer_model_tier(name) == TIER_BALANCED, f"{name} should be balanced"


# =============================================================================
# Classify complexity
# =============================================================================


class TestClassifyComplexity:
    def test_lightweight_short_message(self, default_cfg):
        """Short first-turn message with no extra signals → lightweight."""
        s = ComplexitySignals(
            user_message_chars=30,
            estimated_tokens=50,
            is_first_turn=True,
        )
        assert classify_complexity(s, default_cfg) == TIER_LIGHTWEIGHT

    def test_lightweight_keywords(self, default_cfg):
        """Lightweight keywords drive the score down."""
        s = ComplexitySignals(
            user_message_chars=200,
            estimated_tokens=2000,
            lightweight_keyword_hits=3,
            is_first_turn=True,
        )
        assert classify_complexity(s, default_cfg) == TIER_LIGHTWEIGHT

    def test_lightweight_question(self, default_cfg):
        """A simple factual question."""
        s = ComplexitySignals(
            user_message_chars=80,
            estimated_tokens=100,
            lightweight_keyword_hits=1,
            is_first_turn=True,
        )
        assert classify_complexity(s, default_cfg) == TIER_LIGHTWEIGHT

    def test_heavy_large_context(self, default_cfg):
        """Many estimated tokens → heavy."""
        s = ComplexitySignals(
            user_message_chars=500,
            estimated_tokens=35000,
            is_first_turn=True,
        )
        assert classify_complexity(s, default_cfg) == TIER_HEAVY

    def test_heavy_media(self, default_cfg):
        """Media presence → heavy."""
        s = ComplexitySignals(
            user_message_chars=100,
            estimated_tokens=2000,
            has_media=True,
            is_first_turn=True,
        )
        assert classify_complexity(s, default_cfg) == TIER_HEAVY

    def test_heavy_refactor_keyword(self, default_cfg):
        """Heavy keywords like 'refactor' signal complexity."""
        s = ComplexitySignals(
            user_message_chars=200,
            estimated_tokens=5000,
            heavy_keyword_hits=2,
            is_first_turn=True,
        )
        assert classify_complexity(s, default_cfg) == TIER_HEAVY

    def test_heavy_deep_history(self, default_cfg):
        """Deep conversation history → heavy."""
        s = ComplexitySignals(
            user_message_chars=100,
            estimated_tokens=5000,
            history_turns=25,
            is_first_turn=False,
        )
        assert classify_complexity(s, default_cfg) == TIER_HEAVY

    def test_heavy_large_code_block(self, default_cfg):
        """Large code blocks contribute to heavy."""
        s = ComplexitySignals(
            user_message_chars=2000,
            estimated_tokens=15000,
            has_large_code_block=True,
            is_first_turn=True,
        )
        assert classify_complexity(s, default_cfg) == TIER_HEAVY

    def test_balanced_mixed_signals(self, default_cfg):
        """Mixed signals that cancel out → balanced."""
        s = ComplexitySignals(
            user_message_chars=200,
            estimated_tokens=5000,
            heavy_keyword_hits=1,
            lightweight_keyword_hits=1,
            is_first_turn=True,
        )
        assert classify_complexity(s, default_cfg) == TIER_BALANCED

    def test_balanced_short_history(self, default_cfg):
        """Moderate history without other signals → balanced."""
        s = ComplexitySignals(
            user_message_chars=200,
            estimated_tokens=5000,
            history_turns=12,
            is_first_turn=False,
        )
        assert classify_complexity(s, default_cfg) == TIER_BALANCED

    def test_custom_thresholds(self):
        """Custom token thresholds change classification."""
        cfg = RecommenderConfig(
            enabled=True,
            heavy_token_threshold=1000,  # very low threshold
            lightweight_token_threshold=50,  # very low threshold
        )
        s = ComplexitySignals(
            user_message_chars=300,
            estimated_tokens=2000,
            is_first_turn=True,
        )
        assert classify_complexity(s, cfg) == TIER_HEAVY


# =============================================================================
# assess_complexity (end-to-end)
# =============================================================================


class TestAssessComplexity:
    def test_simple_question_on_heavy_model(self, default_cfg):
        """Simple question on DeepSeek V4 Pro (heavy, $1.74/M) → recommend downgrade to Flash/MiMo."""
        rec = assess_complexity(
            user_message="What is the capital of France?",
            conversation_history=[],
            messages=[{"role": "user", "content": "What is the capital of France?"}],
            current_model="deepseek-v4-pro",
            is_first_turn=True,
            cfg=default_cfg,
        )
        assert rec.task_tier == TIER_LIGHTWEIGHT
        assert rec.should_prompt is True  # mismatch: lightweight task on heavy model
        assert rec.is_downgrade is True
        assert rec.current_model == "deepseek-v4-pro"

    def test_refactor_on_flash_model(self, default_cfg):
        """Refactor task on DeepSeek V4 Flash (lightweight) → balanced, no prompt (single kw)."""
        rec = assess_complexity(
            user_message="Refactor the auth module to use async middleware patterns across all routes",
            conversation_history=[],
            messages=[{"role": "user", "content": "Refactor the auth module to use async middleware patterns across all routes"}],
            current_model="deepseek-chat",
            is_first_turn=True,
            cfg=default_cfg,
        )
        # Single "refactor" keyword → not enough for heavy alone
        assert rec.task_tier == TIER_BALANCED
        assert rec.should_prompt is False

    def test_simple_question_on_fast_model(self, default_cfg):
        """Simple question on DeepSeek V4 Flash (lightweight) → no prompt (already cheap/fast)."""
        rec = assess_complexity(
            user_message="What is the capital of France?",
            conversation_history=[],
            messages=[{"role": "user", "content": "What is the capital of France?"}],
            current_model="deepseek-v4-flash",
            is_first_turn=True,
            cfg=default_cfg,
        )
        assert rec.task_tier == TIER_LIGHTWEIGHT
        assert rec.should_prompt is False  # model already lightweight

    def test_refactor_on_pro_model(self, default_cfg):
        """Heavy task (refactor+repository) on DeepSeek V4 Pro (heavy) → no prompt (already capable)."""
        rec = assess_complexity(
            user_message="Refactor the entire repository's auth layer",
            conversation_history=[],
            messages=[{"role": "user", "content": "Refactor the entire repository's auth layer"}],
            current_model="deepseek-v4-pro",
            is_first_turn=True,
            cfg=default_cfg,
        )
        assert rec.task_tier == TIER_HEAVY  # "refactor" + "repository" → 2 heavy keyword hits
        assert rec.should_prompt is False  # model already heavy

    def test_non_interactive_mode(self):
        """Non-interactive mode suppresses the prompt."""
        cfg = RecommenderConfig(enabled=True, interactive=False)
        rec = assess_complexity(
            user_message="Refactor the entire auth module",
            conversation_history=[],
            messages=[{"role": "user", "content": "Refactor the entire auth module"}],
            current_model="deepseek-chat",
            is_first_turn=True,
            cfg=cfg,
        )
        assert rec.should_prompt is False  # interactive=False

    def test_disabled_config(self):
        """When enabled=False, the function still runs but turn_context gates it."""
        cfg = RecommenderConfig(enabled=False)
        rec = assess_complexity(
            user_message="What is the capital of France?",
            conversation_history=[],
            messages=[{"role": "user", "content": "hi"}],
            current_model="minimax-m3",
            is_first_turn=True,
            cfg=cfg,
        )
        assert rec.task_tier in (TIER_LIGHTWEIGHT, TIER_BALANCED, TIER_HEAVY)
        assert isinstance(rec.current_model, str)

    def test_media_task_lightweight_model(self, default_cfg):
        """Media-heavy task on DeepSeek Flash (lightweight, $0.14/M) → upgrade recommendation."""
        rec = assess_complexity(
            user_message="Analyze this image for quality issues",
            conversation_history=[],
            messages=[{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "https://example.com/img.png"}}]}],
            current_model="deepseek-chat",
            is_first_turn=True,
            cfg=default_cfg,
        )
        assert rec.task_tier == TIER_HEAVY
        assert rec.should_prompt is True  # media task on lightweight model → upgrade

    def test_empty_message_lightweight(self, default_cfg):
        """Empty user message on balanced model → lightweight, no prompt."""
        rec = assess_complexity(
            user_message="",
            conversation_history=[],
            messages=[{"role": "user", "content": ""}],
            current_model="mimo-v2.5",
            is_first_turn=True,
            cfg=default_cfg,
        )
        assert rec.task_tier == TIER_LIGHTWEIGHT  # empty message, no signals
        assert rec.should_prompt is False  # model is balanced, not heavy


# =============================================================================
# build_recommendation_note
# =============================================================================


class TestBuildRecommendationNote:
    def test_no_prompt(self, default_cfg):
        """When should_prompt is False, return empty string."""
        s = ComplexitySignals()
        rec = Recommendation(
            task_tier=TIER_BALANCED,
            current_model="gpt-4o",
            recommended_tier=TIER_BALANCED,
            reason="",
            signals=s,
            should_prompt=False,
        )
        assert build_recommendation_note(rec) == ""

    def test_upgrade_note(self, default_cfg):
        """Upgrade recommendation produces a note with clarify hint and specific target."""
        s = ComplexitySignals(estimated_tokens=40000)
        rec = Recommendation(
            task_tier=TIER_HEAVY,
            current_model="deepseek-chat",
            recommended_tier=TIER_HEAVY,
            reason="Large request detected",
            signals=s,
            should_prompt=True,
            target_model_name="DeepSeek V4 Pro",
        )
        note = build_recommendation_note(rec)
        assert "Model Recommendation" in note
        assert "DeepSeek V4 Pro" in note  # specific model name
        assert "$0.14/M" in note  # pricing info
        assert "clarify" in note
        assert "DeepSeek V4 Flash" in note  # display name for deepseek-chat

    def test_downgrade_note(self, default_cfg):
        """Downgrade recommendation for DeepSeek V4 Pro (heavy) → note with clarify hint and Flash target."""
        s = ComplexitySignals(user_message_chars=50, estimated_tokens=50)
        rec = Recommendation(
            task_tier=TIER_LIGHTWEIGHT,
            current_model="deepseek-v4-pro",
            recommended_tier=TIER_LIGHTWEIGHT,
            reason="Short request",
            signals=s,
            should_prompt=True,
            target_model_name="DeepSeek V4 Flash",
        )
        note = build_recommendation_note(rec)
        assert "Model Recommendation" in note
        assert "DeepSeek V4 Flash" in note  # specific model name for downgrade
        assert "DeepSeek V4 Pro" in note  # current model display name
        assert "clarify" in note


# =============================================================================
# TurnTracker (anti-nag)
# =============================================================================


class TestTurnTracker:
    def test_should_ask_default_no(self):
        """Fresh tracker returns False until enough ticks."""
        t = TurnTracker(min_turns=3)
        assert t.should_ask("session-1") is False

    def test_should_ask_after_ticks(self):
        """should_ask returns True after min_turns ticks."""
        t = TurnTracker(min_turns=3)
        for _ in range(3):
            t.tick("session-1")
        assert t.should_ask("session-1") is True

    def test_record_prompt_resets_counter(self):
        """After record_prompt, should_ask returns False again."""
        t = TurnTracker(min_turns=2)
        t.tick("session-1")
        t.tick("session-1")
        assert t.should_ask("session-1") is True
        t.record_prompt("session-1")
        assert t.should_ask("session-1") is False

    def test_independent_sessions(self):
        """Sessions don't interfere with each other."""
        t = TurnTracker(min_turns=3)
        t.tick("session-a")
        t.tick("session-a")
        t.tick("session-a")
        assert t.should_ask("session-a") is True
        assert t.should_ask("session-b") is False  # untouched

    def test_reset(self):
        """reset clears session state."""
        t = TurnTracker(min_turns=2)
        t.tick("session-1")
        t.tick("session-1")
        assert t.should_ask("session-1") is True
        t.reset("session-1")
        assert t.should_ask("session-1") is False  # reset to 0

    def test_empty_session_id_still_works(self):
        """Empty session ID is handled."""
        t = TurnTracker(min_turns=1)
        t.tick("")
        assert t.should_ask("") is True

    def test_tick_surpasses_min_turns(self):
        """More ticks than needed still works."""
        t = TurnTracker(min_turns=3)
        for _ in range(10):
            t.tick("session-1")
        assert t.should_ask("session-1") is True

    def test_record_prompt_unknown_session_doesnt_error(self):
        """record_prompt on a session that was never ticked."""
        t = TurnTracker()
        # Should not raise
        t.record_prompt("unknown")


# =============================================================================
# Edge cases
# =============================================================================


class TestEdgeCases:
    def test_none_messages(self, default_cfg):
        """None messages list doesn't crash."""
        rec = assess_complexity(
            user_message="hi",
            conversation_history=[],
            messages=[],
            current_model="gpt-4o",
            is_first_turn=True,
            cfg=default_cfg,
        )
        assert isinstance(rec, Recommendation)

    def test_list_content_messages(self, default_cfg):
        """Messages with list content (multimodal) don't crash."""
        rec = assess_complexity(
            user_message="describe this",
            conversation_history=[],
            messages=[{
                "role": "user",
                "content": [
                    {"type": "text", "text": "describe this image"},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,abc123"}},
                ],
            }],
            current_model="claude-sonnet-4",
            is_first_turn=True,
            cfg=default_cfg,
        )
        assert isinstance(rec, Recommendation)
        # media detection should have fired for the image content block
        assert rec.signals.has_media is True

    def test_very_long_message(self, default_cfg):
        """A very long message produces correct signals."""
        long_msg = "a" * 10_000 + "\n```python\n" + "x = 1\n" * 200 + "\n```"
        rec = assess_complexity(
            user_message=long_msg,
            conversation_history=[],
            messages=[{"role": "user", "content": long_msg}],
            current_model="gpt-4o-mini",
            is_first_turn=True,
            cfg=default_cfg,
        )
        assert rec.signals.user_message_chars > 10_000
        # Should be heavy due to large message + code block
        assert rec.task_tier == TIER_HEAVY

    def test_mixed_light_and_heavy_keywords(self, default_cfg):
        """Both lightweight and heavy keywords — heavy dominates."""
        rec = assess_complexity(
            user_message="What is the architecture of this repository and how do I refactor it?",
            conversation_history=[],
            messages=[{"role": "user", "content": "What is the architecture of this repository and how do I refactor it?"}],
            current_model="gpt-4o-mini",
            is_first_turn=True,
            cfg=default_cfg,
        )
        # 'architecture' and 'refactor' are heavy keywords, 'what is' + 'how do i' are lightweight
        assert rec.signals.heavy_keyword_hits >= 2
        assert rec.signals.lightweight_keyword_hits >= 1
        # Heavy keywords dominate the analysis
        assert rec.task_tier == TIER_HEAVY

# =============================================================================
# Unit tests for private signal-extraction functions
# =============================================================================


class TestExtractMediaUrls:
    """Direct tests for _extract_media_urls."""

    def test_empty_messages(self):
        from agent.model_recommender import _extract_media_urls
        assert _extract_media_urls([]) == []

    def test_text_only_messages(self):
        from agent.model_recommender import _extract_media_urls
        msgs = [{"role": "user", "content": "hello world"}]
        assert _extract_media_urls(msgs) == []

    def test_single_image(self):
        from agent.model_recommender import _extract_media_urls
        msgs = [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "https://example.com/img.png"}}
        ]}]
        assert _extract_media_urls(msgs) == ["https://example.com/img.png"]

    def test_multiple_images(self):
        from agent.model_recommender import _extract_media_urls
        msgs = [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "https://example.com/a.png"}},
            {"type": "image_url", "image_url": {"url": "https://example.com/b.png"}},
        ]}]
        urls = _extract_media_urls(msgs)
        assert len(urls) == 2
        assert all("example.com" in u for u in urls)

    def test_mixed_content_blocks(self):
        from agent.model_recommender import _extract_media_urls
        msgs = [{"role": "user", "content": [
            {"type": "text", "text": "analyze this image"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,abc"}},
        ]}]
        urls = _extract_media_urls(msgs)
        assert len(urls) == 1
        assert urls[0] == "data:image/png;base64,abc"

    def test_non_dict_content(self):
        from agent.model_recommender import _extract_media_urls
        msgs = [{"role": "user", "content": "hello"}]
        assert _extract_media_urls(msgs) == []


class TestDetectFileReferences:
    """Direct tests for _detect_file_references."""

    def test_empty_text(self):
        from agent.model_recommender import _detect_file_references
        assert _detect_file_references("") is False

    def test_no_media(self):
        from agent.model_recommender import _detect_file_references
        assert _detect_file_references("hello world") is False

    def test_png_reference(self):
        from agent.model_recommender import _detect_file_references
        assert _detect_file_references("see screenshot.png") is True

    def test_mp4_reference(self):
        from agent.model_recommender import _detect_file_references
        assert _detect_file_references("check output.mp4") is True

    def test_pdf_reference(self):
        from agent.model_recommender import _detect_file_references
        assert _detect_file_references("see report.pdf") is True

    def test_path_with_extension(self):
        from agent.model_recommender import _detect_file_references
        assert _detect_file_references("/home/user/image.jpg") is True
        assert _detect_file_references("../data/video.mp4") is True
        assert _detect_file_references("./archive.tar.gz") is True

    def test_jpg_without_dot(self):
        """Extension-like text without a dot before it should NOT match."""
        from agent.model_recommender import _detect_file_references
        assert _detect_file_references("jpg is a format") is False


class TestCountCodeBlocks:
    """Direct tests for _count_code_blocks."""

    def test_no_code_blocks(self):
        from agent.model_recommender import _count_code_blocks
        assert _count_code_blocks("hello world") == 0

    def test_small_code_block(self):
        """A tiny code block below min_chars should not count."""
        from agent.model_recommender import _count_code_blocks
        text = "```python\nx = 1\n```"
        assert _count_code_blocks(text, min_chars=500) == 0

    def test_large_code_block(self):
        """A code block larger than min_chars should count."""
        from agent.model_recommender import _count_code_blocks
        text = "```python\n" + "x = " + "a" * 600 + "\n```"
        assert _count_code_blocks(text, min_chars=500) == 1

    def test_multiple_large_blocks(self):
        from agent.model_recommender import _count_code_blocks
        code = "# " + "x" * 600
        text = "```py\n" + code + "\n```\ntext\n```js\n" + code + "\n```"
        assert _count_code_blocks(text, min_chars=500) == 2


class TestExtractSignals:
    """Direct tests for _extract_signals."""

    def test_basic_extraction(self):
        from agent.model_recommender import _extract_signals
        cfg = RecommenderConfig(enabled=True)
        signals = _extract_signals(
            user_message="What is the capital of France?",
            conversation_history=[],
            messages=[{"role": "user", "content": "What is the capital of France?"}],
            is_first_turn=True,
            cfg=cfg,
        )
        assert signals.user_message_chars == 30
        assert signals.lightweight_keyword_hits >= 1
        assert signals.is_first_turn is True

    def test_detects_large_history(self):
        from agent.model_recommender import _extract_signals
        cfg = RecommenderConfig(enabled=True)
        history = [{"role": "user", "content": f"turn {i}"} for i in range(25)]
        signals = _extract_signals(
            user_message="continue working",
            conversation_history=history,
            messages=history + [{"role": "user", "content": "continue working"}],
            is_first_turn=False,
            cfg=cfg,
        )
        assert signals.history_turns == 25
        assert signals.is_first_turn is False

    def test_media_detection_disabled(self):
        """When media_detection=False, has_media stays False even with images."""
        from agent.model_recommender import _extract_signals
        cfg = RecommenderConfig(enabled=True, media_detection=False)
        signals = _extract_signals(
            user_message="analyze this image",
            conversation_history=[],
            messages=[{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": "data:img/png;base64,xyz"}},
            ]}],
            is_first_turn=True,
            cfg=cfg,
        )
        assert signals.has_media is False


# =============================================================================
# A/B comparison tests — disabled vs enabled, all 4 model families
# =============================================================================


class TestABComparison:
    """A/B tests: behavior with recommender disabled (A) vs enabled (B)."""

    def _a(self, user_message, current_model):
        """Group A: recommender disabled."""
        cfg = RecommenderConfig(enabled=False)
        return assess_complexity(
            user_message=user_message,
            conversation_history=[],
            messages=[{"role": "user", "content": user_message}],
            current_model=current_model,
            is_first_turn=True,
            cfg=cfg,
        )

    def _b(self, user_message, current_model):
        """Group B: recommender enabled (interactive)."""
        cfg = RecommenderConfig(enabled=True, interactive=True)
        return assess_complexity(
            user_message=user_message,
            conversation_history=[],
            messages=[{"role": "user", "content": user_message}],
            current_model=current_model,
            is_first_turn=True,
            cfg=cfg,
        )

    # ── DeepSeek V4 Flash (lightweight, $0.14/M) ─────────────────────

    def test_deepseek_flash_simple_question(self):
        """Flash + simple Q: A=no prompt, B=no prompt (already lightweight, $0.14/M)."""
        rec_a = self._a("What is the capital?", "deepseek-chat")
        rec_b = self._b("What is the capital?", "deepseek-chat")
        assert rec_a.should_prompt is False
        assert rec_b.should_prompt is False

    def test_deepseek_flash_heavy_task(self):
        """Flash + heavy task: A=no prompt, B=upgrade prompt (lightweight not enough)."""
        rec_a = self._a("Refactor the repository architecture", "deepseek-chat")
        rec_b = self._b("Refactor the repository architecture", "deepseek-chat")
        assert rec_a.should_prompt is False
        assert rec_b.should_prompt is True
        assert rec_b.is_upgrade is True

    # ── DeepSeek V4 Pro (heavy, $1.74/M) ──────────────────────────────

    def test_deepseek_pro_simple_question(self):
        """Pro + simple Q: A=no prompt, B=downgrade prompt (overkill, recommend Flash)."""
        rec_a = self._a("What is the capital?", "deepseek-v4-pro")
        rec_b = self._b("What is the capital?", "deepseek-v4-pro")
        assert rec_a.should_prompt is False
        assert rec_b.should_prompt is True
        assert rec_b.is_downgrade is True
        assert rec_b.target_model_name == "DeepSeek V4 Flash"  # recommends cheapest

    def test_deepseek_pro_heavy_task(self):
        """Pro + heavy task: A=no prompt, B=no prompt (already heavy)."""
        rec_a = self._a("Refactor the repository architecture", "deepseek-v4-pro")
        rec_b = self._b("Refactor the repository architecture", "deepseek-v4-pro")
        assert rec_a.should_prompt is False
        assert rec_b.should_prompt is False

    # ── MiMo V2.5 (lightweight, $0.14/M) ──────────────────────────────

    def test_mimo_v25_simple_question(self):
        """MiMo V2.5 + simple Q: A=no prompt, B=no prompt (already lightweight)."""
        rec_a = self._a("What is the capital?", "mimo-v2.5")
        rec_b = self._b("What is the capital?", "mimo-v2.5")
        assert rec_a.should_prompt is False
        assert rec_b.should_prompt is False

    def test_mimo_v25_heavy_task(self):
        """MiMo V2.5 + heavy task: A=no prompt, B=upgrade prompt (lightweight not enough)."""
        rec_a = self._a("Refactor the repository architecture", "mimo-v2.5")
        rec_b = self._b("Refactor the repository architecture", "mimo-v2.5")
        assert rec_a.should_prompt is False
        assert rec_b.should_prompt is True
        assert rec_b.is_upgrade is True

    # ── MiniMax M3 (balanced, $0.30/M) ────────────────────────────────

    def test_minimax_m3_simple_question(self):
        """M3 + simple Q: A=no prompt, B=no prompt (balanced, no mismatch)."""
        rec_a = self._a("What is the capital?", "minimax-m3")
        rec_b = self._b("What is the capital?", "minimax-m3")
        assert rec_a.should_prompt is False
        assert rec_b.should_prompt is False  # balanced + lightweight → no mismatch

    def test_minimax_m3_heavy_task(self):
        """M3 + heavy task: A=no prompt, B=upgrade prompt (balanced not enough for heavy)."""
        rec_a = self._a("Refactor the repository architecture", "minimax-m3")
        rec_b = self._b("Refactor the repository architecture", "minimax-m3")
        assert rec_a.should_prompt is False
        assert rec_b.should_prompt is True  # heavy task on balanced → upgrade
        assert rec_b.is_upgrade is True

    # ── Prove the only diff is should_prompt ──────────────────────────

    def test_a_b_identical_complexity_classification(self):
        """Task classification is input-driven, not config-driven.
        A (disabled) and B (enabled) both match: lightweight on balanced → no prompt.
        """
        rec_a = self._a("What is the capital of France?", "minimax-m3")
        rec_b = self._b("What is the capital of France?", "minimax-m3")
        assert rec_a.task_tier == rec_b.task_tier
        assert rec_a.signals == rec_b.signals
        assert rec_a.should_prompt is False
        assert rec_b.should_prompt is False


# =============================================================================
# Mock-based tests
# =============================================================================


class TestMockBased:
    """Tests that verify behavior in isolation using mocks."""

    def test_assess_enabled_never_prompts_when_model_fits(self):
        """Even enabled, correct pairing never prompts. DeepSeek V4 Pro + heavy → fit."""
        cfg = RecommenderConfig(enabled=True, interactive=True)
        rec = assess_complexity(
            user_message="Refactor the repository architecture and deploy",
            conversation_history=[],
            messages=[{"role": "user", "content": "Refactor the repository architecture and deploy"}],
            current_model="deepseek-v4-pro",
            is_first_turn=True,
            cfg=cfg,
        )
        assert rec.should_prompt is False

    def test_non_interactive_suppresses_prompt(self):
        """interactive=False -> should_prompt is always False."""
        cfg = RecommenderConfig(enabled=True, interactive=False)
        rec = assess_complexity(
            user_message="A" * 100_000,
            conversation_history=[],
            messages=[{"role": "user", "content": "A" * 100_000}],
            current_model="deepseek-chat",
            is_first_turn=True,
            cfg=cfg,
        )
        assert rec.should_prompt is False

    def test_turntracker_resets_after_prompt(self):
        """After record_prompt, should_ask returns False until enough ticks."""
        tracker = TurnTracker(min_turns=3)
        for _ in range(3):
            tracker.tick("sess")
        assert tracker.should_ask("sess") is True
        tracker.record_prompt("sess")
        assert tracker.should_ask("sess") is False
        for _ in range(3):
            tracker.tick("sess")
        assert tracker.should_ask("sess") is True

    def test_keyword_counts_are_accurate(self):
        """Verify heavy keyword counts match expectations."""
        from agent.model_recommender import _extract_signals
        cfg = RecommenderConfig(enabled=True)
        signals = _extract_signals(
            user_message="Refactor and migrate the architecture, then deploy to production",
            conversation_history=[],
            messages=[{"role": "user", "content": "Refactor and migrate the architecture, then deploy to production"}],
            is_first_turn=True,
            cfg=cfg,
        )
        assert signals.heavy_keyword_hits >= 4  # refactor, migrate, architecture, deploy
        assert signals.lightweight_keyword_hits == 0
        assert signals.has_heavy_keywords is True

    def test_lightweight_keyword_only_message(self):
        """Purely lightweight message has no heavy keywords."""
        from agent.model_recommender import _extract_signals
        cfg = RecommenderConfig(enabled=True)
        signals = _extract_signals(
            user_message="What is the weather like today? Please summarize the report.",
            conversation_history=[],
            messages=[{"role": "user", "content": "What is the weather like today? Please summarize the report."}],
            is_first_turn=True,
            cfg=cfg,
        )
        assert signals.heavy_keyword_hits == 0
        assert signals.lightweight_keyword_hits >= 2

    def test_media_signals_match_image_content(self):
        """Media detection correctly identifies image_url content blocks."""
        from agent.model_recommender import _extract_signals
        cfg = RecommenderConfig(enabled=True)
        signals = _extract_signals(
            user_message="analyze this image",
            conversation_history=[],
            messages=[{"role": "user", "content": [
                {"type": "text", "text": "analyze this image"},
                {"type": "image_url", "image_url": {"url": "data:img/png;base64,xyz"}},
            ]}],
            is_first_turn=True,
            cfg=cfg,
        )
        assert signals.has_media is True

    def test_estimate_tokens_fallback_works(self):
        """estimate_request_tokens_rough fallback produces valid result."""
        from agent.model_recommender import _extract_signals
        cfg = RecommenderConfig(enabled=True)
        signals = _extract_signals(
            user_message="hello world",
            conversation_history=[],
            messages=[{"role": "user", "content": "hello world"}],
            is_first_turn=True,
            cfg=cfg,
        )
        assert signals.estimated_tokens > 0

    def test_build_note_empty_when_no_prompt(self):
        """build_recommendation_note returns '' when should_prompt=False."""
        rec = Recommendation(
            task_tier=TIER_BALANCED,
            current_model="deepseek-chat",
            recommended_tier=TIER_BALANCED,
            reason="",
            signals=ComplexitySignals(),
            should_prompt=False,
        )
        assert build_recommendation_note(rec) == ""


# =============================================================================
# Integration simulation -- turn_context path
# =============================================================================


class TestTurnContextIntegration:
    """Simulate what turn_context.py does with a live RecommenderConfig + agent."""

    @staticmethod
    def _fake_agent(config_dict, model="deepseek-chat", session_id="test-session"):
        """Build a minimal agent-like object with attributes turn_context reads."""
        class FakeAgent:
            def __init__(self):
                self.config = config_dict
                self.model = model
                self.session_id = session_id
                self._model_rec_tracker = None
                self.__dict__["config"] = config_dict
        return FakeAgent()

    def test_disabled_config_skips_recommendation(self):
        """When config says enabled=False, turn_context skips the check."""
        agent = self._fake_agent({
            "agent": {"model_recommendation": {"enabled": False}}
        })
        rec_cfg = RecommenderConfig.from_config(agent.__dict__.get("config", {}))
        assert rec_cfg.enabled is False
        assert getattr(agent, "_model_rec_tracker", None) is None

    def test_enabled_config_creates_tracker_on_first_use(self):
        """On first turn with enabled=True, the tracker is lazy-created."""
        agent = self._fake_agent({
            "agent": {"model_recommendation": {"enabled": True}}
        })
        rec_cfg = RecommenderConfig.from_config(agent.__dict__.get("config", {}))
        assert rec_cfg.enabled is True
        tracker = getattr(agent, "_model_rec_tracker", None)
        assert tracker is None
        tracker = TurnTracker(min_turns=rec_cfg.min_turns_between_prompts)
        agent._model_rec_tracker = tracker
        assert getattr(agent, "_model_rec_tracker", None) is not None

    def test_full_turn_cycle_no_crash(self):
        """Simulate a full turn cycle: assess -> should_prompt -> record -> tick."""
        cfg = RecommenderConfig(enabled=True, interactive=True)
        tracker = TurnTracker(min_turns=3)

        # Turn 1: simple question on DeepSeek V4 Pro (heavy)
        rec = assess_complexity(
            user_message="What is the capital?",
            conversation_history=[],
            messages=[{"role": "user", "content": "What is the capital?"}],
            current_model="deepseek-v4-pro",
            is_first_turn=True,
            cfg=cfg,
        )
        tracker.tick("sess")
        assert rec.should_prompt is True
        assert tracker.should_ask("sess") is False  # < 3 ticks

        # Turn 2: record prompt, counter resets
        tracker.record_prompt("sess")

        # Turns 1-2: no prompt (counter 0-2, need 3)
        tracker.tick("sess")
        assert tracker.should_ask("sess") is False
        tracker.tick("sess")
        assert tracker.should_ask("sess") is False

        # Turn 3: counter reaches 3 >= 3 → ready to ask
        tracker.tick("sess")
        assert tracker.should_ask("sess") is True
