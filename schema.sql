-- NGO Credibility Assessment: MySQL schema (MySQL 5.7 or 8.x)
--
-- Run once from a terminal:
--     mysql -u root -p < schema.sql
-- The database name below must match MYSQL_DATABASE in .env
-- The app also creates any missing tables when it starts (it skips the two lines that create and select the database).
--
-- Make the first admin after they register (later admins can be made on the Admin page):
--     UPDATE users SET role = 'admin' WHERE email = 'name@example.org'

CREATE DATABASE IF NOT EXISTS ngo_web_form CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE ngo_web_form;

-- Accounts. Passwords are stored only as scrypt hashes.
CREATE TABLE IF NOT EXISTS users (
  id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name          VARCHAR(120) NOT NULL,
  email         VARCHAR(190) NOT NULL,
  phone         VARCHAR(30)  NOT NULL,
  org_name      VARCHAR(200) NOT NULL,
  password_hash VARCHAR(255) NOT NULL,
  role          ENUM('ngo','admin') NOT NULL DEFAULT 'ngo',
  active        TINYINT(1) NOT NULL DEFAULT 1,   -- 0: turned off by an admin, cannot sign in
  must_change_password TINYINT(1) NOT NULL DEFAULT 0,  -- 1: an admin reset it, so choose a new one at sign-in
  last_login_at DATETIME NULL,
  email_verified_at DATETIME NULL,              -- set when the person typed the code emailed to them
  consent_at    DATETIME NOT NULL,
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_users_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Organisation details. They decide which parameters apply. Not scored.
CREATE TABLE IF NOT EXISTS profiles (
  user_id              INT UNSIGNED PRIMARY KEY,
  legal_form           ENUM('Trust','Society','Section 8 company') NOT NULL,
  employees            INT UNSIGNED NOT NULL,
  foreign_contribution ENUM('Yes','No') NOT NULL,
  gst_above_limit      ENUM('Yes','No') NOT NULL,
  adviser              ENUM('Yes','No') NOT NULL,
  updated_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_profiles_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- One row per question answered, per form. Saved as the NGO answers.
-- status: A Available, N Not Available, D Applied/Draft, X NA (NULL = cleared)
CREATE TABLE IF NOT EXISTS answers (
  id          INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id     INT UNSIGNED NOT NULL,
  form        ENUM('first','quick','detailed','guided') NOT NULL,
  question_id VARCHAR(10) NOT NULL,
  status      CHAR(1) NULL,
  na_reason   VARCHAR(300) NULL,
  link        VARCHAR(500) NULL,
  updated_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_answers (user_id, form, question_id),
  CONSTRAINT fk_answers_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Key details entered for an Available answer in the Detailed diagnostic or the Expert-Guided Assessment.
CREATE TABLE IF NOT EXISTS answer_details (
  id          INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id     INT UNSIGNED NOT NULL,
  form        ENUM('first','quick','detailed','guided') NOT NULL,
  question_id VARCHAR(10) NOT NULL,
  field_key   VARCHAR(10) NOT NULL,
  value       VARCHAR(500) NULL,
  updated_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_answer_details (user_id, form, question_id, field_key),
  CONSTRAINT fk_details_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Every submission is kept, so progress over time can be shown.
CREATE TABLE IF NOT EXISTS submissions (
  id           INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id      INT UNSIGNED NOT NULL,
  form         ENUM('first','quick','detailed','guided') NOT NULL,
  overall      DECIMAL(5,1) NOT NULL,
  band         ENUM('high','mid','low') NOT NULL,
  questions    INT UNSIGNED NOT NULL,
  gaps_count   INT UNSIGNED NOT NULL,
  submitted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY ix_submissions_user_form (user_id, form),
  CONSTRAINT fk_submissions_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Module results of a submission (Quick and Detailed only).
CREATE TABLE IF NOT EXISTS module_scores (
  id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  submission_id INT UNSIGNED NOT NULL,
  module_id     CHAR(1) NOT NULL,
  module_name   VARCHAR(60) NOT NULL,
  applicable    INT UNSIGNED NOT NULL,
  met           INT UNSIGNED NOT NULL,
  percent       DECIMAL(5,1) NULL,
  CONSTRAINT fk_module_scores_sub FOREIGN KEY (submission_id) REFERENCES submissions (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Parameters not met in a submission, with the reason.
CREATE TABLE IF NOT EXISTS gaps (
  id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  submission_id INT UNSIGNED NOT NULL,
  question_id   VARCHAR(10) NOT NULL,
  module_id     CHAR(1) NULL,
  reason        TEXT NULL,
  proof_failed  TINYINT(1) NOT NULL DEFAULT 0,
  CONSTRAINT fk_gaps_sub FOREIGN KEY (submission_id) REFERENCES submissions (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Copy of the answers a submission was scored on: answers, organisation details, scoring date and
-- question-set version, as JSON text. The Score dashboard (projections, "what changed") reads this
-- copy, never the live answers. A separate table so existing tables are not altered.
CREATE TABLE IF NOT EXISTS submission_snapshots (
  submission_id INT UNSIGNED NOT NULL PRIMARY KEY,
  snapshot      MEDIUMTEXT NOT NULL,
  CONSTRAINT fk_snapshots_sub FOREIGN KEY (submission_id) REFERENCES submissions (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 1-year plan: one row per gap the NGO has planned (per user and form, kept across submissions).
-- quarter 0 = Unplanned, 1-4 = quarter counted from the submission date. No row = default by priority.
CREATE TABLE IF NOT EXISTS plan_items (
  user_id     INT UNSIGNED NOT NULL,
  form        ENUM('first','quick','detailed','guided') NOT NULL,
  question_id VARCHAR(10) NOT NULL,
  quarter     TINYINT UNSIGNED NOT NULL DEFAULT 0,
  owner       VARCHAR(100) NOT NULL DEFAULT '',
  progress    ENUM('not_started','in_progress','done') NOT NULL DEFAULT 'not_started',
  updated_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id, form, question_id),
  CONSTRAINT fk_plan_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Sign-in sessions, so a page refresh does not sign the person out. The browser keeps a random
-- token in a cookie; only its SHA-256 hash is stored here. Deleted on sign out; expires after 30 days.
CREATE TABLE IF NOT EXISTS login_sessions (
  token_hash CHAR(64) NOT NULL PRIMARY KEY,
  user_id    INT UNSIGNED NOT NULL,
  expires_at DATETIME NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY ix_sessions_user (user_id),
  CONSTRAINT fk_sessions_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- What admins changed: password resets, accounts turned off or on, roles, sign-outs. Never deleted by the app.
CREATE TABLE IF NOT EXISTS admin_log (
  id         INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  admin_id   INT UNSIGNED NOT NULL,
  user_id    INT UNSIGNED NULL,
  action     VARCHAR(40)  NOT NULL,
  detail     VARCHAR(255) NOT NULL DEFAULT '',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY ix_admin_log_user (user_id),
  KEY ix_admin_log_time (created_at),
  CONSTRAINT fk_admin_log_admin FOREIGN KEY (admin_id) REFERENCES users (id),
  CONSTRAINT fk_admin_log_user  FOREIGN KEY (user_id)  REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Expert-Guided Assessment (a paid service): an NGO submits interest, Asteya accepts it, the NGO fills in
-- the assessment with document uploads, and Asteya adds its reports. One open request per NGO at a time.
-- status: interested (sent), accepted (assessment and uploads open), closed (engagement over).
CREATE TABLE IF NOT EXISTS assist_requests (
  id         INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id    INT UNSIGNED NOT NULL,
  status     ENUM('interested','accepted','closed') NOT NULL DEFAULT 'interested',
  contact_by ENUM('Phone','Email') NOT NULL,
  call_date  DATE NULL,
  slot       VARCHAR(30) NULL,
  note       VARCHAR(1000) NOT NULL DEFAULT '',
  asked_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY ix_assist_user (user_id),
  KEY ix_assist_slot (call_date, slot),
  CONSTRAINT fk_assist_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Files for the Expert-Guided Assessment. kind upload: the NGO's document for a parameter (question_id);
-- kind report: a report from Asteya (gap analysis, one-year plan), with its title in question_id's place
-- (ref). The file itself is on the server's disk (UPLOAD_DIR), under stored_name; never in a web folder.
CREATE TABLE IF NOT EXISTS documents (
  id          INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id     INT UNSIGNED NOT NULL,
  kind        ENUM('upload','report') NOT NULL,
  ref         VARCHAR(120) NOT NULL,
  name        VARCHAR(255) NOT NULL,
  size        INT UNSIGNED NOT NULL,
  stored_name CHAR(64) NOT NULL,
  added_by    INT UNSIGNED NOT NULL,
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY ix_documents_user (user_id, kind),
  UNIQUE KEY uq_documents_stored (stored_name),
  CONSTRAINT fk_documents_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Consent records (DPDP Act, 2023). One row each time consent is given or withdrawn, per purpose:
-- account (registering) or expert_guided (asking for the Expert-Guided Assessment). Rows are never updated.
-- notice_version and notice_sha256 identify the privacy notice exactly as shown; consent_text is the exact
-- checkbox text. When an account is erased, user_id becomes NULL and email_sha256 (a one-way code of the
-- email ID, not the email itself) still lets the record be matched to the person as proof.
-- source: register, expert_interest, before_records (consent given before this table existed), erasure.
CREATE TABLE IF NOT EXISTS consents (
  id             INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id        INT UNSIGNED NULL,
  email_sha256   CHAR(64) NOT NULL,
  purpose        ENUM('account','expert_guided') NOT NULL,
  action         ENUM('given','withdrawn') NOT NULL,
  notice_version VARCHAR(20) NOT NULL,
  notice_sha256  CHAR(64) NULL,
  consent_text   VARCHAR(1000) NULL,
  source         VARCHAR(30) NOT NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY ix_consents_user (user_id, purpose),
  KEY ix_consents_email (email_sha256),
  CONSTRAINT fk_consents_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
