CREATE TABLE IF NOT EXISTS dim_region (
    region_id BIGINT PRIMARY KEY,
    region_code VARCHAR(32) NOT NULL,
    region_name VARCHAR(64) NOT NULL,
    region_manager_name VARCHAR(64),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS dim_store (
    store_id BIGINT PRIMARY KEY,
    store_code VARCHAR(32) NOT NULL,
    store_name VARCHAR(128) NOT NULL,
    region_id BIGINT NOT NULL,
    city_name VARCHAR(64) NOT NULL,
    store_type VARCHAR(32) NOT NULL,
    open_date DATE,
    floor_area_sqm DECIMAL(10,2),
    employee_count INT,
    monthly_rent_amount DECIMAL(14,2),
    FOREIGN KEY (region_id) REFERENCES dim_region(region_id)
);

CREATE TABLE IF NOT EXISTS dim_channel (
    channel_id BIGINT PRIMARY KEY,
    channel_code VARCHAR(32) NOT NULL,
    channel_name VARCHAR(64) NOT NULL,
    channel_group VARCHAR(32) NOT NULL,
    is_online BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS dim_brand (
    brand_id BIGINT PRIMARY KEY,
    brand_name VARCHAR(64) NOT NULL,
    brand_tier VARCHAR(32),
    owner_department VARCHAR(64)
);

CREATE TABLE IF NOT EXISTS dim_category (
    category_id BIGINT PRIMARY KEY,
    category_level_1 VARCHAR(64) NOT NULL,
    category_level_2 VARCHAR(64) NOT NULL,
    category_level_3 VARCHAR(64),
    seasonality_tag VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS dim_product_sku (
    sku_id BIGINT PRIMARY KEY,
    sku_code VARCHAR(64) NOT NULL,
    spu_code VARCHAR(64) NOT NULL,
    product_name VARCHAR(128) NOT NULL,
    brand_id BIGINT NOT NULL,
    category_id BIGINT NOT NULL,
    color_name VARCHAR(32),
    size_name VARCHAR(32),
    lifecycle_stage VARCHAR(32),
    launch_date DATE,
    standard_cost_amount DECIMAL(14,2),
    list_price DECIMAL(14,2),
    FOREIGN KEY (brand_id) REFERENCES dim_brand(brand_id),
    FOREIGN KEY (category_id) REFERENCES dim_category(category_id)
);

CREATE TABLE IF NOT EXISTS dim_member_tier (
    member_tier_id BIGINT PRIMARY KEY,
    tier_name VARCHAR(32) NOT NULL,
    tier_priority INT NOT NULL,
    discount_rate DECIMAL(8,4),
    lifecycle_hint VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS dim_customer (
    customer_id BIGINT PRIMARY KEY,
    customer_code VARCHAR(64) NOT NULL,
    register_date DATE,
    city_name VARCHAR(64),
    gender VARCHAR(16),
    age_band VARCHAR(16),
    acquisition_channel VARCHAR(32),
    member_tier_id BIGINT,
    lifecycle_stage VARCHAR(32),
    is_vip BOOLEAN NOT NULL DEFAULT FALSE,
    FOREIGN KEY (member_tier_id) REFERENCES dim_member_tier(member_tier_id)
);

CREATE TABLE IF NOT EXISTS dim_campaign (
    campaign_id BIGINT PRIMARY KEY,
    campaign_code VARCHAR(32) NOT NULL,
    campaign_name VARCHAR(128) NOT NULL,
    campaign_type VARCHAR(32) NOT NULL,
    owner_channel_id BIGINT,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    budget_amount DECIMAL(14,2),
    target_segment VARCHAR(64),
    FOREIGN KEY (owner_channel_id) REFERENCES dim_channel(channel_id)
);

CREATE TABLE IF NOT EXISTS fact_sales_order (
    order_id BIGINT PRIMARY KEY,
    order_no VARCHAR(64) NOT NULL,
    order_date DATE NOT NULL,
    order_timestamp TIMESTAMP NOT NULL,
    store_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    customer_id BIGINT,
    campaign_id BIGINT,
    order_status VARCHAR(32) NOT NULL,
    payment_status VARCHAR(32) NOT NULL,
    fulfillment_type VARCHAR(32) NOT NULL,
    gross_sales_amount DECIMAL(14,2) NOT NULL,
    discount_amount DECIMAL(14,2) NOT NULL,
    coupon_amount DECIMAL(14,2) NOT NULL,
    shipping_fee_amount DECIMAL(14,2) NOT NULL,
    net_sales_amount DECIMAL(14,2) NOT NULL,
    tax_amount DECIMAL(14,2) NOT NULL,
    FOREIGN KEY (store_id) REFERENCES dim_store(store_id),
    FOREIGN KEY (channel_id) REFERENCES dim_channel(channel_id),
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id),
    FOREIGN KEY (campaign_id) REFERENCES dim_campaign(campaign_id)
);

CREATE TABLE IF NOT EXISTS fact_sales_order_item (
    order_item_id BIGINT PRIMARY KEY,
    order_id BIGINT NOT NULL,
    sku_id BIGINT NOT NULL,
    qty INT NOT NULL,
    list_price DECIMAL(14,2) NOT NULL,
    sale_price DECIMAL(14,2) NOT NULL,
    item_discount_amount DECIMAL(14,2) NOT NULL,
    item_coupon_amount DECIMAL(14,2) NOT NULL,
    item_net_sales_amount DECIMAL(14,2) NOT NULL,
    standard_cost_amount DECIMAL(14,2) NOT NULL,
    purchase_cost_amount DECIMAL(14,2) NOT NULL,
    gross_profit_amount DECIMAL(14,2) NOT NULL,
    gross_margin_rate DECIMAL(10,4) NOT NULL,
    is_refunded BOOLEAN NOT NULL DEFAULT FALSE,
    is_returned BOOLEAN NOT NULL DEFAULT FALSE,
    FOREIGN KEY (order_id) REFERENCES fact_sales_order(order_id),
    FOREIGN KEY (sku_id) REFERENCES dim_product_sku(sku_id)
);

CREATE TABLE IF NOT EXISTS fact_payment (
    payment_id BIGINT PRIMARY KEY,
    order_id BIGINT NOT NULL,
    payment_date DATE NOT NULL,
    payment_method VARCHAR(32) NOT NULL,
    payment_channel VARCHAR(32) NOT NULL,
    paid_amount DECIMAL(14,2) NOT NULL,
    payment_status VARCHAR(32) NOT NULL,
    installment_flag BOOLEAN NOT NULL DEFAULT FALSE,
    FOREIGN KEY (order_id) REFERENCES fact_sales_order(order_id)
);

CREATE TABLE IF NOT EXISTS fact_refund (
    refund_id BIGINT PRIMARY KEY,
    order_id BIGINT NOT NULL,
    order_item_id BIGINT,
    refund_date DATE NOT NULL,
    refund_amount DECIMAL(14,2) NOT NULL,
    refund_reason VARCHAR(64),
    refund_status VARCHAR(32) NOT NULL,
    refund_channel VARCHAR(32),
    FOREIGN KEY (order_id) REFERENCES fact_sales_order(order_id),
    FOREIGN KEY (order_item_id) REFERENCES fact_sales_order_item(order_item_id)
);

CREATE TABLE IF NOT EXISTS fact_inventory_snapshot (
    snapshot_id BIGINT PRIMARY KEY,
    snapshot_date DATE NOT NULL,
    store_id BIGINT NOT NULL,
    sku_id BIGINT NOT NULL,
    on_hand_qty INT NOT NULL,
    reserved_qty INT NOT NULL,
    available_qty INT NOT NULL,
    inventory_cost_amount DECIMAL(14,2) NOT NULL,
    stock_age_days INT NOT NULL,
    safety_stock_qty INT NOT NULL,
    FOREIGN KEY (store_id) REFERENCES dim_store(store_id),
    FOREIGN KEY (sku_id) REFERENCES dim_product_sku(sku_id)
);

CREATE TABLE IF NOT EXISTS fact_inventory_movement (
    movement_id BIGINT PRIMARY KEY,
    movement_date DATE NOT NULL,
    store_id BIGINT NOT NULL,
    sku_id BIGINT NOT NULL,
    movement_type VARCHAR(32) NOT NULL,
    qty_change INT NOT NULL,
    cost_change_amount DECIMAL(14,2) NOT NULL,
    reference_doc_type VARCHAR(32),
    reference_doc_id VARCHAR(64),
    FOREIGN KEY (store_id) REFERENCES dim_store(store_id),
    FOREIGN KEY (sku_id) REFERENCES dim_product_sku(sku_id)
);

CREATE TABLE IF NOT EXISTS fact_customer_activity (
    activity_id BIGINT PRIMARY KEY,
    activity_date DATE NOT NULL,
    customer_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    activity_type VARCHAR(32) NOT NULL,
    session_count INT NOT NULL,
    conversion_flag BOOLEAN NOT NULL DEFAULT FALSE,
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id),
    FOREIGN KEY (channel_id) REFERENCES dim_channel(channel_id)
);

CREATE TABLE IF NOT EXISTS fact_coupon_redemption (
    coupon_redemption_id BIGINT PRIMARY KEY,
    campaign_id BIGINT,
    customer_id BIGINT NOT NULL,
    order_id BIGINT,
    redeem_date DATE NOT NULL,
    coupon_type VARCHAR(32) NOT NULL,
    coupon_face_value DECIMAL(14,2) NOT NULL,
    redeemed_amount DECIMAL(14,2) NOT NULL,
    FOREIGN KEY (campaign_id) REFERENCES dim_campaign(campaign_id),
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id),
    FOREIGN KEY (order_id) REFERENCES fact_sales_order(order_id)
);

CREATE TABLE IF NOT EXISTS fact_marketing_touchpoint (
    touchpoint_id BIGINT PRIMARY KEY,
    campaign_id BIGINT,
    customer_id BIGINT,
    touch_date DATE NOT NULL,
    channel_id BIGINT NOT NULL,
    touch_type VARCHAR(32) NOT NULL,
    cost_amount DECIMAL(14,2) NOT NULL,
    conversion_flag BOOLEAN NOT NULL DEFAULT FALSE,
    FOREIGN KEY (campaign_id) REFERENCES dim_campaign(campaign_id),
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id),
    FOREIGN KEY (channel_id) REFERENCES dim_channel(channel_id)
);

