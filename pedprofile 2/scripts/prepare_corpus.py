"""Rebuild the corpus from the supplied source set with Poppler pdftotext."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

DOCUMENTS = (
    ("frp_biologiya_5-9.pdf", "Биология", 2025, "basic", 5),
    ("frp_istoriya_5-9.pdf", "История", 2025, "basic", 5),
    ("frp_matematika_5-9.pdf", "Математика", 2025, "basic", 5),
    ("frp_matematika_5-9_541.pdf", "Математика", 2025, "advanced", 7),
    ("frp_russkij_yazyk_5-9.pdf", "Русский язык", 2025, "basic", 5),
    ("method_letter_biologiya.pdf", "Биология", 2026, "method", 5),
    ("method_letter_istoriya.pdf", "История", 2024, "method", 5),
    ("method_letter_matematika.pdf", "Математика", 2026, "method", 5),
    ("method_letter_russkij_yazyk.pdf", "Русский язык", 2026, "method", 5),
)
GRADE = re.compile(r"^\s*([5-9])\s*(?:-й\s*)?класс(?:\s*\([^)]+\))?\s*[.:]?\s*$", re.I)


def records(raw_dir):
    for name, subject, year, level, first_grade in DOCUMENTS:
        file = raw_dir / name
        pages = subprocess.check_output(["pdftotext", "-layout", str(file), "-"]).decode("utf-8").split("\f")
        page_one = pages[0].lower()
        if level != "method" and (subject.lower() not in page_one or f"{first_grade}–9" not in page_one):
            raise ValueError(f"Unexpected cover: {file.name}")
        title = (f"Федеральная рабочая программа. {subject}. {first_grade}–9 классы"
                 if level != "method" else f"Информационно-методическое письмо. {subject}")
        meta = {"file": name, "document": title, "subject": subject, "year": year,
                "origin": "edsoo.ru", "sha256": hashlib.sha256(file.read_bytes()).hexdigest(),
                "level": level, "first_grade": first_grade}
        for number, page in enumerate(pages, 1):
            lines = [" ".join(line.split()) for line in page.splitlines()]
            text = "\n".join(line for line in lines if line and not line.isdigit() and "....." not in line)
            if len(text) < 120 or (level != "method" and number == 1):
                continue
            if level == "method" and subject == "История" and number <= 2:
                continue
            yield {"id": f"{file.stem}:p{number:03d}", "page": number, "text": text, **meta}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in records(args.raw)),
                           encoding="utf-8")


if __name__ == "__main__":
    main()
