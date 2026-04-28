# DataForge Platform — Security & Compliance

## Security Architecture

The DataForge platform implements defense-in-depth security across all layers, meeting requirements for financial services regulatory compliance including PCI-DSS, GDPR, Basel III, and MiFID II.

## Authentication & Authorization

### OAuth2 / OpenID Connect

All user and service authentication flows through Meridian's Azure Active Directory (Azure AD).

**User Authentication Flow:**
1. User accesses DataForge portal
2. Redirect to Azure AD login page
3. User authenticates with credentials + MFA
4. Azure AD issues JWT access token with user claims
5. Token presented to DataForge APIs
6. API validates token signature and claims
7. RBAC policies evaluated for authorization

**Service-to-Service Authentication:**
- OAuth2 Client Credentials flow
- Each microservice has a dedicated Azure AD App Registration
- Client certificates used for high-security service accounts
- Token lifetime: 1 hour, auto-refreshed

### JWT Token Structure

```json
{
  "iss": "https://login.microsoftonline.com/meridian-tenant-id/v2.0",
  "sub": "user-object-id",
  "aud": "api://dataforge",
  "exp": 1700000000,
  "iat": 1699996400,
  "roles": ["dataforge-reader", "dataforge-analyst"],
  "groups": ["sg-dataforge-trading-team"],
  "name": "John Smith",
  "email": "john.smith@meridian.com",
  "department": "Trading Technology"
}
```

### Role-Based Access Control (RBAC)

| Role | API Access | Snowflake Access | Kafka Access |
|------|-----------|-----------------|--------------|
| dataforge-reader | Read data APIs | SELECT on ANALYTICS | Consumer on public topics |
| dataforge-writer | Read + Write APIs | INSERT on RAW | Producer + Consumer |
| dataforge-admin | Full API access | Full access | Full access (all topics) |
| dataforge-analyst | Analytics APIs only | SELECT on ANALYTICS | No access |
| dataforge-compliance | Audit APIs | SELECT on GOVERNANCE | Consumer on audit topics |

### Data-Level Security

**Snowflake Row-Level Security:**
```sql
-- Restrict traders to see only their own book's positions
CREATE OR REPLACE ROW ACCESS POLICY trading_book_policy
AS (book VARCHAR) RETURNS BOOLEAN ->
  CASE
    WHEN CURRENT_ROLE() = 'DATAFORGE_ADMIN' THEN TRUE
    WHEN book IN (SELECT allowed_book FROM access_control.user_books
                  WHERE user_email = CURRENT_USER()) THEN TRUE
    ELSE FALSE
  END;

ALTER TABLE ANALYTICS.CORE.FCT_TRADES
  ADD ROW ACCESS POLICY trading_book_policy ON (book);
```

**Column-Level Masking (PII):**
```sql
-- Mask customer PII for non-privileged roles
CREATE OR REPLACE MASKING POLICY pii_mask AS (val VARCHAR) RETURNS VARCHAR ->
  CASE
    WHEN CURRENT_ROLE() IN ('DATAFORGE_ADMIN', 'DATAFORGE_COMPLIANCE') THEN val
    ELSE '***MASKED***'
  END;

ALTER TABLE ANALYTICS.CORE.DIM_CUSTOMER
  MODIFY COLUMN email SET MASKING POLICY pii_mask;
ALTER TABLE ANALYTICS.CORE.DIM_CUSTOMER
  MODIFY COLUMN phone SET MASKING POLICY pii_mask;
ALTER TABLE ANALYTICS.CORE.DIM_CUSTOMER
  MODIFY COLUMN date_of_birth SET MASKING POLICY pii_mask;
```

## Encryption

### Data at Rest
- **Snowflake:** AES-256 encryption (Snowflake-managed keys + customer-managed key via AWS KMS)
- **S3 Data Lake:** SSE-S3 with AES-256, bucket policy enforces encryption
- **PostgreSQL (RDS):** AES-256 encryption via AWS KMS
- **Redis (ElastiCache):** At-rest encryption enabled
- **EBS Volumes:** AES-256 encryption for all Kubernetes worker nodes

### Data in Transit
- **API Traffic:** TLS 1.3 enforced, minimum TLS 1.2
- **Kafka:** mTLS between brokers and clients, SASL/SCRAM for authentication
- **Database Connections:** SSL/TLS required for all database connections
- **Service Mesh (Istio):** Automatic mTLS between all services in the mesh
- **External Integrations:** VPN or AWS Direct Connect with IPSec

