-- =====================================================================
-- q06_unworn_items.sql                     (Mehmet Akgundogdu)
-- Q-06: Items not worn in the last 3 months, with last worn date.  FR-13
-- Correlated subquery (NOT EXISTS) + MAX subquery.
-- Example value: user_id = 1 (the app passes %s).
-- =====================================================================

SELECT c.item_id,
       c.name,
       (SELECT MAX(w2.worn_date)
          FROM WearLog w2
         WHERE w2.item_id = c.item_id)  AS last_worn      -- NULL = never worn
FROM   ClothingItem c
WHERE  c.user_id = 1
  AND  NOT EXISTS (SELECT 1
                     FROM WearLog w
                    WHERE w.item_id   = c.item_id
                      AND w.worn_date >= CURRENT_DATE - INTERVAL '3 months')
ORDER  BY last_worn NULLS FIRST, c.name;