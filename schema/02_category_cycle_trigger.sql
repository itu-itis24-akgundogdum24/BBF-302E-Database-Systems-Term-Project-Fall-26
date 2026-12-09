-- Apply after schema/02_category.sql. Safe to re-run against an existing
-- Category table; this is also the migration for databases already initialized.
CREATE OR REPLACE FUNCTION prevent_category_cycle()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    creates_cycle BOOLEAN;
BEGIN
    IF NEW.parent_category_id IS NULL
       OR NEW.parent_category_id = NEW.category_id THEN
        RETURN NEW;
    END IF;

    WITH RECURSIVE ancestors(category_id, parent_category_id, path, has_cycle) AS (
        SELECT c.category_id,
               c.parent_category_id,
               ARRAY[c.category_id],
               FALSE
        FROM category AS c
        WHERE c.category_id = NEW.parent_category_id

        UNION ALL

        SELECT c.category_id,
               c.parent_category_id,
               a.path || c.category_id,
               c.category_id = ANY(a.path)
        FROM category AS c
        JOIN ancestors AS a ON c.category_id = a.parent_category_id
        WHERE NOT a.has_cycle
    )
    SELECT EXISTS (
        SELECT 1
        FROM ancestors
        WHERE category_id = NEW.category_id
    )
    INTO creates_cycle;

    IF creates_cycle THEN
        RAISE EXCEPTION
            'Category % cannot be placed below itself; this would create a hierarchy cycle.',
            NEW.category_id
            USING ERRCODE = '23514',
                  CONSTRAINT = 'category_no_hierarchy_cycle';
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS category_prevent_cycle ON category;
CREATE TRIGGER category_prevent_cycle
BEFORE INSERT OR UPDATE ON category
FOR EACH ROW
EXECUTE FUNCTION prevent_category_cycle();
