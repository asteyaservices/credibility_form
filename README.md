# NGO Credibility Assessment (Streamlit + MySQL)

Quick version. NGOs register, fill in three forms (First look, Quick, Detailed) and see a score dashboard.
Every answer is saved to MySQL as it is entered. Admins see all NGOs and can export CSV.

## Set up

1. Install packages: `pip install -r requirements.txt`
2. Create the database and tables: `mysql -u root -p < schema.sql`
3. Copy `.env.example` to `.env` and fill in the MySQL user and password.
   `MYSQL_DATABASE` must match the name in `schema.sql` (`ngo_assessment`).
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
| `scoring.py` | Scoring rules (Python port of the preview's engine) |
| `db.py` | All MySQL queries |
| `auth.py` | Password hashing (scrypt) |
| `ui.py` | Shared question card and autosave |
| `schema.sql` | Database and tables |

## Tables

`users` (accounts) → `profiles` (organisation details) → `answers` + `answer_details` (saved as the NGO types)
→ on submit: `submissions` → `module_scores` + `gaps`. The dashboards read only these tables.

## Known limits of this quick version

- Refreshing the browser signs the user out (answers are kept in MySQL).
- No password reset by email; an admin must help.
- No login attempt limits.
- Legal references in `questions.py` need a CA review before going live.
