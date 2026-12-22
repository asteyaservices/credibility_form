# NGO Credibility Assessment (Streamlit + MySQL)

Quick version. NGOs register, fill in three forms (First look, Quick, Detailed) and see a score dashboard.
Every answer is saved to MySQL as it is entered. Admins see all NGOs and can export CSV.

## Set up

1. Install packages: `pip install -r requirements.txt`
2. Create the database and tables: `mysql -u root -p < schema.sql`
3. Copy `.env.example` to `.env` and fill in the MySQL user and password.
   `MYSQL_DATABASE` must match the name in `schema.sql` (`ngo_web_form`).
4. Run: `streamlit run app.py` and open http://localhost:8501

## Make an admin

Register normally, then in MySQL:

```sql
UPDATE users SET role = 'admin' WHERE email = 'you@example.org';
```

Sign out and in again to see the Admin page.

## Files

| File | What it does |
|---|---|
| `app.py` | Entry point: database check, sign-in gate, page menu |
| `app_pages/` | Register (the landing page), Sign in, My forms, Fill in, Score dashboard, Account, Admin |
| `auth_ui.py` | Look of the Register and Sign in pages: fixed brand bar, hero, form card, footer |
| `assets/` | Asteya Services logo (`asteya_logo.svg`, header) and lotus mark (`asteya_lotus.png`, tab icon and pages) |
| `.streamlit/config.toml` | Brand theme: colours, fonts, corners |
| `questions.py` | Hard-coded question bank (from the v2 HTML preview, with rule fixes) |
| `scoring.py` | Scoring rules (Python port of the preview's engine). The only scoring engine |
| `results.py` | The results method: main issues, action types, Critical check, Backed by details, readiness, written finding, coverage, projections, route to 90%, plan, CSV and HTML report. Plain functions over `scoring.py`; no Streamlit |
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

`submission_snapshots` and `plan_items` are new tables; no existing table is altered. They are created with
`CREATE TABLE IF NOT EXISTS` on the next app start, so this is safe to run any number of times. Back up first:
`mysqldump -u <user> -p ngo_web_form > backup.sql`.
Submissions saved before that have no copy; their dashboard uses the current saved answers and says so.

## Score dashboard

Form switcher, then four tabs (only the open one runs):

- **Your result**: written finding, score bar with 75 and 90 marks, marks still needed, Critical check, Backed
  by details (Detailed), coverage; areas weakest first (click a bar for that area's strengths and issues);
  What you do well; What matters most; readiness by purpose (Quick and Detailed, approved rows only).
- **What to fix**: main issues as cards (dependents inside their main), filters for area, priority and action
  type, and "What if we fix this?" with "Suggest a route to 90%". Runs as a fragment.
- **1-year plan** (Quick and Detailed): quarters from the submission date, editable quarter, owner, progress.
- **Progress**: score over time and what changed since the last submission.

Below the tabs: Update answers, gaps CSV, a one-file HTML report for A4 printing, and All answers.
Projections never change stored answers or the stored score.

## Known limits of this quick version

- Refreshing the browser signs the user out (answers are kept in MySQL).
- No password reset by email; an admin must help.
- No login attempt limits.
- Legal references in `questions.py` need a CA review before going live.