CREATE TABLE IF NOT EXISTS fact_service_ticket (
    ticket_id BIGINT PRIMARY KEY,
    ticket_date DATE NOT NULL,
    store_id BIGINT,
    channel_id BIGINT,
    order_id BIGINT,
    customer_id BIGINT,
    issue_type VARCHAR(32) NOT NULL,
    severity_level VARCHAR(16) NOT NULL,
    resolve_hours DECIMAL(10,2),
    is_complaint BOOLEAN NOT NULL DEFAULT FALSE,
    FOREIGN KEY (store_id) REFERENCES dim_store(store_id),
    FOREIGN KEY (channel_id) REFERENCES dim_channel(channel_id),
    FOREIGN KEY (order_id) REFERENCES fact_sales_order(order_id),
    FOREIGN KEY (customer_id) REFERENCES dim_customer(customer_id)
);

CREATE TABLE IF NOT EXISTS fact_store_expense (
    expense_id BIGINT PRIMARY KEY,
    expense_month DATE NOT NULL,
    store_id BIGINT NOT NULL,
    expense_type VARCHAR(32) NOT NULL,
    expense_amount DECIMAL(14,2) NOT NULL,
    fixed_or_variable VARCHAR(16) NOT NULL,
    FOREIGN KEY (store_id) REFERENCES dim_store(store_id)
);

