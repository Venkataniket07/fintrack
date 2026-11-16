-- External content avoids storing a second copy of narrations and notes.
CREATE VIRTUAL TABLE transaction_search USING fts5(
    narration, note, content='transaction', content_rowid='id', tokenize='trigram'
);

CREATE TRIGGER transaction_search_insert AFTER INSERT ON "transaction" BEGIN
    INSERT INTO transaction_search(rowid, narration, note) VALUES (new.id, new.narration, new.note);
END;

CREATE TRIGGER transaction_search_delete AFTER DELETE ON "transaction" BEGIN
    INSERT INTO transaction_search(transaction_search, rowid, narration, note)
        VALUES ('delete', old.id, old.narration, old.note);
END;

CREATE TRIGGER transaction_search_update AFTER UPDATE OF id, narration, note ON "transaction"
WHEN old.id IS NOT new.id OR old.narration IS NOT new.narration OR old.note IS NOT new.note
BEGIN
    INSERT INTO transaction_search(transaction_search, rowid, narration, note)
        VALUES ('delete', old.id, old.narration, old.note);
    INSERT INTO transaction_search(rowid, narration, note) VALUES (new.id, new.narration, new.note);
END;

INSERT INTO transaction_search(transaction_search) VALUES ('rebuild');
