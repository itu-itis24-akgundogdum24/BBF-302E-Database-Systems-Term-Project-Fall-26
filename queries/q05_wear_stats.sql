-- =====================================================================
-- q05_wear_stats.sql                       (Mehmet Akgundogdu)
-- Q-05: Most / least worn items and cost per wear.  FR-13
-- LEFT JOIN so that never-worn items appear with 0 wears.
-- Example value: user_id = 1 (the app passes %s).
-- =====================================================================

-- Top 5 most worn
SELECT c.item_id,
       c.name,
       c.price,
       COUNT(w.wear_id)                                  AS wear_count,
       ROUND(c.price / NULLIF(COUNT(w.wear_id), 0), 2)   AS cost_per_wear
FROM   ClothingItem c
LEFT   JOIN WearLog w ON w.item_id = c.item_id
WHERE  c.user_id = 1
GROUP  BY c.item_id, c.name, c.price
ORDER  BY wear_count DESC, c.name
LIMIT  5;

-- Top 5 least worn (never-worn items first; cost_per_wear is NULL for them)
SELECT c.item_id,
       c.name,
       c.price,
       COUNT(w.wear_id)                                  AS wear_count,
       ROUND(c.price / NULLIF(COUNT(w.wear_id), 0), 2)   AS cost_per_wear
FROM   ClothingItem c
LEFT   JOIN WearLog w ON w.item_id = c.item_id
WHERE  c.user_id = 1
GROUP  BY c.item_id, c.name, c.price
ORDER  BY wear_count ASC, c.name
LIMIT  5;