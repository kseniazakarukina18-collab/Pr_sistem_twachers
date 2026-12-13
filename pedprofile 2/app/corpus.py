import json
import re
from collections import Counter
from math import log

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .config import ROOT
from .models import ContentChunk

SUBJECTS = ("Математика", "Русский язык", "История", "Биология")
LEVELS = {"basic": "Базовый", "mixed": "Разноуровневый", "advanced": "Углублённый"}
GRADE_LINE = re.compile(r"^\s*([5-9])\s*(?:-й\s*)?класс(?:\s*\([^)]+\))?\s*[.:]?\s*$", re.I)
WORDS = re.compile(r"[а-яёa-z]{3,}", re.I)
STOP = set("класс учитель ученик через чтобы нужно задания урок предмет тема результат выполняются ответ".split())


def tokenize(text):
    return [word[:5] for word in WORDS.findall(text.lower().replace("ё", "е")) if word not in STOP]


def index_corpus(db: Session):
    if db.scalar(select(func.count()).select_from(ContentChunk)):
        return
    for line in (ROOT / "data/methodics.jsonl").read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        source = {key: record[key] for key in ("document", "file", "year", "origin", "sha256", "page")}
        source["first_grade"] = record["first_grade"]
        level = record["level"]
        grade = None
        paragraphs = []
        chunks = []

        def flush():
            if paragraphs:
                chunks.append((grade, " ".join(paragraphs)))
                paragraphs.clear()

        size = 0
        for line_text in record["text"].splitlines():
            line_text = " ".join(line_text.split())
            match = GRADE_LINE.fullmatch(line_text)
            if match:
                flush()
                size = 0
                grade = int(match[1])
            if not line_text or line_text.isdigit() or "....." in line_text:
                continue
            for offset in range(0, len(line_text), 580):
                part = line_text[offset:offset + 580]
                if size + len(part) > 950:
                    flush()
                    size = 0
                paragraphs.append(part)
                size += len(part) + 1
        flush()
        db.add_all(
            ContentChunk(id=f"{record['id']}:{i:03d}", subject=record["subject"], grade=grade,
                         kind="methodical_letter" if level == "method" else "federal_work_program", level=level, source=source,
                         heading=record["document"], body=body)
            for i, (grade, body) in enumerate(chunks, 1)
        )
    db.commit()


def retrieve(db: Session, subject: str, grade: int, level: str, query: str, limit: int = 4) -> list:
    expected_level = "advanced" if level == "advanced" else "basic"
    chunks = db.scalars(select(ContentChunk).where(
        ContentChunk.subject == subject,
        or_(ContentChunk.grade == grade, ContentChunk.grade.is_(None)),
        or_(ContentChunk.kind != "federal_work_program", ContentChunk.level == expected_level),
    )).all()
    chunks = [c for c in chunks if grade >= c.source["first_grade"]]
    target = set(tokenize(query))
    tokens = {chunk.id: Counter(tokenize(chunk.body)) for chunk in chunks}
    frequencies = Counter(term for words in tokens.values() for term in target if term in words)

    def evaluate(chunk):
        words = tokens[chunk.id]
        match_score = sum(log(1 + len(chunks) / frequencies[term]) * min(words[term], 2)
                          for term in target if words[term])
        return match_score, chunk.grade == grade

    ranked = sorted(chunks, key=lambda row: (*evaluate(row), row.id), reverse=True)
    matches = [c for c in ranked if evaluate(c)[0] > 0]
    if not matches:
        return []
    chosen = []
    per_doc = Counter()
    for c in matches:
        key = c.source["file"]
        if per_doc[key] < 2:
            chosen.append(c)
            per_doc[key] += 1
        if len(chosen) == limit:
            break
    return [{"ref": c.id, **c.source, "text": c.body, "grade": c.grade} for c in chosen]
