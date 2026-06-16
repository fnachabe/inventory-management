from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime, timedelta
import uuid
from mock_data import inventory_items, orders, demand_forecasts, backlog_items, spending_summary, monthly_spending, category_spending, recent_transactions, purchase_orders, restock_orders

app = FastAPI(title="Factory Inventory Management System")

# Quarter mapping for date filtering
QUARTER_MAP = {
    'Q1-2025': ['2025-01', '2025-02', '2025-03'],
    'Q2-2025': ['2025-04', '2025-05', '2025-06'],
    'Q3-2025': ['2025-07', '2025-08', '2025-09'],
    'Q4-2025': ['2025-10', '2025-11', '2025-12']
}

# Fixed restocking delivery lead times (in days) per warehouse. Default applies
# to any warehouse not explicitly listed.
WAREHOUSE_LEAD_TIMES = {
    'San Francisco': 7,
    'London': 14,
    'Tokyo': 21
}
DEFAULT_LEAD_TIME_DAYS = 14

def lead_time_for(warehouse: Optional[str]) -> int:
    """Return the fixed delivery lead time (days) for a warehouse."""
    return WAREHOUSE_LEAD_TIMES.get(warehouse, DEFAULT_LEAD_TIME_DAYS)

def filter_by_month(items: list, month: Optional[str]) -> list:
    """Filter items by month/quarter based on order_date field"""
    if not month or month == 'all':
        return items

    if month.startswith('Q'):
        # Handle quarters
        if month in QUARTER_MAP:
            months = QUARTER_MAP[month]
            return [item for item in items if any(m in item.get('order_date', '') for m in months)]
    else:
        # Direct month match
        return [item for item in items if month in item.get('order_date', '')]

    return items

def apply_filters(items: list, warehouse: Optional[str] = None, category: Optional[str] = None,
                 status: Optional[str] = None) -> list:
    """Apply common filters to a list of items"""
    filtered = items

    if warehouse and warehouse != 'all':
        filtered = [item for item in filtered if item.get('warehouse') == warehouse]

    if category and category != 'all':
        filtered = [item for item in filtered if item.get('category', '').lower() == category.lower()]

    if status and status != 'all':
        filtered = [item for item in filtered if item.get('status', '').lower() == status.lower()]

    return filtered

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Data models
class InventoryItem(BaseModel):
    id: str
    sku: str
    name: str
    category: str
    warehouse: str
    quantity_on_hand: int
    reorder_point: int
    unit_cost: float
    location: str
    last_updated: str

class Order(BaseModel):
    id: str
    order_number: str
    customer: str
    items: List[dict]
    status: str
    order_date: str
    expected_delivery: str
    total_value: float
    actual_delivery: Optional[str] = None
    warehouse: Optional[str] = None
    category: Optional[str] = None

class DemandForecast(BaseModel):
    id: str
    item_sku: str
    item_name: str
    current_demand: int
    forecasted_demand: int
    trend: str
    period: str

class BacklogItem(BaseModel):
    id: str
    order_id: str
    item_sku: str
    item_name: str
    quantity_needed: int
    quantity_available: int
    days_delayed: int
    priority: str
    has_purchase_order: Optional[bool] = False

class PurchaseOrder(BaseModel):
    id: str
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    status: str
    created_date: str
    notes: Optional[str] = None

class CreatePurchaseOrderRequest(BaseModel):
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    notes: Optional[str] = None

# --- Restocking models ---
class RestockRecommendationItem(BaseModel):
    item_sku: str
    item_name: str
    warehouse: str
    current_demand: int
    forecasted_demand: int
    shortfall: int            # forecasted_demand - current_demand (demand growth)
    unit_cost: float
    quantity: int             # order quantity = full forecasted_demand
    line_cost: float          # quantity * unit_cost
    lead_time_days: int

class RestockRecommendations(BaseModel):
    budget: float
    total_cost: float
    remaining_budget: float
    item_count: int
    recommended: List[RestockRecommendationItem]
    excluded: List[RestockRecommendationItem]

class RestockOrderItem(BaseModel):
    sku: str
    name: str
    quantity: int
    unit_cost: float
    warehouse: str
    lead_time_days: int
    expected_delivery: str
    line_total: float

class RestockOrder(BaseModel):
    id: str
    order_number: str
    order_date: str
    status: str = "Submitted"
    items: List[RestockOrderItem]
    total_value: float
    lead_time_days: int       # max across items
    expected_delivery: str    # order_date + max lead time

class CreateRestockOrderRequest(BaseModel):
    budget: float
    item_skus: List[str]

# API endpoints
@app.get("/")
def root():
    return {"message": "Factory Inventory Management System API", "version": "1.0.0"}

@app.get("/api/inventory", response_model=List[InventoryItem])
def get_inventory(
    warehouse: Optional[str] = None,
    category: Optional[str] = None
):
    """Get all inventory items with optional filtering"""
    return apply_filters(inventory_items, warehouse, category)

