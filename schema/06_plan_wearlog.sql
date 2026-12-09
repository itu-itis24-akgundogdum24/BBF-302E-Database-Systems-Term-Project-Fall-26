-- DataBee - OutfitPlan and WearLog
-- Run after schema/05_outfit.sql and schema/04_clothing_item.sql.
-- The owner is derived through Outfit or ClothingItem (3NF).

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
    UNIQUE (outfit_id, plan_date)
);

CREATE TABLE WearLog (
    wear_id     BIGINT        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    item_id     INT           NOT NULL
                REFERENCES ClothingItem(item_id) ON DELETE CASCADE,
    plan_id     INT           NULL
                REFERENCES OutfitPlan(plan_id) ON DELETE SET NULL,
    worn_date   DATE          NOT NULL,
    created_at  TIMESTAMPTZ   NOT NULL DEFAULT now(),
    UNIQUE (item_id, worn_date)
);

CREATE INDEX idx_wearlog_plan ON WearLog (plan_id);
