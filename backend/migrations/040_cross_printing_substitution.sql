ALTER TABLE binding_releases
    ADD COLUMN copy_edition text,
    ADD COLUMN leaf_edition text;
UPDATE binding_releases b SET
    copy_edition = (SELECT c.edition FROM repair_cases r
                    JOIN circulating_copies c ON c.code=r.copy_code WHERE r.code=b.repair),
    leaf_edition = (SELECT l.edition FROM loose_leaves l WHERE l.code=b.loose_leaf);
ALTER TABLE binding_releases
    ALTER COLUMN copy_edition SET NOT NULL,
    ALTER COLUMN leaf_edition SET NOT NULL,
    ADD CONSTRAINT binding_releases_copy_edition_fkey FOREIGN KEY(copy_edition) REFERENCES picture_editions(code),
    ADD CONSTRAINT binding_releases_leaf_edition_fkey FOREIGN KEY(leaf_edition) REFERENCES picture_editions(code);
