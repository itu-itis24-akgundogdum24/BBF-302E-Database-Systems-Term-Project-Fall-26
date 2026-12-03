-- =====================================================================
-- Q-07: System-wide statistics per role (Admin dashboard)
-- Related requirement: FR-3                        Responsible: Giray Saygı
-- Tables: Role, "User", ClothingItem, Outfit
--
-- Requires ClothingItem and Outfit to exist (schema files 04 and 05).
-- =====================================================================

-- Part 1: one row per role with user, item and outfit counts.
--
-- Items and outfits are counted per user inside derived tables FIRST
-- and only then joined. Joining ClothingItem and Outfit directly to
-- "User" would multiply the rows (items x outfits) and give wrong
-- totals ("double counting").
SELECT
    r.role_name,
    COUNT(u.user_id)                                 AS user_count,
    COUNT(u.user_id) FILTER (WHERE u.is_active)      AS active_user_count,
    COALESCE(SUM(ic.item_count), 0)                  AS total_items,
    COALESCE(SUM(oc.outfit_count), 0)                AS total_outfits,
    ROUND(COALESCE(SUM(ic.item_count), 0)::NUMERIC
          / NULLIF(COUNT(u.user_id), 0), 2)          AS avg_items_per_user
FROM Role r
LEFT JOIN "User" u
       ON u.role_id = r.role_id
LEFT JOIN (SELECT user_id, COUNT(*) AS item_count
           FROM ClothingItem
           GROUP BY user_id) ic
       ON ic.user_id = u.user_id
LEFT JOIN (SELECT user_id, COUNT(*) AS outfit_count
           FROM Outfit
           GROUP BY user_id) oc
       ON oc.user_id = u.user_id
GROUP BY r.role_id, r.role_name
ORDER BY r.role_id;

-- Part 2: users whose wardrobe is larger than the average wardrobe.
-- The HAVING clause compares each user's item count with the average
-- item count over ALL users (users with 0 items are included in the
-- average through the LEFT JOIN in the nested subquery).
SELECT
    u.user_id,
    u.username,
    r.role_name,
    COUNT(c.item_id) AS item_count
FROM "User" u
JOIN Role r
  ON r.role_id = u.role_id
LEFT JOIN ClothingItem c
       ON c.user_id = u.user_id
GROUP BY u.user_id, u.username, r.role_name
HAVING COUNT(c.item_id) > (
    SELECT AVG(per_user.cnt)
    FROM (SELECT COUNT(c2.item_id) AS cnt
          FROM "User" u2
          LEFT JOIN ClothingItem c2 ON c2.user_id = u2.user_id
          GROUP BY u2.user_id) AS per_user
)
ORDER BY item_count DESC, u.username;
