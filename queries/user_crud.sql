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

-- =====================================================================
-- Role history and permissions (07_role_permissions.sql)
-- =====================================================================

-- READ: the role history of one user (the attributes of "Has").
SELECT r.role_name, ra.assigned_at, ra.revoked_at, ra.reason,
       a.username AS assigned_by
FROM RoleAssignment ra
JOIN Role r        ON r.role_id = ra.role_id
LEFT JOIN "User" a ON a.user_id = ra.assigned_by
WHERE ra.user_id = 3
ORDER BY ra.assigned_at DESC;

-- READ: may this user manage users? (used by @permission_required)
SELECT EXISTS (
    SELECT 1
    FROM "User" u
    JOIN RolePermission rp ON rp.role_id = u.role_id
    JOIN Permission p      ON p.permission_id = rp.permission_id
    WHERE u.user_id = 1 AND p.code = 'manage_users'
) AS allowed;

-- UPDATE: an admin (user 1) makes user 3 a Content Moderator.
-- Three statements, ONE transaction: all of them or none.
BEGIN;
UPDATE RoleAssignment SET revoked_at = now()
WHERE user_id = 3 AND revoked_at IS NULL;
INSERT INTO RoleAssignment (user_id, role_id, assigned_by, reason)
VALUES (3, (SELECT role_id FROM Role WHERE role_name = 'Content Moderator'), 1,
        'Helps with moderation');
UPDATE "User"
SET role_id = (SELECT role_id FROM Role WHERE role_name = 'Content Moderator'),
    updated_at = now()
WHERE user_id = 3;
ROLLBACK;   -- demo only: undo the change

-- CONSISTENCY CHECK: users whose current role has no matching active
-- RoleAssignment row. Expected result: 0 rows.
SELECT u.user_id, u.username
FROM "User" u
WHERE NOT EXISTS (
    SELECT 1 FROM RoleAssignment ra
    WHERE ra.user_id = u.user_id AND ra.revoked_at IS NULL AND ra.role_id = u.role_id
);

-- CONSTRAINT TESTS (each statement is expected to FAIL):
-- a second active role for the same user  -> roleassignment_one_active_uq
-- INSERT INTO RoleAssignment (user_id, role_id) VALUES (3, 2);
-- an admin assigning a role to themselves  -> roleassignment_not_self_ck
-- INSERT INTO RoleAssignment (user_id, role_id, assigned_by, revoked_at) VALUES (1, 2, 1, now());
-- revoked before assigned                  -> roleassignment_dates_ck
-- INSERT INTO RoleAssignment (user_id, role_id, assigned_at, revoked_at)
-- VALUES (3, 2, now(), now() - interval '1 day');
