"""Personal reading vocabulary stored alongside the local translation cache."""
import csv
import io
from datetime import date, timedelta
from providers import ReaderError

SCHEMA = """
CREATE TABLE IF NOT EXISTS vocabulary (
    id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, term TEXT NOT NULL,
    meaning TEXT NOT NULL, source TEXT NOT NULL, stage INTEGER NOT NULL DEFAULT 0,
    due TEXT NOT NULL
);
"""


def import_words(db, q, today):
    text = q.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > 250_000:
        raise ReaderError("请输入非空词表，最多 25 万字符。")
    text = text.lstrip("\ufeff")
    fmt = q.get("format")
    if fmt in ("csv", "tsv"):
        rows = csv.reader(io.StringIO(text, newline=""), delimiter="," if fmt == "csv" else "\t", strict=True)
    else:
        rows = (line.split("\t") if "\t" in line else line.split("=", 1) for line in text.splitlines())
    entries = []
    try:
        for line, cells in enumerate(rows, 1):
            if not any(cell.strip() for cell in cells):
                continue
            if not entries and len(cells) >= 2 and cells[0].strip().casefold() in {"term", "word", "单词", "词条"} \
                    and cells[1].strip().casefold() in {"meaning", "translation", "definition", "释义", "翻译"}:
                continue
            term, meaning, source = (cells + ["", ""])[:3]
            term = " ".join(term.split())
            meaning, source = meaning.strip(), source.strip()
            if len(cells) > 3 or not term or len(term) > 160 or len(meaning) > 1000 or len(source) > 240:
                raise ReaderError(f"第 {line} 条格式或长度有误，请检查单词、释义和出处三列。")
            entries.append((term.casefold(), term, meaning, source, today))
    except csv.Error as error:
        raise ReaderError("词表引号或分隔格式有误。") from error
    if not entries or len(entries) > 2000:
        raise ReaderError("每次导入 1 到 2000 个词条。")
    db.execute("BEGIN")
    try:
        previous = db.total_changes
        db.executemany("""INSERT INTO vocabulary(key,term,meaning,source,due) VALUES(?,?,?,?,?)
                         ON CONFLICT(key) DO NOTHING""", entries)
        inserted = db.total_changes - previous
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
    return {"inserted": inserted, "skipped": len(entries) - inserted}


def vocabulary(db, op, q):
    db.executescript(SCHEMA)
    today = date.today().isoformat()
    if op == "vocab-list":
        rows = db.execute("SELECT id,term,meaning,source,stage,due FROM vocabulary ORDER BY due,id DESC")
        return {"today":today,"words":[dict(zip(("id","term","meaning","source","stage","due"),r)) for r in rows]}
    if op == "vocab-import":
        return import_words(db, q, today)
    if op == "vocab-save":
        term = " ".join(str(q.get("term","")).split())
        meaning = str(q.get("meaning","")).strip()
        source = str(q.get("source","")).strip()
        if not term or len(term)>160 or len(meaning)>1000 or len(source)>240:
            raise ReaderError("词条限 160 字，释义限 1000 字，出处限 240 字。")
        record = db.execute("SELECT id FROM vocabulary WHERE key=?",(term.casefold(),)).fetchone()
        if q.get("id"):
            if record and record[0]!=int(q["id"]):
                raise ReaderError("词书中已有这个词条。")
            db.execute("UPDATE vocabulary SET key=?,term=?,meaning=?,source=? WHERE id=?",
                       (term.casefold(),term,meaning,source,int(q["id"])))
        else:
            db.execute("""INSERT INTO vocabulary(key,term,meaning,source,due) VALUES(?,?,?,?,?)
                        ON CONFLICT(key) DO UPDATE SET meaning=COALESCE(NULLIF(excluded.meaning,''),meaning),
                        source=COALESCE(NULLIF(excluded.source,''),source)""",
                       (term.casefold(),term,meaning,source,today))
        return {}
    item = int(q["id"])
    if op == "vocab-delete":
        db.execute("DELETE FROM vocabulary WHERE id=?",(item,))
        return {}
    prior = db.execute("SELECT stage FROM vocabulary WHERE id=?",(item,)).fetchone()
    if not prior:
        raise ReaderError("找不到该词条。")
    if q.get("known") is True:
        intervals = (1,3,7,14,30)
        stage = min(prior[0]+1,len(intervals))
        due = date.today()+timedelta(days=intervals[stage-1])
    else:
        stage = 0
        due = date.today()
    db.execute("UPDATE vocabulary SET stage=?,due=? WHERE id=?",(stage,due.isoformat(),item))
    return {}
