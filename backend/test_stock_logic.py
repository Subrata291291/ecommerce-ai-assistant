
import pytest
from fastapi.testclient import TestClient

from app.api import (
    detect_stock_intent,
    classify_variation_stock,
    build_stock_answer,
)
from app.main import app


client = TestClient(app)


@pytest.fixture
def sample_products():
    return [
        {
            "name": "Test Back Cover A",
            "price": 999,
            "variations": [
                {
                    "stock_status": "instock",
                    "is_available": True,
                    "attributes": [
                        {"name": "Color", "option": "Black"}
                    ],
                },
                {
                    "stock_status": "outofstock",
                    "is_available": False,
                    "attributes": [
                        {"name": "Color", "option": "Blue"}
                    ],
                },
                {
                    "stock_status": "instock",
                    "is_available": False,
                    "attributes": [
                        {"name": "Color", "option": "Red"}
                    ],
                },
            ],
        },
        {
            "name": "Test Back Cover B",
            "price": 1299,
            "variations": [
                {
                    "stock_status": "instock",
                    "is_available": True,
                    "attributes": [
                        {"name": "Color", "option": "White"}
                    ],
                }
            ],
        },
    ]


# 1. Intent detection

@pytest.mark.parametrize(
    "message, expected",
    [
        ("Which colors are available?", "in_stock"),
        ("Show products in stock", "in_stock"),
        ("Which colors are out of stock?", "out_of_stock"),
        ("Show sold out products", "out_of_stock"),
        ("Hello, how are you?", None),
    ],
)
def test_detect_stock_intent(message, expected):
    assert detect_stock_intent(message) == expected


# 2. Variation stock classification

@pytest.mark.parametrize(
    "variation, expected",
    [
        (
            {"stock_status": "instock", "is_available": True},
            "in_stock",
        ),
        (
            {"stock_status": "outofstock", "is_available": False},
            "out_of_stock",
        ),
        (
            {"stock_status": "onbackorder", "is_available": False},
            "on_backorder",
        ),
        (
            {"stock_status": "instock", "is_available": False},
            "unknown",
        ),
        (
            {"stock_status": "outofstock", "is_available": True},
            "unknown",
        ),
        (
            {"stock_status": None, "is_available": None},
            "unknown",
        ),
    ],
)
def test_classify_variation_stock(variation, expected):
    assert classify_variation_stock(variation) == expected


# 3. Available variations

def test_build_available_stock_answer(sample_products):
    answer, matched = build_stock_answer(
        sample_products,
        "in_stock",
    )

    assert len(matched) == 2
    assert "Black" in answer
    assert "White" in answer
    assert "Blue" not in answer
    assert "Red" not in answer


# 4. Out-of-stock variations

def test_build_out_of_stock_answer(sample_products):
    answer, matched = build_stock_answer(
        sample_products,
        "out_of_stock",
    )

    assert len(matched) == 1
    assert "Blue" in answer
    assert "Black" not in answer
    assert "White" not in answer


# 5. Unknown variations must not be included

def test_unknown_variations_are_excluded(sample_products):
    answer, matched = build_stock_answer(
        sample_products,
        "in_stock",
    )

    assert "Red" not in answer
    assert "unknown or conflicting stock information" in answer.lower()


# 6. Empty product results

def test_empty_product_results():
    answer, matched = build_stock_answer(
        [],
        "out_of_stock",
    )

    assert matched == []
    assert "all checked variations are in stock" not in answer.lower()


# 7. API stock response

def test_chat_api_stock_response(monkeypatch, sample_products):
    monkeypatch.setattr(
        "app.api.retrieve_catalog_products",
        lambda q, limit, colour_filter=None: sample_products,
    )

    response = client.post(
        "/api/chat",
        json={
            "message": "Which test back cover colors are available?"
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["success"] is True
    assert data["stock_intent"] == "in_stock"
    assert data["product_count"] == 2
    assert data["matching_stock_product_count"] == 2
    assert "Black" in data["answer"]


# 8. Non-stock questions must still use Groq

def test_non_stock_question_uses_llm(monkeypatch):
    monkeypatch.setattr(
        "app.api.retrieve_catalog_products",
        lambda q, limit, colour_filter=None: [],
    )

    monkeypatch.setattr(
        "app.api.generate_response",
        lambda message, products: "Mocked Groq response",
    )

    response = client.post(
        "/api/chat",
        json={"message": "Hello, how are you?"},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["success"] is True
    assert data["answer"] == "Mocked Groq response"
    assert "stock_intent" not in data
