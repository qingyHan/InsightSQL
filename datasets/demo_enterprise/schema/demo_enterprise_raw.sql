CREATE TABLE IF NOT EXISTS raw_org_store (
    store_pk BIGINT PRIMARY KEY,
    store_code VARCHAR(32),
    store_name VARCHAR(128),
    region_name VARCHAR(64),
    city_name VARCHAR(64),
    store_category VARCHAR(32),
    open_dt DATE,
    headcount INT,
    rent_amt DECIMAL(14,2)
);

CREATE TABLE IF NOT EXISTS raw_product_master (
    sku_pk BIGINT PRIMARY KEY,
    sku_code VARCHAR(64),
    spu_code VARCHAR(64),
    product_title VARCHAR(128),
    brand_name VARCHAR(64),
    cate_lv1_nm VARCHAR(64),
    cate_lv2_nm VARCHAR(64),
    color_nm VARCHAR(32),
    size_nm VARCHAR(32),
    listed_dt DATE,
    std_cost_amt DECIMAL(14,2),
    sale_tag_price DECIMAL(14,2)
);

CREATE TABLE IF NOT EXISTS raw_member_profile (
    member_pk BIGINT PRIMARY KEY,
    member_code VARCHAR(64),
    registered_dt DATE,
    city_nm VARCHAR(64),
    gender_cd VARCHAR(16),
    age_band_cd VARCHAR(16),
    source_channel_nm VARCHAR(32),
    tier_nm VARCHAR(32),
    lifecycle_tag VARCHAR(32),
    vip_flag BOOLEAN
);

CREATE TABLE IF NOT EXISTS raw_order_header (
    order_pk BIGINT PRIMARY KEY,
    order_no VARCHAR(64),
    biz_dt DATE,
    biz_ts TIMESTAMP,
    shop_pk BIGINT,
    sales_channel_nm VARCHAR(32),
    member_pk BIGINT,
    marketing_act_cd VARCHAR(32),
    order_status_cd VARCHAR(32),
    pay_status_cd VARCHAR(32),
    deliver_mode_cd VARCHAR(32),
    gross_amt DECIMAL(14,2),
    discount_amt DECIMAL(14,2),
    coupon_amt DECIMAL(14,2),
    freight_amt DECIMAL(14,2),
    net_paid_amt DECIMAL(14,2),
    vat_amt DECIMAL(14,2)
);

CREATE TABLE IF NOT EXISTS raw_order_line (
    order_line_pk BIGINT PRIMARY KEY,
    order_pk BIGINT,
    sku_pk BIGINT,
    qty INT,
    tag_price_amt DECIMAL(14,2),
    deal_price_amt DECIMAL(14,2),
    line_discount_amt DECIMAL(14,2),
    line_coupon_amt DECIMAL(14,2),
    net_sales_amt DECIMAL(14,2),
    std_cost_amt DECIMAL(14,2),
    buy_cost_amt DECIMAL(14,2),
    gp_amt DECIMAL(14,2),
    gp_rate DECIMAL(10,4),
    refunded_flag BOOLEAN,
    returned_flag BOOLEAN
);

CREATE TABLE IF NOT EXISTS raw_inventory_daily (
    inventory_snapshot_pk BIGINT PRIMARY KEY,
    snapshot_dt DATE,
    shop_pk BIGINT,
    sku_pk BIGINT,
    onhand_qty INT,
    reserved_qty INT,
    available_qty INT,
    inventory_cost_amt DECIMAL(14,2),
    ageing_days INT,
    safe_stock_qty INT
);

CREATE TABLE IF NOT EXISTS raw_marketing_touch (
    touch_pk BIGINT PRIMARY KEY,
    campaign_cd VARCHAR(32),
    member_pk BIGINT,
    touch_dt DATE,
    channel_nm VARCHAR(32),
    touch_type_nm VARCHAR(32),
    spend_amt DECIMAL(14,2),
    converted_flag BOOLEAN
);

CREATE TABLE IF NOT EXISTS raw_service_case (
    case_pk BIGINT PRIMARY KEY,
    case_dt DATE,
    shop_pk BIGINT,
    channel_nm VARCHAR(32),
    order_pk BIGINT,
    member_pk BIGINT,
    issue_type_nm VARCHAR(32),
    severity_cd VARCHAR(16),
    resolve_hrs DECIMAL(10,2),
    complaint_flag BOOLEAN
);

CREATE TABLE IF NOT EXISTS raw_store_expense_monthly (
    expense_pk BIGINT PRIMARY KEY,
    expense_month DATE,
    shop_pk BIGINT,
    fee_type_nm VARCHAR(32),
    fee_amt DECIMAL(14,2),
    fixed_variable_cd VARCHAR(16)
);
