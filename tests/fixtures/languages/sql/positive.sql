DELETE FROM records;
UPDATE records SET owner_id = 1;
GRANT SELECT ON records TO PUBLIC;
