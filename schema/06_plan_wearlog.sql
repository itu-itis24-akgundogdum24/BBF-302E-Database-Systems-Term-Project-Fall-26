-- =====================================================================
-- DataBee - 06_plan_wearlog.sql
-- Tables: OutfitPlan, WearLog          Responsible: Mehmet Akgundogdu
-- Related requirements: FR-12, FR-13, NFR-5, NFR-6, NFR-8
--
-- Run AFTER 05 (Outfit) and 04 (ClothingItem).
--
-- user_id is intentionally not stored here (3NF): the owner is reached
-- through Outfit (for OutfitPlan) and ClothingItem (for WearLog).
-- =====================================================================

CREATE TABLE OutfitPlan (
    plan_id     INT           GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    outfit_id   INT           NOT NULL
                REFERENCES Outfit(outfit_id) ON DELETE CASCADE,
    plan_date   DATE          NOT NULL,
    status      VARCHAR(10)   NOT NULL DEFAULT 'planned'
                CHECK (status IN ('planned', 'worn', 'cancelled')),
    note        VARCHAR(255)  NULL,
    created_at  TIMESTAMPTZ   NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ   NOT NULL DEFAULT now(),

    -- The same outfit cannot be planned twice on one date (NFR-8).
    UNIQUE (outfit_id, plan_date)
);

CREATE TABLE WearLog (
    wear_id     BIGINT        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    item_id     INT           NOT NULL
                REFERENCES ClothingItem(item_id) ON DELETE CASCADE,
    -- NULL = item worn directly; deleting a plan keeps the wear history.
    plan_id     INT           NULL
                REFERENCES OutfitPlan(plan_id) ON DELETE SET NULL,
    worn_date   DATE          NOT NULL,
    created_at  TIMESTAMPTZ   NOT NULL DEFAULT now(),

    -- One wear record per item per day; also the index for usage stats.
    UNIQUE (item_id, worn_date)
);

-- Speeds up "which logs came from this plan" and the ON DELETE SET NULL.
CREATE INDEX idx_wearlog_plan ON WearLog (plan_id);