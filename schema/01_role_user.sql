-- =====================================================================
-- DataBee - 01_role_user.sql
-- Tables: Role, "User"                         Responsible: Giray Saygı
-- Related requirements: FR-1, FR-2, FR-3, NFR-1, NFR-2
--
-- This file must run FIRST: every other user-owned table
-- (ClothingItem, Outfit, ...) references "User"(user_id).
--
-- NOTE: USER is a reserved word in PostgreSQL, so the table is created
-- as the quoted identifier "User". Always write it with double quotes,
-- e.g.  REFERENCES "User"(user_id)  or  SELECT * FROM "User".
-- =====================================================================

-- ---------------------------------------------------------------------
-- Role: the three stored authorization levels.
-- Guests are unauthenticated visitors and are not stored.
-- ---------------------------------------------------------------------
CREATE TABLE Role (
    role_id      SMALLINT     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    role_name    VARCHAR(30)  NOT NULL UNIQUE
                 CHECK (role_name IN ('Registered User', 'Content Moderator', 'Admin')),
    description  VARCHAR(255) NULL
);

-- Fixed reference rows. The ids are given explicitly so that
-- role_id = 1 is always 'Registered User' (used as the DEFAULT below).
INSERT INTO Role (role_id, role_name, description)
OVERRIDING SYSTEM VALUE
VALUES
    (1, 'Registered User',   'Manages their own wardrobe, outfits and calendar.'),
    (2, 'Content Moderator', 'Maintains shared reference data and moderates public outfits.'),
    (3, 'Admin',             'Manages user accounts and roles; full access.');

-- Keep the identity sequence ahead of the explicit ids above.
SELECT setval(pg_get_serial_sequence('role', 'role_id'), 3);

-- ---------------------------------------------------------------------
-- "User": registered accounts.
-- ---------------------------------------------------------------------
CREATE TABLE "User" (
    user_id        INT           GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    role_id        SMALLINT      NOT NULL DEFAULT 1
                   REFERENCES Role(role_id) ON DELETE RESTRICT,
    username       VARCHAR(30)   NOT NULL UNIQUE
                   CHECK (char_length(username) BETWEEN 3 AND 30),
    email          VARCHAR(254)  NOT NULL
                   CHECK (email LIKE '%_@_%._%'),
    password_hash  CHAR(60)      NOT NULL,          -- bcrypt hash, cost >= 10 (NFR-2)
    is_active      BOOLEAN       NOT NULL DEFAULT TRUE,   -- Admin deactivation (FR-3)
    last_login_at  TIMESTAMPTZ   NULL,
    created_at     TIMESTAMPTZ   NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ   NOT NULL DEFAULT now()
);

-- E-mail addresses are unique regardless of letter case.
CREATE UNIQUE INDEX user_email_lower_uq ON "User" (LOWER(email));

-- Supports listing users per role (admin pages, Q-07).
CREATE INDEX user_role_idx ON "User" (role_id);