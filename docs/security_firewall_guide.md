# WattWise Production Security & Firewall Deployment Guide

> **Important Security Boundary:** Application code (Argon2id, CSRF checks, rate limiting, security headers, and RBAC) **is NOT a firewall**. Production deployments **must** place a Web Application Firewall (WAF) and a Linux host firewall in front of FastAPI and PostgreSQL.

---

## 1. Network Architecture (Only Ports 80 & 443 Public)

```text
Shopkeeper Phone (HTTPS)
        │
        ▼
[ Cloudflare Edge + WAF ]   (TLS Full Strict, DDoS protection, WAF rate rules)
        │  HTTPS (443) / HTTP redirect (80)
        ▼
[ Host Firewall (UFW / nftables) ]  ── BLOCKS 22/8000/5432/8501 from public internet
        │
        ▼
[ Nginx / Caddy Reverse Proxy ]  (127.0.0.1:80/443)
        │  Internal loopback only (127.0.0.1)
        ├─► FastAPI Uvicorn Worker (127.0.0.1:8000)
        └─► PostgreSQL (127.0.0.1:5432 or private VPC subnet)
```

- Bind **FastAPI (`uvicorn backend.main:app --host 127.0.0.1 --port 8000`)** strictly to `127.0.0.1`.
- Bind **PostgreSQL** strictly to `127.0.0.1` or an isolated private VPC interface (`sslmode=require`).

---

## 2. Host Firewall Setup (`ufw` & `nftables` — Exposing Only Ports 80 and 443)

### Option A: Ubuntu / Debian `ufw`
```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing

# Expose ONLY HTTP (80, redirected to HTTPS) and HTTPS (443) publicly
sudo ufw allow proto tcp from any to any port 80
sudo ufw allow proto tcp from any to any port 443

# Restrict SSH (22) strictly to your management VPN or static IP (do NOT leave open to 0.0.0.0/0)
sudo ufw allow from <YOUR_ADMIN_IP_OR_VPN_CIDR> to any port 22 proto tcp

# Never expose FastAPI (8000), Vite (5173), Streamlit (8501), or PostgreSQL (5432) publicly
sudo ufw deny 8000
sudo ufw deny 5432
sudo ufw deny 8501

sudo ufw enable
sudo ufw status verbose
```

### Option B: Linux `nftables` (`/etc/nftables.conf`)
```nft
flush ruleset

table inet filter {
  chain input {
    type filter hook input priority 0; policy drop;

    iifname "lo" accept
    ct state established,related accept
    ct state invalid drop

    # Public web traffic ONLY (80 for TLS ACME/redirect, 443 for HTTPS)
    tcp dport { 80, 443 } accept

    # Management SSH restricted to admin IP
    ip saddr <YOUR_ADMIN_IP>/32 tcp dport 22 accept
  }

  chain forward { type filter hook forward priority 0; policy drop; }
  chain output  { type filter hook output  priority 0; policy accept; }
}
```
> Note: On cloud providers (AWS Security Groups, GCP Firewall Rules, DigitalOcean Cloud Firewall), mirror the exact same allowlist (`TCP 80` and `TCP 443` inbound; restrict `22` to your admin CIDR or Bastion; drop all other inbound ports).

---

## 3. Reverse Proxy & TLS (`Caddy` / `Nginx`)

Ensure production `.env` enables:
```env
APP_ENV=production
COOKIE_SECURE=true
ALLOWED_ORIGINS=https://wattwise.example.com
DATABASE_URL=postgresql+psycopg://wattwise_user:<STRONG_PASSWORD>@127.0.0.1:5432/wattwise
```

Minimal **Caddyfile** (`/etc/caddy/Caddyfile` — automatic HTTPS + reverse proxy to FastAPI + built static Vite assets):
```caddy
wattwise.example.com {
    encode gzip zstd

    handle /api/* {
        reverse_proxy 127.0.0.1:8000
    }

    handle {
        root * /opt/wattwise/frontend/dist
        try_files {path} /index.html
        file_server
    }
}
```

---

## 4. Cloudflare Web Application Firewall (WAF) Rules

1. **SSL/TLS Mode:** Set to **Full (Strict)** with **Always Use HTTPS** and **Minimum TLS Version = 1.2**.
2. **Origin Server Allowlist (Authenticated Origin Pulls or Cloudflare IP Allowlist):** Configure your host firewall / Nginx to accept port `443` **only** from Cloudflare Edge IP ranges (`https://www.cloudflare.com/ips/`) so attackers cannot bypass Cloudflare WAF by hitting your origin IP directly.
3. **Managed WAF Rulesets:** Enable **Cloudflare Managed Ruleset** and **OWASP Core Ruleset** (`SQLi`, `XSS`, `Command Injection`, `Path Traversal`).
4. **WAF Rate Limiting Rules:**
   - **Rule 1 (`Auth Brute-Force Guard`):** `URI Path equals /api/auth/login` or `/api/auth/register` → block/challenge if `> 10 requests / 10 seconds` per IP.
   - **Rule 2 (`Bill Photo Upload Guard`):** `URI Path equals /api/bills/ocr` → enforce `<= 5 MB` request body size and rate-limit `> 15 requests / minute` per IP.
5. **Bot Fight Mode & Security Level:** Enable Bot Fight Mode; disable caching (`Bypass Cache`) on `/api/*` so authenticated sessions, CSRF cookies, and shop data are never cached on CDN edge nodes.

---

## 5. Initial Admin Provisioning (Zero Default Passwords)

Run cleanly over SSH on the server:
```bash
.venv/bin/python -m scripts.create_admin --email owner@example.com
```
Never hardcode admin credentials in `.env.example`, source code, or CI logs.
