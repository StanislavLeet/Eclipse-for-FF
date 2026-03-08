# Deployment Guide

This document covers deploying the Eclipse: Second Dawn application to a private hosted server.
The target is a single-machine deployment (VPS or similar) for a small group of friends/family.

---

## Requirements

- Python 3.11
- PostgreSQL 14+
- A server with a public IP or domain (for email invite links)
- Optional: nginx (as a reverse proxy / TLS terminator)
- Optional: systemd (to keep the process alive)

---

## 1. Provision the Server

Create a VPS (e.g. DigitalOcean Droplet, Hetzner CX21, or equivalent).
Minimum specs: 1 vCPU, 1 GB RAM, 20 GB disk — sufficient for a small private game.

SSH in and update the system:

```bash
apt update && apt upgrade -y
apt install -y python3.11 python3.11-venv postgresql nginx git
```

---

## 2. Set Up PostgreSQL

```bash
# Switch to postgres user
sudo -u postgres psql

-- Inside psql:
CREATE USER eclipse_user WITH PASSWORD 'choose_a_strong_password';
CREATE DATABASE eclipse_game OWNER eclipse_user;
\q
```

---

## 3. Clone and Install

```bash
cd /opt
git clone <repo-url> eclipse
cd eclipse

python3.11 -m venv venv
venv/bin/pip install -r requirements.txt
```

---

## 4. Configure Environment

```bash
cp .env.example .env
nano .env
```

Set at minimum:

```
DATABASE_URL=postgresql+asyncpg://eclipse_user:choose_a_strong_password@localhost/eclipse_game
SECRET_KEY=<random 32+ character string>
FRONTEND_URL=https://your-domain.example.com
```

Optional email (for invite/turn notifications):

```
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USER=noreply@example.com
SMTP_PASSWORD=<smtp password>
SMTP_FROM=noreply@example.com
```

If SMTP is not configured, invites will still work but email notifications will be silently skipped (errors are logged, not raised).

---

## 5. Run Migrations

```bash
venv/bin/alembic upgrade head
```

This creates all tables. Run this command again whenever you pull a new version with new migrations.

---

## 6. Configure systemd Service

Create `/etc/systemd/system/eclipse.service`:

```ini
[Unit]
Description=Eclipse Second Dawn Game Server
After=network.target postgresql.service

[Service]
User=www-data
WorkingDirectory=/opt/eclipse
EnvironmentFile=/opt/eclipse/.env
ExecStart=/opt/eclipse/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 2
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Enable and start:

```bash
systemctl daemon-reload
systemctl enable eclipse
systemctl start eclipse
systemctl status eclipse
```

---

## 7. Configure nginx (Reverse Proxy + TLS)

Install certbot for Let's Encrypt TLS:

```bash
apt install -y certbot python3-certbot-nginx
certbot --nginx -d your-domain.example.com
```

Create `/etc/nginx/sites-available/eclipse`:

```nginx
server {
    listen 80;
    server_name your-domain.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    server_name your-domain.example.com;

    ssl_certificate     /etc/letsencrypt/live/your-domain.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/your-domain.example.com/privkey.pem;

    location / {
        proxy_pass         http://127.0.0.1:8000;
        proxy_set_header   Host $host;
        proxy_set_header   X-Real-IP $remote_addr;
        proxy_set_header   X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto $scheme;
    }
}
```

Enable and reload:

```bash
ln -s /etc/nginx/sites-available/eclipse /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx
```

---

## 8. Updating

Pull new code and restart:

```bash
cd /opt/eclipse
git pull
venv/bin/pip install -r requirements.txt   # if dependencies changed
venv/bin/alembic upgrade head               # if new migrations
systemctl restart eclipse
```

---

## 9. Monitoring and Logs

View application logs:

```bash
journalctl -u eclipse -f
```

View nginx access logs:

```bash
tail -f /var/log/nginx/access.log
```

---

## 10. Backup

Back up the PostgreSQL database regularly:

```bash
# Daily backup (add to crontab)
pg_dump -U eclipse_user eclipse_game | gzip > /backup/eclipse_$(date +%Y%m%d).sql.gz
```

Store backups off-server (e.g. S3, rsync to another machine).

---

## Notes

- The frontend is served as static files by the FastAPI process itself (mounted at `/`). No separate Node.js server is needed.
- Worker count (`--workers 2`) can be increased on larger servers, but SQLAlchemy async sessions are not shared between workers — each worker is independent.
- The application uses SQLite for local development and tests. Never use SQLite in production.
