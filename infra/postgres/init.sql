-- PostgreSQL initialisation for the demand forecasting system.
-- Runs once at container first start (docker-entrypoint-initdb.d).

-- Extensions
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- Schemas are created by Alembic migrations, not here.
-- This file is just for extensions and initial setup that
-- must exist before Alembic runs.

-- Performance tuning
ALTER SYSTEM SET shared_buffers TO '256MB';
ALTER SYSTEM SET work_mem TO '16MB';
ALTER SYSTEM SET maintenance_work_mem TO '64MB';
ALTER SYSTEM SET effective_cache_size TO '1GB';
ALTER SYSTEM SET random_page_cost TO 1.1;  -- SSD-optimised
