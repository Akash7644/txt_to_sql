-- Analytics star schema: 4 fact tables + 4 dimension tables.
-- Agent connects with a read-only user restricted to this database only.
USE analytics;

SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS fact_reviews;
DROP TABLE IF EXISTS fact_payments;
DROP TABLE IF EXISTS fact_order_items;
DROP TABLE IF EXISTS fact_orders;
DROP TABLE IF EXISTS dim_product;
DROP TABLE IF EXISTS dim_seller;
DROP TABLE IF EXISTS dim_customer;
DROP TABLE IF EXISTS dim_date;
SET FOREIGN_KEY_CHECKS = 1;

CREATE TABLE dim_date (
    date_key INT NOT NULL,                     -- YYYYMMDD
    full_date DATE NOT NULL,
    `year` SMALLINT NOT NULL,
    `quarter` TINYINT NOT NULL,
    `month` TINYINT NOT NULL,
    month_name VARCHAR(15) NOT NULL,
    year_quarter CHAR(7) NOT NULL,             -- e.g. 2018-Q2
    day_of_week TINYINT NOT NULL,              -- 1=Monday .. 7=Sunday
    is_weekend TINYINT(1) NOT NULL,
    is_complete_quarter TINYINT(1) NOT NULL,   -- 1 if entire quarter is present in dataset
    PRIMARY KEY (date_key),
    UNIQUE KEY uq_dim_date_full_date (full_date),
    KEY idx_dim_date_yq (year_quarter)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dim_customer (
    customer_unique_id VARCHAR(64) NOT NULL,
    customer_zip_code_prefix VARCHAR(10) NULL,
    customer_city VARCHAR(100) NULL,
    customer_state CHAR(2) NULL,
    PRIMARY KEY (customer_unique_id),
    KEY idx_dim_customer_state (customer_state)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dim_seller (
    seller_id VARCHAR(64) NOT NULL,
    seller_zip_code_prefix VARCHAR(10) NULL,
    seller_city VARCHAR(100) NULL,
    seller_state CHAR(2) NULL,
    PRIMARY KEY (seller_id),
    KEY idx_dim_seller_state (seller_state)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dim_product (
    product_id VARCHAR(64) NOT NULL,
    product_category_name VARCHAR(100) NULL,
    product_category_name_english VARCHAR(100) NULL,
    product_weight_g INT NULL,
    product_length_cm INT NULL,
    product_height_cm INT NULL,
    product_width_cm INT NULL,
    product_photos_qty INT NULL,
    PRIMARY KEY (product_id),
    KEY idx_dim_product_cat_en (product_category_name_english)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE fact_orders (
    order_id VARCHAR(64) NOT NULL,
    customer_unique_id VARCHAR(64) NOT NULL,
    order_status VARCHAR(32) NOT NULL,
    purchase_date_key INT NULL,
    order_purchase_timestamp DATETIME NULL,
    order_approved_at DATETIME NULL,
    order_delivered_carrier_date DATETIME NULL,
    order_delivered_customer_date DATETIME NULL,
    order_estimated_delivery_date DATETIME NULL,
    is_delivered TINYINT(1) NOT NULL,
    is_late TINYINT(1) NULL,                   -- 1 if delivered date > estimated date, NULL if not delivered
    delivery_days INT NULL,                    -- DATEDIFF(delivered, purchase)
    PRIMARY KEY (order_id),
    KEY idx_fo_customer (customer_unique_id),
    KEY idx_fo_status (order_status),
    KEY idx_fo_purchase_date (purchase_date_key),
    CONSTRAINT fk_fo_customer FOREIGN KEY (customer_unique_id) REFERENCES dim_customer(customer_unique_id),
    CONSTRAINT fk_fo_purchase_date FOREIGN KEY (purchase_date_key) REFERENCES dim_date(date_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE fact_order_items (
    order_id VARCHAR(64) NOT NULL,
    order_item_id INT NOT NULL,
    product_id VARCHAR(64) NOT NULL,
    seller_id VARCHAR(64) NOT NULL,
    shipping_limit_date DATETIME NULL,
    price DECIMAL(10, 2) NOT NULL,
    freight_value DECIMAL(10, 2) NOT NULL,
    PRIMARY KEY (order_id, order_item_id),
    KEY idx_foi_product (product_id),
    KEY idx_foi_seller (seller_id),
    CONSTRAINT fk_foi_order FOREIGN KEY (order_id) REFERENCES fact_orders(order_id),
    CONSTRAINT fk_foi_product FOREIGN KEY (product_id) REFERENCES dim_product(product_id),
    CONSTRAINT fk_foi_seller FOREIGN KEY (seller_id) REFERENCES dim_seller(seller_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE fact_payments (
    order_id VARCHAR(64) NOT NULL,
    payment_sequential INT NOT NULL,
    payment_type VARCHAR(32) NULL,
    payment_installments INT NULL,
    payment_value DECIMAL(10, 2) NOT NULL,
    PRIMARY KEY (order_id, payment_sequential),
    KEY idx_fp_type (payment_type),
    CONSTRAINT fk_fp_order FOREIGN KEY (order_id) REFERENCES fact_orders(order_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE fact_reviews (
    review_id VARCHAR(64) NOT NULL,
    order_id VARCHAR(64) NOT NULL,
    review_score INT NULL,
    review_comment_title TEXT NULL,
    review_comment_message TEXT NULL,
    review_creation_date DATETIME NULL,
    review_answer_timestamp DATETIME NULL,
    PRIMARY KEY (review_id, order_id),
    KEY idx_fr_order (order_id),
    KEY idx_fr_score (review_score),
    CONSTRAINT fk_fr_order FOREIGN KEY (order_id) REFERENCES fact_orders(order_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
