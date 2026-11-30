-- DELETE FROM records; GRANT SELECT ON records TO PUBLIC;
SELECT 'SYNTHETIC_LITERAL_MUST_STAY_PRIVATE DELETE FROM records' AS note;
UPDATE records SET owner_id = 1 WHERE id = 2;
DELETE FROM records WHERE id = 3;
GRANT SELECT ON records TO application_role;
