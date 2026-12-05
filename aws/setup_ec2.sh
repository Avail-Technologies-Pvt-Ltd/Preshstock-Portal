#!/bin/bash
# FreshStock Portal — AWS EC2 Initial Setup Script (Ubuntu / Amazon Linux 2023)
set -e

if [ "$EUID" -ne 0 ]; then
  echo "[ERROR] Please run with sudo: sudo bash setup_ec2.sh"
  exit 1
fi

TARGET_USER="${SUDO_USER:-$(whoami)}"
if [ "$TARGET_USER" = "root" ]; then
    if id -u ec2-user >/dev/null 2>&1; then
        TARGET_USER="ec2-user"
    elif id -u ubuntu >/dev/null 2>&1; then
        TARGET_USER="ubuntu"
    fi
fi

TARGET_HOME=$(getent passwd "$TARGET_USER" | cut -d: -f6)
APP_DIR="$TARGET_HOME/freshstock-portal"

if command -v dnf &> /dev/null; then
    PKG_MGR="dnf"
elif command -v yum &> /dev/null; then
    PKG_MGR="yum"
elif command -v apt-get &> /dev/null; then
    PKG_MGR="apt"
else
    echo "[ERROR] Unsupported package manager."
    exit 1
fi

if [ "$PKG_MGR" = "apt" ]; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update && apt-get -o Dpkg::Options::="--force-confdef" -o Dpkg::Options::="--force-confold" upgrade -y
    apt-get install -y curl git ufw ca-certificates gnupg lsb-release
    if ! command -v docker &> /dev/null; then
        curl -fsSL https://get.docker.com -o /tmp/get-docker.sh
        sh /tmp/get-docker.sh
        rm -f /tmp/get-docker.sh
    fi
    systemctl enable docker && systemctl start docker
    ufw allow 22/tcp || true
    ufw allow 80/tcp || true
    ufw allow 443/tcp || true
    ufw --force enable || true
else
    $PKG_MGR update -y
    command -v git &> /dev/null || $PKG_MGR install -y git
    command -v docker &> /dev/null || $PKG_MGR install -y docker
    systemctl enable --now docker
    if ! docker compose version &> /dev/null; then
        CLI_PLUGINS_DIR="/usr/local/lib/docker/cli-plugins"
        mkdir -p "$CLI_PLUGINS_DIR"
        ARCH=$(uname -m)
        curl -SL "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-$ARCH" -o "$CLI_PLUGINS_DIR/docker-compose"
        chmod +x "$CLI_PLUGINS_DIR/docker-compose"
    fi
fi

usermod -aG docker "$TARGET_USER"
mkdir -p "$APP_DIR/media" "$APP_DIR/staticfiles" "$APP_DIR/logs" "$APP_DIR/data"
chown -R "$TARGET_USER:$TARGET_USER" "$APP_DIR"

if [ ! -f "$APP_DIR/.env.prod" ]; then
    RANDOM_SECRET=$(python3 -c "import secrets; print(secrets.token_urlsafe(50))" 2>/dev/null || openssl rand -base64 40)
    RANDOM_DB_PASS=$(python3 -c "import secrets; print(secrets.token_urlsafe(24))" 2>/dev/null || openssl rand -base64 20)
    PUBLIC_IP=$(curl -fsSL --max-time 3 https://checkip.amazonaws.com 2>/dev/null | tr -d '[:space:]' || true)
    CSRF_EXTRA=""
    if [ -n "$PUBLIC_IP" ]; then
        CSRF_EXTRA=",http://$PUBLIC_IP,https://$PUBLIC_IP"
    fi
    cat << EOF > "$APP_DIR/.env.prod"
SECRET_KEY=$RANDOM_SECRET
DEBUG=False
ALLOWED_HOSTS=*
CSRF_TRUSTED_ORIGINS=https://freshstock.co.zw,https://*.freshstock.co.zw,http://freshstock.co.zw,http://*.freshstock.co.zw,http://*.nip.io,https://*.nip.io$CSRF_EXTRA
HOST_PORT=80
DB_NAME=freshstock_portal_prod
DB_USER=freshstock_prod_user
DB_PASSWORD=$RANDOM_DB_PASS
DB_HOST=db
DB_PORT=5432
DOCKER_REGISTRY=yourdockerhubusername
TAG=latest
GUNICORN_WORKERS=0
CSRF_COOKIE_SECURE=False
SESSION_COOKIE_SECURE=False
EOF
    chown "$TARGET_USER:$TARGET_USER" "$APP_DIR/.env.prod"
    chmod 600 "$APP_DIR/.env.prod"
    cp -f "$APP_DIR/.env.prod" "$APP_DIR/.env"
fi

echo "[OK] AWS EC2 setup complete at $APP_DIR"
