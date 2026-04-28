# DataForge Platform — Database Schema Documentation

## Overview

The DataForge platform uses three database systems for different purposes:

1. **Snowflake** — Analytics data warehouse (primary analytical store)
2. **PostgreSQL 16** — Operational metadata and API backing store
3. **Redis 7.2** — Caching layer for low-latency access

## Snowflake Schema Design

### Database: RAW

The RAW database contains landing tables that mirror source system structures. Data is loaded via Kafka Sink Connectors and Spark jobs.

#### RAW.BANKING Schema

```sql
-- Core account data from T24
CREATE TABLE RAW.BANKING.ACCOUNTS (
    account_id          VARCHAR(20) PRIMARY KEY,
    customer_id         VARCHAR(20) NOT NULL,
    account_type        VARCHAR(20),        -- CURRENT, SAVINGS, LOAN, MORTGAGE
    currency            VARCHAR(3),
    balance             DECIMAL(18,2),
    available_balance   DECIMAL(18,2),
    status              VARCHAR(10),        -- ACTIVE, DORMANT, CLOSED, FROZEN
    opened_date         DATE,
    closed_date         DATE,
    branch_code         VARCHAR(10),
    interest_rate       DECIMAL(8,4),
    overdraft_limit     DECIMAL(18,2),
    _loaded_at          TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    _source_system      VARCHAR(20) DEFAULT 'T24',
    _cdc_operation      VARCHAR(1)           -- I=Insert, U=Update, D=Delete
);

-- Transaction records
CREATE TABLE RAW.BANKING.TRANSACTIONS (
    transaction_id      VARCHAR(30) PRIMARY KEY,
    account_id          VARCHAR(20) NOT NULL,
    transaction_type    VARCHAR(20),        -- CREDIT, DEBIT, TRANSFER, FEE
    amount              DECIMAL(18,2),
    currency            VARCHAR(3),
    balance_after       DECIMAL(18,2),
    description         VARCHAR(500),
    reference           VARCHAR(50),
    counterparty_name   VARCHAR(200),
    counterparty_account VARCHAR(34),       -- IBAN format
    transaction_date    TIMESTAMP_NTZ,
    value_date          DATE,
    channel             VARCHAR(20),        -- ONLINE, BRANCH, ATM, MOBILE, API
    fraud_score         DECIMAL(5,4),
    _loaded_at          TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    _source_system      VARCHAR(20) DEFAULT 'T24'
);
```

#### RAW.TRADING Schema

```sql
-- Trade lifecycle events from Murex
CREATE TABLE RAW.TRADING.TRADES (
    trade_id            VARCHAR(30) PRIMARY KEY,
    trade_version       INTEGER,
    instrument_id       VARCHAR(20),        -- Internal instrument ID
    isin                VARCHAR(12),
    asset_class         VARCHAR(20),        -- EQUITY, FIXED_INCOME, FX, DERIVATIVES
    direction           VARCHAR(4),         -- BUY, SELL
    quantity            DECIMAL(18,4),
    price               DECIMAL(18,8),
    notional            DECIMAL(18,2),
    currency            VARCHAR(3),
    trade_date          DATE,
    settlement_date     DATE,
    maturity_date       DATE,               -- For bonds/derivatives
    status              VARCHAR(20),        -- NEW, VERIFIED, EXECUTED, SETTLED, CANCELLED
    counterparty_id     VARCHAR(20),
    counterparty_name   VARCHAR(200),
    trader_id           VARCHAR(20),
    book                VARCHAR(50),
    strategy            VARCHAR(50),
    execution_venue     VARCHAR(50),        -- LSE, NYSE, OTC
    pnl_realized        DECIMAL(18,2),
    pnl_unrealized      DECIMAL(18,2),
    _loaded_at          TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    _source_system      VARCHAR(20) DEFAULT 'MUREX'
);

-- Real-time position snapshots
CREATE TABLE RAW.TRADING.POSITIONS (
    position_id         VARCHAR(30),
    portfolio_id        VARCHAR(30),
    instrument_id       VARCHAR(20),
    isin                VARCHAR(12),
    quantity            DECIMAL(18,4),
    avg_cost            DECIMAL(18,8),
    market_price        DECIMAL(18,8),
    market_value        DECIMAL(18,2),
    unrealized_pnl      DECIMAL(18,2),
    currency            VARCHAR(3),
    as_of_date          DATE,
    as_of_time          TIMESTAMP_NTZ,
    _loaded_at          TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);
```

#### RAW.CUSTOMER Schema

```sql
-- Unified customer data from multiple sources
CREATE TABLE RAW.CUSTOMER.PROFILES (
    source_customer_id  VARCHAR(30),
    source_system       VARCHAR(20),        -- T24, SALESFORCE, MOBILE_APP
    first_name          VARCHAR(100),
    last_name           VARCHAR(100),
    date_of_birth       DATE,
    email               VARCHAR(200),
    phone               VARCHAR(30),
    address_line1       VARCHAR(200),
    address_line2       VARCHAR(200),
    city                VARCHAR(100),
    postcode            VARCHAR(20),
    country             VARCHAR(3),
    nationality         VARCHAR(3),
    segment             VARCHAR(30),
    risk_rating         VARCHAR(10),
    kyc_status          VARCHAR(20),
    kyc_verified_date   DATE,
    kyc_expiry_date     DATE,
    pep_flag            BOOLEAN,
    sanctions_flag      BOOLEAN,
    _loaded_at          TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    PRIMARY KEY (source_customer_id, source_system)
);
```

