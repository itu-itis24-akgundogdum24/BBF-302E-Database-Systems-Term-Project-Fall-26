-- =====================================================================
-- hasan_crud.sql                              (Hasan Basri Ayvat)
-- CRUD operations for ClothingItem, Color and Occasion.
-- Related requirements: FR-6, FR-7, FR-8, NFR-6
--
-- The application runs the same statements through psycopg2 with
-- parameters (%s), see repositories/clothing_items.py and
-- repositories/colors.py. Here they use example values so they can be
-- tried directly in psql / pgAdmin after the seed scripts have run.
-- The session user is user 3 (demo_user) in the examples.
-- =====================================================================


-- =========================== ClothingItem =============================

-- ---------- CREATE (FR-6) --------------------------------------------
-- The form drop-downs only offer active reference values:
SELECT category_id, name FROM Category WHERE is_active ORDER BY name;
SELECT color_id, name, hex_code FROM Color WHERE is_active ORDER BY name;
SELECT occasion_id, name FROM Occasion WHERE is_active ORDER BY name;

-- Add an item for the logged-in user. Lookups by name keep the example
-- independent of the generated ids; the app sends the selected ids.
INSERT INTO ClothingItem (user_id, category_id, brand_id, color_id, season_id,
                          occasion_id, name, size, purchase_date, price, image_path)
VALUES (3,
        (SELECT c.category_id FROM Category c
         JOIN Category p ON p.category_id = c.parent_category_id
         WHERE p.name = 'Apparel' AND c.name = 'Topwear'),
        NULL,                                            -- unbranded
        (SELECT color_id    FROM Color    WHERE name = 'Navy Blue'),
        (SELECT season_id   FROM Season   WHERE name = 'Winter'),
        (SELECT occasion_id FROM Occasion WHERE name = 'Casual'),
        'Navy Blue Wool Sweater', 'M', DATE '2026-11-15', 899.90,
        'uploads/items/navy-sweater.jpg')
RETURNING item_id, created_at;

-- These rows are REJECTED by the constraints:
--   price = -5                     -> CHECK (price >= 0)
--   image_path = 'notes.pdf'       -> CHECK (image_path ~* '\.(jpg|jpeg|png|webp)$')  (NFR-4)
--   name = '   '                   -> CHECK (btrim(name) <> '')
--   color_id = NULL                -> NOT NULL (every item has one main color)

-- ---------- READ (FR-7) ----------------------------------------------
-- One item with readable names instead of ids (item details page).
-- The full multi-criteria search is Q-02 (queries/q02_wardrobe_search.sql).
SELECT ci.item_id, ci.user_id, ci.name, ci.size, ci.purchase_date, ci.price,
       ci.image_path,
       COALESCE(pc.name || ' / ', '') || c.name AS category,
       b.name AS brand, col.name AS color, col.hex_code,
       s.name AS season, o.name AS occasion
FROM ClothingItem ci
JOIN Category c       ON c.category_id  = ci.category_id
LEFT JOIN Category pc ON pc.category_id = c.parent_category_id
LEFT JOIN Brand b     ON b.brand_id     = ci.brand_id
JOIN Color col        ON col.color_id   = ci.color_id
JOIN Season s         ON s.season_id    = ci.season_id
JOIN Occasion o       ON o.occasion_id  = ci.occasion_id
WHERE ci.item_id = 1;
-- The route compares ci.user_id with the session user: another user's
-- item gives HTTP 403, a missing id gives HTTP 404 (NFR-1).

-- ---------- UPDATE (FR-6) --------------------------------------------
-- Ownership is checked in the same statement (AND user_id = session user),
-- so a user can never change somebody else's item.
UPDATE ClothingItem
SET name          = 'Navy Blue Merino Sweater',
    size          = 'L',
    price         = 949.90,
    occasion_id   = (SELECT occasion_id FROM Occasion WHERE name = 'Smart Casual'),
    updated_at    = now()
WHERE item_id = (SELECT MAX(item_id) FROM ClothingItem WHERE user_id = 3)
  AND user_id = 3
RETURNING item_id, name, updated_at;

-- ---------- DELETE (FR-6, NFR-6) -------------------------------------
-- Before deleting, the page lists the user's outfits that contain the item:
SELECT o.name
FROM OutfitItem oi
JOIN Outfit o ON o.outfit_id = oi.outfit_id
WHERE oi.item_id = 1 AND o.user_id = 3;

-- ON DELETE CASCADE removes the item's OutfitItem and WearLog rows,
-- so no outfit keeps a reference to a deleted item.
DELETE FROM ClothingItem
WHERE item_id = (SELECT MAX(item_id) FROM ClothingItem WHERE user_id = 3)
  AND user_id = 3
RETURNING item_id, image_path;

-- Seeded items of different users can share one dataset photo, so the
-- photo file is only removed when no other item still points to it:
SELECT EXISTS (SELECT 1 FROM ClothingItem
               WHERE image_path = 'uploads/items/navy-sweater.jpg');


-- ============================ Color (FR-8) ============================

-- CREATE: a moderator adds a color (UNIQUE name, CHECK on '#RRGGBB').
INSERT INTO Color (name, hex_code)
VALUES ('Sky Blue', '#87CEEB')
RETURNING color_id;
-- Rejected: INSERT INTO Color (name, hex_code) VALUES ('Bad', 'blue');
--           -> CHECK (hex_code ~ '^#[0-9A-Fa-f]{6}$')

-- READ: the palette with usage statistics is Q-08 (queries/q08_color_usage.sql).
SELECT color_id, name, hex_code, is_active FROM Color ORDER BY name;

-- UPDATE: rename / recolor, then deactivate. A deactivated color is no
-- longer offered in the item form but stays on the items that use it.
UPDATE Color SET name = 'Light Sky Blue', hex_code = '#87CEFA'
WHERE name = 'Sky Blue';

UPDATE Color SET is_active = FALSE WHERE name = 'Light Sky Blue';
UPDATE Color SET is_active = TRUE  WHERE name = 'Light Sky Blue';

-- DELETE (Admin only): works for an unused color ...
DELETE FROM Color WHERE name = 'Light Sky Blue' RETURNING color_id;

-- ... but a color that items still use cannot be deleted
-- (ClothingItem.color_id is ON DELETE RESTRICT). This fails with a
-- foreign-key error and the page asks the admin to deactivate it instead:
-- DELETE FROM Color WHERE name = 'Black';


-- ============================== Occasion ==============================

INSERT INTO Occasion (name) VALUES ('Wedding') RETURNING occasion_id;
SELECT occasion_id, name, is_active FROM Occasion ORDER BY name;
UPDATE Occasion SET is_active = FALSE WHERE name = 'Wedding';
DELETE FROM Occasion WHERE name = 'Wedding';   -- only possible while unused
