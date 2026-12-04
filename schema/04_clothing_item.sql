-- =====================================================================
-- DataBee - 04_clothing_item.sql
-- Table: ClothingItem                        Responsible: Hasan Basri Ayvat
-- Related requirements: FR-5, FR-6, FR-7, FR-10, FR-13, NFR-3, NFR-4, NFR-6
--
-- Run AFTER 01 ("User"), 02 (Category, Brand, Season) and
-- 03 (Color, Occasion). Outfit/OutfitItem (05) and WearLog (06)
-- reference this table.
--
-- Rules that depend on the session or the current date are checked in
-- Flask before the SQL runs (integrity rule 5):
--   * a user may only read or change their own items (HTTP 403),
--   * purchase_date cannot be in the future (HTTP 422).
-- =====================================================================

CREATE TABLE ClothingItem (
    item_id        INT            GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    -- Owner: deleting an account deletes its private wardrobe.
    user_id        INT            NOT NULL
                   REFERENCES "User"(user_id) ON DELETE CASCADE,

    -- Shared reference values. Values in use cannot be deleted (RESTRICT);
    -- moderators deactivate them instead. Brand is optional, so deleting a
    -- brand only leaves its items unbranded (SET NULL).
    category_id    INT            NOT NULL
                   REFERENCES Category(category_id) ON DELETE RESTRICT,
    brand_id       INT            NULL
                   REFERENCES Brand(brand_id) ON DELETE SET NULL,
    color_id       SMALLINT       NOT NULL
                   REFERENCES Color(color_id) ON DELETE RESTRICT,
    season_id      SMALLINT       NOT NULL
                   REFERENCES Season(season_id) ON DELETE RESTRICT,
    occasion_id    SMALLINT       NOT NULL
                   REFERENCES Occasion(occasion_id) ON DELETE RESTRICT,

    name           VARCHAR(100)   NOT NULL
                   CHECK (btrim(name) <> ''),
    size           VARCHAR(10)    NULL,
    purchase_date  DATE           NULL,
    price          NUMERIC(10,2)  NULL
                   CHECK (price >= 0),
    -- Path of the photo inside the Flask static folder,
    -- e.g. 'uploads/items/15970.jpg'. Only image files are accepted (NFR-4).
    image_path     VARCHAR(255)   NULL
                   CHECK (image_path ~* '\.(jpg|jpeg|png|webp)$'),

    created_at     TIMESTAMPTZ    NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ    NOT NULL DEFAULT now()
);

-- Indexes for the wardrobe filter page (Q-02, NFR-3). Every query on this
-- table filters by the owner first, so user_id is the leading column.
CREATE INDEX clothingitem_user_category_idx ON ClothingItem (user_id, category_id);
CREATE INDEX clothingitem_user_color_idx    ON ClothingItem (user_id, color_id);
CREATE INDEX clothingitem_user_season_idx   ON ClothingItem (user_id, season_id);
