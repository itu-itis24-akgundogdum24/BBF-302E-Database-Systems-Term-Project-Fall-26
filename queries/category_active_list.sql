-- Active: 1796319106600@@127.0.0.1@5432@databee@public
-- List the first 10 active categories alphabetically.
SELECT
    category_id,
    name,
    parent_category_id,
    is_active
FROM category
WHERE is_active = TRUE
ORDER BY name
LIMIT 10;
