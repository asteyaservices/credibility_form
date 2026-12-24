# NGO Credibility Assessment (Streamlit + MySQL)

Quick version. NGOs register, fill in three forms (First look, Quick, Detailed) and see a score dashboard with a
score trend over time. They can also ask for the paid Expert-Guided Assessment (see below). Every answer is saved
to MySQL as it is entered. Admins see all NGOs, manage accounts and passwords, handle Expert-Guided requests, and
export CSV. Questions, scoring rules and wording follow "Credibility Assessment Web Forms Preview v1.8".

## Set up

1. Install packages (Python 3.11 or newer): `pip install -r requirements.txt` (exact tested versions)
2. Create the database and tables: `mysql -u root -p < schema.sql`
3. Copy `.env.example` to `.env` and fill in the MySQL user and password.
   `MYSQL_DATABASE` must match the name in `schema.sql` (`ngo_web_form`).
   Optional: `UPLOAD_DIR` (where Expert-Guided documents are kept; default `uploads/` next to `app.py`),
   `CONTACT_EMAIL` and `ASSESSMENT_OWNER` (shown on the pages; defaults contact@asteyaservices.com and
   Asteya Services Pvt Ltd).
4. Run: `streamlit run app.py` and open http://localhost:8501

On the company server, run it behind nginx with HTTPS: see [deploy/README.md](deploy/README.md). If the app shows
"The assessment is not available right now", the reason is in the server log (`journalctl -u credibility` on the
server, or Manage app -> Logs on Streamlit Community Cloud); visitors never see error details.

## Admins

The first admin: register normally, then in MySQL:

```sql
UPDATE users SET role = 'admin' WHERE email = 'you@example.org';
```

After that, admins manage everything on the Admin page:

- **Users**: search, then pick a row to reset the password, turn the account off or on (nothing is deleted),
  make someone an admin or remove that, sign them out everywhere, or open their Score dashboard (read-only,
  with the PDF). You cannot turn off or change the role of your own account, and the last active admin
  cannot be removed.
- **Password reset**: the admin gets a 12-character temporary password, shown once, to give the user by
  phone or in person. The user signs in with it and must choose their own password before anything else.
  Users cannot reset their own password; they ask an admin.
- **Expert-Guided**: requests from NGOs (with the call slot they chose). Accept once scope and fee are agreed:
  the NGO's Detailed diagnostic answers are copied to its Expert-Guided Assessment and it can upload documents.
  Add reports (gap analysis, one-year plan, progress report) for the NGO, see and download its documents, and
  close the request when the engagement ends.
- **Erase account**: only when the person has asked in writing to withdraw consent or erase their data (see
  Privacy below). Type their email ID to confirm. Admin accounts cannot be erased here.
- **Activity**: every admin change (who, what, for whom, when), from the `admin_log` table.
- Changes reach a user's open browser within a minute at most; a turned-off or reset account is signed out.

## Privacy (DPDP Act, 2023)

- **Notice**: `privacy.py` holds the privacy notice (what is collected, why, rights, grievance contact) and the
  consent wording. It is shown in full on Register (expandable) and on its own page (`/privacy`, linked from
  Sign in, the name menu, Account and Expert-Guided). Change the wording -> change `NOTICE_VERSION`.
- **Consent records** (`consents` table): one row each time consent is given or withdrawn, per purpose
  (`account` on Register, `expert_guided` when asking for the Expert-Guided Assessment), with the notice version,
  a SHA-256 of the notice as shown, and the exact checkbox text. Accounts made before this table existed get one
  row dated from `users.consent_at` (marked `before_records`) when the app starts.
- **Rights requests** come by email to `CONTACT_EMAIL`. To withdraw consent / erase: Admin -> Users -> Erase
  account. This deletes the account and everything linked to it, including uploaded files on disk; it keeps the
  consent rows (unlinked, with only a one-way code of the email ID) and an activity line as proof.