### Database: ANALYTICS

The ANALYTICS database contains business-ready dimensional models built by dbt.

#### ANALYTICS.CORE Schema — Dimension Tables

```sql
-- Customer dimension (golden record)
CREATE TABLE ANALYTICS.CORE.DIM_CUSTOMER (
    customer_key        INTEGER AUTOINCREMENT PRIMARY KEY,
    customer_id         VARCHAR(20) UNIQUE,     -- MFS-CUST-XXXXXXXX
    first_name          VARCHAR(100),
    last_name           VARCHAR(100),
    full_name           VARCHAR(200),
    date_of_birth       DATE,
    age                 INTEGER,
    email               VARCHAR(200),
    phone               VARCHAR(30),
    full_address        VARCHAR(500),
    city                VARCHAR(100),
    country             VARCHAR(3),
    segment             VARCHAR(30),
    sub_segment         VARCHAR(50),
    risk_rating         VARCHAR(10),
    kyc_status          VARCHAR(20),
    relationship_manager VARCHAR(100),
    total_aum           DECIMAL(18,2),
    account_count       INTEGER,
    first_account_date  DATE,
    tenure_years        DECIMAL(5,1),
    confidence_score    DECIMAL(5,4),
    is_current          BOOLEAN DEFAULT TRUE,
    valid_from          TIMESTAMP_NTZ,
    valid_to            TIMESTAMP_NTZ,
    _etl_loaded_at      TIMESTAMP_NTZ
);

-- Instrument dimension
CREATE TABLE ANALYTICS.CORE.DIM_INSTRUMENT (
    instrument_key      INTEGER AUTOINCREMENT PRIMARY KEY,
    instrument_id       VARCHAR(20) UNIQUE,
    isin                VARCHAR(12),
    cusip               VARCHAR(9),
    sedol               VARCHAR(7),
    bloomberg_ticker    VARCHAR(30),
    name                VARCHAR(200),
    asset_class         VARCHAR(20),
    instrument_type     VARCHAR(30),
    currency            VARCHAR(3),
    exchange            VARCHAR(50),
    country_of_issue    VARCHAR(3),
    sector              VARCHAR(50),
    industry            VARCHAR(50),
    issuer              VARCHAR(200),
    maturity_date       DATE,
    coupon_rate         DECIMAL(8,4),
    is_active           BOOLEAN DEFAULT TRUE,
    _etl_loaded_at      TIMESTAMP_NTZ
);

-- Date dimension
CREATE TABLE ANALYTICS.CORE.DIM_DATE (
    date_key            INTEGER PRIMARY KEY,     -- YYYYMMDD
    full_date           DATE UNIQUE,
    day_of_week         INTEGER,
    day_name            VARCHAR(10),
    day_of_month        INTEGER,
    day_of_year         INTEGER,
    week_of_year        INTEGER,
    month_number        INTEGER,
    month_name          VARCHAR(10),
    quarter             INTEGER,
    year                INTEGER,
    is_business_day     BOOLEAN,
    is_month_end        BOOLEAN,
    is_quarter_end      BOOLEAN,
    fiscal_year         INTEGER,
    fiscal_quarter      INTEGER
);
```

#### ANALYTICS.CORE Schema — Fact Tables

