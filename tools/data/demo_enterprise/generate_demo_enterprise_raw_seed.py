from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modeling.training.portable_paths import portable_path  # noqa: E402
from tools.data.demo_enterprise.generate_demo_enterprise_seed import (  # noqa: E402
    BRANDS,
    CATEGORIES,
    DEFAULT_OUTPUT,
    PRODUCTS,
    REGIONS,
    STORES,
    TIERS,
    generate_dataset,
)

DEFAULT_RAW_OUTPUT = ROOT / "runtime" / "demo_enterprise" / "generated" / "raw"
DEFAULT_ANOMALY_MANIFEST = (
    ROOT / "datasets" / "demo_enterprise" / "manifests" / "anomaly_scenarios.json"
)


def ensure_raw_dirs(output_dir: Path) -> None:
    for name in ["csv", "manifests"]:
        (output_dir / name).mkdir(parents=True, exist_ok=True)


def write_csv(table_name: str, rows: list[dict[str, object]], output_dir: Path) -> None:
    if not rows:
        return
    path = output_dir / "csv" / f"{table_name}.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def _month_key(value: str) -> str:
    return value[:7]


def _build_lookup(payload: list[dict[str, object]], key_field: str) -> dict[object, dict[str, object]]:
    return {row[key_field]: row for row in payload}


def _load_scenario_manifest() -> dict[str, object]:
    return json.loads(DEFAULT_ANOMALY_MANIFEST.read_text(encoding="utf-8"))