CREATE VIEW IF NOT EXISTS vw_sales_order_item_enriched AS
SELECT
    oi.order_item_id,
    oi.order_id,
    oi.sku_id,
    o.order_date,
    o.order_timestamp,
    o.store_id,
    s.store_name,
    s.region_id,
    r.region_name,
    o.channel_id,
    ch.channel_name,
    o.customer_id,
    c.member_tier_id,
    mt.tier_name,
    o.campaign_id,
    camp.campaign_name,
    sku.brand_id,
    b.brand_name,
    sku.category_id,
    cat.category_level_1,
    cat.category_level_2,
    sku.product_name,
    oi.qty,
    oi.item_net_sales_amount,
    oi.gross_profit_amount,
    oi.gross_margin_rate,
    oi.purchase_cost_amount,
    oi.standard_cost_amount
FROM fact_sales_order_item oi
JOIN fact_sales_order o ON o.order_id = oi.order_id
JOIN dim_store s ON s.store_id = o.store_id
JOIN dim_region r ON r.region_id = s.region_id
JOIN dim_channel ch ON ch.channel_id = o.channel_id
LEFT JOIN dim_customer c ON c.customer_id = o.customer_id
LEFT JOIN dim_member_tier mt ON mt.member_tier_id = c.member_tier_id
LEFT JOIN dim_campaign camp ON camp.campaign_id = o.campaign_id
JOIN dim_product_sku sku ON sku.sku_id = oi.sku_id
JOIN dim_brand b ON b.brand_id = sku.brand_id
JOIN dim_category cat ON cat.category_id = sku.category_id;

