CREATE TABLE records (id INT PRIMARY KEY, owner_id INT NOT NULL);
SELECT r.id FROM records r JOIN owners o ON r.owner_id=o.id
WHERE r.id IN (SELECT id FROM allowed_records);
