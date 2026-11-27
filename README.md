# University Account Management System

A secure web application for a university accounts office to manage student fees from start to finish:
set up programs and fee packages, assign fees to students, split them into installments, issue printable
vouchers, record payments and track what is still outstanding.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.2-092E20?logo=django&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-14%2B-4169E1?logo=postgresql&logoColor=white)
![Tests](https://img.shields.io/badge/tests-186%20passing-2ea44f)

## Contents

- [Features](#features)
- [Tech stack](#tech-stack)
- [User roles](#user-roles)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Demo data](#demo-data)
- [How to use it](#how-to-use-it)
- [Security](#security)
- [Running the tests](#running-the-tests)
- [Project structure](#project-structure)
- [API overview](#api-overview)

## Features

- **Dashboard** with fees charged, collected and outstanding, monthly collection chart, overdue vouchers
  and a *Getting started* checklist that guides new users through setup.
- **Academic setup** – sessions, semesters, departments and programs.
- **Fee structure** – fee types and a fee package per program and session.
- **Student records** – search, filter and manage student details.
- **Student fee account** – one screen per student: assign a package, plan installments (one, or split
  into equal monthly parts), issue vouchers and see every payment.
- **Printable vouchers** with a student copy and an accounts-office copy.
- **Payments** – record full or partial payments; over-payment is blocked. Mistakes are reversed, never deleted.
- **Reports** – collections by month and session, unpaid-voucher list, export to Excel (CSV).
- **Staff accounts** – create logins, reset passwords, unlock locked accounts.
- **Activity log** – permanent, read-only record of every sign-in and change.
- Responsive layout for desktop, tablet and phone.

## Tech stack

| Layer | Technology |
|-------|-----------|
| Backend | Django 5.2, Django REST Framework, django-filter, django-allauth |
| Database | PostgreSQL 14+ (triggers and constraints protect financial records) |
| Frontend | React 19, React Router 7, Vite 8, Bootstrap 5, Chart.js |
| Security | Argon2id password hashing, session auth with CSRF, role-based permissions, audit log |

## User roles

| Role | Can do |
|------|--------|
| **Accountant** | View everything; assign fee packages, add installments, issue vouchers, record payments, run reports. |
| **Super Admin** | Everything an accountant can, plus: academic setup, fee amounts, registering students, cancelling vouchers, reversing payments, managing staff accounts and reading the activity log. |

## Getting started

### Requirements

- Python 3.12
- Node.js 20 or newer
- PostgreSQL 14 or newer

### 1. Clone the repository

```bash
git clone https://github.com/ASJAD-coder/University-Management-System.git
cd University-Management-System
```

### 2. Create the database

In `psql` (or pgAdmin):

```sql
CREATE DATABASE university_accounts;
```

### 3. Configure the environment

Copy `.env.example` to `.env` in the project root and fill in every value (see [Configuration](#configuration)).
Generate a secret key with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

### 4. Start the backend

Windows:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r backend/requirements.txt
cd backend
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:8000
```

macOS / Linux: same steps, but activate with `source .venv/bin/activate`.

### 5. Start the frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

### 6. Sign in

Open **http://127.0.0.1:5173** and sign in with the super user you created in step 4.

## Configuration

All settings come from the `.env` file in the project root. The server refuses to start if a required
value is missing or the secret key is weak.

| Variable | Purpose |
|----------|---------|
| `DJANGO_DEBUG` | `True` on your own computer only. `False` on a server turns on HTTPS redirect, HSTS and secure cookies. |
| `DJANGO_SECRET_KEY` | At least 50 random characters. |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated host names, e.g. `127.0.0.1,localhost`. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | The frontend address, e.g. `http://127.0.0.1:5173`. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | Database connection. |
| `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` | Optional Google sign-in for staff who link their account. Leave blank to disable. |

Never commit your `.env` file – it is already listed in `.gitignore`.

## Demo data

To explore the system with sample records on a **local development database**:

```bash
cd backend
python manage.py seed_demo
```

This adds a fictional session `DEMO 2026-2030` with six students (`DEMO-001` to `DEMO-006`), two fee
packages, twelve vouchers and six payments, created through the normal financial rules:

| Student | Example | Assigned (PKR) | Paid (PKR) | Outstanding (PKR) |
|---|---|---:|---:|---:|
| DEMO-001 Ayesha Khan | Fully paid | 100,000 | 100,000 | 0 |
| DEMO-002 Ahmed Ali | Partially paid | 100,000 | 25,000 | 75,000 |
| DEMO-003 Sara Malik | Unpaid | 100,000 | 0 | 100,000 |
| DEMO-004 Hassan Raza | Fully paid | 80,000 | 80,000 | 0 |
| DEMO-005 Fatima Noor | Partially paid | 80,000 | 20,000 | 60,000 |
| DEMO-006 Bilal Ahmed | Unpaid | 80,000 | 0 | 80,000 |

- `--dry-run` checks everything and then rolls it back.
- Running it again does nothing if the demo data already exists.
- It only runs with `DJANGO_DEBUG=True` and creates **no login accounts**.
- Demo records count towards dashboard totals, so use a separate empty database for real university data.

## How to use it

The dashboard's **Getting started** checklist walks through these steps in order:

1. **Academic Setup** – add the session (e.g. 2026-2030), its semesters, departments and programs.
2. **Fee Structure** – add fee types (Tuition, Admission, …), then a fee package for each program and its fees.
3. **Students** – register students and choose their program and session.
4. **Student Fees** – open a student, assign their fee package, add installments and click **Issue voucher**.
   Use the printer icon to print the voucher.
5. **Payments** – when the student pays, click **Record payment** (or the button on the voucher row).
6. **Reports** – collection totals and the unpaid-voucher list, exportable to Excel (CSV).

Every page shows a one-line explanation under its title.

## Security

| Area | What the system does |
|------|----------------------|
| Brute-force sign-in | After **5 wrong passwords** the username is **locked for 15 minutes** on every sign-in path (app, Django admin, password re-checks). Unknown usernames lock the same way, so attackers cannot discover which accounts exist. A Super Admin can unlock an account early. Sign-in is also rate-limited to 20 requests per minute per IP. |
| Password storage | **Argon2id** hashing (OWASP recommended); older PBKDF2 hashes upgrade automatically at the next sign-in. Minimum 10 characters, checked against common-password and similarity lists. |
| Sessions | Server-side sessions in HTTP-only cookies; signed out after **30 minutes of inactivity** or when the browser closes. Session ID rotates at sign-in. Changing a password signs out every other device. |
| Transport | With `DJANGO_DEBUG=False`: HTTPS redirect, one-year HSTS, secure-only cookies. |
| CSRF & clickjacking | CSRF token required for every change; `X-Frame-Options: DENY`; `nosniff`, same-origin referrer and opener policies. |
| Access control | Deny by default: every API endpoint requires an active staff account, and role checks are enforced on the server. Super Admins cannot demote, deactivate or delete themselves. |
| Separation of duties | Accountants record money but cannot change fee amounts, cancel vouchers or reverse payments. |
| Financial integrity | Payments, vouchers and installments are never edited or deleted – only cancelled/reversed with reason, user and time recorded. Database triggers and constraints block over-payment, duplicate vouchers and direct tampering; row locks prevent two people paying the same voucher at once. |
| Audit trail | Sign-ins, failed sign-ins, lockouts, password changes, creates, updates, deletes and reversals are written to a permanent, read-only log with user and IP address. |
| Input validation | All input is validated on the server; unknown fields are rejected. Database access uses the Django ORM (parameterised queries). React escapes output. CSV export neutralises spreadsheet formulas. |
| Secrets | No secrets in source code – everything sensitive comes from `.env`. |

## Running the tests

The backend has **186 automated tests** covering fee rules, payments, permissions, lockout, password
changes and the audit log. They need the PostgreSQL connection from `.env` (the runner creates and removes
its own test database):

```bash
cd backend
python manage.py test
```

Frontend lint and production build:

```bash
cd frontend
npm run lint
npm run build
```

## Project structure

```
.
├── backend/
│   ├── config/      settings, URLs, API error handling
│   ├── accounts/    staff users, roles, sign-in, lockout, password change
│   ├── academic/    sessions, semesters, departments, programs, demo-data command
│   ├── students/    student records
│   ├── fees/        fee types, packages, assignments, installments, vouchers
│   ├── payments/    payments and reversals
│   ├── reports/     financial reports
│   ├── audit/       permanent activity log
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── pages/   one file per screen
│       ├── ui.jsx   shared dialogs, badges and form fields
│       └── hooks.jsx data-loading and form-submit helpers
├── .env.example
└── README.md
```

## API overview

All endpoints are under `/api/` and use session authentication with CSRF protection.

| Endpoint | Purpose |
|----------|---------|
| `auth/login/`, `auth/logout/`, `auth/me/`, `auth/change-password/` | Sign-in and account |
| `staff/` | Staff accounts (Super Admin) |
| `academic-sessions/`, `semesters/`, `departments/`, `programs/` | Academic setup |
| `students/` | Student records |
| `fee-components/`, `fee-packages/`, `fee-package-items/` | Fee structure |
| `student-fee-assignments/`, `installments/`, `vouchers/` | Student fee accounts |
| `payments/` | Payments and reversals |
| `reports/financial/`, `reports/student-history/` | Reports |
| `audit-log/` | Activity log (Super Admin) |
