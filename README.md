# NGO Credibility Assessment (Streamlit + MySQL)

Quick version. NGOs register, fill in three forms (First look, Quick, Detailed) and see a score dashboard.
Every answer is saved to MySQL as it is entered. Admins see all NGOs, manage accounts and passwords, and export CSV.

## Set up

1. Install packages: `pip install -r requirements.txt`
2. Create the database and tables: `mysql -u root -p < schema.sql`
3. Copy `.env.example` to `.env` and fill in the MySQL user and password.
   `MYSQL_DATABASE` must match the name in `schema.sql` (`ngo_web_form`).
4. Run: `streamlit run app.py` and open http://localhost:8501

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
- **Activity**: every admin change (who, what, for whom, when), from the `admin_log` table.
- Changes reach a user's open browser within a minute at most; a turned-off or reset account is signed out.

## Files

| File | What it does |
|---|---|
| `app.py` | Entry point: database check, sign-in gate, page menu |
| `app_pages/` | Register (the landing page), Sign in, Choose a new password, My forms, Fill in, Score dashboard, Account, Admin |
| `auth_ui.py` | Look of the Register and Sign in pages: fixed brand bar, hero, form card, footer |
| `assets/` | Asteya Services logo (`asteya_logo.svg`, header) and lotus mark (`asteya_lotus.png`, tab icon and pages) |
| `.streamlit/config.toml` | Brand theme: colours, fonts, corners |
| `questions.py` | Hard-coded question bank (from the v2 HTML preview, with rule fixes) |
| `scoring.py` | Scoring rules (Python port of the preview's engine). The only scoring engine |
| `dashboard_logic.py` | Score dashboard calculations (no Streamlit): statuses, areas, actions and follow-ons, gains, growth, summary text, tiles. Must-have lists at the top |
| `dashboard_view.py` | Score dashboard drawing (Streamlit, Plotly for the growth chart) |
| `data/dashboard_items.csv` | Wording per question: level, short name, finding when missing, what to do |
| `report.py` | The Score dashboard as a PDF (fpdf2) |
| `results.py` | Runs the scoring engine on a saved submission; older analysis helpers. No Streamlit |
| `readiness_map.csv` | Which parameters count towards each purpose (CSR funding, Foreign funding, Individual donors, Audit or inspection). A row shows only once `approved` is `yes` |
| `question_bank.json` | Optional. Priority, meaning, evidence and immediate step by parameter ID; read by `results.py` when present. Without it these show "Not set" |
| `tests/` | pytest and AppTest: `py -3 -m pip install -r requirements-dev.txt`, then `py -3 -m pytest` (no MySQL needed) |
| `db.py` | All MySQL queries |
| `auth.py` | Password hashing (scrypt) |
| `ui.py` | Shared question card and autosave |
| `schema.sql` | Database and tables |

## Tables

`users` (accounts) → `profiles` (organisation details) → `answers` + `answer_details` (saved as the NGO types)
→ on submit: `submissions` + `submission_snapshots` (the copy of the answers and organisation details it was scored on)
→ `module_scores` + `gaps`. `plan_items` holds each NGO's 1-year plan (quarter, owner, progress) per form.
`login_sessions` keeps people signed in across a page refresh: the browser holds a random token in a cookie
(`asteya_session`, 30 days); only its SHA-256 hash is stored. Signing out deletes it; changing the password
signs out every other browser. `admin_log` records every admin change. `users` also holds `active`,
`must_change_password` and `last_login_at`.

On every start the app creates missing tables (`CREATE TABLE IF NOT EXISTS`) and adds missing `users` columns
(`ALTER TABLE ... ADD COLUMN`; it never changes or drops one), so this is safe to run any number of times. Back up first:
`mysqldump -u <user> -p ngo_web_form > backup.sql`.
Submissions saved before that have no copy; their dashboard uses the current saved answers and says so.

## Score dashboard

The page after a form is submitted, built on the copy of the answers saved with the submission:
summary (score, band, 75/90 scale, headline, strongest and weakest area, fix first, quick win, status split),
must-have documents (First look: what a donor finds online), score by area, how the score can grow (Quick and
Detailed), the action plan (area and type filters, first 10 then all, details, update this answer), all answers,
Update answers and Download PDF. Scores on this page are rounded half up for display; the stored score
(shown on My forms) is rounded down, so the two can differ by 0.1.
## Known limits of this quick version

- No password reset by email; an admin gives a temporary password.
- No login attempt limits.
- Legal references in `questions.py` need a CA review before going live.
