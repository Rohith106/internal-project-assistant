# DataForge Platform — API Documentation

## Overview

The DataForge platform exposes three REST API services for data access, administration, and real-time streaming. All APIs are built with FastAPI and deployed on Kubernetes.

**Base URLs:**
- Data API: `https://api.dataforge.meridian.internal/data/v2`
- Admin API: `https://api.dataforge.meridian.internal/admin/v1`
- Streaming API: `wss://api.dataforge.meridian.internal/stream/v1`

## Authentication

All API requests require OAuth2 Bearer Token authentication via Meridian's Azure Active Directory.

### Token Acquisition

```
POST https://login.microsoftonline.com/meridian-tenant-id/oauth2/v2.0/token

Body (x-www-form-urlencoded):
  grant_type=client_credentials
  client_id=<your-service-client-id>
  client_secret=<your-service-client-secret>
  scope=api://dataforge/.default

Response:
{
  "access_token": "eyJhbGciOiJSUzI1NiIs...",
  "token_type": "Bearer",
  "expires_in": 3600
}
```

### Request Header
```
Authorization: Bearer <access_token>
X-Request-ID: <uuid>  (optional, for tracing)
X-Client-Name: <your-service-name>
```

### RBAC Roles

| Role | Permissions |
|------|------------|
| `dataforge-reader` | Read data products, query APIs |
| `dataforge-writer` | Write data, trigger ingestion |
| `dataforge-admin` | Full access including configuration |
| `dataforge-analyst` | Read analytics data, export reports |

## Data API Endpoints

### GET /data/v2/customers/{customer_id}

Retrieves the unified Customer 360 profile.

**Parameters:**
- `customer_id` (path, required): Meridian customer ID (format: MFS-CUST-XXXXXXXX)
- `fields` (query, optional): Comma-separated list of fields to return
- `include_history` (query, optional): Include change history (default: false)

**Response (200):**
```json
{
  "customer_id": "MFS-CUST-00123456",
  "golden_record": {
    "first_name": "John",
    "last_name": "Smith",
    "date_of_birth": "1985-03-15",
    "email": "john.smith@email.com",
    "phone": "+44-7700-900123",
    "segment": "WEALTH_MANAGEMENT",
    "risk_rating": "MEDIUM",
    "kyc_status": "VERIFIED",
    "kyc_expiry": "2026-09-30",
    "relationship_manager": "Sarah Thompson",
    "total_aum": 2450000.00,
    "currency": "GBP"
  },
  "accounts": [
    {
      "account_id": "ACC-001234",
      "type": "CURRENT",
      "balance": 45230.50,
      "currency": "GBP",
      "status": "ACTIVE",
      "opened_date": "2018-06-12"
    }
  ],
  "last_updated": "2025-11-15T14:23:45Z",
  "confidence_score": 0.97,
  "source_systems": ["T24", "SALESFORCE", "MOBILE_APP"]
}
```

**Error Responses:**
- `404`: Customer not found
- `403`: Insufficient permissions (requires PII access scope)
- `429`: Rate limit exceeded

### GET /data/v2/trades

Retrieves trade data with filtering and pagination.

**Parameters:**
- `instrument_id` (query, optional): Filter by instrument (ISIN format)
- `counterparty_id` (query, optional): Filter by counterparty
- `trade_date_from` (query, optional): Start date (ISO 8601)
- `trade_date_to` (query, optional): End date (ISO 8601)
- `status` (query, optional): EXECUTED, SETTLED, CANCELLED, PENDING
- `asset_class` (query, optional): EQUITY, FIXED_INCOME, FX, DERIVATIVES
- `page` (query, optional): Page number (default: 1)
- `page_size` (query, optional): Results per page (default: 50, max: 500)
- `sort_by` (query, optional): Field to sort by (default: trade_date)
- `sort_order` (query, optional): asc or desc (default: desc)

**Response (200):**
```json
{
  "data": [
    {
      "trade_id": "TRD-2025-00456789",
      "instrument": {
        "isin": "GB0002634946",
        "name": "BAE Systems PLC",
        "asset_class": "EQUITY",
        "currency": "GBP"
      },
      "direction": "BUY",
      "quantity": 10000,
      "price": 12.45,
      "notional": 124500.00,
      "trade_date": "2025-11-15",
      "settlement_date": "2025-11-17",
      "status": "SETTLED",
      "counterparty": "Goldman Sachs International",
      "trader": "Mark Stevens",
      "book": "UK_EQUITY_FLOW",
      "pnl": 3200.00
    }
  ],
  "pagination": {
    "page": 1,
    "page_size": 50,
    "total_records": 1234,
    "total_pages": 25
  }
}
```

### GET /data/v2/positions

Returns current portfolio positions.

**Parameters:**
- `portfolio_id` (query, optional): Filter by portfolio
- `asset_class` (query, optional): Filter by asset class
- `as_of_date` (query, optional): Historical position date (default: today)

