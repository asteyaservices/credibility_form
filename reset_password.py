"""Set a new password for any account from the server's terminal.

For when the only admin has forgotten their password and nobody can reset it on the Admin page.
Needs the same database settings (.env) as the app.

    py -3 reset_password.py someone@example.org                      (Windows)
    sudo -u asteya .venv/bin/python reset_password.py someone@example.org   (Linux server, in /opt/credibility)

It asks for the new password twice (hidden as you type), turns the account on if it was turned off,
and signs it out of every browser. Nothing is printed except the result.
"""

from __future__ import annotations

import getpass
import sys

import auth
import db


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: py -3 reset_password.py <email>")
        return 2
    email = sys.argv[1].strip().lower()
    user = db.get_user_by_email(email)
    # MySQL's email column ignores accents and case, so 'bóss@' finds 'boss@': insist on the exact address
    if not user or user["email"].lower() != email:
        print(f"No account with the email {email}.")
        return 1

    pw = getpass.getpass("New password (8 to 128 characters): ")
    problem = auth.password_problem(pw, email, user.get("org_name") or "")  # the same rules as the app
    if problem:
        print(f"{problem} Nothing was changed.")
        return 1
    if getpass.getpass("Type it again: ") != pw:
        print("The two passwords do not match. Nothing was changed.")
        return 1

    db.update_password(user["id"], auth.hash_password(pw))
    with db.cursor() as cur:
        cur.execute("UPDATE users SET active = 1 WHERE id = %s", (user["id"],))
        cur.execute("DELETE FROM login_sessions WHERE user_id = %s", (user["id"],))
    print(f"Password changed for {email} (role: {user['role']}). Sign in with the new password.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