```sql
-- Trade fact table
CREATE TABLE ANALYTICS.CORE.FCT_TRADES (
    trade_key           INTEGER AUTOINCREMENT PRIMARY KEY,
    trade_id            VARCHAR(30) UNIQUE,
    trade_date_key      INTEGER REFERENCES ANALYTICS.CORE.DIM_DATE(date_key),
    settlement_date_key INTEGER REFERENCES ANALYTICS.CORE.DIM_DATE(date_key),
    customer_key        INTEGER REFERENCES ANALYTICS.CORE.DIM_CUSTOMER(customer_key),
    instrument_key      INTEGER REFERENCES ANALYTICS.CORE.DIM_INSTRUMENT(instrument_key),
    direction           VARCHAR(4),
    quantity            DECIMAL(18,4),
    price               DECIMAL(18,8),
    notional            DECIMAL(18,2),
    commission          DECIMAL(18,2),
    tax                 DECIMAL(18,2),
    net_amount          DECIMAL(18,2),
    pnl_realized        DECIMAL(18,2),
    currency            VARCHAR(3),
    book                VARCHAR(50),
    status              VARCHAR(20),
    execution_venue     VARCHAR(50),
    _etl_loaded_at      TIMESTAMP_NTZ
);

-- Daily position fact table
CREATE TABLE ANALYTICS.CORE.FCT_POSITIONS (
    position_key        INTEGER AUTOINCREMENT PRIMARY KEY,
    date_key            INTEGER REFERENCES ANALYTICS.CORE.DIM_DATE(date_key),
    portfolio_id        VARCHAR(30),
    instrument_key      INTEGER REFERENCES ANALYTICS.CORE.DIM_INSTRUMENT(instrument_key),
    quantity            DECIMAL(18,4),
    avg_cost            DECIMAL(18,8),
    market_price        DECIMAL(18,8),
    market_value        DECIMAL(18,2),
    cost_basis          DECIMAL(18,2),
    unrealized_pnl      DECIMAL(18,2),
    weight_pct          DECIMAL(8,4),
    currency            VARCHAR(3),
    _etl_loaded_at      TIMESTAMP_NTZ
);

-- Transaction fact table
CREATE TABLE ANALYTICS.CORE.FCT_TRANSACTIONS (
    transaction_key     INTEGER AUTOINCREMENT PRIMARY KEY,
    transaction_id      VARCHAR(30) UNIQUE,
    date_key            INTEGER REFERENCES ANALYTICS.CORE.DIM_DATE(date_key),
    customer_key        INTEGER REFERENCES ANALYTICS.CORE.DIM_CUSTOMER(customer_key),
    account_id          VARCHAR(20),
    transaction_type    VARCHAR(20),
    amount              DECIMAL(18,2),
    currency            VARCHAR(3),
    channel             VARCHAR(20),
    fraud_score         DECIMAL(5,4),
    is_flagged          BOOLEAN,
    _etl_loaded_at      TIMESTAMP_NTZ
);
```

## PostgreSQL Schema

### pipeline_metadata Schema

```sql
-- Pipeline run tracking
CREATE TABLE pipeline_metadata.pipeline_runs (
    run_id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_name       VARCHAR(100) NOT NULL,
    dag_id              VARCHAR(100),
    status              VARCHAR(20) DEFAULT 'RUNNING',  -- RUNNING, SUCCESS, FAILED, SKIPPED
    started_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at        TIMESTAMPTZ,
    records_processed   BIGINT DEFAULT 0,
    records_failed      BIGINT DEFAULT 0,
    error_message       TEXT,
    parameters          JSONB,
    triggered_by        VARCHAR(50)         -- SCHEDULE, MANUAL, EVENT
);

-- Data quality results
CREATE TABLE pipeline_metadata.quality_results (
    result_id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id              UUID REFERENCES pipeline_metadata.pipeline_runs(run_id),
    suite_name          VARCHAR(100),
    expectation_type    VARCHAR(100),
    column_name         VARCHAR(100),
    success             BOOLEAN,
    observed_value      TEXT,
    expected_value      TEXT,
    evaluated_at        TIMESTAMPTZ DEFAULT NOW()
);
```

### data_catalog Schema

```sql
-- Table registry
CREATE TABLE data_catalog.tables (
    table_id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    database_name       VARCHAR(50),
    schema_name         VARCHAR(50),
    table_name          VARCHAR(100),
    description         TEXT,
    owner_team          VARCHAR(50),
    owner_email         VARCHAR(200),
    classification      VARCHAR(20),        -- PUBLIC, INTERNAL, CONFIDENTIAL, RESTRICTED
    pii_flag            BOOLEAN DEFAULT FALSE,
    freshness_sla       INTERVAL,
    row_count           BIGINT,
    size_bytes          BIGINT,
    last_updated        TIMESTAMPTZ,
    created_at          TIMESTAMPTZ DEFAULT NOW()
);

-- Column-level metadata
CREATE TABLE data_catalog.columns (
    column_id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    table_id            UUID REFERENCES data_catalog.tables(table_id),
    column_name         VARCHAR(100),
    data_type           VARCHAR(50),
    description         TEXT,
    is_nullable         BOOLEAN,
    is_pii              BOOLEAN DEFAULT FALSE,
    pii_type            VARCHAR(30),        -- NAME, EMAIL, PHONE, SSN, DOB, ADDRESS
    business_definition TEXT,
    example_values      TEXT,
    created_at          TIMESTAMPTZ DEFAULT NOW()
);
```

## Redis Data Structures

### Customer Profile Cache
```
Key:    customer:{customer_id}
Type:   Hash
TTL:    900 seconds (15 minutes)
Fields: first_name, last_name, segment, risk_rating, total_aum, kyc_status
```

### Market Data Cache
```
Key:    market:{instrument_id}:latest
Type:   Hash
TTL:    30 seconds
Fields: last_price, bid, ask, volume, timestamp, source
```

### API Rate Limiting
```
Key:    ratelimit:{client_id}:{window}
Type:   Sorted Set
TTL:    60 seconds
Members: Request timestamps (score = unix timestamp)
```

### Pipeline Checkpoint
```
Key:    checkpoint:{pipeline_name}
Type:   Hash
TTL:    None (persistent)
Fields: last_offset, last_timestamp, partition, consumer_group
```

### Real-Time Dashboard Metrics
```
Key:    dashboard:trade_volume:{date}
Type:   Hash
TTL:    86400 seconds (24 hours)
Fields: hourly counts (h00, h01, ..., h23), total
```
