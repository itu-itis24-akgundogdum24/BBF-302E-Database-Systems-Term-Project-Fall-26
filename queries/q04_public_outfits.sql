-- Q-04  (Yusuf Yigit Yildirim)
-- Public outfit feed (FR-11): public and visible outfits with the owner's username,
-- number of items and total price of the items. Newest first, 20 per page.
-- Uses: JOIN of 4 tables, WHERE, GROUP BY, COUNT, SUM, ORDER BY, LIMIT.

SELECT o.outfit_id,
       o.name,
       u.username                  AS owner,
       COUNT(oi.item_id)           AS item_count,
       COALESCE(SUM(ci.price), 0)  AS total_price,
       o.created_at
FROM Outfit o
JOIN "User" u        ON u.user_id    = o.user_id
JOIN OutfitItem oi   ON oi.outfit_id = o.outfit_id
JOIN ClothingItem ci ON ci.item_id   = oi.item_id
WHERE o.is_public = TRUE
  AND o.moderation_status = 'visible'
GROUP BY o.outfit_id, o.name, u.username, o.created_at
ORDER BY o.created_at DESC
LIMIT 20;
