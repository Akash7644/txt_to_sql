-- Transform `raw` staging tables into the `analytics` star schema.
USE analytics;

SET FOREIGN_KEY_CHECKS = 0;
TRUNCATE TABLE fact_reviews;
TRUNCATE TABLE fact_payments;
TRUNCATE TABLE fact_order_items;
TRUNCATE TABLE fact_orders;
TRUNCATE TABLE dim_product;
TRUNCATE TABLE dim_seller;
TRUNCATE TABLE dim_customer;
TRUNCATE TABLE dim_date;
SET FOREIGN_KEY_CHECKS = 1;

-- 1. dim_date: covers full calendar span from min to max order_purchase_timestamp
-- Uses recursive CTE (requires MySQL 8.0+).
SET @@cte_max_recursion_depth = 2000;

INSERT INTO dim_date (
    date_key, full_date, `year`, `quarter`, `month`,
    month_name, year_quarter, day_of_week, is_weekend, is_complete_quarter
)
WITH RECURSIVE bounds AS (
    SELECT
        DATE(MIN(order_purchase_timestamp)) AS min_d,
        DATE(MAX(order_purchase_timestamp)) AS max_d
    FROM raw.orders
    WHERE order_purchase_timestamp IS NOT NULL
),
dates AS (
    SELECT min_d AS d FROM bounds
    UNION ALL
    SELECT DATE_ADD(d, INTERVAL 1 DAY) FROM dates, bounds WHERE d < bounds.max_d
)
SELECT
    CAST(DATE_FORMAT(d, '%Y%m%d') AS UNSIGNED) AS date_key,
    d AS full_date,
    YEAR(d) AS `year`,
    QUARTER(d) AS `quarter`,
    MONTH(d) AS `month`,
    MONTHNAME(d) AS month_name,
    CONCAT(YEAR(d), '-Q', QUARTER(d)) AS year_quarter,
    WEEKDAY(d) + 1 AS day_of_week,
    CASE WHEN WEEKDAY(d) >= 5 THEN 1 ELSE 0 END AS is_weekend,
    CASE
        WHEN MAKEDATE(YEAR(d), 1) + INTERVAL (QUARTER(d) - 1) QUARTER >= (SELECT min_d FROM bounds)
         AND LAST_DAY(MAKEDATE(YEAR(d), 1) + INTERVAL (QUARTER(d) * 3 - 1) MONTH) <= (SELECT max_d FROM bounds)
        THEN 1
        ELSE 0
    END AS is_complete_quarter
FROM dates;

-- 2. dim_customer: 1 row per customer_unique_id (uses most recent order's address)
INSERT INTO dim_customer (
    customer_unique_id, customer_zip_code_prefix, customer_city, customer_state
)
SELECT
    customer_unique_id,
    customer_zip_code_prefix,
    customer_city,
    customer_state
FROM (
    SELECT
        c.customer_unique_id,
        c.customer_zip_code_prefix,
        c.customer_city,
        c.customer_state,
        ROW_NUMBER() OVER (
            PARTITION BY c.customer_unique_id
            ORDER BY o.order_purchase_timestamp DESC, c.customer_id DESC
        ) AS rn
    FROM raw.customers c
    LEFT JOIN raw.orders o ON o.customer_id = c.customer_id
) ranked
WHERE rn = 1;

-- 3. dim_seller: 1 row per seller_id
INSERT INTO dim_seller (
    seller_id, seller_zip_code_prefix, seller_city, seller_state
)
SELECT
    seller_id,
    seller_zip_code_prefix,
    seller_city,
    seller_state
FROM raw.sellers;

-- 4. dim_product: 1 row per product_id with English category translation
INSERT INTO dim_product (
    product_id, product_category_name, product_category_name_english,
    product_weight_g, product_length_cm, product_height_cm, product_width_cm, product_photos_qty
)
SELECT
    p.product_id,
    p.product_category_name,
    COALESCE(t.product_category_name_english, p.product_category_name, 'unknown') AS product_category_name_english,
    p.product_weight_g,
    p.product_length_cm,
    p.product_height_cm,
    p.product_width_cm,
    p.product_photos_qty
FROM raw.products p
LEFT JOIN raw.product_category_name_translation t
    ON t.product_category_name = p.product_category_name;

-- 5. fact_orders: 1 row per order_id
INSERT INTO fact_orders (
    order_id, customer_unique_id, order_status, purchase_date_key,
    order_purchase_timestamp, order_approved_at,
    order_delivered_carrier_date, order_delivered_customer_date,
    order_estimated_delivery_date, is_delivered, is_late, delivery_days
)
SELECT
    o.order_id,
    c.customer_unique_id,
    o.order_status,
    CASE
        WHEN o.order_purchase_timestamp IS NOT NULL
        THEN CAST(DATE_FORMAT(o.order_purchase_timestamp, '%Y%m%d') AS UNSIGNED)
        ELSE NULL
    END AS purchase_date_key,
    o.order_purchase_timestamp,
    o.order_approved_at,
    o.order_delivered_carrier_date,
    o.order_delivered_customer_date,
    o.order_estimated_delivery_date,
    CASE WHEN o.order_status = 'delivered' THEN 1 ELSE 0 END AS is_delivered,
    CASE
        WHEN o.order_status = 'delivered'
         AND o.order_delivered_customer_date IS NOT NULL
         AND o.order_estimated_delivery_date IS NOT NULL
        THEN CASE
            WHEN DATE(o.order_delivered_customer_date) > DATE(o.order_estimated_delivery_date) THEN 1
            ELSE 0
        END
        ELSE NULL
    END AS is_late,
    CASE
        WHEN o.order_delivered_customer_date IS NOT NULL
         AND o.order_purchase_timestamp IS NOT NULL
        THEN DATEDIFF(o.order_delivered_customer_date, o.order_purchase_timestamp)
        ELSE NULL
    END AS delivery_days
FROM raw.orders o
INNER JOIN raw.customers c ON c.customer_id = o.customer_id;

-- 6. fact_order_items: 1 row per (order_id, order_item_id)
INSERT INTO fact_order_items (
    order_id, order_item_id, product_id, seller_id,
    shipping_limit_date, price, freight_value
)
SELECT
    order_id, order_item_id, product_id, seller_id,
    shipping_limit_date, price, freight_value
FROM raw.order_items;

-- 7. fact_payments: 1 row per (order_id, payment_sequential)
INSERT INTO fact_payments (
    order_id, payment_sequential, payment_type, payment_installments, payment_value
)
SELECT
    order_id, payment_sequential, payment_type, payment_installments, payment_value
FROM raw.order_payments;

-- 8. fact_reviews: 1 row per (review_id, order_id)
INSERT INTO fact_reviews (
    review_id, order_id, review_score, review_comment_title,
    review_comment_message, review_creation_date, review_answer_timestamp
)
SELECT
    review_id, order_id, review_score, review_comment_title,
    review_comment_message, review_creation_date, review_answer_timestamp
FROM raw.order_reviews;
