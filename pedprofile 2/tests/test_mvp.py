import os
import re
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import httpx
import pytest
from docx import Document
from fastapi.testclient import TestClient
from pypdf import PdfReader

TEST_DIR = TemporaryDirectory(prefix="pedprofile-test-")
os.environ["APP_ENV"] = "demo"
os.environ["AI_MODE"] = "mock"
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", f"sqlite:///{Path(TEST_DIR.name) / 'test.db'}"
)
os.environ["APP_ALLOWED_HOSTS"] = "testserver"

from app import ai, workshop
from app.config import ROOT
from app.content import demo_draft
from app.corpus import retrieve
from app.database import SessionLocal
from app.exports import docx_bytes, pdf_bytes
from app.main import app
from app.models import User
from app.parser import extract_file
from app.security import hash_password, verify_password


def csrf(response):
    match = re.search(r'name="csrf" value="([^"]+)"', response.text)
    assert match, response.text[:1000]
    return match[1]


def enter(client, identity, path="/app"):
    token = csrf(client.get("/login"))
    assert client.post("/demo", data={"csrf": token, "identity": identity},
                       follow_redirects=False).status_code == 303
    return client.get(path)


def test_password():
    stored = hash_password("a-long-password")
    assert verify_password("a-long-password", stored)
    assert not verify_password("invalid", stored)


def test_four_formats():
    sample = "Сравнение обыкновенных дробей."
    assert extract_file("lesson.txt", sample.encode("cp1251")) == sample
    assert sample in extract_file("lesson.docx", docx_bytes("Математика", [sample]))
    assert sample in extract_file("lesson.pdf", pdf_bytes("Математика", [sample]))
    from xml.sax.saxutils import escape

    buf = BytesIO()
    with ZipFile(buf, "w") as archive:
        archive.writestr("[Content_Types].xml", "presentationml.presentation.main+xml")
        archive.writestr("ppt/slides/slide2.xml",
                         '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                         'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                         f'<a:p><a:r><a:t>{escape(sample)}</a:t></a:r></a:p></p:sld>')
    assert sample in extract_file("lesson.pptx", buf.getvalue())
    with pytest.raises(ValueError):
        extract_file("lesson.pdf", b"not a PDF")


def test_main_journey_and_roles():
    with TestClient(app) as teacher:
        assert teacher.get("/health").json() == {"status": "ok"}
        assert teacher.get("/").status_code == 200
        assert teacher.get("/app/ai", follow_redirects=False).status_code == 303
        assert teacher.post("/demo", data={"identity": "teacher"}).status_code == 403
        editor = enter(teacher, "teacher", "/app/ai")
        selected = re.search(r'value="(\d+\|Математика)"', editor.text)[1]
        form = {
            "csrf": csrf(editor), "target": selected, "topic": "Действия с дробями", "level": "mixed",
            "notes": "Сложение знаменателей", "minutes": "5", "attempts": "2", "check_in": "yes", "mode": "generate",
        }
        upload = {"material": ("lesson.txt", (ROOT / "docs/demo.txt").read_bytes(), "text/plain")}
        response = teacher.post("/workshop", data=form, files=upload, follow_redirects=False)
        assert response.status_code == 303, response.text
        href = response.headers["location"]
        author = teacher.get(href)
        assert author.status_code == 200, author.text
        assert "Методические материалы" in author.text
        assert "frp_matematika_5-9.pdf" in author.text
        test = demo_draft("Действия с дробями", True)
        edit = {"csrf": csrf(author), "title": "Действия с дробями, 7 класс", "plan": test.plan,
                "cards": "\n".join(test.cards), "item_id": ["0", "1", "2"], "level": "mixed",
                "minutes": "5", "attempts": "2", "shuffle": "yes", "check_in": "yes"}
        for n, q in enumerate(test.questions):
            edit.update({f"text_{n}": q.text, f"correct_{n}": str(q.correct), f"skill_{n}": q.skill,
                         f"difficulty_{n}": q.difficulty, f"error_{n}": q.misconception})
            edit.update({f"option_{n}_{j}": option for j, option in enumerate(q.options)})
        newer = teacher.post(href, data=edit, follow_redirects=False)
        assert newer.status_code == 303, newer.text
        href2 = newer.headers["location"]
        assert href2.endswith("/2")
        author = teacher.get(href2)
        assert "Действия с дробями, 7 класс" in author.text
        assert teacher.get(href2 + "/preview").status_code == 200
        pdf = teacher.get(href2 + "/export/pdf")
        assert "Действия с дробями" in PdfReader(BytesIO(pdf.content)).pages[0].extract_text()
        assert Document(BytesIO(teacher.get(href2 + "/export/docx").content)).paragraphs
        publication = teacher.post(href2 + "/publish", data={"csrf": csrf(author), "reviewed": "yes"})
        links = re.findall(r'href="(/play/[A-Za-z0-9_-]+)">Ученик (\d)</a>', publication.text)
        assert len(links) == 5, publication.text
        assert "0 / 5" in teacher.get(href2 + "/analytics").text
        browsers = []
        try:
            for n, (link, student_id) in enumerate(links):
                student = TestClient(app)
                browsers.append(student)
                enter(student, f"student{student_id}")
                assert student.get(href2 + "/analytics").status_code == 403
                assert student.get(links[(n + 1) % len(links)][0]).status_code == 404
                start = student.get(link)
                active = student.post(link + "/start", data={"csrf": csrf(start)})
                assert "Сдать работу" in active.text
                assert "options" not in active.text
                data = {"csrf": csrf(active), "number": "1", "q_0": "1" if n < 4 else "0",
                        "q_1": "0" if n < 3 else "1", "q_2": "2" if n < 2 else "0",
                        "comfort": "4", "confidence": "3"}
                result = student.post(link + "/submit", data=data)
                assert "Работа принята" in result.text
                assert "Работа принята" in student.post(link + "/submit", data=data).text
                if n == 3:
                    assert "Сводка пока недоступна" in teacher.get(href2 + "/analytics").text
        finally:
            for browser in browsers:
                browser.close()
        stat = teacher.get(href2 + "/analytics")
        for value in ("80<small>", "60<small>", "40<small>", "4<small> / 5", "3<small> / 5"):
            assert value in stat.text
        assert "Ученик 1" not in stat.text
        assert teacher.get(href2 + "/report/docx").status_code == 200
        recommendation = teacher.post(href2 + "/advice", data={"csrf": csrf(stat)})
        assert "применение знаний" in recommendation.text
        assert "0 / 0" in teacher.get(href + "/analytics").text

        with TestClient(app) as deputy:
            listing = enter(deputy, "deputy", "/app/analytics")
            assert "Действия с дробями" in listing.text
            assert deputy.get(href2 + "/analytics").status_code == 200
            assert deputy.get(href2).status_code == 403

        with SessionLocal() as db:
            db.add(User(email="outside@testing.invalid", school_id=42, role="deputy", full_name="Другая школа",
                        password_hash=hash_password("test-user-interactive-password")))
            db.commit()
            assert retrieve(db, "Математика", 7, "mixed", "сравнение дробей")
        with TestClient(app) as stranger:
            assert stranger.post("/login", data={"email": "outside@testing.invalid",
                "password": "test-user-interactive-password", "csrf": csrf(stranger.get("/login"))}).status_code == 200
            assert stranger.get(href2 + "/analytics").status_code == 404
            assert stranger.get(href2 + "/export/pdf").status_code == 404

        old_cookie = teacher.cookies.get("pedprofile")
        teacher.post("/logout", data={"csrf": csrf(stat)})
        with TestClient(app) as reused:
            reused.cookies.set("pedprofile", old_cookie)
            assert reused.get(href2, follow_redirects=False).status_code == 303