- Have the notice checked by your legal adviser before going live.

## Expert-Guided Assessment

A paid service: an Asteya expert works through the Detailed diagnostic with the NGO and checks its documents.
1. The NGO submits interest (Home, its Score dashboard, or the Detailed diagnostic page), by email or with a
   one-hour call slot (Monday to Friday, tomorrow up to 60 days ahead; a slot another NGO holds is shown as taken).
2. An admin accepts it. The NGO then sees a fourth form, Expert-Guided Assessment: the Detailed questions with
   key details checked, plus an upload per parameter (PDF, JPG, PNG, Word, Excel, PowerPoint without macros; up to 10 MB each).
3. Admins add reports; the NGO downloads them from its Expert-Guided page. Closing the request stops edits and
   uploads; reports and results stay.

**Email**: when an NGO submits interest it gets a thank-you email from Asteya (what happens next, its chosen
call slot), with Reply-To set to `CONTACT_EMAIL`. Addresses in `NOTIFY_EMAIL` (comma-separated) are put in CC,
so the team sees each new request. Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USER`, `SMTP_PASSWORD` and `SMTP_FROM` in `.env`
(see `.env.example`), then test with `py -3 mailer.py you@example.org`. Without `SMTP_HOST` nothing is sent and
everything else works. Mail is sent in the background; a failure is logged and never blocks the request.

Files are stored on the server's disk in `UPLOAD_DIR` under random names; MySQL keeps only who owns each file
and its name (`documents`). Back this folder up with the database. It is not in git.

## Files

| File | What it does |
|---|---|
| `app.py` | Entry point: database check, sign-in gate, page menu |
| `app_pages/` | Register (the landing page), Sign in, Choose a new password, Home, Fill in, Score dashboard, Expert-Guided, Account, Admin |
| `mailer.py` | Email over SMTP (settings in `.env`) and the Expert-Guided email wording. No Streamlit |
| `privacy.py` | Privacy notice and consent wording, notice version, hashes for consent records. No Streamlit |
| `guided.py` | Expert-Guided rules (call slots, upload checks) and file storage on disk. No Streamlit |
| `auth_ui.py` | Look of the Register and Sign in pages: fixed brand bar, hero, form card, footer |
| `assets/` | Asteya Services logo (`asteya_logo.svg`, header) and lotus mark (`asteya_lotus.png`, tab icon and pages) |
| `.streamlit/config.toml` | Brand theme: colours, fonts, corners |
| `questions.py` | Hard-coded question bank (from the v1.8 HTML preview) |
| `scoring.py` | Scoring rules (Python port of the preview's engine). The only scoring engine |
| `dashboard_logic.py` | Score dashboard calculations (no Streamlit): statuses, areas, actions and follow-ons, gains, growth, summary text, tiles. Must-have lists at the top |
| `dashboard_view.py` | Score dashboard drawing (Streamlit, Plotly for the growth chart) |
| `data/dashboard_items.csv` | Wording per question: level, short name, finding when missing, what to do |
| `report.py` | The Score dashboard as a PDF (fpdf2), one form or all submitted forms combined |
| `results.py` | Runs the scoring engine on a saved submission; older analysis helpers. No Streamlit |
| `readiness_map.csv` | Which parameters count towards each purpose (CSR funding, Foreign funding, Individual donors, Audit or inspection). A row shows only once `approved` is `yes` |
| `question_bank.json` | Optional. Priority, meaning, evidence and immediate step by parameter ID; read by `results.py` when present. Without it these show "Not set" |
| `tests/` | pytest and AppTest: `py -3 -m pip install -r requirements-dev.txt`, then `py -3 -m pytest` (no MySQL needed) |
| `db.py` | All MySQL queries |
| `auth.py` | Password hashing (scrypt) |
| `ui.py` | Shared question card and autosave |
| `schema.sql` | Database and tables |
| `ratelimit.py` | Sign-in and registration attempt limits (in memory). No Streamlit |
| `deploy/` | nginx and systemd files for the company server, and how to deploy |
| `docs/Security_Test_Report.pdf` | OWASP WSTG test report: what was tested, findings, fixes, what to check on the server |

## Tables

`users` (accounts) → `profiles` (organisation details) → `answers` + `answer_details` (saved as the NGO types)
→ on submit: `submissions` + `submission_snapshots` (the copy of the answers and organisation details it was scored on)
→ `module_scores` + `gaps`. `plan_items` holds each NGO's 1-year plan (quarter, owner, progress) per form.
`login_sessions` keeps people signed in across a page refresh: the browser holds a random token in a cookie
(`asteya_session`, 30 days); only its SHA-256 hash is stored. Signing out deletes it; changing the password
signs out every other browser. `admin_log` records every admin change. `users` also holds `active`,
`must_change_password` and `last_login_at`. `assist_requests` holds Expert-Guided requests (interested →
accepted → closed) and `documents` the NGO's uploads and Asteya's reports (file names only; the files are in
`UPLOAD_DIR`). `consents` records every consent given or withdrawn (see Privacy).

On every start the app creates missing tables (`CREATE TABLE IF NOT EXISTS`) and adds missing `users` columns
(`ALTER TABLE ... ADD COLUMN`; it never drops one). It also widens the `form` columns to allow 'guided', and once
moves key details saved before v1.8 to the fields v1.8 uses (C06, C27, C28, C43, C52). It is safe to run any number
of times. Back up first:
`mysqldump --single-transaction --no-tablespaces -u <user> -p ngo_web_form > backup.sql`.
Submissions saved before that have no copy; their dashboard uses the current saved answers and says so.

## Score dashboard

The page after a form is submitted, built on the copy of the answers saved with the submission:
summary (score, band, 75/90 scale, headline, strongest and weakest area, fix first, quick win, status split),
must-have documents (First look: what a donor finds online), score by dimension (First look: by area), score
trend (every submission of the form), how the score can grow (Quick and Detailed), the action plan (dimension and
type filters, first 10 then all, details, update this answer), all answers, Update score, Download PDF and, with
more than one form submitted, Download combined PDF. Scores on this page are rounded half up for display; the
stored score (shown on Home) is rounded down, so the two can differ by 0.1.

## Security

Tested against the OWASP Web Security Testing Guide; the report is `docs/Security_Test_Report.pdf`.

- **Passwords**: scrypt hashes. 8 to 128 characters; common passwords, one or two repeated characters, the
  email ID or the organisation name are refused.
- **Attempt limits** (`ratelimit.py`): 5 wrong passwords for one email ID in 15 minutes, or 20 failed sign-ins
  from one address, then a wait; 30 new accounts per address per hour. A wrong email ID and a wrong password get
  the same message and take the same time. Behind nginx set `TRUST_PROXY=1` so the real address is used.
- **Uploads**: PDF, JPG, PNG, DOCX, XLSX, PPTX only, up to 10 MB each, 300 files and 500 MB per NGO. The content
  must match the type (Office files with macros are refused); names are cleaned; files get random names on disk.
- **Exports**: CSV cells that a spreadsheet would run as a formula start with an apostrophe.
- **Errors**: visitors see a plain message; details go to the server log only (`showErrorDetails = "none"`).
- **Browser**: nginx (`deploy/nginx.conf`) adds a tested Content-Security-Policy, HSTS and clickjacking
  protection. The sign-in cookie is set by the page, so it cannot be HttpOnly; escaping, the CSP, `SameSite=Lax`
  and `Secure` protect it, and signing out or a password change ends it on the server.

## Known limits of this quick version

- No password reset by email; an admin gives a temporary password.
- Attempt limits are kept in memory: a restart clears them, and they assume one app process.
- Sessions last 30 days with no idle timeout; people on shared computers should sign out.
- Legal references in `questions.py` need a CA review before going live.
