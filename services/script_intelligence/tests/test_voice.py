"""Unit tests for Sneha's Voice OS models, persistence, tone modes, and prompt builder."""

from pathlib import Path

from script_intelligence.voice import (
    build_voice_prompt_block,
    default_sneha_voice_profile,
    default_sneha_voice_samples,
    load_voice_os,
    save_voice_os_files,
)


def test_default_voice_os_round_trip(tmp_path: Path):
    profile = default_sneha_voice_profile()
    samples = default_sneha_voice_samples()

    assert profile.slug == "sneha"
    assert len(samples) == 6
    assert set(profile.pillar_registers.keys()) == {
        "business_audit",
        "app_audit",
        "growth_in_the_wild",
        "data",
        "ai",
        "personal",
    }
    assert set(profile.tone_modes.keys()) == {
        "personal_reflective",
        "conversational_storyteller",
        "calm_authoritative",
        "over_the_shoulder_demo",
        "playful_trojan_horse",
    }

    j_path, m_path = save_voice_os_files(profile, samples, tmp_path)
    assert j_path.exists()
    assert m_path.exists()

    loaded_profile, loaded_samples = load_voice_os(tmp_path)
    assert loaded_profile.slug == profile.slug
    assert loaded_profile.banned_phrases == profile.banned_phrases
    assert len(loaded_samples) == 6
    assert {s.sample_key for s in loaded_samples} == {
        "toronto_intro_vo",
        "ai_four_bets",
        "steal_from_apps_phone_numbers",
        "vu_forno_phone_numbers",
        "apple_wifi_two_users_vo",
        "agatha_christie_house_of_cards_vo",
    }

    md = m_path.read_text(encoding="utf-8")
    assert "# Voice OS — Sneha Mehrin" in md
    assert "## Tone Modes (How You Want to Sound)" in md
    assert "first hello" in md
    assert "vu_forno_phone_numbers" in md


def test_build_voice_prompt_block_prioritizes_pillar_and_tone():
    profile = default_sneha_voice_profile()
    samples = default_sneha_voice_samples()

    block = build_voice_prompt_block(
        profile,
        pillar="personal",
        tone_mode="playful_trojan_horse",
        samples=samples,
        max_samples=2,
    )
    assert "PILLAR REGISTER (personal):" in block
    assert "TONE MODE (playful_trojan_horse" in block
    assert "NEVER USE (banned phrases/jargon):" in block
    assert "first touchpoint" in block
    # Sample matching BOTH pillar + tone_mode MUST appear first
    agatha_idx = block.index("Agatha Christie")
    assert agatha_idx < block.index("Sample 2")
