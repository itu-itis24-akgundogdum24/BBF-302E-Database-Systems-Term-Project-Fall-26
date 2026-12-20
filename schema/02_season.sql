-- Season: Spring, Summer, Autumn, Winter.
-- Responsible: Mehmet Ali Türkoğlu
--
-- A small fixed list, so SMALLINT is enough for the key. Every item needs a
-- season (ON DELETE RESTRICT on ClothingItem): a season in use cannot be
-- deleted, only deactivated.
CREATE TABLE season (
    season_id SMALLINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name VARCHAR(20) NOT NULL UNIQUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);
