from __future__ import annotations

import argparse
import csv
import json
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from modeling.training.portable_paths import portable_path

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUTPUT = ROOT / "runtime" / "demo_enterprise" / "generated"


@dataclass(frozen=True)
class Store:
    store_id: int
    store_code: str
    store_name: str
    region_id: int
    city_name: str
    store_type: str
    floor_area_sqm: float
    employee_count: int
    monthly_rent_amount: float


REGIONS = [
    {"region_id": 1, "region_code": "NORTH", "region_name": "北区", "region_manager_name": "赵北"},
    {"region_id": 2, "region_code": "EAST", "region_name": "东区", "region_manager_name": "钱东"},
    {"region_id": 3, "region_code": "SOUTH", "region_name": "南区", "region_manager_name": "孙南"},
    {"region_id": 4, "region_code": "WEST", "region_name": "西区", "region_manager_name": "李西"},
]

STORES = [
    Store(101, "BJ-CY", "朝阳旗舰店", 1, "北京", "直营", 860.0, 26, 180000.0),
    Store(102, "BJ-HD", "海淀科技店", 1, "北京", "直营", 620.0, 19, 132000.0),
    Store(201, "SH-PD", "浦东中心店", 2, "上海", "直营", 910.0, 28, 220000.0),
    Store(202, "HZ-BIN", "滨江体验店", 2, "杭州", "加盟", 540.0, 16, 90000.0),
    Store(301, "GZ-THE", "天河形象店", 3, "广州", "直营", 760.0, 23, 150000.0),
    Store(401, "CD-GJ", "高新生活馆", 4, "成都", "直营", 650.0, 20, 108000.0),
]

CHANNELS = [
    {"channel_id": 1, "channel_code": "STORE", "channel_name": "门店", "channel_group": "线下", "is_online": False},
    {"channel_id": 2, "channel_code": "MINIPROGRAM", "channel_name": "小程序", "channel_group": "私域", "is_online": True},
    {"channel_id": 3, "channel_code": "MARKETPLACE", "channel_name": "电商平台", "channel_group": "平台", "is_online": True},
]

BRANDS = [
    {"brand_id": 1, "brand_name": "Insight Wear", "brand_tier": "A", "owner_department": "服饰事业部"},
    {"brand_id": 2, "brand_name": "Insight Beauty", "brand_tier": "A", "owner_department": "美妆事业部"},
    {"brand_id": 3, "brand_name": "Insight Home", "brand_tier": "B", "owner_department": "家居事业部"},
]

CATEGORIES = [
    {"category_id": 11, "category_level_1": "服饰", "category_level_2": "男装", "category_level_3": "外套", "seasonality_tag": "冬季"},
    {"category_id": 12, "category_level_1": "服饰", "category_level_2": "女装", "category_level_3": "连衣裙", "seasonality_tag": "春夏"},
    {"category_id": 21, "category_level_1": "美妆", "category_level_2": "护肤", "category_level_3": "精华", "seasonality_tag": "常青"},
    {"category_id": 22, "category_level_1": "美妆", "category_level_2": "彩妆", "category_level_3": "底妆", "seasonality_tag": "常青"},
    {"category_id": 31, "category_level_1": "家居", "category_level_2": "收纳", "category_level_3": "置物架", "seasonality_tag": "常青"}
]

