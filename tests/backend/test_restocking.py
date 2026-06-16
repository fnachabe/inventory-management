"""
Tests for restocking API endpoints.
"""
import re

import pytest


# Fixed lead times mirror WAREHOUSE_LEAD_TIMES in server/main.py
WAREHOUSE_LEAD_TIMES = {"San Francisco": 7, "London": 14, "Tokyo": 21}

# Cheapest forecast line cost (SNR-420: 182 * 22.00 = 4004.0) and the full total
CHEAPEST_LINE_COST = 4004.0
ALL_ITEMS_TOTAL = 68488.5
TOTAL_CANDIDATES = 9


class TestRestockRecommendations:
    """Test suite for GET /api/restocking/recommendations."""

    def test_recommendations_structure(self, client):
        """Recommendations response has the expected shape."""
        response = client.get("/api/restocking/recommendations?budget=100000")
        assert response.status_code == 200

        data = response.json()
        for key in ["budget", "total_cost", "remaining_budget",
                    "item_count", "recommended", "excluded"]:
            assert key in data
        assert isinstance(data["recommended"], list)
        assert isinstance(data["excluded"], list)

        item = data["recommended"][0]
        for key in ["item_sku", "item_name", "warehouse", "current_demand",
                    "forecasted_demand", "shortfall", "unit_cost", "quantity",
                    "line_cost", "lead_time_days"]:
            assert key in item
        # Order quantity is the full forecasted demand
        assert item["quantity"] == item["forecasted_demand"]
        # Shortfall is forecasted minus current demand
        assert item["shortfall"] == item["forecasted_demand"] - item["current_demand"]

    def test_recommendations_sorted_by_shortfall_desc(self, client):
        """Recommended items are ranked by largest shortfall first."""
        response = client.get("/api/restocking/recommendations?budget=1000000")
        data = response.json()

        shortfalls = [item["shortfall"] for item in data["recommended"]]
        assert shortfalls == sorted(shortfalls, reverse=True)

    def test_recommendations_within_budget(self, client):
        """Total cost never exceeds the budget."""
        for budget in [5000, 20000, 50000]:
            response = client.get(f"/api/restocking/recommendations?budget={budget}")
            data = response.json()
            assert data["total_cost"] <= budget
            # remaining_budget is consistent with budget - total_cost
            assert abs(data["remaining_budget"] - (budget - data["total_cost"])) < 0.01
            # Sum of recommended line costs equals reported total
            line_sum = sum(item["line_cost"] for item in data["recommended"])
            assert abs(line_sum - data["total_cost"]) < 0.01

    def test_budget_below_cheapest_returns_empty(self, client):
        """A budget below the cheapest item yields no recommendations."""
        response = client.get(
            f"/api/restocking/recommendations?budget={CHEAPEST_LINE_COST - 1}"
        )
        data = response.json()
        assert data["item_count"] == 0
        assert data["recommended"] == []
        assert len(data["excluded"]) == TOTAL_CANDIDATES

    def test_huge_budget_includes_all_candidates(self, client):
        """A very large budget funds every candidate."""
        response = client.get("/api/restocking/recommendations?budget=1000000")
        data = response.json()
        assert data["item_count"] == TOTAL_CANDIDATES
        assert data["excluded"] == []
        assert abs(data["total_cost"] - ALL_ITEMS_TOTAL) < 0.01

    def test_skip_and_continue_funds_cheaper_lower_ranked_item(self, client):
        """When top items don't fit, a cheaper lower-ranked item is still funded."""
        # Cheapest item is 4004; the three highest-shortfall items each cost >5000
        response = client.get(
            f"/api/restocking/recommendations?budget={CHEAPEST_LINE_COST + 100}"
        )
        data = response.json()
        assert data["item_count"] == 1
        assert data["recommended"][0]["line_cost"] == CHEAPEST_LINE_COST

    def test_warehouse_filter_narrows_candidates(self, client):
        """Filtering by warehouse only returns that warehouse's items."""
        response = client.get(
            "/api/restocking/recommendations?budget=1000000&warehouse=San Francisco"
        )
        data = response.json()
        all_items = data["recommended"] + data["excluded"]
        assert len(all_items) == 3  # WDG-001, MTR-304, PSU-501
        for item in all_items:
            assert item["warehouse"] == "San Francisco"

    def test_lead_time_matches_warehouse_map(self, client):
        """Each candidate's lead time matches the warehouse map."""
        response = client.get("/api/restocking/recommendations?budget=1000000")
        data = response.json()
        for item in data["recommended"]:
            expected = WAREHOUSE_LEAD_TIMES.get(item["warehouse"], 14)
            assert item["lead_time_days"] == expected


