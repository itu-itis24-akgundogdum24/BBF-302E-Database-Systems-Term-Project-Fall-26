-- Q-01: wardrobe totals by parent category, subcategory and brand.
WITH wardrobe_items AS (
    SELECT
        COALESCE(parent_cat.name, sub_cat.name) AS parent_cat,
        CASE
            WHEN parent_cat.category_id IS NULL THEN NULL
            ELSE sub_cat.name
        END AS sub_cat,
        COALESCE(b.name, 'Unbranded') AS brand_name,
        ci.price
    FROM ClothingItem AS ci
    JOIN Category AS sub_cat
        ON sub_cat.category_id = ci.category_id
    LEFT JOIN Category AS parent_cat
        ON parent_cat.category_id = sub_cat.parent_category_id
    LEFT JOIN Brand AS b
        ON b.brand_id = ci.brand_id
    WHERE ci.user_id = %s
)
SELECT
    parent_cat,
    sub_cat,
    brand_name,
    GROUPING(parent_cat) AS parent_cat_is_total,
    GROUPING(sub_cat) AS sub_cat_is_total,
    GROUPING(brand_name) AS brand_is_total,
    COUNT(*) AS item_count,
    COALESCE(SUM(price), 0) AS total_price
FROM wardrobe_items
GROUP BY ROLLUP (parent_cat, sub_cat, brand_name)
ORDER BY
    parent_cat NULLS LAST,
    GROUPING(parent_cat),
    sub_cat NULLS LAST,
    GROUPING(sub_cat),
    brand_name NULLS LAST,
    GROUPING(brand_name);