PRODUCTS = [
    {"sku_id": 1001, "sku_code": "SKU-1001", "spu_code": "SPU-100", "product_name": "轻暖羽绒外套", "brand_id": 1, "category_id": 11, "color_name": "黑色", "size_name": "M", "lifecycle_stage": "在售", "launch_date": "2025-08-01", "standard_cost_amount": 188.0, "list_price": 459.0},
    {"sku_id": 1002, "sku_code": "SKU-1002", "spu_code": "SPU-101", "product_name": "城市通勤连衣裙", "brand_id": 1, "category_id": 12, "color_name": "蓝色", "size_name": "S", "lifecycle_stage": "在售", "launch_date": "2025-03-15", "standard_cost_amount": 126.0, "list_price": 329.0},
    {"sku_id": 2001, "sku_code": "SKU-2001", "spu_code": "SPU-200", "product_name": "维稳修护精华", "brand_id": 2, "category_id": 21, "color_name": "", "size_name": "30ml", "lifecycle_stage": "在售", "launch_date": "2025-01-10", "standard_cost_amount": 84.0, "list_price": 239.0},
    {"sku_id": 2002, "sku_code": "SKU-2002", "spu_code": "SPU-201", "product_name": "轻雾持妆粉底液", "brand_id": 2, "category_id": 22, "color_name": "自然色", "size_name": "35ml", "lifecycle_stage": "在售", "launch_date": "2025-05-20", "standard_cost_amount": 76.0, "list_price": 219.0},
    {"sku_id": 3001, "sku_code": "SKU-3001", "spu_code": "SPU-300", "product_name": "模块化收纳置物架", "brand_id": 3, "category_id": 31, "color_name": "原木色", "size_name": "标准", "lifecycle_stage": "在售", "launch_date": "2024-11-01", "standard_cost_amount": 112.0, "list_price": 279.0}
]

TIERS = [
    {"member_tier_id": 1, "tier_name": "普通", "tier_priority": 1, "discount_rate": 1.0, "lifecycle_hint": "新客"},
    {"member_tier_id": 2, "tier_name": "银卡", "tier_priority": 2, "discount_rate": 0.98, "lifecycle_hint": "活跃"},
    {"member_tier_id": 3, "tier_name": "金卡", "tier_priority": 3, "discount_rate": 0.95, "lifecycle_hint": "高价值"}
]

CAMPAIGNS = [
    {"campaign_id": 501, "campaign_code": "C11", "campaign_name": "双十一年度大促", "campaign_type": "大促", "owner_channel_id": 3, "start_date": "2025-11-01", "end_date": "2025-11-15", "budget_amount": 280000.0, "target_segment": "全量客户"},
    {"campaign_id": 502, "campaign_code": "SPRING", "campaign_name": "春季会员焕新", "campaign_type": "会员", "owner_channel_id": 2, "start_date": "2026-03-01", "end_date": "2026-03-15", "budget_amount": 90000.0, "target_segment": "会员"},
    {"campaign_id": 503, "campaign_code": "CLEAR", "campaign_name": "冬末清仓", "campaign_type": "清仓", "owner_channel_id": 1, "start_date": "2026-01-10", "end_date": "2026-01-25", "budget_amount": 60000.0, "target_segment": "价格敏感客群"}
]


def ensure_dirs(output_dir: Path) -> None:
    for name in ["csv", "manifests"]:
        (output_dir / name).mkdir(parents=True, exist_ok=True)