CREATE VIEW IF NOT EXISTS vw_sales_order_enriched AS
SELECT
    o.order_id,
    o.order_date,
    o.order_timestamp,
    o.store_id,
    s.store_name,
    s.region_id,
    r.region_name,
    o.channel_id,
    ch.channel_name,
    o.customer_id,
    c.member_tier_id,
    mt.tier_name,
    o.campaign_id,
    camp.campaign_name,
    o.order_status,
    o.payment_status,
    o.fulfillment_type,
    o.gross_sales_amount,
    o.discount_amount,
    o.coupon_amount,
    o.shipping_fee_amount,
    o.net_sales_amount,
    o.tax_amount
FROM fact_sales_order o
JOIN dim_store s ON s.store_id = o.store_id
JOIN dim_region r ON r.region_id = s.region_id
JOIN dim_channel ch ON ch.channel_id = o.channel_id
LEFT JOIN dim_customer c ON c.customer_id = o.customer_id
LEFT JOIN dim_member_tier mt ON mt.member_tier_id = c.member_tier_id
LEFT JOIN dim_campaign camp ON camp.campaign_id = o.campaign_id;

CREATE VIEW IF NOT EXISTS vw_refund_enriched AS
SELECT
    rf.refund_id,
    rf.order_id,
    rf.order_item_id,
    rf.refund_date,
    rf.refund_amount,
    rf.refund_reason,
    rf.refund_status,
    o.store_id,
    s.store_name,
    s.region_id,
    r.region_name,
    o.channel_id,
    ch.channel_name,
    camp.campaign_name,
    cat.category_level_1,
    cat.category_level_2
FROM fact_refund rf
JOIN fact_sales_order o ON o.order_id = rf.order_id
JOIN dim_store s ON s.store_id = o.store_id
JOIN dim_region r ON r.region_id = s.region_id
JOIN dim_channel ch ON ch.channel_id = o.channel_id
LEFT JOIN dim_campaign camp ON camp.campaign_id = o.campaign_id
LEFT JOIN fact_sales_order_item oi ON oi.order_item_id = rf.order_item_id
LEFT JOIN dim_product_sku sku ON sku.sku_id = oi.sku_id
LEFT JOIN dim_category cat ON cat.category_id = sku.category_id;

CREATE VIEW IF NOT EXISTS vw_inventory_snapshot_enriched AS
SELECT
    inv.snapshot_id,
    inv.snapshot_date,
    inv.store_id,
    s.store_name,
    s.region_id,
    r.region_name,
    inv.sku_id,
    sku.product_name,
    sku.brand_id,
    b.brand_name,
    sku.category_id,
    cat.category_level_1,
    cat.category_level_2,
    inv.on_hand_qty,
    inv.reserved_qty,
    inv.available_qty,
    inv.inventory_cost_amount,
    inv.stock_age_days,
    inv.safety_stock_qty
FROM fact_inventory_snapshot inv
JOIN dim_store s ON s.store_id = inv.store_id
JOIN dim_region r ON r.region_id = s.region_id
JOIN dim_product_sku sku ON sku.sku_id = inv.sku_id
JOIN dim_brand b ON b.brand_id = sku.brand_id
JOIN dim_category cat ON cat.category_id = sku.category_id;

CREATE VIEW IF NOT EXISTS vw_service_ticket_enriched AS
SELECT
    t.ticket_id,
    t.ticket_date,
    t.store_id,
    s.store_name,
    s.region_id,
    r.region_name,
    t.channel_id,
    ch.channel_name,
    t.order_id,
    t.customer_id,
    mt.tier_name,
    t.issue_type,
    t.severity_level,
    t.resolve_hours,
    t.is_complaint
FROM fact_service_ticket t
LEFT JOIN dim_store s ON s.store_id = t.store_id
LEFT JOIN dim_region r ON r.region_id = s.region_id
LEFT JOIN dim_channel ch ON ch.channel_id = t.channel_id
LEFT JOIN dim_customer c ON c.customer_id = t.customer_id
LEFT JOIN dim_member_tier mt ON mt.member_tier_id = c.member_tier_id;

CREATE VIEW IF NOT EXISTS vw_store_expense_enriched AS
SELECT
    e.expense_id,
    e.expense_month,
    e.store_id,
    s.store_name,
    s.region_id,
    r.region_name,
    e.expense_type,
    e.expense_amount,
    e.fixed_or_variable
FROM fact_store_expense e
JOIN dim_store s ON s.store_id = e.store_id
JOIN dim_region r ON r.region_id = s.region_id;
