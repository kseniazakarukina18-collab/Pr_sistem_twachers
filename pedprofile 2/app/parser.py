"""Bounded text extraction. The subprocess never follows document links."""

import io
import re
import subprocess
import sys
import zipfile
from pathlib import Path

MAX_UPLOAD = 4 * 1024 * 1024
MAX_TEXT = 12_000
DOC_TYPES = {".txt", ".pdf", ".docx", ".pptx"}


def extract_file(name: str, data: bytes) -> str:
    ext = Path(name).suffix.lower()
    if ext not in DOC_TYPES:
        raise ValueError("Разрешены форматы TXT, PDF, DOCX и PPTX.")
    if not 0 < len(data) <= MAX_UPLOAD:
        raise ValueError("Размер файла должен быть от 1 байта до 4 МБ.")
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "app.parser", ext], input=data, capture_output=True,
            timeout=9, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Обработка файла заняла слишком много времени.") from exc
    if proc.returncode:
        if proc.returncode == 2:
            raise ValueError("В документе отсутствует извлекаемый текст. Для скана загрузите TXT после OCR.")
        raise ValueError("Файл повреждён, защищён паролем или превышает ограничения обработки.")
    return proc.stdout.decode("utf-8")


def office_text(data, ext):
    from defusedxml.ElementTree import fromstring

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        names = {e.filename for e in entries}
        if (len(entries) > 700 or len(entries) != len(names)
                or "[Content_Types].xml" not in names
                or sum(e.file_size for e in entries) > 32 * 1024 * 1024
                or any(e.flag_bits & 1 for e in entries)):
            raise ValueError("Office format")
        types = archive.read("[Content_Types].xml")
        if ext == ".docx":
            if b"wordprocessingml.document.main+xml" not in types:
                raise ValueError("DOCX format")
            parts = ["word/document.xml"]
            namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        else:
            if b"presentationml.presentation.main+xml" not in types:
                raise ValueError("PPTX format")
            parts = sorted((n for n in names if re.fullmatch(r"ppt/slides/slide[1-9]\d*\.xml", n)),
                           key=lambda n: int(re.search(r"(\d+)\.xml$", n)[1]))
            namespace = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
        if len(parts) > 60:
            raise ValueError("Too many slides")
        for part in parts:
            xml = fromstring(archive.read(part))
            yield "\n".join("".join(node.itertext()).strip()
                            for p in xml.iter(namespace + "p") for node in p.iter(namespace + "t"))


def pdf_text(data):
    from pypdf import PdfReader

    if not data.startswith(b"%PDF-"):
        raise ValueError("PDF format")
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted or len(reader.pages) > 60:
        raise ValueError("PDF limits")
    for page in reader.pages:
        yield page.extract_text(extraction_mode="plain") or ""


def parse(data: bytes, ext: str):
    if ext == ".txt":
        try:
            sections = [data.decode("utf-8-sig")]
        except UnicodeDecodeError:
            sections = [data.decode("cp1251")]
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", sections[0]):
            raise ValueError("TXT format")
    elif ext == ".pdf":
        sections = pdf_text(data)
    else:
        sections = office_text(data, ext)
    output = ""
    for part in sections:
        if part.strip():
            output += part.strip() + "\n"
        if len(output) >= MAX_TEXT:
            break
    return output[:MAX_TEXT].strip()


def main():
    if sys.platform.startswith("linux"):
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (400 * 1024**2, 400 * 1024**2))
        resource.setrlimit(resource.RLIMIT_CPU, (6, 8))
    try:
        text = parse(sys.stdin.buffer.read(MAX_UPLOAD + 1), sys.argv[1])
    except Exception:
        return 1
    if not text:
        return 2
    sys.stdout.buffer.write(text.encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