### Secrets Management

All secrets are stored in HashiCorp Vault:

```
vault/
├── secret/
│   ├── dataforge/
│   │   ├── snowflake/          # Snowflake credentials
│   │   ├── postgresql/         # RDS credentials
│   │   ├── redis/              # ElastiCache passwords
│   │   ├── kafka/              # Kafka SASL credentials
│   │   ├── azure-ad/           # OAuth client secrets
│   │   ├── api-keys/           # Third-party API keys
│   │   └── certificates/       # TLS certificates
```

- **Secret Rotation:** Automated rotation every 90 days for database passwords, 365 days for certificates
- **Dynamic Secrets:** Vault generates short-lived database credentials on demand
- **Kubernetes Integration:** Vault Agent Injector provides secrets to pods via annotations

## Network Security

### Security Groups

| Component | Inbound Rules | Outbound Rules |
|-----------|--------------|----------------|
| API Load Balancer | 443 from Meridian VPN CIDR | All to EKS nodes |
| EKS Worker Nodes | 443, 8000 from ALB | Kafka, RDS, Redis, S3, internet (NAT) |
| Kafka (MSK) | 9092, 9094 from EKS | Inter-broker replication |
| PostgreSQL (RDS) | 5432 from EKS, bastion | None |
| Redis (ElastiCache) | 6379 from EKS | None |

### Network Policies (Kubernetes)

```yaml
# Only allow API pods to access PostgreSQL
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: allow-api-to-postgres
  namespace: dataforge-api
spec:
  podSelector:
    matchLabels:
      app: dataforge-data-api
  policyTypes:
    - Egress
  egress:
    - to:
        - ipBlock:
            cidr: 10.0.100.0/24    # RDS subnet
      ports:
        - protocol: TCP
          port: 5432
```

## Compliance

### GDPR Compliance

- **Data Subject Access Requests (DSAR):** Automated pipeline to extract all data for a customer within 72 hours
- **Right to Erasure:** Soft-delete with 30-day purge cycle, cascades across all systems
- **Data Minimization:** PII fields are masked in non-production environments
- **Consent Management:** Integrated with Meridian's consent platform
- **Data Processing Register:** Maintained in the data catalog with classification tags
- **DPO Contact:** dpo@meridian.com

### PCI-DSS Requirements

- Card data (PAN) is tokenized at ingestion; raw card numbers never stored in DataForge
- Tokenization service: Meridian's Payment Token Vault
- Quarterly vulnerability scans (Qualys)
- Annual penetration testing (NCC Group)
- Access to cardholder data environment requires additional MFA

### Audit Logging

All actions are logged to an immutable audit trail:

```json
{
  "timestamp": "2025-11-15T14:23:45.123Z",
  "event_type": "DATA_ACCESS",
  "user": "john.smith@meridian.com",
  "service": "dataforge-data-api",
  "action": "GET",
  "resource": "/data/v2/customers/MFS-CUST-00123456",
  "ip_address": "10.0.50.23",
  "user_agent": "DataForge-Client/1.2",
  "response_code": 200,
  "data_classification": "CONFIDENTIAL",
  "pii_accessed": true,
  "request_id": "req-abc123"
}
```

- **Storage:** AWS CloudWatch Logs → Kinesis → S3 (immutable, WORM)
- **Retention:** 7 years for compliance, searchable via Elasticsearch
- **Alerting:** Real-time alerts for suspicious access patterns

## Incident Response

### Severity Levels

| Level | Description | Response Time | Examples |
|-------|------------|---------------|---------|
| SEV-1 | Data breach, complete platform outage | 15 minutes | Unauthorized data access, full Kafka cluster down |
| SEV-2 | Major functionality degraded | 30 minutes | Pipeline failures affecting reporting, API errors > 5% |
| SEV-3 | Minor issue, workaround available | 2 hours | Single pipeline failure, performance degradation |
| SEV-4 | Low impact, cosmetic issues | Next business day | Dashboard display issues, non-critical alerts |

### Incident Response Contacts

- **On-Call Engineer:** PagerDuty rotation (dataforge-oncall)
- **Security Incident:** security@meridian.com + Slack #security-incidents
- **Data Breach:** CISO office notification within 1 hour, regulatory notification within 72 hours
