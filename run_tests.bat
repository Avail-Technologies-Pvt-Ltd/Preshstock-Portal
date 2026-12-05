@echo off
cd /d "%~dp0"
echo Running FreshStock Portal Tests against Docker PostgreSQL...
docker compose -f docker-compose.dev.yml up -d db
if %ERRORLEVEL% neq 0 (
    echo [ERROR] Docker Postgres failed to start. Is Docker Desktop running?
    exit /b 1
)
docker compose -f docker-compose.dev.yml run --rm web python manage.py test --settings=freshstock_hub.settings_test --verbosity=2
exit /b %ERRORLEVEL%
