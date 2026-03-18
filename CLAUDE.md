# ChaseGuard — Full Project Context for Claude Code

You are working on **ChaseGuard**, a full-stack enterprise banking application built for the JPMorgan Chase × Bournemouth University Software Engineering in Industry programme. The demo is on **6th May 2026**. The project runs from 9th March to 6th May (8 weeks).

---

## PROJECT OVERVIEW

ChaseGuard is an intelligent banking platform with 4 user roles (Customer, Teller, Compliance Officer, Admin), real-time fraud detection, comprehensive audit logging, and a financial wellness dashboard. It is NOT a basic CRUD banking app — it mirrors real enterprise banking workflows that JPMorgan engineers would recognise.

---

## TECH STACK

| Layer | Technology | Version |
|-------|-----------|---------|
| Backend | Django + Django REST Framework | 5.1+ / 3.15+ |
| Auth | SimpleJWT (JSON Web Tokens) | 5.3+ |
| API Docs | drf-spectacular (OpenAPI 3.0 / Swagger / ReDoc) | 0.27+ |
| Database | PostgreSQL | 16 |
| Async | Celery + Redis | 5.4+ / 7+ |
| Frontend | React + React Router | 18.2+ / 6.22+ |
| Charts | Recharts | 2.12+ |
| HTTP Client | Axios | 1.6+ |
| Containers | Docker Compose | 3.8+ |
| CI/CD | GitHub Actions + Jenkins | Latest |
| Testing | pytest + React Testing Library | 8.0+ |
| Mutation Testing | mutmut (backend) + Stryker (frontend) | Latest |

---

## REPO STRUCTURE

```
bu_banking/
├── manage.py
├── requirements.txt
├── requirements-mutation.txt
├── setup.cfg                          # mutmut config
├── pytest.ini                         # pytest config with coverage
├── conftest.py                        # Shared fixtures (api_client, make_user)
├── Dockerfile
├── docker-compose.yml                 # 4 services: db, redis, backend, celery
├── Jenkinsfile
├── run_mutation_tests.sh
├── MUTATION_TESTING_GUIDE.md
├── .env.example
├── .github/
│   └── workflows/
│       ├── ci.yml                     # Main CI: tests + lint + frontend build
│       └── mutation-testing.yml       # Weekly mutation testing
│
├── extra_credit_union/                # Django project settings
│   ├── settings.py                    # PostgreSQL, JWT, CORS, Celery, audit middleware
│   ├── urls.py                        # API versioning under /api/v1/
│   ├── celery.py
│   ├── wsgi.py
│   └── asgi.py
│
├── accounts/                          # User management & auth
│   ├── models.py                      # Custom User model (UUID PK, email login, role field)
│   ├── serializers.py                 # Registration, login, profile, user management
│   ├── views.py                       # Auth endpoints (register/login/refresh/logout), user CRUD
│   ├── permissions.py                 # IsCustomer, IsTeller, IsComplianceOfficer, IsBankAdmin, IsStaffRole, IsComplianceOrAdmin, IsOwnerOrStaff
│   ├── urls.py                        # /api/v1/auth/*
│   ├── urls_users.py                  # /api/v1/users/*
│   ├── admin.py
│   ├── tests.py                       # Registration, login, profile, admin tests
│   └── management/commands/
│       └── seed_data.py               # Creates 5 demo users + accounts + transactions
│
├── banking/                           # Core banking operations
│   ├── models.py                      # BankAccount (8-digit acc num, sort code, balance, status) + Transaction (UUID, reference TXN-xxx, atomic transfers, risk_score) + Beneficiary
│   ├── serializers.py                 # TransferSerializer (atomic with SELECT FOR UPDATE), DepositSerializer, AccountSerializer, BeneficiarySerializer
│   ├── views.py                       # Accounts CRUD, transfer endpoint, deposit (staff only), transaction history, beneficiaries
│   ├── urls_accounts.py               # /api/v1/accounts/*
│   ├── urls_transactions.py           # /api/v1/transactions/*, /api/v1/transactions/transfer/, /api/v1/transactions/deposit/
│   ├── urls_beneficiaries.py          # /api/v1/beneficiaries/*
│   ├── admin.py
│   └── tests.py                       # Account creation, transfers (success + failures), deposits, history
│
├── compliance/                        # Audit logging
│   ├── models.py                      # AuditLog (user, action, resource, IP, user_agent, http_method, status_code, timestamp)
│   ├── middleware.py                   # AuditLogMiddleware — auto-logs every API request
│   ├── serializers.py                 # AuditLog read-only serializer
│   ├── views.py                       # Audit log list with search/filter (compliance + admin only)
│   ├── urls.py                        # /api/v1/audit/*
│   └── admin.py
│
├── fraud/                             # Fraud detection (Phase 2 — not yet implemented)
│   ├── models.py                      # Placeholder — will hold FraudRule, FraudAlert, RiskScore
│   ├── admin.py
│   └── apps.py
│
├── analytics/                         # Financial wellness (Phase 3 — not yet implemented)
│   ├── models.py                      # Placeholder — will hold SpendingCategory, Budget, SavingsGoal
│   ├── admin.py
│   └── apps.py
│
└── frontend/
    ├── package.json
    ├── stryker.config.mjs             # Stryker mutation testing config
    ├── public/
    │   └── index.html
    └── src/
        ├── index.js
        ├── App.js                     # React Router with protected routes, role-based guards
        ├── App.css                    # Full design system (JPMorgan navy/blue palette, cards, badges)
        ├── context/
        │   └── AuthContext.js         # JWT token state, login/register/logout, auto-refresh on 401, role properties (isCustomer, isTeller, isCompliance, isAdmin, isStaff)
        ├── services/
        │   └── api.js                 # Axios instance with JWT interceptors, all API endpoint functions (authAPI, userAPI, bankingAPI, beneficiaryAPI, auditAPI)
        ├── components/
        │   └── Navbar.js              # Role-based nav links, user info display, logout
        ├── pages/
        │   ├── LoginPage.js           # Email/password form with error handling
        │   ├── RegisterPage.js        # Multi-field registration with password confirmation
        │   ├── Dashboard.js           # Account cards, stat grid, recent transactions
        │   ├── AccountsPage.js        # Account cards with create functionality
        │   ├── TransferPage.js        # Transfer form with sender dropdown and validation
        │   └── TransactionsPage.js    # Transaction history with type/status filters
        └── __tests__/
            └── Auth.test.js           # Login/register component tests for Stryker

```