class TestCreateRestockOrder:
    """Test suite for POST /api/restocking/orders."""

    def test_create_order_success(self, client):
        """Submitting an order returns 201 with a well-formed order."""
        payload = {"budget": 100000, "item_skus": ["WDG-001", "GSK-203"]}
        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 201

        order = response.json()
        assert re.match(r"^RST-\d{4}-\d{4}$", order["order_number"])
        assert order["status"] == "Submitted"
        assert len(order["items"]) == 2
        assert order["id"]

    def test_order_total_value_calculation(self, client):
        """Order total equals the sum of item line totals."""
        payload = {"budget": 100000, "item_skus": ["WDG-001", "CTL-330"]}
        response = client.post("/api/restocking/orders", json=payload)
        order = response.json()

        calculated = sum(item["line_total"] for item in order["items"])
        assert abs(order["total_value"] - calculated) < 0.01
        # Each line total = quantity * unit_cost
        for item in order["items"]:
            assert abs(item["line_total"] - item["quantity"] * item["unit_cost"]) < 0.01

    def test_order_lead_time_is_max_across_items(self, client):
        """Order-level lead time equals the max of its items' lead times."""
        # WDG-001 -> San Francisco (7), CTL-330 -> Tokyo (21)
        payload = {"budget": 100000, "item_skus": ["WDG-001", "CTL-330"]}
        response = client.post("/api/restocking/orders", json=payload)
        order = response.json()

        item_leads = [item["lead_time_days"] for item in order["items"]]
        assert order["lead_time_days"] == max(item_leads)
        assert order["lead_time_days"] == 21
        # Per-item lead times match the warehouse map
        for item in order["items"]:
            assert item["lead_time_days"] == WAREHOUSE_LEAD_TIMES[item["warehouse"]]

    def test_order_expected_delivery_after_order_date(self, client):
        """Expected delivery is later than the order date and has a time component."""
        payload = {"budget": 100000, "item_skus": ["GSK-203"]}
        response = client.post("/api/restocking/orders", json=payload)
        order = response.json()

        assert "T" in order["expected_delivery"]
        assert order["expected_delivery"] > order["order_date"]

    def test_create_order_unknown_sku_returns_400(self, client):
        """An unknown SKU is rejected with 400."""
        payload = {"budget": 100000, "item_skus": ["NOPE-999"]}
        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 400
        assert "detail" in response.json()

    def test_create_order_empty_items_returns_400(self, client):
        """An empty item list is rejected with 400."""
        payload = {"budget": 100000, "item_skus": []}
        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 400

    def test_create_order_missing_fields_returns_422(self, client):
        """Missing required fields trigger Pydantic validation errors."""
        response = client.post("/api/restocking/orders", json={"budget": 100})
        assert response.status_code == 422


class TestRestockOrdersList:
    """Test suite for GET /api/restocking/orders."""

    def test_get_restock_orders_returns_list(self, client):
        """The orders endpoint returns a list."""
        response = client.get("/api/restocking/orders")
        assert response.status_code == 200
        assert isinstance(response.json(), list)

    def test_submitted_order_appears_in_list(self, client):
        """An order created via POST is retrievable via GET (by order_number)."""
        payload = {"budget": 100000, "item_skus": ["FLT-405"]}
        created = client.post("/api/restocking/orders", json=payload).json()

        response = client.get("/api/restocking/orders")
        order_numbers = [o["order_number"] for o in response.json()]
        assert created["order_number"] in order_numbers
