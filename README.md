# FreshStock Online Portal (`django-tenants` + PostgreSQL 16 + Docker)

Multi-tenant cloud portal and tablet sync gateway for **FreshStock**, built with **Django 5 + `django-tenants` + DRF + PostgreSQL 16 + Tailwind CSS + AJAX + SweetAlert2**, packaged in **Docker**, and deployed via **GitHub Actions -> Docker Hub -> AWS EC2**.

## Quick Start (Windows + Docker Desktop)

1. Start PostgreSQL + Django Portal in Docker:
   ```powershell
   cd online-portal
   docker compose -f docker-compose.dev.yml up --build
   ```
2. Open `http://localhost:8072` in your browser:
   - Sign in on the public workspace portal (`owner@primecuts.com` / `demo1234` or `owner@savannahmeats.com` / `demo1234`).
   - Click **Open Workspace** to SSO directly into your isolated PostgreSQL tenant schema (`primecuts.localhost:8072` or `savannah.localhost:8072`).
3. Run automated `django-tenants` PostgreSQL tests:
   ```powershell
   .\run_tests.bat
   ```
4. Release & Deploy (`push.bat`):
   - Configure GitHub Secrets (`DOCKER_USERNAME`, `DOCKER_TOKEN`, `AWS_HOST`, `AWS_USER`, `AWS_SSH_PRIVATE_KEY`) and run `push.bat` to test, tag `vX.Y.Z`, push to GitHub, build the Docker image, and deploy to EC2.
