# Data Dictionary (`analytics` database)

Source: [Olist Brazilian E-commerce Public Dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) (2016–2018, ~100K orders).

---

## Fact Tables

### `fact_orders`
- **Grain:** One row per order (`order_id`).
- **Key columns:**
  - `order_id` (PK): Unique order identifier.
  - `customer_unique_id` (FK → `dim_customer`): Stable customer identifier across orders.
  - `order_status`: Order lifecycle status (`delivered`, `shipped`, `canceled`, `unavailable`, `invoiced`, `processing`, `created`, `approved`).
  - `purchase_date_key` (FK → `dim_date`): `YYYYMMDD` integer matching `order_purchase_timestamp`.
  - `order_purchase_timestamp`: When the order was placed.
  - `order_delivered_customer_date`: Actual delivery timestamp (NULL if not delivered).
  - `order_estimated_delivery_date`: Promised delivery timestamp.
  - `is_delivered`: `1` if `order_status = 'delivered'`, else `0`.
  - `is_late`: `1` if delivered on a later calendar date than estimated, `0` if on time/early, `NULL` if not delivered.
  - `delivery_days`: Calendar days between purchase and actual delivery.

### `fact_order_items`
- **Grain:** One row per item in an order (`order_id`, `order_item_id`).
- **Key columns:**
  - `order_id` (PK, FK → `fact_orders`)
  - `order_item_id` (PK): Sequential item number within the order.
  - `product_id` (FK → `dim_product`)
  - `seller_id` (FK → `dim_seller`)
  - `price`: Item price in BRL (excludes freight). Used for **Revenue**.
  - `freight_value`: Shipping cost for this item in BRL.

### `fact_payments`
- **Grain:** One row per payment entry on an order (`order_id`, `payment_sequential`).
- **Key columns:**
  - `order_id` (PK, FK → `fact_orders`)
  - `payment_sequential` (PK): Sequence number for split payments.
  - `payment_type`: `credit_card`, `boleto`, `voucher`, `debit_card`, `not_defined`.
  - `payment_installments`: Number of installments chosen.
  - `payment_value`: Amount paid in BRL (includes freight/taxes).

### `fact_reviews`
- **Grain:** One row per review on an order (`review_id`, `order_id`).
- **Key columns:**
  - `review_id` (PK)
  - `order_id` (PK, FK → `fact_orders`)
  - `review_score`: Customer rating from 1 (worst) to 5 (best).
  - `review_comment_title` / `review_comment_message`: Optional Portuguese review text.
  - `review_creation_date` / `review_answer_timestamp`: Review lifecycle timestamps.

---

## Dimension Tables

### `dim_customer`
- **Grain:** One row per unique customer (`customer_unique_id`).
- **Why:** In raw Olist data, `customer_id` changes on every order. Always use `customer_unique_id` for repeat-customer and cohort analysis.
- **Columns:** `customer_unique_id` (PK), `customer_zip_code_prefix`, `customer_city`, `customer_state`.

### `dim_seller`
- **Grain:** One row per seller (`seller_id`).
- **Columns:** `seller_id` (PK), `seller_zip_code_prefix`, `seller_city`, `seller_state`.

### `dim_product`
- **Grain:** One row per product (`product_id`).
- **Columns:** `product_id` (PK), `product_category_name` (Portuguese), `product_category_name_english` (English, defaults to `'unknown'` if missing), weight/dimension attributes, `product_photos_qty`.

### `dim_date`
- **Grain:** One row per calendar day (`date_key` = `YYYYMMDD`).
- **Columns:** `date_key` (PK), `full_date`, `year`, `quarter`, `month`, `month_name`, `year_quarter` (e.g. `'2018-Q2'`), `day_of_week` (1=Mon..7=Sun), `is_weekend`, `is_complete_quarter`.
- **Important:** The dataset is historical (2016–2018). "Last quarter" always means `MAX(year_quarter)` where `is_complete_quarter = 1` in `dim_date`, never `CURDATE()`.