---

## KEY ARCHITECTURAL DECISIONS

### Authentication
- Email is the USERNAME_FIELD (not username)
- JWT tokens: access = 30 min, refresh = 24 hours
- Role is embedded in the JWT payload (user_id, email, role, full_name)
- Frontend stores tokens in localStorage
- Axios interceptor auto-refreshes on 401
- Refresh token rotation enabled — old token blacklisted on each refresh
- Logout blacklists the refresh token server-side

### RBAC (4 Roles)
- **Customer**: View own accounts/balances, transfer between own accounts, manage beneficiaries, view own transaction history, financial analytics (Phase 3)
- **Teller**: All of above + process deposits into any account, search/view all customers and accounts
- **Compliance Officer**: View all transactions, search/filter audit logs, investigate/resolve fraud alerts (Phase 2)
- **Admin**: Full access — manage users/roles, CRUD fraud rules, system config, everything compliance can do

### Transfer Logic (CRITICAL — money movement)
- Atomic with `@transaction.atomic` and `SELECT FOR UPDATE` row locking on both accounts
- Validates: sender ownership (or staff override), active status on both accounts, sufficient balance, sender ≠ receiver, amount between £0.01 and £50,000
- Creates Transaction record with status=completed
- Risk_score field exists but is populated by fraud engine in Phase 2

