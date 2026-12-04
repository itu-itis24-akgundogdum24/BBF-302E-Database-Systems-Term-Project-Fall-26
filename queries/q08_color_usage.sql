-- =====================================================================
-- Q-08: Color palette usage for moderators       (Hasan Basri Ayvat)
-- Related requirement: FR-8
-- Tables: Color, ClothingItem
--
-- For every color of the shared palette: how many items use it and how
-- many different users own those items. The LEFT JOIN keeps colors that
-- no item uses (item_count = 0); they are candidates for deactivation or
-- deletion. item_share_pct is the color's share of all items:
-- SUM(COUNT(...)) OVER () is a window function over the grouped rows, so
-- the grand total is computed in the same query.
--
-- Shown on the /colors page (repositories/colors.py, list_color_usage).
-- =====================================================================

SELECT col.color_id,
       col.name,
       col.hex_code,
       col.is_active,
       COUNT(ci.item_id)          AS item_count,   -- COUNT(column) ignores the NULLs of unused colors
       COUNT(DISTINCT ci.user_id) AS user_count,
       ROUND(100.0 * COUNT(ci.item_id)
             / NULLIF(SUM(COUNT(ci.item_id)) OVER (), 0), 1) AS item_share_pct
FROM Color col
LEFT JOIN ClothingItem ci ON ci.color_id = col.color_id
GROUP BY col.color_id, col.name, col.hex_code, col.is_active
ORDER BY item_count DESC, col.name;

-- Only the unused colors (deactivation / deletion candidates):
SELECT col.color_id, col.name, col.hex_code, col.is_active
FROM Color col
LEFT JOIN ClothingItem ci ON ci.color_id = col.color_id
GROUP BY col.color_id, col.name, col.hex_code, col.is_active
HAVING COUNT(ci.item_id) = 0
ORDER BY col.name;
