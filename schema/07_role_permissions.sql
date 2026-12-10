-- =====================================================================
-- DataBee - 07_role_permissions.sql
-- Tables: Permission, RolePermission, RoleAssignment   Responsible: Giray Saygı
-- Related requirements: FR-1, FR-3, NFR-2
--
-- Strengthens the User–Role ("Has") relationship after TA feedback:
--   * Permission + RolePermission: what each role is allowed to do is
--     stored as data (M:N between Role and Permission).
--   * RoleAssignment: the attributes of the Has relationship - who
--     assigned a role, when, why, and when it was revoked (role history).
--
-- "User".role_id stays as the user's CURRENT role. The application
-- changes it and RoleAssignment in ONE transaction
-- (repositories/users.py -> change_role).
--
-- Requires: 01_role_user.sql
-- =====================================================================

-- ---------------------------------------------------------------------
-- Permission: one row per action that can be allowed or denied.
-- ---------------------------------------------------------------------
CREATE TABLE Permission (
    permission_id  SMALLINT     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code           VARCHAR(50)  NOT NULL UNIQUE
                   CHECK (code ~ '^[a-z_]+$'),          -- e.g. manage_users
    description    VARCHAR(255) NOT NULL
);

-- ---------------------------------------------------------------------
-- RolePermission: junction table, Role M:N Permission.
-- Composite primary key: a role cannot get the same permission twice.
-- ---------------------------------------------------------------------
CREATE TABLE RolePermission (
    role_id        SMALLINT    NOT NULL
                   REFERENCES Role(role_id) ON DELETE CASCADE,
    permission_id  SMALLINT    NOT NULL
                   REFERENCES Permission(permission_id) ON DELETE CASCADE,
    granted_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (role_id, permission_id)
);

-- ---------------------------------------------------------------------
-- RoleAssignment: history of the Has relationship.
-- Exactly one ACTIVE row (revoked_at IS NULL) per user.
-- ---------------------------------------------------------------------
CREATE TABLE RoleAssignment (
    assignment_id  INT          GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id        INT          NOT NULL
                   REFERENCES "User"(user_id) ON DELETE CASCADE,
    role_id        SMALLINT     NOT NULL
                   REFERENCES Role(role_id) ON DELETE RESTRICT,
    assigned_by    INT          NULL                     -- NULL = system (registration, seed)
                   REFERENCES "User"(user_id) ON DELETE SET NULL,
    assigned_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    revoked_at     TIMESTAMPTZ  NULL,                    -- NULL = still active
    reason         VARCHAR(255) NULL,

    -- A role cannot be revoked before it was assigned.
    CONSTRAINT roleassignment_dates_ck
        CHECK (revoked_at IS NULL OR revoked_at >= assigned_at),
    -- Nobody can assign a role to themselves (an admin cannot promote
    -- or demote their own account).
    CONSTRAINT roleassignment_not_self_ck
        CHECK (assigned_by IS NULL OR assigned_by <> user_id)
);

-- At most one active assignment per user (partial unique index).
CREATE UNIQUE INDEX roleassignment_one_active_uq
    ON RoleAssignment (user_id)
    WHERE revoked_at IS NULL;

-- Speeds up "role history of a user", newest first.
CREATE INDEX roleassignment_user_idx ON RoleAssignment (user_id, assigned_at DESC);

-- ---------------------------------------------------------------------
-- Fixed reference data: permissions and which role has which.
-- ---------------------------------------------------------------------
INSERT INTO Permission (code, description) VALUES
    ('manage_own_wardrobe',   'Add, edit and delete own items, outfits and plans'),
    ('moderate_outfits',      'Hide or remove inappropriate public outfits'),
    ('manage_reference_data', 'Add, edit and deactivate categories, brands, colors, seasons and occasions'),
    ('delete_reference_data', 'Delete unused reference values'),
    ('manage_users',          'List, deactivate and delete user accounts'),
    ('assign_roles',          'Change the role of a user'),
    ('view_statistics',       'See system-wide statistics');

INSERT INTO RolePermission (role_id, permission_id)
SELECT r.role_id, p.permission_id
FROM Role r
JOIN Permission p ON
       (r.role_name = 'Registered User'   AND p.code = 'manage_own_wardrobe')
    OR (r.role_name = 'Content Moderator' AND p.code IN ('manage_own_wardrobe',
                                                         'moderate_outfits',
                                                         'manage_reference_data'))
    OR (r.role_name = 'Admin');                          -- Admin: every permission

-- ---------------------------------------------------------------------
-- Backfill: users that already exist get their initial assignment,
-- so every user has exactly one active row from the start.
-- ---------------------------------------------------------------------
INSERT INTO RoleAssignment (user_id, role_id, assigned_by, assigned_at, reason)
SELECT u.user_id, u.role_id, NULL, u.created_at, 'Initial role'
FROM "User" u
WHERE NOT EXISTS (SELECT 1 FROM RoleAssignment ra
                  WHERE ra.user_id = u.user_id AND ra.revoked_at IS NULL);
