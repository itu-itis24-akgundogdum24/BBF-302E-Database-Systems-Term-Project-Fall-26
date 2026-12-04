-- =====================================================================
-- DataBee - 03_color_occasion.sql
-- Tables: Color, Occasion                    Responsible: Hasan Basri Ayvat
-- Related requirements: FR-6, FR-7, FR-8
--
-- Shared reference lists used by ClothingItem (04_clothing_item.sql).
-- Run AFTER 01 (Role, "User") and 02 (Category, Brand, Season).
--
-- Values are not deleted while items use them: moderators set
-- is_active = FALSE instead, so the value disappears from the selection
-- lists but stays on the existing items (integrity rule 3).
-- The rows are loaded from the Kaggle dataset by seed/03_colors_occasions.py.
-- =====================================================================

-- ---------------------------------------------------------------------
-- Color: the shared color palette (FR-8). Moderators maintain it on the
-- /colors page; every item has exactly one main color.
-- ---------------------------------------------------------------------
CREATE TABLE Color (
    color_id   SMALLINT     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name       VARCHAR(40)  NOT NULL UNIQUE
               CHECK (btrim(name) <> ''),
    hex_code   CHAR(7)      NOT NULL
               CHECK (hex_code ~ '^#[0-9A-Fa-f]{6}$'),   -- '#RRGGBB'
    is_active  BOOLEAN      NOT NULL DEFAULT TRUE
);

-- ---------------------------------------------------------------------
-- Occasion: what an item is intended for (Casual, Formal, Sports, ...).
-- ---------------------------------------------------------------------
CREATE TABLE Occasion (
    occasion_id  SMALLINT     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name         VARCHAR(40)  NOT NULL UNIQUE
                 CHECK (btrim(name) <> ''),
    is_active    BOOLEAN      NOT NULL DEFAULT TRUE
);