**Response (200):**
```json
{
  "as_of_date": "2025-11-15",
  "positions": [
    {
      "portfolio_id": "PF-UK-EQUITY-01",
      "instrument_isin": "GB0002634946",
      "instrument_name": "BAE Systems PLC",
      "quantity": 150000,
      "avg_cost": 11.23,
      "market_price": 12.45,
      "market_value": 1867500.00,
      "unrealized_pnl": 183000.00,
      "currency": "GBP",
      "weight_pct": 2.34
    }
  ],
  "summary": {
    "total_market_value": 79800000.00,
    "total_unrealized_pnl": 4500000.00,
    "position_count": 245
  }
}
```

### GET /data/v2/market-data/{instrument_id}

Returns current and historical market data.

**Parameters:**
- `instrument_id` (path, required): ISIN or Bloomberg ticker
- `interval` (query, optional): TICK, 1MIN, 5MIN, 1HOUR, 1DAY (default: 1DAY)
- `from` (query, optional): Start datetime
- `to` (query, optional): End datetime

**Response (200):**
```json
{
  "instrument_id": "GB0002634946",
  "name": "BAE Systems PLC",
  "current": {
    "last_price": 12.45,
    "bid": 12.44,
    "ask": 12.46,
    "volume": 3456789,
    "timestamp": "2025-11-15T16:35:00Z",
    "source": "BLOOMBERG"
  },
  "history": [
    {
      "date": "2025-11-15",
      "open": 12.30,
      "high": 12.55,
      "low": 12.25,
      "close": 12.45,
      "volume": 3456789
    }
  ]
}
```

### POST /data/v2/query

Execute ad-hoc analytical queries against data products.

**Request Body:**
```json
{
  "data_product": "trading.positions",
  "query": {
    "select": ["portfolio_id", "SUM(market_value) as total_value"],
    "where": {
      "asset_class": "EQUITY",
      "as_of_date": "2025-11-15"
    },
    "group_by": ["portfolio_id"],
    "order_by": {"total_value": "desc"},
    "limit": 10
  },
  "format": "json"
}
```

**Response (200):**
```json
{
  "columns": ["portfolio_id", "total_value"],
  "data": [
    ["PF-UK-EQUITY-01", 79800000.00],
    ["PF-US-EQUITY-01", 65400000.00]
  ],
  "row_count": 2,
  "execution_time_ms": 245
}
```

## Admin API Endpoints

### GET /admin/v1/pipelines

List all pipeline configurations and their status.

### POST /admin/v1/pipelines/{pipeline_id}/trigger

Manually trigger a pipeline run.

**Parameters:**
- `pipeline_id` (path, required): Pipeline identifier
- `parameters` (body, optional): Runtime parameters override

### GET /admin/v1/pipelines/{pipeline_id}/runs

Get pipeline run history.

### GET /admin/v1/health

System health check endpoint.

**Response (200):**
```json
{
  "status": "healthy",
  "components": {
    "kafka": "healthy",
    "snowflake": "healthy",
    "redis": "healthy",
    "postgres": "healthy",
    "spark": "healthy",
    "airflow": "healthy"
  },
  "version": "2.4.1",
  "uptime_seconds": 2592000
}
```

## Streaming API (WebSocket)

### Connection

```javascript
const ws = new WebSocket(
  'wss://api.dataforge.meridian.internal/stream/v1/subscribe',
  { headers: { 'Authorization': 'Bearer <token>' } }
);
```

### Subscribe to Topics

```json
{
  "action": "subscribe",
  "topics": ["trades.EQUITY", "market-data.GB0002634946"],
  "filters": {
    "min_notional": 100000
  }
}
```

### Message Format

```json
{
  "topic": "trades.EQUITY",
  "event_type": "TRADE_EXECUTED",
  "timestamp": "2025-11-15T14:23:45.123Z",
  "data": {
    "trade_id": "TRD-2025-00456789",
    "instrument": "GB0002634946",
    "direction": "BUY",
    "quantity": 10000,
    "price": 12.45
  }
}
```

## Rate Limiting

| Tier | Rate Limit | Burst |
|------|-----------|-------|
| Standard | 1,000 req/min | 50 req/sec |
| Premium | 5,000 req/min | 200 req/sec |
| Internal | 10,000 req/min | 500 req/sec |

Rate limit headers are included in every response:
```
X-RateLimit-Limit: 1000
X-RateLimit-Remaining: 456
X-RateLimit-Reset: 1700000000
```

## Error Codes

| Code | Meaning | Resolution |
|------|---------|------------|
| 400 | Bad Request | Check request parameters and body format |
| 401 | Unauthorized | Token expired or invalid; re-authenticate |
| 403 | Forbidden | Insufficient role permissions |
| 404 | Not Found | Resource does not exist |
| 429 | Too Many Requests | Reduce request frequency; check rate limit headers |
| 500 | Internal Server Error | Contact DataForge support team |
| 503 | Service Unavailable | System under maintenance; retry after Retry-After header |
