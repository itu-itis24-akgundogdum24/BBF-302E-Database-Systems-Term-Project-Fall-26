-- Brand: shared list of clothing brands.
-- Responsible: Mehmet Ali Türkoğlu
--
-- Brand is optional on ClothingItem (ON DELETE SET NULL there), so an admin
-- can delete a brand that is in use; its items just become unbranded.
CREATE TABLE brand (
    brand_id INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name VARCHAR(80) NOT NULL UNIQUE,
    -- Deactivated brands stay on existing items but are hidden on forms.
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
