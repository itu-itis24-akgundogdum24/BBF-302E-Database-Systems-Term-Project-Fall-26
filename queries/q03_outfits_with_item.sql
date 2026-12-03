-- Q-03  (Yusuf Yigit Yildirim)
-- All outfits of a user that contain a selected clothing item (FR-10).
-- Uses: nested query (IN), JOIN, GROUP BY, COUNT, STRING_AGG.
-- Example values: user 1, item 1.

SELECT o.outfit_id,
       o.name,
       o.is_favorite,
       COUNT(ci.item_id)          AS item_count,
       STRING_AGG(ci.name, ', ')  AS items
FROM Outfit o
JOIN OutfitItem oi   ON oi.outfit_id = o.outfit_id
JOIN ClothingItem ci ON ci.item_id   = oi.item_id
WHERE o.user_id = 1
  AND o.outfit_id IN (SELECT outfit_id FROM OutfitItem WHERE item_id = 1)
GROUP BY o.outfit_id, o.name, o.is_favorite
ORDER BY o.is_favorite DESC, o.name;
