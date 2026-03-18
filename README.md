# ChaseGuard — Intelligent Banking Platform

> **JPMorgan Chase × Bournemouth University** | Software Engineering in Industry 2025/26

A full-stack enterprise banking application featuring real-time fraud detection, role-based access control, financial wellness dashboards, and comprehensive audit logging.

## Tech Stack

| Layer | Technology |
|-------|-----------|
| **Backend** | Django 5 + Django REST Framework |
| **Frontend** | React 18 + React Router + Recharts |
| **Auth** | SimpleJWT (JSON Web Tokens with role claims) |
| **Database** | PostgreSQL 16 |
| **Async** | Celery + Redis |
| **Containers** | Docker Compose |
| **CI/CD** | GitHub Actions + Jenkins |
| **API Docs** | drf-spectacular (Swagger / ReDoc) |

## Quick Start

### Prerequisites
- Docker & Docker Compose
- Node.js 18+ (for frontend development)

### 1. Clone and start services

```bash
git clone https://github.com/FarisElshammouty/bu_banking.git
cd bu_banking
docker compose up --build
```

This starts:
- **Django API** at `http://localhost:8000`
- **PostgreSQL** at `localhost:5432`
- **Redis** at `localhost:6379`
- **Celery worker** for async tasks

### 2. Seed demo data

```bash
docker compose exec backend python manage.py seed_data
```

### 3. Start the React frontend

```bash
cd frontend
npm install
npm start
```

Frontend runs at `http://localhost:3000`

### 4. Access the app

| URL | Description |
|-----|-------------|
| `http://localhost:3000` | React Frontend |
| `http://localhost:8000/api/swagger/` | Swagger API Docs |
| `http://localhost:8000/api/redoc/` | ReDoc API Docs |
| `http://localhost:8000/admin/` | Django Admin |

## Demo Credentials

| Role | Email | Password |
|------|-------|----------|
| **Admin** | admin@chaseguard.co.uk | Admin123! |
| **Compliance Officer** | compliance@chaseguard.co.uk | Compliance123! |
| **Teller** | teller@chaseguard.co.uk | Teller123! |
| **Customer** | alice@example.com | Customer123! |
| **Customer** | bob@example.com | Customer123! |

## API Endpoints

All endpoints are versioned under `/api/v1/`.

| Endpoint | Methods | Description |
|----------|---------|-------------|
| `/api/v1/auth/register/` | POST | Register a new customer |
| `/api/v1/auth/login/` | POST | Login (returns JWT tokens) |
| `/api/v1/auth/refresh/` | POST | Refresh access token |
| `/api/v1/auth/logout/` | POST | Blacklist refresh token |
| `/api/v1/users/me/` | GET, PATCH | User profile |
| `/api/v1/users/` | GET | List all users (Admin) |
| `/api/v1/accounts/` | GET, POST | Bank accounts |
| `/api/v1/transactions/` | GET | Transaction history |
| `/api/v1/transactions/transfer/` | POST | Fund transfer |
| `/api/v1/transactions/deposit/` | POST | Deposit (Teller+) |
| `/api/v1/beneficiaries/` | GET, POST | Manage recipients |
| `/api/v1/audit/` | GET | Audit logs (Compliance+) |

## Project Structure

```
bu_banking/
├── accounts/          # Custom User model, auth, RBAC
├── banking/           # BankAccount, Transaction, Beneficiary
├── compliance/        # AuditLog, middleware, compliance views
├── fraud/             # Fraud detection (Phase 2)
├── analytics/         # Financial wellness (Phase 3)
├── extra_credit_union/# Django project settings
├── frontend/          # React application
│   └── src/
│       ├── components/  # Navbar, shared UI
│       ├── context/     # AuthContext
│       ├── pages/       # Dashboard, Accounts, Transfer, etc.
│       └── services/    # API client (axios)
├── docker-compose.yml
├── Dockerfile
├── Jenkinsfile
└── requirements.txt
```

## Running Tests

```bash
# Backend tests
docker compose exec backend pytest -v

# With coverage
docker compose exec backend pytest --cov --cov-report=html
```

## Team

Bournemouth University — MSc Software Engineering in Industry cohort 2025/26

## Licence

This project is for educational purposes as part of the BU × JPMorgan Chase programme.