@app.get("/api/inventory/{item_id}", response_model=InventoryItem)
def get_inventory_item(item_id: str):
    """Get a specific inventory item"""
    item = next((item for item in inventory_items if item["id"] == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return item

@app.get("/api/orders", response_model=List[Order])
def get_orders(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get all orders with optional filtering"""
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)
    return filtered_orders

@app.get("/api/orders/{order_id}", response_model=Order)
def get_order(order_id: str):
    """Get a specific order"""
    order = next((order for order in orders if order["id"] == order_id), None)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order

@app.get("/api/demand", response_model=List[DemandForecast])
def get_demand_forecasts():
    """Get demand forecasts"""
    return demand_forecasts

@app.get("/api/backlog", response_model=List[BacklogItem])
def get_backlog():
    """Get backlog items with purchase order status"""
    # Add has_purchase_order flag to each backlog item
    result = []
    for item in backlog_items:
        item_dict = dict(item)
        # Check if this backlog item has a purchase order
        has_po = any(po["backlog_item_id"] == item["id"] for po in purchase_orders)
        item_dict["has_purchase_order"] = has_po
        result.append(item_dict)
    return result

@app.get("/api/dashboard/summary")
def get_dashboard_summary(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get summary statistics for dashboard with optional filtering"""
    # Filter inventory
    filtered_inventory = apply_filters(inventory_items, warehouse, category)

    # Filter orders
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)

    total_inventory_value = sum(item["quantity_on_hand"] * item["unit_cost"] for item in filtered_inventory)
    low_stock_items = len([item for item in filtered_inventory if item["quantity_on_hand"] <= item["reorder_point"]])
    pending_orders = len([order for order in filtered_orders if order["status"] in ["Processing", "Backordered"]])
    total_backlog_items = len(backlog_items)

    return {
        "total_inventory_value": round(total_inventory_value, 2),
        "low_stock_items": low_stock_items,
        "pending_orders": pending_orders,
        "total_backlog_items": total_backlog_items,
        "total_orders_value": sum(order["total_value"] for order in filtered_orders)
    }

@app.get("/api/spending/summary")
def get_spending_summary():
    """Get spending summary statistics"""
    return spending_summary

@app.get("/api/spending/monthly")
def get_monthly_spending():
    """Get monthly spending breakdown"""
    return monthly_spending

@app.get("/api/spending/categories")
def get_category_spending():
    """Get spending by category"""
    return category_spending

@app.get("/api/spending/transactions")
def get_recent_transactions():
    """Get recent transactions"""
    return recent_transactions

@app.get("/api/reports/quarterly")
def get_quarterly_reports():
    """Get quarterly performance reports"""
    # Calculate quarterly statistics from orders
    quarters = {}

    for order in orders:
        order_date = order.get('order_date', '')
        # Determine quarter
        if '2025-01' in order_date or '2025-02' in order_date or '2025-03' in order_date:
            quarter = 'Q1-2025'
        elif '2025-04' in order_date or '2025-05' in order_date or '2025-06' in order_date:
            quarter = 'Q2-2025'
        elif '2025-07' in order_date or '2025-08' in order_date or '2025-09' in order_date:
            quarter = 'Q3-2025'
        elif '2025-10' in order_date or '2025-11' in order_date or '2025-12' in order_date:
            quarter = 'Q4-2025'
        else:
            continue

        if quarter not in quarters:
            quarters[quarter] = {
                'quarter': quarter,
                'total_orders': 0,
                'total_revenue': 0,
                'delivered_orders': 0,
                'avg_order_value': 0
            }

        quarters[quarter]['total_orders'] += 1
        quarters[quarter]['total_revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            quarters[quarter]['delivered_orders'] += 1

    # Calculate averages and fulfillment rate
    result = []
    for q, data in quarters.items():
        if data['total_orders'] > 0:
            data['avg_order_value'] = round(data['total_revenue'] / data['total_orders'], 2)
            data['fulfillment_rate'] = round((data['delivered_orders'] / data['total_orders']) * 100, 1)
        result.append(data)

    # Sort by quarter
    result.sort(key=lambda x: x['quarter'])
    return result

@app.get("/api/reports/monthly-trends")
def get_monthly_trends():
    """Get month-over-month trends"""
    months = {}

    for order in orders:
        order_date = order.get('order_date', '')
        if not order_date:
            continue

        # Extract month (format: YYYY-MM-DD)
        month = order_date[:7]  # Gets YYYY-MM

        if month not in months:
            months[month] = {
                'month': month,
                'order_count': 0,
                'revenue': 0,
                'delivered_count': 0
            }

        months[month]['order_count'] += 1
        months[month]['revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            months[month]['delivered_count'] += 1

    # Convert to list and sort
    result = list(months.values())
    result.sort(key=lambda x: x['month'])
    return result

# --- Restocking endpoints ---
def _build_candidates(warehouse: Optional[str] = None) -> list:
    """Build priced restock candidates from the demand forecast.

    Each candidate orders the FULL forecasted demand. Items are ranked by
    shortfall (forecasted_demand - current_demand) descending so the most
    under-supplied items are funded first. Cross-references nothing else —
    cost and warehouse live on the enriched forecast records.
    """
    candidates = []
    for f in demand_forecasts:
        if warehouse and warehouse != 'all' and f.get('warehouse') != warehouse:
            continue
        quantity = f['forecasted_demand']
        unit_cost = f.get('unit_cost', 0.0)
        wh = f.get('warehouse', '')
        candidates.append({
            'item_sku': f['item_sku'],
            'item_name': f['item_name'],
            'warehouse': wh,
            'current_demand': f['current_demand'],
            'forecasted_demand': f['forecasted_demand'],
            'shortfall': f['forecasted_demand'] - f['current_demand'],
            'unit_cost': unit_cost,
            'quantity': quantity,
            'line_cost': round(quantity * unit_cost, 2),
            'lead_time_days': lead_time_for(wh)
        })
    # Rank by largest shortfall first; tiebreak on line_cost then SKU for stable ordering
    candidates.sort(key=lambda c: (-c['shortfall'], c['line_cost'], c['item_sku']))
    return candidates

@app.get("/api/restocking/recommendations", response_model=RestockRecommendations)
def get_restock_recommendations(budget: float = 0, warehouse: Optional[str] = None):
    """Recommend forecast items to restock within a budget.

    Greedy skip-and-continue: walk candidates by shortfall desc and include each
    item whose line cost still fits the remaining budget, so a cheaper lower-ranked
    item can still be funded after a pricier one is skipped.
    """
    candidates = _build_candidates(warehouse)

    recommended = []
    excluded = []
    total_cost = 0.0
    for c in candidates:
        if total_cost + c['line_cost'] <= budget:
            recommended.append(c)
            total_cost = round(total_cost + c['line_cost'], 2)
        else:
            excluded.append(c)

    return {
        'budget': budget,
        'total_cost': total_cost,
        'remaining_budget': round(budget - total_cost, 2),
        'item_count': len(recommended),
        'recommended': recommended,
        'excluded': excluded
    }

def _next_restock_order_number() -> str:
    """Generate the next RST-YYYY-NNNN number via a max-suffix scan."""
    year = datetime.now().year
    max_suffix = 0
    for o in restock_orders:
        num = o.get('order_number', '')
        # Expected format: RST-<year>-<NNNN>
        parts = num.split('-')
        if len(parts) == 3 and parts[0] == 'RST' and parts[2].isdigit():
            max_suffix = max(max_suffix, int(parts[2]))
    return f"RST-{year}-{max_suffix + 1:04d}"

@app.post("/api/restocking/orders", response_model=RestockOrder, status_code=201)
def create_restock_order(request: CreateRestockOrderRequest):
    """Create a restock order from a list of forecast SKUs.

    The server re-derives quantity (full forecasted demand), unit cost, warehouse,
    and lead time from the forecast so the client cannot mis-price the order.
    """
    if not request.item_skus:
        raise HTTPException(status_code=400, detail="No items provided for the restock order")

    forecast_by_sku = {f['item_sku']: f for f in demand_forecasts}
    now = datetime.now()
    order_date = now.replace(microsecond=0).isoformat()

    items = []
    total_value = 0.0
    max_lead = 0
    for sku in request.item_skus:
        f = forecast_by_sku.get(sku)
        if not f:
            raise HTTPException(status_code=400, detail=f"Unknown forecast SKU: {sku}")
        quantity = f['forecasted_demand']
        unit_cost = f.get('unit_cost', 0.0)
        wh = f.get('warehouse', '')
        lead = lead_time_for(wh)
        line_total = round(quantity * unit_cost, 2)
        item_delivery = (now + timedelta(days=lead)).replace(microsecond=0).isoformat()
        items.append({
            'sku': sku,
            'name': f['item_name'],
            'quantity': quantity,
            'unit_cost': unit_cost,
            'warehouse': wh,
            'lead_time_days': lead,
            'expected_delivery': item_delivery,
            'line_total': line_total
        })
        total_value = round(total_value + line_total, 2)
        max_lead = max(max_lead, lead)

    order = {
        'id': str(uuid.uuid4()),
        'order_number': _next_restock_order_number(),
        'order_date': order_date,
        'status': 'Submitted',
        'items': items,
        'total_value': total_value,
        'lead_time_days': max_lead,
        'expected_delivery': (now + timedelta(days=max_lead)).replace(microsecond=0).isoformat()
    }
    restock_orders.append(order)
    return order

@app.get("/api/restocking/orders", response_model=List[RestockOrder])
def get_restock_orders():
    """Get all submitted restock orders (in-memory; resets on server restart)."""
    return restock_orders

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
