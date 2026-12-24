# Deploying on the company server

The app runs as a systemd service on `127.0.0.1:8501`; nginx in front of it handles HTTPS, security headers
and the public address. Nothing else should reach port 8501. Paths below assume `/opt/credibility`, a system
user `asteya` and the host name `assessment.example.org`: replace them in both files.

| File | Goes to |
|---|---|
| `nginx.conf` | `/etc/nginx/sites-available/credibility` (link it into `sites-enabled`) |
| `credibility.service` | `/etc/systemd/system/credibility.service` |

## Steps

1. Code and packages (Python 3.11 or newer: Ubuntu 24.04 and Debian 12 have it; Ubuntu 22.04 has 3.10, so
   install a newer Python first). On Ubuntu/Debian, `sudo apt install python3-venv` first:
   ```bash
   sudo useradd --system --home /opt/credibility --shell /usr/sbin/nologin asteya
   sudo git clone https://github.com/asteyaservices/credibility_form.git /opt/credibility
   cd /opt/credibility
   sudo python3 -m venv .venv && sudo .venv/bin/pip install -r requirements.txt
   ```
   Upgrading a copy installed before December 2026? Rebuild `.venv` the same way: the MySQL driver now
   needs the `cryptography` package when MySQL's TLS is off, and without it the app fails after every MySQL
   restart. Once the site works, save the exact versions for the next install with
   `sudo .venv/bin/pip freeze > constraints.txt`, and install later with `-r requirements.txt -c constraints.txt`.
2. Database: `sudo mysql < schema.sql` (on Ubuntu/Debian, root signs in through the socket, so
   `mysql -u root -p` fails), then a user for the app with rights on this database only. Run `sudo mysql`:
   ```sql
   CREATE USER 'ngo_app'@'127.0.0.1' IDENTIFIED BY '<long random password>';
   GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES ON ngo_web_form.* TO 'ngo_app'@'127.0.0.1';
   ```
   Set `MYSQL_HOST=127.0.0.1` in `.env`. The app always connects over TCP, so an account made for
   `'ngo_app'@'localhost'` is refused when MySQL runs with `skip_name_resolve`, and the site shows
   "Service unavailable". Test the way the app connects:
   `mysql --protocol=TCP -h 127.0.0.1 -u ngo_app -p ngo_web_form`.
   Keep the whole grant: the app checks its tables on every start, so without `CREATE`, `ALTER` or
   `REFERENCES` it does not start (every page shows "Service unavailable").
   If MySQL is on another machine, turn on TLS there and set `MYSQL_SSL_CA` in `.env` to its CA certificate.
3. Settings: copy `.env.example` to `.env`, fill it in, and lock it down:
   ```bash
   sudo mkdir -p /opt/credibility/uploads
   sudo chown -R asteya:asteya /opt/credibility
   sudo chmod 600 /opt/credibility/.env
   sudo chmod 750 /opt/credibility/uploads
   ```
   `UPLOAD_DIR` may point elsewhere; then change `ReadWritePaths` in the service file to match.
4. Service: copy `credibility.service`, set `STREAMLIT_SERVER_ALLOWED_HOSTS` to the real host name, then
   `sudo systemctl daemon-reload && sudo systemctl enable --now credibility`.
5. HTTPS: get a certificate (for example `sudo certbot certonly --nginx -d assessment.example.org`), copy
   `nginx.conf`, set the host name and certificate paths, then:
   ```bash
   sudo rm /etc/nginx/sites-enabled/default     # Debian/Ubuntu's sample site also claims default_server
   sudo ln -s /etc/nginx/sites-available/credibility /etc/nginx/sites-enabled/
   sudo nginx -t && sudo systemctl reload nginx
   ```
   nginx.org packages have no `sites-enabled`: copy the file to `/etc/nginx/conf.d/credibility.conf`.
   Needs nginx 1.19.4 or newer. nginx must be the program on ports 80 and 443 (`sudo ss -ltnp | grep -E ':(80|443)\b'`);
   if another service holds them, visitors reach that service instead of this app.
6. Firewall: open 80 and 443 only. 8501 and 3306 stay closed to the outside.
7. First admin: register in the app, then
   `sudo mysql ngo_web_form -e "UPDATE users SET role = 'admin' WHERE email = 'you@example.org';"`

## Why these settings

- `TRUST_PROXY=1`: the app reads the visitor's address from the `X-Real-IP` header nginx sets, for the
  sign-in and registration limits. Never set it when the app is reachable without nginx: anyone could then
  fake the header. Without it, behind a proxy the app sees the proxy's address for everyone; it notices the
  proxy headers, logs "A proxy is in front of the app but TRUST_PROXY=1 is not set" and turns the
  per-address limits off (per-account limits stay), so one busy network can never block the whole site.
- `STREAMLIT_SERVER_ALLOWED_HOSTS`: the app's live connection refuses any other host name (protects against
  DNS rebinding). Tested: with it set, a connection for another host gets HTTP 403.
- nginx adds the Content-Security-Policy (checked through nginx in Chrome on every page), HSTS, clickjacking protection
  (`frame-ancestors 'none'`, `X-Frame-Options`), `nosniff`, a referrer policy and `noindex`; hides server
  version banners; blocks Streamlit's `/_stcore/metrics` and `/_stcore/agent/`; allows only GET (and PUT and
  DELETE for uploads); and drops requests for unknown host names.
- The service runs as an unprivileged user that can write only to the uploads folder, with `UMask=0027` so
  uploaded files are not readable by other users.

## After going live, check

```bash
curl -sI https://assessment.example.org/ | grep -iE 'content-security|strict-transport|x-frame|server'
curl -s -o /dev/null -w '%{http_code}\n' https://assessment.example.org/_stcore/metrics      # 404
curl -s -o /dev/null -w '%{http_code}\n' -X POST https://assessment.example.org/                # 403
curl -sk -o /dev/null -w '%{http_code}\n' -H 'Host: other.example' https://<server IP>/          # 000 (dropped)
# The live connection must open (101). 403 means nginx is not passing the host name on: the site will not load.
curl -s --http1.1 --max-time 3 -o /dev/null -w '%{http_code}\n' -H 'Connection: Upgrade' -H 'Upgrade: websocket' \
  -H 'Sec-WebSocket-Version: 13' -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' \
  -H 'Origin: https://assessment.example.org' https://assessment.example.org/_stcore/stream          # 101
```

Then open the site in a browser and sign in. The checks above pass even on some setups where the page
never loads. If it stays blank, `journalctl -u credibility | grep "Rejecting WebSocket"` shows a host name
problem.

Also run an external TLS check (for example SSL Labs) and confirm DNS has no stale records pointing to
retired servers.

## Running it

- Logs: `journalctl -u credibility -f`. Errors visitors do not see (they get a plain "not available right
  now" message) are written here.
- Update: `cd /opt/credibility && sudo -u asteya git pull && sudo .venv/bin/pip install -r requirements.txt &&
  sudo systemctl restart credibility`. Back up first.
- Backups, daily, kept off the server: the database
  (`mysqldump --single-transaction --no-tablespaces -u <user> -p ngo_web_form > backup.sql`; without
  `--no-tablespaces`, MySQL 8 asks for the PROCESS right the app account does not have) and the uploads
  folder, together, so files and their database rows match. Test a restore now and then. Keep backups for
  30 days, then delete them: an erased account stays in older backups until they are gone.
- Sign-in and registration limits are kept in memory: a restart clears them. Run one app process; with
  several, each would keep its own counts.
