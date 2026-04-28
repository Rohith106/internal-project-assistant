# DataForge Platform — Developer Onboarding Guide

## Welcome to DataForge!

This guide will help you get set up and productive on the DataForge platform. Follow the steps below in order. Most developers are fully onboarded within 3-5 days.

## Day 1: Access & Environment Setup

### Step 1: Request Access

Submit access requests through Meridian's ServiceNow portal for the following:

| System | Access Type | Approver | Typical SLA |
|--------|-----------|----------|-------------|
| GitLab (meridian/dataforge) | Developer role | Tech Lead | 1 day |
| Azure AD | dataforge-reader role | Team Lead | 1 day |
| AWS Console | dataforge-dev account | DevOps Lead | 2 days |
| Snowflake | DATAFORGE_DEV role | Data Governance | 2 days |
| Jira (MFS-DATAFORGE) | Developer | Scrum Master | 1 day |
| Confluence (DataForge space) | Editor | Tech Lead | 1 day |
| Slack channels | Join #dataforge-* | Self-service | Immediate |
| PagerDuty | On-call schedule | Engineering Manager | 3 days |
| VPN (Meridian GlobalProtect) | Standard access | IT Service Desk | 1 day |

### Step 2: Development Machine Setup

#### Required Software

```bash
# 1. Install Homebrew (macOS) or use your package manager
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# 2. Install core tools
brew install python@3.12 java@17 node@20 docker kubectl helm terraform

# 3. Install additional development tools
brew install awscli jq yq kafka git-lfs pre-commit

# 4. Install Python tools
pip install poetry dbt-snowflake airflow great-expectations

# 5. Install IDE
# Recommended: VS Code with extensions:
#   - Python
#   - Jupyter
#   - Docker
#   - Kubernetes
#   - SQL Tools + Snowflake Driver
#   - GitLens

# 6. Configure AWS CLI
aws configure --profile dataforge-dev
# Region: us-east-1
# Output: json

# 7. Configure kubectl
aws eks update-kubeconfig --name dataforge-dev --region us-east-1 --profile dataforge-dev
```

#### Clone Repositories

```bash
# Clone all DataForge repositories
mkdir -p ~/projects/dataforge && cd ~/projects/dataforge

git clone git@gitlab.meridian.internal:meridian/dataforge/infrastructure.git
git clone git@gitlab.meridian.internal:meridian/dataforge/pipelines.git
git clone git@gitlab.meridian.internal:meridian/dataforge/orchestration.git
git clone git@gitlab.meridian.internal:meridian/dataforge/api.git
git clone git@gitlab.meridian.internal:meridian/dataforge/monitoring.git
git clone git@gitlab.meridian.internal:meridian/dataforge/quality.git
git clone git@gitlab.meridian.internal:meridian/dataforge/docs.git
```

### Step 3: Local Development Environment

#### Running Services Locally with Docker Compose

```bash
cd ~/projects/dataforge/infrastructure/local-dev

# Start local Kafka, PostgreSQL, Redis
docker-compose up -d

# Verify services are running
docker-compose ps

# Services available locally:
# Kafka:      localhost:9092
# PostgreSQL: localhost:5432 (user: dataforge, password: localdev123)
# Redis:      localhost:6379
# Kafka UI:   localhost:8080
```

#### Running Spark Jobs Locally

```bash
cd ~/projects/dataforge/pipelines

# Install dependencies
poetry install

# Run a Spark job locally
python -m spark_jobs.trade_enrichment --env local --input sample_data/trades.json

# Run unit tests
poetry run pytest tests/ -v
```

#### Running API Service Locally

```bash
cd ~/projects/dataforge/api

# Install dependencies
poetry install

# Start FastAPI server
poetry run uvicorn src.main:app --reload --port 8000

# API docs: http://localhost:8000/docs
# Health check: http://localhost:8000/health
```

## Day 2: Understanding the System

### Recommended Reading Order

1. **Start here:** [01_project_overview.md] — Understand the business context and team
2. **Architecture:** [02_system_architecture.md] — Learn the overall system design
3. **Data Flow:** [03_data_pipeline.md] — Understand how data moves through the system
4. **APIs:** [04_api_documentation.md] — Learn the API interfaces
5. **Database:** [05_database_schema.md] — Explore the data models
6. **Deep dives:** Security, Monitoring, Deployment docs as needed

### Key Concepts to Understand

- **Event-Driven Architecture:** Everything flows through Kafka topics. Understand producers, consumers, and topics.
- **CDC (Change Data Capture):** Debezium captures database changes in real-time. Understand how source system changes become Kafka events.
- **dbt Models:** SQL transformations in Snowflake follow the staging → intermediate → marts pattern.
- **Hybrid Retrieval:** Streaming pipelines provide near real-time data; batch pipelines provide completeness and reconciliation.

### Explore the Dev Environment

```bash
# Check running pipelines in dev
kubectl get pods -n dataforge-processing

# View Airflow DAGs
# Open: https://airflow.dataforge-dev.meridian.internal

# Query Snowflake (dev)
# Open: https://app.snowflake.com/meridian-dataforge-dev
# Run: SELECT COUNT(*) FROM RAW.TRADING.TRADES WHERE trade_date = CURRENT_DATE();

# View Grafana dashboards
# Open: https://grafana.dataforge-dev.meridian.internal
```

