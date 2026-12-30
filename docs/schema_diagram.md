# Analytics Star Schema Diagram

```mermaid
erDiagram
    dim_date ||--o{ fact_orders : "purchase_date_key"
    dim_customer ||--o{ fact_orders : "customer_unique_id"
    fact_orders ||--o{ fact_order_items : "order_id"
    fact_orders ||--o{ fact_payments : "order_id"
    fact_orders ||--o{ fact_reviews : "order_id"
    dim_product ||--o{ fact_order_items : "product_id"
    dim_seller ||--o{ fact_order_items : "seller_id"

    dim_date {
        int date_key PK
        date full_date
        smallint year
        tinyint quarter
        tinyint month
        varchar month_name
        char year_quarter
        tinyint day_of_week
        tinyint is_weekend
        tinyint is_complete_quarter
    }

    dim_customer {
        varchar customer_unique_id PK
        varchar customer_zip_code_prefix
        varchar customer_city
        char customer_state
    }

    dim_seller {
        varchar seller_id PK
        varchar seller_zip_code_prefix
        varchar seller_city
        char seller_state
    }

    dim_product {
        varchar product_id PK
        varchar product_category_name
        varchar product_category_name_english
        int product_weight_g
        int product_length_cm
        int product_height_cm
        int product_width_cm
        int product_photos_qty
    }

    fact_orders {
        varchar order_id PK
        varchar customer_unique_id FK
        varchar order_status
        int purchase_date_key FK
        datetime order_purchase_timestamp
        datetime order_approved_at
        datetime order_delivered_carrier_date
        datetime order_delivered_customer_date
        datetime order_estimated_delivery_date
        tinyint is_delivered
        tinyint is_late
        int delivery_days
    }

    fact_order_items {
        varchar order_id PK,FK
        int order_item_id PK
        varchar product_id FK
        varchar seller_id FK
        datetime shipping_limit_date
        decimal price
        decimal freight_value
    }

    fact_payments {
        varchar order_id PK,FK
        int payment_sequential PK
        varchar payment_type
        int payment_installments
        decimal payment_value
    }

    fact_reviews {
        varchar review_id PK
        varchar order_id PK,FK
        int review_score
        text review_comment_title
        text review_comment_message
        datetime review_creation_date
        datetime review_answer_timestamp
    }
```

## Join-Trap Warning
`fact_order_items`, `fact_payments`, and `fact_reviews` all have a **1-to-many** relationship with `fact_orders`. Never join two of these fact tables directly before aggregating each to `order_id` level first, or row multiplication will inflate sums and counts.
