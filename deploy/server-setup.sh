#!/bin/bash
# =============================================================================
# Deal Catcher AI Agent — DigitalOcean Droplet One-Time Setup
# Target: Ubuntu 22.04 LTS | Frankfurt | 157.245.24.16
#
# Run as root:  bash server-setup.sh
# =============================================================================
set -euo pipefail

REPO_URL="https://github.com/victorphreitas/deal_catcher_ai_agent.git"
REPO_BRANCH="main"
APP_DIR="/opt/deal-catcher"
DOMAIN="agent.dealcatcherai.com"
ADMIN_EMAIL="victorphreitas@gmail.com"

echo "================================================================"
echo "  Deal Catcher — Server Setup"
echo "  Domain : $DOMAIN"
echo "  Dir    : $APP_DIR"
echo "================================================================"

# ── 1. System update ──────────────────────────────────────────────────────────
echo "[1/7] Updating system packages..."
apt-get update -qq && apt-get upgrade -y -qq

# ── 2. Install Docker ─────────────────────────────────────────────────────────
echo "[2/7] Installing Docker..."
if ! command -v docker &>/dev/null; then
    apt-get install -y -qq ca-certificates curl gnupg
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
        | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
    chmod a+r /etc/apt/keyrings/docker.gpg
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
        > /etc/apt/sources.list.d/docker.list
    apt-get update -qq
    apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-compose-plugin
    systemctl enable --now docker
    echo "Docker installed: $(docker --version)"
else
    echo "Docker already installed: $(docker --version)"
fi

# ── 3. Install Nginx + Certbot ────────────────────────────────────────────────
echo "[3/7] Installing Nginx and Certbot..."
apt-get install -y -qq nginx certbot python3-certbot-nginx
systemctl enable nginx

# ── 4. Clone / update repository ─────────────────────────────────────────────
echo "[4/7] Cloning repository..."
if [ -d "$APP_DIR/.git" ]; then
    echo "Repo already cloned — pulling latest $REPO_BRANCH..."
    git -C "$APP_DIR" fetch origin
    git -C "$APP_DIR" checkout "$REPO_BRANCH"
    git -C "$APP_DIR" pull origin "$REPO_BRANCH"
else
    git clone --branch "$REPO_BRANCH" "$REPO_URL" "$APP_DIR"
fi

# ── 5. Bootstrap data directory & whitelist ───────────────────────────────────
echo "[5/7] Bootstrapping data/ directory..."
mkdir -p "$APP_DIR/data"

# Create whitelist.json if it doesn't exist yet
WHITELIST="$APP_DIR/data/whitelist.json"
if [ ! -f "$WHITELIST" ]; then
    cat > "$WHITELIST" <<'EOF'
[
  "victorphreitas@gmail.com"
]
EOF
    echo "whitelist.json created. Add more emails via the Admin tab in the app."
fi

# Create empty credit_ledger if missing
LEDGER="$APP_DIR/data/credit_ledger.json"
if [ ! -f "$LEDGER" ]; then
    echo "{}" > "$LEDGER"
fi

# ── 6. Deploy Nginx config ────────────────────────────────────────────────────
echo "[6/7] Deploying Nginx config for $DOMAIN..."
cp "$(dirname "$0")/nginx-agent.conf" /etc/nginx/sites-available/"$DOMAIN"
ln -sf /etc/nginx/sites-available/"$DOMAIN" /etc/nginx/sites-enabled/"$DOMAIN"
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx
echo "Nginx configured. HTTP serving $DOMAIN -> localhost:8501"

# ── 7. Open firewall ports ────────────────────────────────────────────────────
echo "[7/7] Configuring UFW firewall..."
ufw allow OpenSSH
ufw allow 'Nginx Full'
ufw --force enable
echo "Firewall: SSH + HTTP(S) allowed."

echo ""
echo "================================================================"
echo "  NEXT STEPS — complete these manually:"
echo ""
echo "  A) Create the .env file (REQUIRED before docker-compose up):"
echo "     nano $APP_DIR/.env"
echo "     (See .env.example for the full template)"
echo ""
echo "  B) Launch the container:"
echo "     cd $APP_DIR && docker compose up -d --build"
echo ""
echo "  C) Issue the SSL certificate:"
echo "     certbot --nginx -d $DOMAIN --non-interactive \\"
echo "       --agree-tos -m $ADMIN_EMAIL"
echo ""
echo "  D) Verify:"
echo "     docker compose ps"
echo "     curl -s https://$DOMAIN/_stcore/health"
echo "================================================================"