def build_raw_seed_bundle(
    *,
    output_dir: Path = DEFAULT_RAW_OUTPUT,
    start_month: date = date(2025, 3, 1),
    months: int = 24,
    seed: int = 42,
) -> dict[str, object]:
    ensure_raw_dirs(output_dir)
    analytics = generate_dataset(start_month, months, seed)

    region_by_id = {row["region_id"]: row for row in REGIONS}
    brand_by_id = {row["brand_id"]: row for row in BRANDS}
    category_by_id = {row["category_id"]: row for row in CATEGORIES}
    channel_by_id = _build_lookup(analytics["dim_channel"], "channel_id")
    tier_by_id = {row["member_tier_id"]: row for row in TIERS}
    campaign_by_id = _build_lookup(analytics["dim_campaign"], "campaign_id")
    product_by_id = _build_lookup(analytics["dim_product_sku"], "sku_id")
    order_by_id = _build_lookup(analytics["fact_sales_order"], "order_id")

    raw_org_store: list[dict[str, object]] = []
    for store in STORES:
        region = region_by_id[store.region_id]
        raw_org_store.append(
            {
                "store_pk": store.store_id,
                "store_code": store.store_code,
                "store_name": store.store_name,
                "region_name": region["region_name"],
                "city_name": store.city_name,
                "store_category": store.store_type,
                "open_dt": "2023-01-01",
                "headcount": store.employee_count,
                "rent_amt": round(store.monthly_rent_amount, 2),
            }
        )

    raw_product_master: list[dict[str, object]] = []
    incomplete_product_master_count = 0
    for product in PRODUCTS:
        brand = brand_by_id[product["brand_id"]]
        category = category_by_id[product["category_id"]]
        row = {
            "sku_pk": product["sku_id"],
            "sku_code": product["sku_code"],
            "spu_code": product["spu_code"],
            "product_title": product["product_name"],
            "brand_name": brand["brand_name"],
            "cate_lv1_nm": category["category_level_1"],
            "cate_lv2_nm": category["category_level_2"],
            "color_nm": product["color_name"],
            "size_nm": product["size_name"],
            "listed_dt": product["launch_date"],
            "std_cost_amt": round(float(product["standard_cost_amount"]), 2),
            "sale_tag_price": round(float(product["list_price"]), 2),
        }
        if product["sku_id"] == 3001:
            row["cate_lv2_nm"] = ""
            incomplete_product_master_count += 1
        if product["sku_id"] == 2002:
            row["brand_name"] = ""
            incomplete_product_master_count += 1
        raw_product_master.append(row)

    raw_member_profile: list[dict[str, object]] = []
    duplicate_member_codes = 0
    duplicated_code = "MEM-DUP-0001"
    for customer in analytics["dim_customer"]:
        tier = tier_by_id[customer["member_tier_id"]]
        member_code = customer["customer_code"]
        if customer["customer_id"] in {8, 108}:
            member_code = duplicated_code
            duplicate_member_codes += 1
        raw_member_profile.append(
            {
                "member_pk": customer["customer_id"],
                "member_code": member_code,
                "registered_dt": customer["register_date"],
                "city_nm": customer["city_name"],
                "gender_cd": customer["gender"],
                "age_band_cd": customer["age_band"],
                "source_channel_nm": customer["acquisition_channel"],
                "tier_nm": tier["tier_name"],
                "lifecycle_tag": customer["lifecycle_stage"],
                "vip_flag": customer["is_vip"],
            }
        )

    missing_campaign_codes = 0
    raw_order_header: list[dict[str, object]] = []
    for order in analytics["fact_sales_order"]:
        channel = channel_by_id[order["channel_id"]]
        marketing_code = ""
        if order["campaign_id"]:
            campaign = campaign_by_id.get(order["campaign_id"])
            marketing_code = campaign["campaign_code"] if campaign else ""
            if order["order_id"] % 19 == 0:
                marketing_code = ""
                missing_campaign_codes += 1
        raw_order_header.append(
            {
                "order_pk": order["order_id"],
                "order_no": order["order_no"],
                "biz_dt": order["order_date"],
                "biz_ts": order["order_timestamp"],
                "shop_pk": order["store_id"],
                "sales_channel_nm": channel["channel_name"],
                "member_pk": order["customer_id"],
                "marketing_act_cd": marketing_code,
                "order_status_cd": order["order_status"],
                "pay_status_cd": order["payment_status"],
                "deliver_mode_cd": order["fulfillment_type"],
                "gross_amt": order["gross_sales_amount"],
                "discount_amt": order["discount_amount"],
                "coupon_amt": order["coupon_amount"],
                "freight_amt": order["shipping_fee_amount"],
                "net_paid_amt": order["net_sales_amount"],
                "vat_amt": order["tax_amount"],
            }
        )

    raw_order_line: list[dict[str, object]] = []
    apparel_cost_spike_lines = 0
    campaign_high_sales_low_margin_lines = 0
    marketplace_refund_lines = 0
    for line in analytics["fact_sales_order_item"]:
        order = order_by_id[line["order_id"]]
        product = product_by_id[line["sku_id"]]
        category = category_by_id[product["category_id"]]
        order_month = _month_key(order["order_date"])
        order_channel_name = channel_by_id[order["channel_id"]]["channel_name"]
        purchase_cost = float(line["purchase_cost_amount"])
        standard_cost = float(line["standard_cost_amount"])
        net_sales = float(line["item_net_sales_amount"])
        gross_profit = float(line["gross_profit_amount"])

        if order_month in {"2025-11", "2025-12"} and category["category_level_1"] == "服饰" and order["store_id"] in {101, 102}:
            apparel_cost_spike_lines += 1
        if order_month == "2025-11" and order["campaign_id"] == 501 and line["order_item_id"] % 17 == 0:
            purchase_cost = round(max(purchase_cost, net_sales * 0.91), 2)
            gross_profit = round(net_sales - purchase_cost, 2)
        if order_month == "2026-01" and order_channel_name == "电商平台" and line["is_refunded"]:
            marketplace_refund_lines += 1
        gp_rate = round(gross_profit / net_sales, 4) if net_sales else 0.0
        if order_month == "2025-11" and order["campaign_id"] == 501 and gp_rate < 0.2:
            campaign_high_sales_low_margin_lines += 1

        raw_order_line.append(
            {
                "order_line_pk": line["order_item_id"],
                "order_pk": line["order_id"],
                "sku_pk": line["sku_id"],
                "qty": line["qty"],
                "tag_price_amt": line["list_price"],
                "deal_price_amt": line["sale_price"],
                "line_discount_amt": line["item_discount_amount"],
                "line_coupon_amt": line["item_coupon_amount"],
                "net_sales_amt": line["item_net_sales_amount"],
                "std_cost_amt": round(standard_cost, 2),
                "buy_cost_amt": round(purchase_cost, 2),
                "gp_amt": gross_profit,
                "gp_rate": gp_rate,
                "refunded_flag": line["is_refunded"],
                "returned_flag": line["is_returned"],
            }
        )

    raw_inventory_daily: list[dict[str, object]] = []
    inventory_backlog_rows = 0
    for snapshot in analytics["fact_inventory_snapshot"]:
        product = product_by_id[snapshot["sku_id"]]
        category = category_by_id[product["category_id"]]
        snapshot_month = _month_key(snapshot["snapshot_date"])
        if (
            snapshot_month == "2026-02"
            and category["category_level_1"] == "美妆"
            and snapshot["store_id"] == 401
            and int(snapshot["stock_age_days"]) >= 120
        ):
            inventory_backlog_rows += 1
        raw_inventory_daily.append(
            {
                "inventory_snapshot_pk": snapshot["snapshot_id"],
                "snapshot_dt": snapshot["snapshot_date"],
                "shop_pk": snapshot["store_id"],
                "sku_pk": snapshot["sku_id"],
                "onhand_qty": snapshot["on_hand_qty"],
                "reserved_qty": snapshot["reserved_qty"],
                "available_qty": snapshot["available_qty"],
                "inventory_cost_amt": snapshot["inventory_cost_amount"],
                "ageing_days": snapshot["stock_age_days"],
                "safe_stock_qty": snapshot["safety_stock_qty"],
            }
        )

    raw_marketing_touch: list[dict[str, object]] = []
    for touch in analytics["fact_marketing_touchpoint"]:
        channel = channel_by_id[touch["channel_id"]]
        campaign_code = ""
        if touch["campaign_id"]:
            campaign = campaign_by_id.get(touch["campaign_id"])
            campaign_code = campaign["campaign_code"] if campaign else ""
        raw_marketing_touch.append(
            {
                "touch_pk": touch["touchpoint_id"],
                "campaign_cd": campaign_code,
                "member_pk": touch["customer_id"],
                "touch_dt": touch["touch_date"],
                "channel_nm": channel["channel_name"],
                "touch_type_nm": touch["touch_type"],
                "spend_amt": touch["cost_amount"],
                "converted_flag": touch["conversion_flag"],
            }
        )

    raw_service_case: list[dict[str, object]] = []
    complaint_spike_cases = 0
    for case in analytics["fact_service_ticket"]:
        channel = channel_by_id[case["channel_id"]]
        case_month = _month_key(case["ticket_date"])
        if case_month == "2026-01" and channel["channel_name"] == "电商平台" and case["is_complaint"]:
            complaint_spike_cases += 1
        raw_service_case.append(
            {
                "case_pk": case["ticket_id"],
                "case_dt": case["ticket_date"],
                "shop_pk": case["store_id"],
                "channel_nm": channel["channel_name"],
                "order_pk": case["order_id"],
                "member_pk": case["customer_id"],
                "issue_type_nm": case["issue_type"],
                "severity_cd": case["severity_level"],
                "resolve_hrs": case["resolve_hours"],
                "complaint_flag": case["is_complaint"],
            }
        )

    raw_store_expense_monthly: list[dict[str, object]] = []
    for expense in analytics["fact_store_expense"]:
        raw_store_expense_monthly.append(
            {
                "expense_pk": expense["expense_id"],
                "expense_month": expense["expense_month"],
                "shop_pk": expense["store_id"],
                "fee_type_nm": expense["expense_type"],
                "fee_amt": expense["expense_amount"],
                "fixed_variable_cd": expense["fixed_or_variable"],
            }
        )

    raw_dataset = {
        "raw_org_store": raw_org_store,
        "raw_product_master": raw_product_master,
        "raw_member_profile": raw_member_profile,
        "raw_order_header": raw_order_header,
        "raw_order_line": raw_order_line,
        "raw_inventory_daily": raw_inventory_daily,
        "raw_marketing_touch": raw_marketing_touch,
        "raw_service_case": raw_service_case,
        "raw_store_expense_monthly": raw_store_expense_monthly,
    }

    for table_name, rows in raw_dataset.items():
        write_csv(table_name, rows, output_dir)

    order_counts_by_channel = Counter(row["sales_channel_nm"] for row in raw_order_header)
    anomaly_counts = {
        "cost_spike_apparel_north_lines": apparel_cost_spike_lines,
        "campaign_high_sales_low_margin_lines": campaign_high_sales_low_margin_lines,
        "refund_spike_marketplace_lines": marketplace_refund_lines,
        "inventory_backlog_beauty_west_rows": inventory_backlog_rows,
        "complaint_spike_marketplace_cases": complaint_spike_cases,
        "missing_campaign_codes": missing_campaign_codes,
        "duplicate_member_codes": duplicate_member_codes,
        "incomplete_product_master_fields": incomplete_product_master_count,
    }

    manifest = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "seed": seed,
        "start_month": str(start_month),
        "months": months,
        "source_analytics_output": portable_path(DEFAULT_OUTPUT, root=ROOT),
        "table_counts": {name: len(rows) for name, rows in raw_dataset.items()},
        "order_counts_by_channel": dict(order_counts_by_channel),
        "anomaly_counts": anomaly_counts,
        "scenario_manifest": _load_scenario_manifest(),
        "output_dir": portable_path(output_dir, root=ROOT),
    }
    (output_dir / "manifests" / "raw_seed_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the first demo_enterprise_raw seed dataset.")
    parser.add_argument("--output-dir", default=str(DEFAULT_RAW_OUTPUT))
    parser.add_argument("--start-month", default="2025-03-01")
    parser.add_argument("--months", type=int, default=24)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    payload = build_raw_seed_bundle(
        output_dir=Path(args.output_dir),
        start_month=date.fromisoformat(args.start_month),
        months=args.months,
        seed=args.seed,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
