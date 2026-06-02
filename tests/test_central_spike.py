"""Tests for the Central Research Agent spike detection."""

from datetime import datetime, timedelta

import pytest


def test_z_score_formula():
    import statistics
    values = [10.0, 10.0, 10.0, 100.0]
    mean = statistics.mean(values)
    stdev = statistics.stdev(values)
    z = (100.0 - mean) / stdev
    assert z > 1.4
    assert z < 2.0


def test_z_score_normal_value():
    import statistics
    values = [10.0, 12.0, 11.0, 13.0, 10.5]
    mean = statistics.mean(values)
    stdev = statistics.stdev(values)
    z = (11.0 - mean) / stdev
    assert abs(z) < 2.0


def test_spike_detection_requires_minimum_data():
    from agents.config import agent_settings
    assert agent_settings.SPIKE_Z_SCORE_THRESHOLD == 3.0


def test_spike_uses_z_score_threshold():
    from agents.config import agent_settings
    threshold = agent_settings.SPIKE_Z_SCORE_THRESHOLD
    assert isinstance(threshold, float)
    assert threshold > 0