## Day 3: Hands-On Exercises

### Exercise 1: Trace a Data Flow

Follow a trade event from source to analytics:

1. Produce a test trade event to Kafka:
   ```bash
   python scripts/produce_test_trade.py --topic trading.raw.trades
   ```
2. Watch the Spark Streaming job process it:
   ```bash
   kubectl logs -f deployment/trade-enrichment-job -n dataforge-processing
   ```
3. Verify it appears in Snowflake:
   ```sql
   SELECT * FROM RAW.TRADING.TRADES
   WHERE trade_id = 'TEST-001'
   ORDER BY _loaded_at DESC LIMIT 1;
   ```

### Exercise 2: Create a Simple dbt Model

1. Navigate to the dbt project:
   ```bash
   cd ~/projects/dataforge/orchestration/dbt_dataforge
   ```
2. Create a new staging model:
   ```sql
   -- models/staging/stg_test_exercise.sql
   SELECT
       trade_id,
       instrument_id,
       direction,
       quantity,
       price,
       quantity * price AS notional_value,
       trade_date
   FROM {{ source('trading', 'trades') }}
   WHERE trade_date = CURRENT_DATE()
   ```
3. Run the model:
   ```bash
   dbt run --select stg_test_exercise --target dev
   ```

### Exercise 3: Write a Data Quality Check

1. Navigate to the quality project:
   ```bash
   cd ~/projects/dataforge/quality
   ```
2. Add a Great Expectations check:
   ```python
   # tests/test_trade_quality.py
   def test_trade_prices_positive(batch):
       result = batch.expect_column_values_to_be_between(
           column="price",
           min_value=0,
           max_value=1000000,
           mostly=0.99
       )
       assert result.success
   ```

## Day 4-5: Team Integration

### Attend Key Meetings

| Meeting | When | Purpose |
|---------|------|---------|
| Daily Standup | 09:30 AM EST | Share progress, blockers |
| Sprint Planning | Monday 10:00 AM | Plan sprint work |
| Architecture Review | Wednesday 10:00 AM | Cross-team sync, design discussions |
| Demo Friday | Friday 3:00 PM | Sprint demo to stakeholders |
| Tech Debt Review | Bi-weekly Thursday | Address technical debt items |

### Pick Up Your First Task

1. Check the Jira board for tasks tagged `good-first-issue`
2. Common starter tasks:
   - Add a new column to a staging model
   - Write data quality tests for an existing pipeline
   - Add monitoring for a new metric
   - Fix a documentation gap
3. Follow the branching strategy:
   ```bash
   git checkout develop
   git pull origin develop
   git checkout -b feature/MFS-1234-add-column-to-stg-accounts
   # ... make changes ...
   git push origin feature/MFS-1234-add-column-to-stg-accounts
   # Create merge request in GitLab
   ```

### Code Review Guidelines

- All changes require 2 approvals before merging
- Use conventional commits: `feat:`, `fix:`, `docs:`, `refactor:`, `test:`
- Include tests for all new pipeline logic
- Update documentation for any interface changes
- Run `pre-commit` hooks before pushing

## Key Contacts

| Need Help With | Contact | Channel |
|---------------|---------|---------|
| Architecture questions | Rajesh Krishnamurthy | Slack DM or #dataforge-engineering |
| Pipeline development | Sarah Chen | Slack DM |
| Kafka / Streaming | Marcus Williams | Slack DM |
| Airflow / dbt | Priya Sharma | Slack DM |
| API questions | James O'Brien | Slack DM |
| DevOps / Infrastructure | Viktor Petrov | Slack #dataforge-devops |
| Access issues | IT Service Desk | ServiceNow portal |
| Snowflake access | Alan Stewart | Email: alan.stewart@meridian.com |

## Frequently Asked Questions (New Joiners)

**Q: How do I connect to Snowflake?**
A: Use the Snowflake web UI at `https://app.snowflake.com/meridian-dataforge-dev` or configure your SQL client with the account `meridian-dataforge-dev`, your Azure AD credentials, and the `DATAFORGE_DEV` role.

**Q: How do I view Kafka messages?**
A: Use the Kafka UI at `https://kafka-ui.dataforge-dev.meridian.internal` or the CLI:
```bash
kafka-console-consumer.sh --bootstrap-server kafka-dev:9092 --topic trading.raw.trades --from-beginning --max-messages 5
```

**Q: How do I trigger an Airflow DAG manually?**
A: Go to the Airflow UI, find the DAG, click the "Play" button, or use:
```bash
airflow dags trigger daily_reconciliation --conf '{"date": "2025-11-15"}'
```

**Q: Where are the API docs?**
A: FastAPI auto-generates docs at `https://api.dataforge-dev.meridian.internal/data/v2/docs`

**Q: How do I get production access?**
A: Production access requires: 1) Completion of onboarding, 2) Security awareness training, 3) Approval from Engineering Manager. Submit request via ServiceNow after Day 5.
