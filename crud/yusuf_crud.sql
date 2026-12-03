-- yusuf_crud.sql  (Yusuf Yigit Yildirim)
-- CREATE an outfit together with its items inside ONE transaction.
-- Either both the outfit and all its items are saved, or nothing is saved.
-- Example values: user 1 creates "My New Outfit" with items 1, 2 and 3.

BEGIN;

-- 1) Create the outfit
INSERT INTO Outfit (user_id, name, is_favorite, is_public)
VALUES (1, 'My New Outfit', FALSE, TRUE);

-- 2) Add the items. Only items that belong to the same user are accepted.
INSERT INTO OutfitItem (outfit_id, item_id, display_order)
SELECT currval(pg_get_serial_sequence('outfit', 'outfit_id')),  -- id of the outfit created above
       ci.item_id,
       ROW_NUMBER() OVER (ORDER BY ci.item_id)
FROM ClothingItem ci
WHERE ci.item_id IN (1, 2, 3)
  AND ci.user_id = 1;

COMMIT;
-- If any statement fails, run ROLLBACK; instead and nothing is saved.
