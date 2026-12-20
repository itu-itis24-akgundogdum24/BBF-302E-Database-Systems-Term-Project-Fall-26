-- Category: the clothing category hierarchy (e.g. Apparel > Topwear).
-- Responsible: Mehmet Ali Türkoğlu
--
-- Top-level categories have parent_category_id = NULL; a subcategory points
-- to its parent in the same table (self-referencing foreign key).
-- 02_category_cycle_trigger.sql adds the rule that a category cannot end up
-- under one of its own subcategories.
CREATE TABLE category (
    category_id INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    parent_category_id INT,
    name VARCHAR(50) NOT NULL,
    -- Moderators deactivate categories instead of deleting them, so old
    -- items keep their category while it is no longer offered on forms.
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- RESTRICT: a parent that still has subcategories cannot be deleted.
    CONSTRAINT category_parent_fk
        FOREIGN KEY (parent_category_id)
        REFERENCES category (category_id)
        ON DELETE RESTRICT,
    CONSTRAINT category_not_own_parent
        CHECK (parent_category_id <> category_id),
    -- The same name may appear under different parents, but not twice under
    -- one parent. NULLS NOT DISTINCT (PostgreSQL 15+) applies this to the
    -- top level too, where the parent is NULL.
    CONSTRAINT category_parent_name_unique
        UNIQUE NULLS NOT DISTINCT (parent_category_id, name)
);
