-- =====================================================================
-- Q-02: Multi-criteria wardrobe search            (Hasan Basri Ayvat)
-- Related requirement: FR-7 (NFR-3 for speed)
-- Tables: ClothingItem, Category (twice), Brand, Color, Season, Occasion
--
-- Returns only the logged-in user's items that match the chosen filters,
-- with readable names instead of ids, sorted by name, one page at a time.
--
-- * Every filter is optional: the app sends NULL for a filter the user
--   did not choose, and "NULL IS NULL" makes that condition TRUE.
-- * Choosing a parent category (e.g. Apparel) also returns the items of
--   its subcategories (Topwear, Bottomwear, ...).
-- * COUNT(*) OVER () and SUM(price) OVER () are window functions: they add
--   the number and the total price of ALL matching items to every row, so
--   the page and its summary ("37 items, total value 12,450.00") come from
--   one query although only one page of rows is returned.
--
-- The application sends the same statement with %(name)s parameters
-- (repositories/clothing_items.py, search_items). psycopg2 puts the values
-- into the statement before sending it, so PostgreSQL drops the switched-
-- off conditions while planning and can use the (user_id, category_id /
-- color_id / season_id) indexes.
--
-- To try it in psql / pgAdmin, the example values are given in the
-- "params" CTE: user 3 (demo_user), category Apparel, season Summer,
-- name contains "shirt", no color / brand / occasion filter, page 1.
-- =====================================================================

WITH params AS (
    SELECT 3                                   AS user_id,
           (SELECT category_id FROM Category
            WHERE name = 'Apparel' AND parent_category_id IS NULL) AS category_id,
           NULL::SMALLINT                      AS color_id,
           (SELECT season_id FROM Season WHERE name = 'Summer') AS season_id,
           NULL::INT                           AS brand_id,
           NULL::SMALLINT                      AS occasion_id,
           '%shirt%'::TEXT                     AS name_pattern,
           24                                  AS page_size,
           0                                   AS page_offset
)
SELECT COUNT(*)      OVER () AS total_count,
       SUM(ci.price) OVER () AS total_value,
       ci.item_id,
       ci.name,
       COALESCE(pc.name || ' / ', '') || c.name AS category,
       b.name        AS brand,
       col.name      AS color,
       col.hex_code,
       s.name        AS season,
       o.name        AS occasion,
       ci.size,
       ci.price,
       ci.purchase_date,
       ci.image_path
FROM params p
JOIN ClothingItem ci  ON ci.user_id     = p.user_id              -- session user only
JOIN Category c       ON c.category_id  = ci.category_id
LEFT JOIN Category pc ON pc.category_id = c.parent_category_id   -- parent category
LEFT JOIN Brand b     ON b.brand_id     = ci.brand_id            -- brand is optional
JOIN Color col        ON col.color_id   = ci.color_id
JOIN Season s         ON s.season_id    = ci.season_id
JOIN Occasion o       ON o.occasion_id  = ci.occasion_id
WHERE (p.category_id IS NULL
       OR ci.category_id = p.category_id
       OR c.parent_category_id = p.category_id)
  AND (p.color_id     IS NULL OR ci.color_id    = p.color_id)
  AND (p.season_id    IS NULL OR ci.season_id   = p.season_id)
  AND (p.brand_id     IS NULL OR ci.brand_id    = p.brand_id)
  AND (p.occasion_id  IS NULL OR ci.occasion_id = p.occasion_id)
  AND (p.name_pattern IS NULL OR ci.name ILIKE p.name_pattern)
ORDER BY ci.name, ci.item_id
LIMIT (SELECT page_size FROM params) OFFSET (SELECT page_offset FROM params);

-- The WHERE clause as the application sends it:
--
-- WHERE ci.user_id = %(user_id)s
--   AND (%(category_id)s IS NULL
--        OR ci.category_id = %(category_id)s
--        OR c.parent_category_id = %(category_id)s)
--   AND (%(color_id)s     IS NULL OR ci.color_id    = %(color_id)s)
--   AND (%(season_id)s    IS NULL OR ci.season_id   = %(season_id)s)
--   AND (%(brand_id)s     IS NULL OR ci.brand_id    = %(brand_id)s)
--   AND (%(occasion_id)s  IS NULL OR ci.occasion_id = %(occasion_id)s)
--   AND (%(name_pattern)s IS NULL OR ci.name ILIKE %(name_pattern)s)
-- ORDER BY ci.name, ci.item_id
-- LIMIT %(limit)s OFFSET %(offset)s;
