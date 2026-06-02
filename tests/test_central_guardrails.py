"""Tests for the Central Research Agent guardrails."""

import pytest

from agents.central.guardrails import apply_confidence_cap, validate_multiplier


def test_low_confidence_caps_at_1_2x():
    capped, tier, was_capped = apply_confidence_cap(3.0, 0.3)
    assert capped == 1.2
    assert tier == "low"
    assert was_capped is True


def test_medium_confidence_caps_at_2_0x():
    capped, tier, was_capped = apply_confidence_cap(3.0, 0.6)
    assert capped == 2.0
    assert tier == "medium"
    assert was_capped is True


def test_high_confidence_caps_at_3_0x():
    capped, tier, was_capped = apply_confidence_cap(5.0, 0.9)
    assert capped == 3.0
    assert tier == "high"
    assert was_capped is True


def test_low_confidence_no_cap_needed():
    capped, tier, was_capped = apply_confidence_cap(1.0, 0.3)
    assert capped == 1.0
    assert tier == "low"
    assert was_capped is False


def test_medium_confidence_no_cap_needed():
    capped, tier, was_capped = apply_confidence_cap(1.5, 0.6)
    assert capped == 1.5
    assert tier == "medium"
    assert was_capped is False


def test_high_confidence_no_cap_needed():
    capped, tier, was_capped = apply_confidence_cap(2.5, 0.9)
    assert capped == 2.5
    assert tier == "high"
    assert was_capped is False


def test_boundary_low_medium():
    capped, tier, was_capped = apply_confidence_cap(3.0, 0.4)
    assert tier == "medium"
    assert capped == 2.0


def test_boundary_medium_high():
    capped, tier, was_capped = apply_confidence_cap(3.0, 0.7)
    assert tier == "high"
    assert capped == 3.0
    assert was_capped is False


def test_validate_multiplier_too_low():
    assert validate_multiplier(0.1) is False


def test_validate_multiplier_too_high():
    assert validate_multiplier(10.0) is False


def test_validate_multiplier_valid():
    assert validate_multiplier(1.5) is True


def test_validate_multiplier_at_min():
    assert validate_multiplier(0.5) is True


def test_validate_multiplier_at_max():
    assert validate_multiplier(3.0) is True
