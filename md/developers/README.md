# Developer, Engineering & Operations Documentation (`md/developers/`)

Technical architecture, database schemas, API specs, SLA mechanics, DevOps deployment, and internal governance documentation for engineers, DevOps, Business Support, and Admins.

| Document | Focus |
| :--- | :--- |
| [ARCHITECTURE.md](ARCHITECTURE.md) | 3-tier topology, modular backend/frontend structure, RBAC, and concurrency design |
| [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) | All 21 PostgreSQL tables, Alembic migration changelog (`16f3f2f04733` to `d7a4c2e91f05`), pool/TTL settings, and Redis wiring |
| [TECH_STACK.md](TECH_STACK.md) | Complete frontend, backend, database, security, and Docker Compose breakdown |
| [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md) | Local development setup, `pytest` / `oxlint` checks, and parallel module ownership |
| [DEVOPS_DEPLOYMENT.md](DEVOPS_DEPLOYMENT.md) | Container topology, `.env` variables, DB pool limits, backups, and cloud checklist |
| [FRD.md](FRD.md) | Detailed functional specifications (`FR-1` to `FR-6`), including SLA timers and breach alerts |
| [ADMIN_GOVERNANCE_GUIDE.md](ADMIN_GOVERNANCE_GUIDE.md) | Space isolation, custom roles, hierarchy enforcement, SLA policy, and audit recovery |
| [INTERNAL_OPERATIONS_PLAYBOOK.md](INTERNAL_OPERATIONS_PLAYBOOK.md) | Day-to-day Business Support & Developer triage, briefs, blockers, and SLA workflow |
| [TICKET_MANAGEMENT_MODULES_AND_CATEGORIES.md](TICKET_MANAGEMENT_MODULES_AND_CATEGORIES.md) | CAG portal taxonomy, routing, and role-specific ticket form behavior |
| [SECURITY_AND_FEATURE_EVALUATION_REPORT.md](SECURITY_AND_FEATURE_EVALUATION_REPORT.md) | Technical review of proposed changes (what to cherry-pick vs. defer/skip) |
| [CODEBASE_COMPARISON_AND_CHANGES.md](CODEBASE_COMPARISON_AND_CHANGES.md) | Summary of external developer comparison baseline |