def test_landing_and_demo_email_login():
    with TestClient(app) as client:
        landing = client.get("/")
        for phrase in ("Ученики", "вовлечены", "Меньше рутины", "успеваемости", "Администратор"):
            assert phrase.lower() in landing.text.lower()
        page = client.get("/login")
        assert "Demo2026!" in page.text
        assert "teacher@mvp-demo.invalid" in page.text
        assert "deputy@mvp-demo.invalid" in page.text
        for email in ("teacher@mvp-demo.invalid", "deputy@mvp-demo.invalid", "student1@mvp-demo.invalid"):
            token = csrf(client.get("/login"))
            response = client.post("/login", data={"csrf": token, "email": email,
                "password": "Demo2026!"}, follow_redirects=False)
            assert response.status_code == 303, (email, response.text)
            assert client.get("/app").status_code == 200
            token = csrf(client.get("/app"))
            client.post("/logout", data={"csrf": token}, follow_redirects=False)


def test_ai_contract_and_failure(monkeypatch):
    draft = demo_draft("Действия с дробями", True)
    calls = []

    def provider(request):
        assert request.url == "https://api.orcarouter.ai/v1/chat/completions"
        assert b'"model":"orcarouter/auto"' in request.content
        assert b"subject" in request.content
        calls.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": draft.model_dump_json()}}]})

    original = httpx.Client
    monkeypatch.setattr(ai.httpx, "Client", lambda **kwargs: original(
        transport=httpx.MockTransport(provider), **kwargs))
    monkeypatch.setattr(ai, "AI_API_KEY", "synthetic-only-testing")
    assert ai.generate_draft({"subject": "Математика"}) == draft
    assert len(calls) == 1
    monkeypatch.setattr(ai, "request_model", lambda *_args, **_kwargs: '{"bad": true}')
    with pytest.raises(ai.AIUnavailable):
        ai.generate_draft({"subject": "Математика"})


def test_request_limits():
    from app.web import enforce_limit
    from fastapi import HTTPException

    with TestClient(app), SessionLocal() as db:
        for _ in range(5):
            enforce_limit(db, "llm:test-only", 5)
        with pytest.raises(HTTPException) as limited:
            enforce_limit(db, "llm:test-only", 5)
        assert limited.value.status_code == 429
