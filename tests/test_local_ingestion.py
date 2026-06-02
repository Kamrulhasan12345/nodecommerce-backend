"""Tests for the Local Seller Agent ingestion module."""

from datetime import datetime, timedelta

import pytest
from agents.local.ingestion import parse_seller_request


def test_parse_english_text_with_sku_and_qty():
    result = parse_seller_request("node1", "need 100 units of SKU-123 from 2026-06-01 to 2026-06-15")
    assert result.node_id == "node1"
    assert result.parsed_sku is not None
    assert result.parsed_qty == 100.0
    assert result.source == "text"
    assert result.parsed_sku != ""
    assert result.confidence > 0.5


def test_parse_with_product_label():
    result = parse_seller_request("node2", "product: RICE-001 quantity 500 kg")
    assert result.parsed_qty == 500.0
    assert "RICE" in (result.parsed_sku or "")
    assert result.confidence > 0.5


def test_parse_with_item_label():
    result = parse_seller_request("node3", "item: WHEAT-002 need 200")
    assert result.parsed_qty == 200.0
    assert result.confidence > 0.5


def test_parse_with_pcs_label():
    result = parse_seller_request("node4", "want 50 pcs of SKU-ABC")
    assert result.parsed_qty == 50.0


def test_parse_bengali_mixed_text():
    result = parse_seller_request(
        "node5",
        "আমার SKU-123 দরকার ১০০ ইউনিট",
        source="voice",
    )
    assert result.source == "voice"
    assert result.parsed_sku is not None
    assert result.parsed_sku != ""
    assert result.confidence >= 0.3


def test_parse_empty_input():
    result = parse_seller_request("node6", "")
    assert result.parsed_sku is None
    assert result.parsed_qty is None
    assert result.confidence == 0.3
    assert result.source == "text"


def test_parse_only_sku():
    result = parse_seller_request("node7", "SKU-TEST-001")
    assert result.parsed_sku is not None
    assert result.parsed_qty is None


def test_parse_only_qty():
    result = parse_seller_request("node8", "need 50")
    assert result.parsed_qty == 50.0
    assert result.parsed_sku is None


def test_parse_extracts_dates():
    result = parse_seller_request("node9", "from 2026-07-01 to 2026-07-15 need 200 of PROD-1")
    assert result.valid_from is not None
    assert result.valid_to is not None
    assert result.valid_from < result.valid_to
    if result.valid_from and result.valid_to:
        diff = (result.valid_to - result.valid_from).days
        assert diff == 14


def test_parse_only_from_date_sets_default_duration():
    result = parse_seller_request("node10", "from 2026-08-01 need PROD-2 qty 100")
    assert result.valid_from is not None
    assert result.valid_to is not None
    if result.valid_from and result.valid_to:
        diff = (result.valid_to - result.valid_from).days
        assert diff == 7


def test_parse_only_to_date_sets_default_duration():
    result = parse_seller_request("node11", "until 2026-09-01 qty 300 sku XYZ")
    assert result.valid_from is not None
    assert result.valid_to is not None
    if result.valid_from and result.valid_to:
        diff = (result.valid_to - result.valid_from).days
        assert diff == 7


def test_parse_no_dates_defaults_now_plus_7():
    result = parse_seller_request("node12", "50 units of FISH-001")
    assert result.valid_from is not None
    assert result.valid_to is not None
    if result.valid_from and result.valid_to:
        diff = (result.valid_to - result.valid_from).days
        assert diff == 7
    assert result.parsed_qty == 50.0


def test_parse_form_source():
    result = parse_seller_request("node13", "sku: FORM-001 qty: 75", source="form")
    assert result.source == "form"
    assert result.parsed_qty == 75.0
