-- =====================================================================
-- DataBee - 08_wearlog_rules.sql
-- Integrity rules for OutfitPlan and WearLog      Responsible: Mehmet Akgundogdu
-- Related requirements: FR-12, FR-13, NFR-5, NFR-8
--
-- Apply after schema/06_plan_wearlog.sql. Safe to re-run against an
-- existing database (every statement drops its object first), so it is
-- also the migration for databases that already have the 06 tables.
--
--   outfitplan_worn_not_future_ck   a future plan cannot be 'worn'
--   wearlog_not_future_ck           a wear record cannot be in the future
--   wearlog_not_before_purchase     an item cannot be worn before it was bought
--
-- A CHECK constraint cannot read another table, so the purchase-date rule
-- is a trigger. It raises SQLSTATE 23514 (check_violation) with a constraint
-- name, exactly like the category-cycle trigger, so Flask can catch it as a
-- psycopg2 CheckViolation. The "not in the future" rules are plain CHECKs:
-- once a past date is accepted it stays valid, so they never go stale.
-- =====================================================================

ALTER TABLE OutfitPlan DROP CONSTRAINT IF EXISTS outfitplan_worn_not_future_ck;
ALTER TABLE OutfitPlan ADD CONSTRAINT outfitplan_worn_not_future_ck
    CHECK (status <> 'worn' OR plan_date <= CURRENT_DATE);

ALTER TABLE WearLog DROP CONSTRAINT IF EXISTS wearlog_not_future_ck;
ALTER TABLE WearLog ADD CONSTRAINT wearlog_not_future_ck
    CHECK (worn_date <= CURRENT_DATE);

CREATE OR REPLACE FUNCTION prevent_wear_before_purchase()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    bought DATE;
BEGIN
    SELECT purchase_date INTO bought
    FROM ClothingItem
    WHERE item_id = NEW.item_id;

    -- purchase_date is optional: an item without one can be worn on any day.
    IF bought IS NOT NULL AND NEW.worn_date < bought THEN
        RAISE EXCEPTION
            'Item % was bought on %, so it cannot be worn on %.',
            NEW.item_id, bought, NEW.worn_date
            USING ERRCODE = '23514',
                  CONSTRAINT = 'wearlog_not_before_purchase';
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS wearlog_check_purchase_date ON WearLog;
CREATE TRIGGER wearlog_check_purchase_date
BEFORE INSERT OR UPDATE OF item_id, worn_date ON WearLog
FOR EACH ROW
EXECUTE FUNCTION prevent_wear_before_purchase();
