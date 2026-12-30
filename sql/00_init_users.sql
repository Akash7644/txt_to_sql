-- Initialize `raw` and `analytics` databases and the least-privilege read-only user.
-- For local MySQL, rebuild_db.py runs this logic using MYSQL_RO_USER / MYSQL_RO_PASSWORD from .env.

CREATE DATABASE IF NOT EXISTS raw
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

CREATE DATABASE IF NOT EXISTS analytics
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

-- Read-only agent user: SELECT on `analytics` only.
-- No access to `raw`, no INSERT/UPDATE/DELETE/DDL, no FILE/PROCESS privileges.
CREATE USER IF NOT EXISTS 'analytics_ro'@'%' IDENTIFIED BY 'analytics_ro_pass';
REVOKE ALL PRIVILEGES, GRANT OPTION FROM 'analytics_ro'@'%';
GRANT SELECT ON analytics.* TO 'analytics_ro'@'%';

CREATE USER IF NOT EXISTS 'analytics_ro'@'localhost' IDENTIFIED BY 'analytics_ro_pass';
REVOKE ALL PRIVILEGES, GRANT OPTION FROM 'analytics_ro'@'localhost';
GRANT SELECT ON analytics.* TO 'analytics_ro'@'localhost';

FLUSH PRIVILEGES;
