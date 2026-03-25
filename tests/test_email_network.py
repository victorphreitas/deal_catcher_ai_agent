"""
Standalone SMTP connectivity diagnostic for DigitalOcean deployment.

Usage (from project root):
    python3 tests/test_email_network.py

Reads credentials from the project .env file. No project imports required.
"""
import os
import smtplib
import socket
import sys
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

# ── Load .env manually (no dotenv dependency required) ────────────────────────
_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"

def _load_env(path: Path) -> None:
    if not path.exists():
        print(f"[WARN] .env file not found at {path}. Relying on shell environment.")
        return
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value

_load_env(_ENV_PATH)

# ── Read config (mirrors email_service.py exactly) ────────────────────────────
HOST      = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
PORT      = int(os.getenv("SMTP_PORT", "465").strip() or "465")
USER      = (os.getenv("SMTP_USER") or "").strip()
PASSWORD  = (os.getenv("SMTP_PASSWORD") or "").strip()
FROM_ADDR = (os.getenv("EMAIL_FROM") or USER or "").strip()
TO_ADDR   = (os.getenv("EMAIL_TO") or USER or "").strip()

# ── Pre-flight checks ─────────────────────────────────────────────────────────
print("=" * 60)
print("SMTP CONNECTIVITY DIAGNOSTIC")
print("=" * 60)
print(f"  SMTP_HOST  : {HOST}")
print(f"  SMTP_PORT  : {PORT}")
print(f"  SMTP_USER  : {USER or '[NOT SET]'}")
print(f"  EMAIL_FROM : {FROM_ADDR or '[NOT SET]'}")
print(f"  EMAIL_TO   : {TO_ADDR or '[NOT SET]'}")
print("=" * 60)

if not USER or not PASSWORD:
    print("[FATAL] SMTP_USER and SMTP_PASSWORD must be set in .env")
    sys.exit(1)

if not TO_ADDR:
    print("[FATAL] EMAIL_TO must be set in .env")
    sys.exit(1)

# ── Step 1: DNS resolution (IPv4 only) ───────────────────────────────────────
print(f"\n[1/3] Resolving {HOST} to IPv4 (AF_INET)...")
try:
    addr_infos = socket.getaddrinfo(HOST, PORT, socket.AF_INET, socket.SOCK_STREAM)
    ipv4 = addr_infos[0][4][0]
    print(f"      OK — resolved to {ipv4}")
except socket.gaierror as exc:
    print(f"      FAIL — DNS resolution error: {exc}")
    sys.exit(1)

# ── Step 2: Raw TCP reachability check ───────────────────────────────────────
print(f"\n[2/3] TCP connect to {ipv4}:{PORT} (timeout=10s)...")
try:
    with socket.create_connection((ipv4, PORT), timeout=10):
        print(f"      OK — TCP port {PORT} is reachable")
except socket.timeout:
    print(f"      FAIL — Connection timed out. Port {PORT} is likely blocked by the firewall.")
    print("      ACTION: In DigitalOcean Firewall, add an outbound rule:")
    print(f"              Protocol=TCP  Port={PORT}  Destination=All IPv4")
    sys.exit(1)
except OSError as exc:
    print(f"      FAIL — OS network error: {exc}")
    print("      This may indicate Docker bridge network has no IPv4 route or the port is refused.")
    sys.exit(1)

# ── Step 3: Full SMTP_SSL handshake + send ───────────────────────────────────
print(f"\n[3/3] SMTP_SSL handshake and test email send (debug output below)...")
print("-" * 60)

msg = MIMEMultipart("alternative")
msg["Subject"] = "[Deal Catcher] SMTP Connectivity Test"
msg["From"]    = FROM_ADDR
msg["To"]      = TO_ADDR
msg.attach(MIMEText(
    "<p>SMTP test from DigitalOcean droplet. If you receive this, email delivery works.</p>",
    "html", "utf-8",
))

try:
    with smtplib.SMTP_SSL(ipv4, PORT) as server:
        server.set_debuglevel(1)          # prints full SMTP handshake
        server.login(USER, PASSWORD)
        server.sendmail(FROM_ADDR, [TO_ADDR], msg.as_string())
    print("-" * 60)
    print(f"\n[SUCCESS] Test email sent to {TO_ADDR}")
except smtplib.SMTPAuthenticationError as exc:
    print("-" * 60)
    print(f"\n[FAIL] Authentication error: {exc}")
    print("  → Check SMTP_USER and SMTP_PASSWORD in .env")
    print("  → For Gmail: use an App Password, not your login password")
    print("  → Generate one at: https://myaccount.google.com/apppasswords")
    sys.exit(1)
except socket.timeout:
    print("-" * 60)
    print(f"\n[FAIL] Timed out during SMTP handshake on port {PORT}")
    print("  → The TCP port opened but TLS negotiation stalled")
    sys.exit(1)
except OSError as exc:
    print("-" * 60)
    print(f"\n[FAIL] Network error during SMTP session: {exc}")
    sys.exit(1)
