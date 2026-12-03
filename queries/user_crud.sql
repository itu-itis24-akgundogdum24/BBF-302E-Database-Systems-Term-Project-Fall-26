-- =====================================================================
-- DataBee - CRUD operations for Role and "User"   Responsible: Giray Saygı
-- Related requirements: FR-1, FR-2, FR-3
--
-- The application runs these statements through psycopg2 with
-- parameters (%s), see repositories/users.py. Here they are written with
-- example values so they can be tried directly in psql / pgAdmin.
-- =====================================================================

-- ---------- CREATE ---------------------------------------------------
-- FR-1: a guest registers. role_id is omitted, so the DEFAULT
-- (1 = 'Registered User') is used. The hash comes from bcrypt in Python.
INSERT INTO "User" (username, email, password_hash)
VALUES ('new_user', 'new_user@example.com',
        '$2b$10$abcdefghijklmnopqrstuuJ1jY7y7Wq6XGgq5fM8vVQ9kP3m2Lr6e')
RETURNING user_id, username, role_id, created_at;

-- FR-3: an admin creates an account with a chosen role.
INSERT INTO "User" (username, email, password_hash, role_id)
VALUES ('new_moderator', 'new_moderator@example.com',
        '$2b$10$abcdefghijklmnopqrstuuJ1jY7y7Wq6XGgq5fM8vVQ9kP3m2Lr6e',
        (SELECT role_id FROM Role WHERE role_name = 'Content Moderator'))
RETURNING user_id;

-- ---------- READ -----------------------------------------------------
-- FR-1: login lookup by username OR e-mail (case-insensitive e-mail).
-- The password itself is checked in Python with bcrypt.checkpw().
SELECT u.user_id, u.username, u.password_hash, u.is_active, r.role_name
FROM "User" u
JOIN Role r ON r.role_id = u.role_id
WHERE u.username = 'new_user' OR LOWER(u.email) = LOWER('new_user@example.com');

-- FR-2: a user views their own profile.
SELECT u.user_id, u.username, u.email, r.role_name, u.created_at, u.last_login_at
FROM "User" u
JOIN Role r ON r.role_id = u.role_id
WHERE u.user_id = 1;

-- FR-3: an admin lists all users with their roles (newest first).
SELECT u.user_id, u.username, u.email, r.role_name, u.is_active, u.created_at
FROM "User" u
JOIN Role r ON r.role_id = u.role_id
ORDER BY u.created_at DESC
LIMIT 50;

-- ---------- UPDATE ---------------------------------------------------
-- FR-1: record a successful login.
UPDATE "User" SET last_login_at = now() WHERE user_id = 1;

-- FR-2: a user updates their own profile / password.
-- The WHERE clause uses the session user's id, so nobody can edit
-- another account.
UPDATE "User"
SET email = 'changed@example.com', updated_at = now()
WHERE user_id = 1
RETURNING user_id, email;

UPDATE "User"
SET password_hash = '$2b$10$zyxwvutsrqponmlkjihgfeJ1jY7y7Wq6XGgq5fM8vVQ9kP3m2Lr6e',
    updated_at = now()
WHERE user_id = 1;

-- FR-3: an admin changes a role or deactivates an account.
UPDATE "User"
SET role_id = (SELECT role_id FROM Role WHERE role_name = 'Admin'), updated_at = now()
WHERE user_id = 2;

UPDATE "User" SET is_active = FALSE, updated_at = now() WHERE user_id = 2;

-- ---------- DELETE ---------------------------------------------------
-- FR-2 / FR-3: delete an account. Rows in ClothingItem and Outfit that
-- reference this user are removed by their ON DELETE CASCADE foreign
-- keys (and, through them, OutfitItem, OutfitPlan and WearLog).
DELETE FROM "User" WHERE user_id = 2 RETURNING user_id, username;

-- A role that is still assigned to users cannot be deleted
-- (ON DELETE RESTRICT). This statement fails with a foreign-key error:
-- DELETE FROM Role WHERE role_name = 'Registered User';
