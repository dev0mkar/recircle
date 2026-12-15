# ReCircle Deployment Guide

**Status:** ReCircle has **not** been deployed anywhere. This guide and the files in `deploy/` are ready to use, but they have not been run on a real server. No domain, server or cloud account was created.

Target setup: one Ubuntu 24.04 LTS server running MySQL 8, Gunicorn (behind systemd), Nginx with a Let's Encrypt certificate, and optionally Redis.

```mermaid
flowchart LR
    U[Browser] -->|443 HTTPS| N[Nginx]
    N -->|/static/| S[(/srv/recircle/staticfiles)]
    N -->|/media/| M[(/var/lib/recircle/media)]
    N -->|unix socket| G[Gunicorn x3 workers]
    G --> D[Django]
    D --> DB[(MySQL recircle_db)]
    D --> R[(Redis, optional)]
```

## 1. Server packages

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-dev build-essential \
    pkg-config default-libmysqlclient-dev mysql-server nginx certbot python3-certbot-nginx
# Optional, recommended when running more than one Gunicorn worker:
sudo apt install -y redis-server
```

## 2. System user and folders

```bash
sudo adduser --system --group --home /srv/recircle recircle
sudo mkdir -p /srv/recircle /var/lib/recircle/media /etc/recircle
sudo chown -R recircle:www-data /srv/recircle /var/lib/recircle
sudo chmod 750 /var/lib/recircle
```

## 3. Database

```sql
CREATE DATABASE recircle_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'recircle_user'@'localhost' IDENTIFIED BY '<strong password>';
GRANT ALL PRIVILEGES ON recircle_db.* TO 'recircle_user'@'localhost';

-- Read-only account for backups:
CREATE USER 'recircle_backup'@'localhost' IDENTIFIED BY '<another strong password>';
GRANT SELECT, SHOW VIEW, TRIGGER, LOCK TABLES, PROCESS ON *.* TO 'recircle_backup'@'localhost';
```

`PROCESS` is needed by `mysqldump` on MySQL 8. Give the backup user global `SELECT` only if you accept that it can read every database on the server; otherwise grant `SELECT, SHOW VIEW, TRIGGER, LOCK TABLES` on `recircle_db.*` and add `--no-tablespaces` to the dump command.

## 4. Code and virtual environment

```bash
sudo -u recircle git clone <your repository URL> /srv/recircle
cd /srv/recircle
sudo -u recircle python3 -m venv venv
sudo -u recircle venv/bin/pip install -r requirements-prod.txt
```

`requirements-prod.txt` adds `gunicorn` and `redis` to the normal requirements.

## 5. Environment file

Create `/etc/recircle/recircle.env` (owner root, `chmod 600`). systemd reads it before starting the service. Use `.env.example` as the reference.

```ini
SECRET_KEY=<output of: python3 -c "import secrets; print(secrets.token_urlsafe(64))">
DEBUG=False
ALLOWED_HOSTS=recircle.example.edu
CSRF_TRUSTED_ORIGINS=https://recircle.example.edu
DB_NAME=recircle_db
DB_USER=recircle_user
DB_PASSWORD=<strong password>
DB_HOST=127.0.0.1
DB_PORT=3306
DB_CONN_MAX_AGE=60
MEDIA_ROOT=/var/lib/recircle/media
SECURE_SSL_REDIRECT=True
SESSION_COOKIE_SECURE=True
CSRF_COOKIE_SECURE=True
SECURE_HSTS_SECONDS=3600
USE_X_FORWARDED_PROTO=True
TRUSTED_PROXY_COUNT=1
REDIS_URL=redis://127.0.0.1:6379/1
LOG_LEVEL=INFO
```

Notes:

- `USE_X_FORWARDED_PROTO=True` is safe only because the Nginx config overwrites `X-Forwarded-Proto`.
- `TRUSTED_PROXY_COUNT=1` makes the login throttle use the IP that Nginx appends. Use 0 if there is no proxy.
- After HTTPS works everywhere, raise `SECURE_HSTS_SECONDS` to `31536000`.
- Without `REDIS_URL`, each Gunicorn worker keeps its own login-failure counters, so the throttle is weaker. With Redis it is shared.

## 6. Prepare Django

Run these as the `recircle` user with the environment loaded:

```bash
cd /srv/recircle
set -a; . /etc/recircle/recircle.env; set +a
venv/bin/python manage.py migrate              # also seeds the default categories
venv/bin/python manage.py collectstatic --noinput
venv/bin/python manage.py check --deploy       # should report no issues
```

Create the first administrator: register through the website, then run

```bash
venv/bin/python manage.py promote_admin <username>
```

No administrator account or password is ever hardcoded.

## 7. Gunicorn service

```bash
sudo cp deploy/gunicorn.service /etc/systemd/system/recircle.service
sudo systemctl daemon-reload
sudo systemctl enable --now recircle
sudo systemctl status recircle
```

The service runs 3 workers on the socket `/run/recircle/gunicorn.sock` as the unprivileged `recircle` user.

## 8. Nginx and HTTPS

```bash
sudo cp deploy/nginx-recircle.conf /etc/nginx/sites-available/recircle
# edit server_name to your domain
sudo ln -s /etc/nginx/sites-available/recircle /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d recircle.example.edu
```

The config does the following:

- Redirects HTTP to HTTPS.
- Limits uploads to 6 MB (the app's own limit is 5 MB).
- Serves `/static/` and `/media/` directly.
- Adds `nosniff` and a strict Content-Security-Policy to uploaded files.
- Overwrites `X-Forwarded-Proto` and appends the client IP to `X-Forwarded-For`.

## 9. Backups

```bash
sudo install -m 600 /dev/null /etc/recircle/mysql-backup.cnf   # add [client] user/password
sudo chmod 700 /srv/recircle/deploy/backup_mysql.sh
sudo crontab -e
# 15 2 * * * /srv/recircle/deploy/backup_mysql.sh
```

The script does the following:

- Dumps `recircle_db` with `--single-transaction`.
- Archives the media folder.
- Keeps 14 days of backups in `/var/backups/recircle` (mode 700).

Test a restore on a separate database before you rely on it.

## 10. Updating

```bash
cd /srv/recircle
sudo -u recircle git pull
sudo -u recircle venv/bin/pip install -r requirements-prod.txt
# load env as in step 6, then:
venv/bin/python manage.py migrate
venv/bin/python manage.py collectstatic --noinput
sudo systemctl restart recircle
```

## Checklist

- [ ] `DEBUG=False` and a new random `SECRET_KEY` (never the development key)
- [ ] `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` set to the real domain
- [ ] Secrets only in `/etc/recircle/recircle.env` (mode 600), never in git
- [ ] `check --deploy` reports no issues
- [ ] HTTPS works; HSTS raised after confirming
- [ ] `TRUSTED_PROXY_COUNT=1` and `USE_X_FORWARDED_PROTO=True` behind Nginx
- [ ] Redis configured if using more than one worker
- [ ] Media folder outside the code folder and included in backups
- [ ] First admin promoted with `promote_admin`
- [ ] Backup cron installed and a restore tested

## Free or low-cost hosting

Free tiers change often, so no specific provider has been checked or tested for this guide. A platform that offers a managed MySQL database, persistent file storage for uploads and a Python web process could host ReCircle with the same environment variables. Uploaded images must live on persistent storage, not on a container's temporary disk. Before choosing a provider, confirm these points; this guide does not claim any of them works.
