-- =====================================================================
-- mehmet_akgundogdu_crud.sql              (Mehmet Akgundogdu)
-- CRUD operations for OutfitPlan and WearLog.
-- Related requirements: FR-12, FR-13, NFR-5, NFR-6, NFR-8
--
-- The application runs the same statements through psycopg2 with
-- parameters (%s). Here they use example values so they can be run in
-- psql: user_id = 1, outfit_id = 1, item_id = 1, plan_id = 1.
--
-- OutfitPlan and WearLog have no user_id column (3NF), so ownership is
-- checked inside each statement through Outfit / ClothingItem. If a
-- statement returns no row, Flask answers 403. A UNIQUE violation is
-- caught in Flask and returned as HTTP 422 (NFR-8).
-- =====================================================================


-- ---------- OutfitPlan: CREATE ----------------------------------------
-- Plan an outfit for a date; inserts only if the outfit is the user's.
INSERT INTO OutfitPlan (outfit_id, plan_date, note)
SELECT o.outfit_id, DATE '2026-12-10', 'Team meeting'
FROM   Outfit o
WHERE  o.outfit_id = 1
  AND  o.user_id   = 1
RETURNING plan_id;


-- ---------- OutfitPlan: READ (calendar view) --------------------------
SELECT p.plan_id, p.plan_date, p.status, p.note,
       o.outfit_id, o.name AS outfit_name
FROM   OutfitPlan p
JOIN   Outfit o ON o.outfit_id = p.outfit_id
WHERE  o.user_id = 1
  AND  p.plan_date BETWEEN DATE '2026-12-01' AND DATE '2026-12-31'
ORDER  BY p.plan_date, o.name;


-- ---------- OutfitPlan: UPDATE (change outfit / date / note) ----------
-- Only a still-'planned' plan can be changed. Both the current outfit
-- and the new outfit must belong to the user.
UPDATE OutfitPlan p
SET    outfit_id  = 2,
       plan_date  = DATE '2026-12-11',
       note       = 'Moved to Friday',
       updated_at = now()
WHERE  p.plan_id = 1
  AND  p.status  = 'planned'
  AND  EXISTS (SELECT 1 FROM Outfit o
               WHERE o.outfit_id = p.outfit_id AND o.user_id = 1)
  AND  EXISTS (SELECT 1 FROM Outfit o2
               WHERE o2.outfit_id = 2 AND o2.user_id = 1)
RETURNING p.plan_id;


-- ---------- OutfitPlan: UPDATE (cancel; the history is kept) ----------
UPDATE OutfitPlan p
SET    status     = 'cancelled',
       updated_at = now()
FROM   Outfit o
WHERE  o.outfit_id = p.outfit_id
  AND  o.user_id   = 1
  AND  p.plan_id   = 1
  AND  p.status    = 'planned'
RETURNING p.plan_id;


-- ---------- OutfitPlan: DELETE ----------------------------------------
-- WearLog.plan_id becomes NULL (ON DELETE SET NULL); wear history stays.
DELETE FROM OutfitPlan p
USING  Outfit o
WHERE  o.outfit_id = p.outfit_id
  AND  o.user_id   = 1
  AND  p.plan_id   = 1
RETURNING p.plan_id;


-- ---------- Mark a planned outfit as worn (ONE transaction) -----------
-- If step A returns no row, ROLLBACK and answer 403/422 in Flask.
-- Flask also checks plan_date <= today before running this (rule 5).
BEGIN;

-- Step A: change the status (checks ownership and 'planned')
UPDATE OutfitPlan p
SET    status     = 'worn',
       updated_at = now()
FROM   Outfit o
WHERE  o.outfit_id = p.outfit_id
  AND  o.user_id   = 1
  AND  p.plan_id   = 1
  AND  p.status    = 'planned'
  AND  p.plan_date <= CURRENT_DATE      -- a future plan cannot be worn yet
RETURNING p.plan_id;

-- Step B: one WearLog row per item of the outfit. An item already
-- logged on that date is skipped instead of failing the transaction.
INSERT INTO WearLog (item_id, worn_date, plan_id)
SELECT oi.item_id, p.plan_date, p.plan_id
FROM   OutfitPlan p
JOIN   OutfitItem oi ON oi.outfit_id = p.outfit_id
JOIN   ClothingItem ci ON ci.item_id = oi.item_id
WHERE  p.plan_id = 1
  AND  (ci.purchase_date IS NULL OR ci.purchase_date <= p.plan_date)  -- not before purchase
ON CONFLICT (item_id, worn_date) DO NOTHING;

COMMIT;


-- ---------- WearLog: CREATE (one item, no plan) -----------------------
INSERT INTO WearLog (item_id, worn_date)
SELECT c.item_id, DATE '2026-12-03'
FROM   ClothingItem c
WHERE  c.item_id = 1
  AND  c.user_id = 1
RETURNING wear_id;


-- ---------- WearLog: READ (usage history) -----------------------------
SELECT w.wear_id, w.worn_date, c.item_id, c.name AS item_name, w.plan_id
FROM   WearLog w
JOIN   ClothingItem c ON c.item_id = w.item_id
WHERE  c.user_id = 1
ORDER  BY w.worn_date DESC, c.name;


-- ---------- WearLog: DELETE (remove a record made by mistake) ---------
DELETE FROM WearLog w
USING  ClothingItem c
WHERE  c.item_id = w.item_id
  AND  c.user_id = 1
  AND  w.wear_id = 1
RETURNING w.wear_id;