### Audit Logging
- AuditLogMiddleware intercepts ALL /api/* requests
- Maps HTTP methods to action types (GET→read, POST→create, etc.)
- Special action types for login, logout, transfer, deposit
- Immutable — no create/edit/delete via admin or API
- Only Compliance + Admin can access logs

### Database
- All primary keys are UUIDs
- Account numbers are auto-generated 8-digit strings
- Sort codes are auto-generated XX-XX-XX format
- Transaction references are TXN-{12_hex_chars}

---

## DOCKER SETUP

```bash
docker compose up --build                              # Start all 4 services
docker compose exec backend python manage.py seed_data  # Seed demo data
cd frontend && npm install && npm start                  # Start React dev server
```

Services:
- **db**: PostgreSQL 16 on port 5432
- **redis**: Redis 7 on port 6379
- **backend**: Django on port 8000 (auto-runs migrate on startup)
- **celery**: Celery worker connected to Redis

---

## DEMO CREDENTIALS

| Role | Email | Password |
|------|-------|----------|
| Admin | admin@chaseguard.co.uk | Admin123! |
| Compliance | compliance@chaseguard.co.uk | Compliance123! |
| Teller | teller@chaseguard.co.uk | Teller123! |
| Customer | alice@example.com | Customer123! |
| Customer | bob@example.com | Customer123! |

---

## API ENDPOINTS (all under /api/v1/)

### Auth
- `POST /auth/register/` — Register new customer
- `POST /auth/login/` — Get JWT tokens
- `POST /auth/refresh/` — Refresh access token
- `POST /auth/logout/` — Blacklist refresh token

### Users
- `GET /users/me/` — Current user profile
- `PATCH /users/me/` — Update own profile
- `GET /users/` — List all users (admin only)
- `PATCH /users/{id}/` — Update user role/status (admin only)

### Banking
- `GET /accounts/` — List accounts (own for customers, all for staff)
- `POST /accounts/` — Create account (type: current/savings)
- `GET /accounts/{id}/` — Account detail
- `GET /transactions/` — Transaction history with filters
- `POST /transactions/transfer/` — Transfer funds
- `POST /transactions/deposit/` — Deposit (staff only)
- `GET /beneficiaries/` — List beneficiaries
- `POST /beneficiaries/` — Add beneficiary
- `DELETE /beneficiaries/{id}/` — Remove beneficiary

### Compliance
- `GET /audit/` — Search audit logs (compliance/admin only)

### API Docs
- `GET /api/swagger/` — Swagger UI
- `GET /api/redoc/` — ReDoc
- `GET /api/schema/` — Raw OpenAPI 3.0 schema

---

## PHASED DEVELOPMENT (9 Mar → 6 May)

### Phase 1 ✅ COMPLETE (Weeks 1-2: 9–21 Mar)
Foundation — models, auth, core banking, Docker, CI, React dashboard

### Phase 2 — IN PROGRESS (Weeks 3-5: 22 Mar–11 Apr)
- Fraud detection engine (FraudRule, FraudAlert models)
- Rules engine: amount threshold, velocity check, new beneficiary, time anomaly, round amount, near-balance
- Risk scoring (0-100) with thresholds: Low (0-25), Medium (26-50), High (51-75), Critical (76-100)
- Compliance dashboard with investigation workflow (approve/escalate/block)
- Teller dashboard with customer search and deposit processing
- Fraud scoring runs async via Celery

### Phase 3 (Weeks 6-7: 12–25 Apr)
- Financial wellness dashboard with Recharts
- SpendingCategory model with keyword-based categorisation
- Budget tracking (monthly per category, progress bars)
- Savings goals (target amount + date, progress rings)
- Security hardening (rate limiting, input validation)
- UI polish (responsive, loading states, error boundaries)

### Phase 4 (Week 8+: 26 Apr–6 May)
- Testing to >85% coverage
- Mutation testing (mutmut + Stryker)
- Complete Swagger docs
- 6-month cloud deployment plan
- Demo prep with realistic data

---

## CODING CONVENTIONS

- **Python**: Django/DRF patterns, snake_case, docstrings on all models
- **JavaScript**: React functional components with hooks, camelCase, no class components
- **CSS**: Custom properties (CSS variables) for theming, BEM-ish naming, JPMorgan colour palette (--navy: #003A70, --blue: #2E86C1)
- **API**: RESTful, versioned under /api/v1/, DRF serializers for all validation
- **Permissions**: Always use DRF permission classes, never check roles in view logic manually
- **Transactions**: ALWAYS use @transaction.atomic with select_for_update() for any balance changes
- **Tests**: pytest with fixtures from conftest.py, use make_user factory, use api_client fixture
- **Git**: Feature branches, PRs to develop, develop → main for releases

---

## IMPORTANT NOTES

1. The project name in Django settings is `extra_credit_union` (inherited from the original repo scaffold) — this is intentional, don't rename it
2. The frontend runs separately (not served by Django) — it's a standalone React app on port 3000 that talks to Django on port 8000
3. CORS is configured to allow localhost:3000 in development
4. Migrations need to be generated with `makemigrations accounts banking compliance` before running migrate (the migration files may not be committed)
5. The fraud/ and analytics/ apps exist as placeholders with empty models — they're for Phase 2 and 3
6. All monetary values use DecimalField(max_digits=12, decimal_places=2) — never use FloatField for money
7. The seed_data management command is idempotent — it checks if data exists before creating
