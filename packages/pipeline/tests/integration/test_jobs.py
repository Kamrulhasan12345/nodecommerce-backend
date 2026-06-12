import pytest

pytestmark = pytest.mark.integration


def test_daily_features_imports():
    from pipeline.jobs.daily_features import main
    assert callable(main)


def test_daily_inference_imports():
    from pipeline.jobs.daily_inference import main
    assert callable(main)


def test_weekly_recsys_imports():
    from pipeline.jobs.weekly_recsys import main
    assert callable(main)



