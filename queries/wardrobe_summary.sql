WITH wardrobe_items AS (
    SELECT
        COALESCE(parent_category.name, category.name) AS parent_cat,
        CASE
            WHEN parent_category.category_id IS NULL THEN NULL
            ELSE category.name
        END AS sub_cat,
        brand.name AS brand,
        clothing_item.price
    FROM clothingitem AS clothing_item
    JOIN category
        ON category.category_id = clothing_item.category_id
    LEFT JOIN category AS parent_category
        ON parent_category.category_id = category.parent_category_id
    LEFT JOIN brand
        ON brand.brand_id = clothing_item.brand_id
    WHERE clothing_item.user_id = %s
)
SELECT
    parent_cat,
    sub_cat,
    brand,
    GROUPING(parent_cat) AS parent_cat_is_total,
    GROUPING(sub_cat) AS sub_cat_is_total,
    GROUPING(brand) AS brand_is_total,
    COUNT(*) AS item_count,
    SUM(price) AS total_price
FROM wardrobe_items
GROUP BY ROLLUP (parent_cat, sub_cat, brand)
ORDER BY
    parent_cat NULLS LAST,
    GROUPING(parent_cat),
    sub_cat NULLS LAST,
    GROUPING(sub_cat),
    brand NULLS LAST,
    GROUPING(brand);
