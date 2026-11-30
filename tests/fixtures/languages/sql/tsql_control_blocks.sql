SET NOCOUNT ON;
IF EXISTS (SELECT 1 FROM flags)
BEGIN
 SELECT m.definition FROM modules AS m JOIN objects AS o ON o.id=m.id;
 DELETE FROM scratch;
END
ELSE
BEGIN
 UPDATE scratch SET id=2 WHERE id=1;
END;
