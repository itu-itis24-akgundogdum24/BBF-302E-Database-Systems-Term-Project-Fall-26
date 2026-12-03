CREATE TABLE category (
    category_id INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    parent_category_id INT,
    name VARCHAR(50) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT category_parent_fk
        FOREIGN KEY (parent_category_id)
        REFERENCES category (category_id)
        ON DELETE RESTRICT,
    CONSTRAINT category_not_own_parent
        CHECK (parent_category_id <> category_id),
    CONSTRAINT category_parent_name_unique
        UNIQUE NULLS NOT DISTINCT (parent_category_id, name)
);
