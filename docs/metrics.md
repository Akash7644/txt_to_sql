# Business Metric Definitions

These definitions are the single source of truth for both the evaluation benchmark and the Text-to-SQL agent.

## 1. Revenue
- **Definition:** Sum of item `price` on delivered orders, **excluding** `freight_value`.
- **SQL pattern:**
```sql
SELECT ROUND(SUM(oi.price), 2) AS revenue
FROM analytics.fact_order_items oi
JOIN analytics.fact_orders o ON o.order_id = oi.order_id
WHERE o.order_status = 'delivered';
```
- **Trap to avoid:** Do not use `fact_payments.payment_value` for Revenue (payments include freight and can be split across vouchers/cards). Do not join `fact_payments` or `fact_reviews` directly to `fact_order_items`.

## 2. Average Order Value (AOV)
- **Definition:** Revenue divided by the number of delivered orders.
- **SQL pattern:**
```sql
SELECT ROUND(SUM(oi.price) / COUNT(DISTINCT o.order_id), 2) AS aov
FROM analytics.fact_order_items oi
JOIN analytics.fact_orders o ON o.order_id = oi.order_id
WHERE o.order_status = 'delivered';
```

## 3. Late Order
- **Definition:** A delivered order whose actual delivery **calendar date** is strictly later than its estimated delivery **calendar date** (`DATE(order_delivered_customer_date) > DATE(order_estimated_delivery_date)`). Precomputed as `fact_orders.is_late = 1`.
- **Late Order Rate SQL pattern:**
```sql
SELECT ROUND(100.0 * AVG(is_late), 2) AS late_order_pct
FROM analytics.fact_orders
WHERE order_status = 'delivered'
  AND is_late IS NOT NULL;
```

## 4. Repeat Customer
- **Definition:** A unique customer (`customer_unique_id`) with **2 or more** orders.
- **SQL pattern:**
```sql
SELECT COUNT(*) AS repeat_customers
FROM (
    SELECT customer_unique_id
    FROM analytics.fact_orders
    GROUP BY customer_unique_id
    HAVING COUNT(order_id) >= 2
) t;
```
- **Trap to avoid:** Never group by raw `customer_id`, which changes on every order.

## 5. Relative Time: "Last Quarter"
- **Definition:** The latest **complete** quarter present in `dim_date` (`is_complete_quarter = 1`). Never use `NOW()` or `CURDATE()` because the dataset is historical (2016–2018).
- **SQL pattern:**
```sql
SELECT MAX(year_quarter) AS last_complete_quarter
FROM analytics.dim_date
WHERE is_complete_quarter = 1;
```
