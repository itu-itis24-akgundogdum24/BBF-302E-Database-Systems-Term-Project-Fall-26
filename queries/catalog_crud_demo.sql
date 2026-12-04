-- Simple Category and Brand CRUD demo. ROLLBACK keeps the database unchanged.
-- BEGIN starts a transaction so the demo changes can be undone at the end.
BEGIN;

-- Create a temporary top-level category and inspect it.
INSERT INTO category (name) VALUES ('ta_demo_category');

SELECT category_id, name, is_active
FROM category
WHERE name = 'ta_demo_category' AND parent_category_id IS NULL;

-- Rename the category, then soft-deactivate it instead of deleting it.
-- RETURNING prints the updated row in the query results.
UPDATE category
SET name = 'ta_demo_category_updated'
WHERE name = 'ta_demo_category' AND parent_category_id IS NULL
RETURNING category_id, name, is_active;

-- Read back the renamed category.
SELECT category_id, name, is_active
FROM category
WHERE name = 'ta_demo_category_updated' AND parent_category_id IS NULL;

UPDATE category
SET is_active = FALSE
WHERE name = 'ta_demo_category_updated' AND parent_category_id IS NULL
RETURNING category_id, name, is_active;

-- Confirm the category is now inactive.
SELECT category_id, name, is_active
FROM category
WHERE name = 'ta_demo_category_updated' AND parent_category_id IS NULL;

-- Create and inspect a temporary brand.
INSERT INTO brand (name) VALUES ('ta_demo_brand');

SELECT brand_id, name, is_active
FROM brand
WHERE name = 'ta_demo_brand';

-- Rename the brand, then soft-deactivate it.
-- RETURNING prints the updated row in the query results.
UPDATE brand
SET name = 'ta_demo_brand_updated'
WHERE name = 'ta_demo_brand'
RETURNING brand_id, name, is_active;

-- Read back the renamed brand.
SELECT brand_id, name, is_active
FROM brand
WHERE name = 'ta_demo_brand_updated';

UPDATE brand
SET is_active = FALSE
WHERE name = 'ta_demo_brand_updated'
RETURNING brand_id, name, is_active;

-- Confirm the brand is now inactive.
SELECT brand_id, name, is_active
FROM brand
WHERE name = 'ta_demo_brand_updated';

-- Undo every insert and update above; no demo rows remain.
ROLLBACK;
