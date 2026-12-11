-- 05_outfit.sql  (Yusuf Yigit Yildirim)
-- Outfit and OutfitItem tables.
-- Run AFTER the "User" and ClothingItem tables exist (01 and 04).

CREATE TABLE Outfit (
    outfit_id         INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id           INT NOT NULL REFERENCES "User"(user_id) ON DELETE CASCADE,
    name              VARCHAR(100) NOT NULL,
    description       VARCHAR(500),
    is_favorite       BOOLEAN NOT NULL DEFAULT FALSE,
    is_public         BOOLEAN NOT NULL DEFAULT FALSE,
    moderation_status VARCHAR(10) NOT NULL DEFAULT 'visible'
                      CHECK (moderation_status IN ('visible', 'hidden', 'removed')),
    moderated_by      INT REFERENCES "User"(user_id) ON DELETE SET NULL,
    moderated_at      TIMESTAMPTZ,
    moderation_note   VARCHAR(255),
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),

    UNIQUE (user_id, name),  -- one user cannot have two outfits with the same name
    CHECK (moderation_status = 'visible' OR moderated_at IS NOT NULL)
);

-- Junction table: which clothing items are inside which outfit (M:N)
CREATE TABLE OutfitItem (
    outfit_id     INT NOT NULL REFERENCES Outfit(outfit_id) ON DELETE CASCADE,
    item_id       INT NOT NULL REFERENCES ClothingItem(item_id) ON DELETE CASCADE,
    display_order SMALLINT NOT NULL DEFAULT 1 CHECK (display_order BETWEEN 1 AND 20),
    added_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (outfit_id, item_id)  -- the same item cannot be added to an outfit twice
);

CREATE INDEX idx_outfititem_item ON OutfitItem (item_id);

-- Public outfit feed (Q-04): only visible public outfits, newest first.
CREATE INDEX idx_outfit_public_feed ON Outfit (created_at DESC)
    WHERE is_public AND moderation_status = 'visible';

-- An outfit always has at least one item. When the last item of an outfit is
-- deleted (for example the clothing item itself is deleted and OutfitItem
-- goes with it by ON DELETE CASCADE), the empty outfit is deleted as well.
-- The trigger is deferred to COMMIT, so editing an outfit (delete all items,
-- then insert the new ones in the same transaction) is not affected.
CREATE OR REPLACE FUNCTION delete_empty_outfit()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    DELETE FROM Outfit o
    WHERE o.outfit_id = OLD.outfit_id
      AND NOT EXISTS (SELECT 1 FROM OutfitItem oi WHERE oi.outfit_id = OLD.outfit_id);
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS outfititem_keep_outfit_not_empty ON OutfitItem;
CREATE CONSTRAINT TRIGGER outfititem_keep_outfit_not_empty
AFTER DELETE OR UPDATE OF outfit_id ON OutfitItem
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION delete_empty_outfit();