def month_range(start: date, months: int) -> list[date]:
    result: list[date] = []
    current = start
    for _ in range(months):
        result.append(current)
        year = current.year + (current.month // 12)
        month = current.month % 12 + 1
        current = date(year, month, 1)
    return result


def generate_customers(count: int = 240) -> list[dict[str, object]]:
    customers = []
    for idx in range(1, count + 1):
        tier = TIERS[idx % len(TIERS)]
        customers.append(
            {
                "customer_id": idx,
                "customer_code": f"CUST-{idx:05d}",
                "register_date": str(date(2024, 1, 1) + timedelta(days=idx * 3 % 720)),
                "city_name": random.choice(["北京", "上海", "杭州", "广州", "成都"]),
                "gender": random.choice(["女", "男", "未知"]),
                "age_band": random.choice(["18-24", "25-34", "35-44", "45+"]),
                "acquisition_channel": random.choice(["门店", "小程序", "电商平台", "私域活动"]),
                "member_tier_id": tier["member_tier_id"],
                "lifecycle_stage": random.choice(["新客", "活跃", "沉默", "高价值"]),
                "is_vip": tier["member_tier_id"] >= 3,
            }
        )
    return customers


def generate_dataset(start_month: date, months: int, seed: int) -> dict[str, list[dict[str, object]]]:
    random.seed(seed)
    customers = generate_customers()
    orders: list[dict[str, object]] = []
    order_items: list[dict[str, object]] = []
    payments: list[dict[str, object]] = []
    refunds: list[dict[str, object]] = []
    inventory_snapshots: list[dict[str, object]] = []
    inventory_moves: list[dict[str, object]] = []
    activities: list[dict[str, object]] = []
    coupon_redemptions: list[dict[str, object]] = []
    touchpoints: list[dict[str, object]] = []
    tickets: list[dict[str, object]] = []
    expenses: list[dict[str, object]] = []

    order_id = 1
    order_item_id = 1
    refund_id = 1
    payment_id = 1
    activity_id = 1
    touchpoint_id = 1
    ticket_id = 1
    expense_id = 1
    snapshot_id = 1
    movement_id = 1
    redemption_id = 1

    months_list = month_range(start_month, months)

    for month_start in months_list:
        for store in STORES:
            expense_base = store.monthly_rent_amount + store.employee_count * 9500
            for expense_type, multiplier, kind in [
                ("租金", 1.0, "fixed"),
                ("人工", 0.78, "fixed"),
                ("水电", 0.18, "variable"),
                ("推广", 0.22, "variable"),
            ]:
                expenses.append(
                    {
                        "expense_id": expense_id,
                        "expense_month": str(month_start),
                        "store_id": store.store_id,
                        "expense_type": expense_type,
                        "expense_amount": round(expense_base * multiplier, 2),
                        "fixed_or_variable": kind,
                    }
                )
                expense_id += 1

            for product in PRODUCTS:
                base_qty = random.randint(45, 180)
                stock_age = random.randint(18, 120)
                if month_start.year == 2026 and month_start.month == 2 and product["category_id"] == 21 and store.region_id == 4:
                    base_qty += 90
                    stock_age += 35
                inventory_snapshots.append(
                    {
                        "snapshot_id": snapshot_id,
                        "snapshot_date": str(month_start),
                        "store_id": store.store_id,
                        "sku_id": product["sku_id"],
                        "on_hand_qty": base_qty,
                        "reserved_qty": random.randint(2, 16),
                        "available_qty": base_qty - random.randint(2, 16),
                        "inventory_cost_amount": round(base_qty * float(product["standard_cost_amount"]), 2),
                        "stock_age_days": stock_age,
                        "safety_stock_qty": 24,
                    }
                )
                snapshot_id += 1

                inventory_moves.append(
                    {
                        "movement_id": movement_id,
                        "movement_date": str(month_start + timedelta(days=random.randint(0, 25))),
                        "store_id": store.store_id,
                        "sku_id": product["sku_id"],
                        "movement_type": random.choice(["purchase_in", "sale_out", "adjustment"]),
                        "qty_change": random.randint(-40, 80),
                        "cost_change_amount": round(random.uniform(-3000, 6000), 2),
                        "reference_doc_type": random.choice(["PO", "SALE", "ADJ"]),
                        "reference_doc_id": f"DOC-{movement_id:06d}",
                    }
                )
                movement_id += 1

            for _ in range(random.randint(30, 55)):
                channel = random.choice(CHANNELS)
                customer = random.choice(customers)
                campaign = random.choice(CAMPAIGNS + [None, None])
                product = random.choice(PRODUCTS)
                qty = random.randint(1, 3)
                list_price = float(product["list_price"])
                sale_price = round(list_price * random.uniform(0.72, 0.98), 2)
                sales_amount = round(sale_price * qty, 2)
                discount_amount = round((list_price - sale_price) * qty, 2)
                coupon_amount = round(random.choice([0, 10, 20, 30]), 2)
                shipping_fee = 0.0 if channel["channel_code"] == "STORE" else round(random.choice([6, 8, 10]), 2)
                net_amount = round(max(0.0, sales_amount - coupon_amount), 2)
                cost = float(product["standard_cost_amount"]) * random.uniform(0.95, 1.1)
                if month_start.year == 2025 and month_start.month in [11, 12] and product["category_id"] in [11, 12] and store.region_id == 1:
                    cost *= 1.22
                gross_profit = round(net_amount - cost * qty, 2)

                order_date = month_start + timedelta(days=random.randint(0, 27))
                order_timestamp = datetime.combine(order_date, datetime.min.time()) + timedelta(hours=random.randint(9, 21), minutes=random.randint(0, 59))

                orders.append(
                    {
                        "order_id": order_id,
                        "order_no": f"SO-{order_id:08d}",
                        "order_date": str(order_date),
                        "order_timestamp": order_timestamp.isoformat(sep=" "),
                        "store_id": store.store_id,
                        "channel_id": channel["channel_id"],
                        "customer_id": customer["customer_id"],
                        "campaign_id": campaign["campaign_id"] if campaign else "",
                        "order_status": "completed",
                        "payment_status": "paid",
                        "fulfillment_type": random.choice(["deliver", "pickup", "instant"]),
                        "gross_sales_amount": round(sales_amount, 2),
                        "discount_amount": discount_amount,
                        "coupon_amount": coupon_amount,
                        "shipping_fee_amount": shipping_fee,
                        "net_sales_amount": net_amount,
                        "tax_amount": round(net_amount * 0.06, 2),
                    }
                )

                order_items.append(
                    {
                        "order_item_id": order_item_id,
                        "order_id": order_id,
                        "sku_id": product["sku_id"],
                        "qty": qty,
                        "list_price": list_price,
                        "sale_price": sale_price,
                        "item_discount_amount": discount_amount,
                        "item_coupon_amount": coupon_amount,
                        "item_net_sales_amount": net_amount,
                        "standard_cost_amount": round(float(product["standard_cost_amount"]) * qty, 2),
                        "purchase_cost_amount": round(cost * qty, 2),
                        "gross_profit_amount": gross_profit,
                        "gross_margin_rate": round(gross_profit / net_amount, 4) if net_amount else 0,
                        "is_refunded": False,
                        "is_returned": False,
                    }
                )

                payments.append(
                    {
                        "payment_id": payment_id,
                        "order_id": order_id,
                        "payment_date": str(order_date),
                        "payment_method": random.choice(["支付宝", "微信", "银行卡"]),
                        "payment_channel": channel["channel_name"],
                        "paid_amount": net_amount + shipping_fee,
                        "payment_status": "success",
                        "installment_flag": False,
                    }
                )

                if channel["channel_code"] == "MARKETPLACE" and month_start.year == 2026 and month_start.month == 1 and random.random() < 0.22:
                    refund_amount = round(net_amount * random.uniform(0.4, 1.0), 2)
                    refunds.append(
                        {
                            "refund_id": refund_id,
                            "order_id": order_id,
                            "order_item_id": order_item_id,
                            "refund_date": str(order_date + timedelta(days=random.randint(1, 7))),
                            "refund_amount": refund_amount,
                            "refund_reason": random.choice(["尺码不合适", "质量问题", "发货延迟"]),
                            "refund_status": "completed",
                            "refund_channel": channel["channel_name"],
                        }
                    )
                    order_items[-1]["is_refunded"] = True
                    refund_id += 1

                if campaign:
                    coupon_redemptions.append(
                        {
                            "coupon_redemption_id": redemption_id,
                            "campaign_id": campaign["campaign_id"],
                            "customer_id": customer["customer_id"],
                            "order_id": order_id,
                            "redeem_date": str(order_date),
                            "coupon_type": random.choice(["满减", "折扣券", "会员券"]),
                            "coupon_face_value": max(coupon_amount, 20.0),
                            "redeemed_amount": coupon_amount,
                        }
                    )
                    redemption_id += 1

                touchpoints.append(
                    {
                        "touchpoint_id": touchpoint_id,
                        "campaign_id": campaign["campaign_id"] if campaign else "",
                        "customer_id": customer["customer_id"],
                        "touch_date": str(order_date - timedelta(days=random.randint(0, 5))),
                        "channel_id": channel["channel_id"],
                        "touch_type": random.choice(["曝光", "点击", "站内推荐", "私域触达"]),
                        "cost_amount": round(random.uniform(1.2, 22.0), 2),
                        "conversion_flag": True,
                    }
                )
                touchpoint_id += 1

                activities.append(
                    {
                        "activity_id": activity_id,
                        "activity_date": str(order_date),
                        "customer_id": customer["customer_id"],
                        "channel_id": channel["channel_id"],
                        "activity_type": random.choice(["访问", "加购", "下单", "复购"]),
                        "session_count": random.randint(1, 4),
                        "conversion_flag": True,
                    }
                )
                activity_id += 1

                if channel["channel_code"] == "MARKETPLACE" and month_start.year == 2026 and month_start.month == 1 and random.random() < 0.18:
                    tickets.append(
                        {
                            "ticket_id": ticket_id,
                            "ticket_date": str(order_date + timedelta(days=random.randint(1, 5))),
                            "store_id": store.store_id,
                            "channel_id": channel["channel_id"],
                            "order_id": order_id,
                            "customer_id": customer["customer_id"],
                            "issue_type": random.choice(["物流投诉", "质量投诉", "客服响应慢"]),
                            "severity_level": random.choice(["中", "高"]),
                            "resolve_hours": round(random.uniform(6.0, 48.0), 2),
                            "is_complaint": True,
                        }
                    )
                    ticket_id += 1

                order_id += 1
                order_item_id += 1
                payment_id += 1

    return {
        "dim_region": REGIONS,
        "dim_store": [store.__dict__ for store in STORES],
        "dim_channel": CHANNELS,
        "dim_brand": BRANDS,
        "dim_category": CATEGORIES,
        "dim_product_sku": PRODUCTS,
        "dim_member_tier": TIERS,
        "dim_customer": customers,
        "dim_campaign": CAMPAIGNS,
        "fact_sales_order": orders,
        "fact_sales_order_item": order_items,
        "fact_payment": payments,
        "fact_refund": refunds,
        "fact_inventory_snapshot": inventory_snapshots,
        "fact_inventory_movement": inventory_moves,
        "fact_customer_activity": activities,
        "fact_coupon_redemption": coupon_redemptions,
        "fact_marketing_touchpoint": touchpoints,
        "fact_service_ticket": tickets,
        "fact_store_expense": expenses,
    }


def write_csv(table_name: str, rows: list[dict[str, object]], output_dir: Path) -> None:
    if not rows:
        return
    path = output_dir / "csv" / f"{table_name}.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def generate_seed_bundle(
    *,
    output_dir: Path = DEFAULT_OUTPUT,
    start_month: date = date(2025, 3, 1),
    months: int = 24,
    seed: int = 42,
) -> dict[str, object]:
    ensure_dirs(output_dir)
    dataset = generate_dataset(start_month, months, seed)

    for table_name, rows in dataset.items():
        write_csv(table_name, rows, output_dir)

    manifest = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "seed": seed,
        "start_month": str(start_month),
        "months": months,
        "table_counts": {name: len(rows) for name, rows in dataset.items()},
        "output_dir": portable_path(output_dir, root=ROOT),
    }
    (output_dir / "manifests" / "seed_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the first demo_enterprise_analytics seed dataset.")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--start-month", default="2025-03-01")
    parser.add_argument("--months", type=int, default=24)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    manifest = generate_seed_bundle(
        output_dir=Path(args.output_dir),
        start_month=date.fromisoformat(args.start_month),
        months=args.months,
        seed=args.seed,
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
