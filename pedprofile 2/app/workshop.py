import re
import secrets
from datetime import timedelta
from random import Random

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from . import ai
from .analytics import MIN_CHECK_IN, class_statistics, rank_band
from .config import AI_MODE
from .content import CHECK_INS, SKILLS, LessonContent, demo_draft
from .corpus import LEVELS, retrieve
from .database import get_db
from .exports import docx_bytes, lesson_lines, pdf_bytes
from .models import (
    Attempt, ClassGroup, Delivery, Enrollment, Lesson, LessonVersion, User, utcnow,
)
from .parser import MAX_UPLOAD, extract_file
from .web import check_csrf, context_class, enforce_limit, redirect, render, require_staff, require_teacher, require_user, teacher_classes

router = APIRouter()
async def form_data(request: Request):
    return await request.form(max_fields=180, max_files=1)


SCORES = {"basic": "Базовый", "practice": "Тренировочный", "challenge": "Повышенный"}


def parse_number(value, minimum, maximum, message):
    try:
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,9}", value):
            raise ValueError()
        result = int(value)
        if minimum <= result <= maximum:
            return result
    except ValueError:
        pass
    raise HTTPException(422, message)


def clean(form, name, limit, required=True):
    val = form.get(name, "")
    if not isinstance(val, str):
        raise HTTPException(422, "Проверьте поля формы.")
    val = val.strip()
    if (required and not val) or len(val) > limit or any(ord(c) < 32 and c not in "\r\n\t" for c in val):
        raise HTTPException(422, f"Заполните обязательные поля. Допустимая длина поля – до {limit} символов.")
    return val


def lesson_scope(db, user):
    base = select(Lesson).where(Lesson.school_id == user.school_id)
    if user.role == "teacher":
        base = base.where(Lesson.owner_id == user.id)
    return base


def load_version(db, user, lesson_id, number=None):
    lesson = db.scalar(lesson_scope(db, user).where(Lesson.id == lesson_id))
    if lesson is None:
        raise HTTPException(404, "Комплект не найден.")
    cls = db.get(ClassGroup, lesson.class_id)
    if cls is None or cls.school_id != user.school_id:
        raise HTTPException(404, "Класс не найден.")
    if user.role == "teacher":
        context_class(db, user, cls.id, lesson.subject)
    versions = select(LessonVersion).where(LessonVersion.lesson_id == lesson.id)
    if number is not None:
        versions = versions.where(LessonVersion.number == number)
    version = db.scalar(versions.order_by(LessonVersion.number.desc()).limit(1))
    if version is None:
        raise HTTPException(404, "Версия не найдена.")
    return lesson, cls, version, LessonContent.model_validate(version.content)


def workshop_list(request, user, db, error=None, values=None, status=200):
    lessons = []
    subjects_by_class = teacher_classes(db, user)
    allowed = {(cls.id, subject): cls.name for cls, subject in subjects_by_class}
    for lesson in db.scalars(lesson_scope(db, user).order_by(Lesson.id.desc()).limit(100)):
        class_name = allowed.get((lesson.class_id, lesson.subject))
        if class_name is None:
            continue
        version = db.scalar(select(LessonVersion).where(LessonVersion.lesson_id == lesson.id)
                            .order_by(LessonVersion.number.desc()).limit(1))
        if version:
            lessons.append((lesson, version, class_name))
    return render(request, "workshop", user=user, entries=lessons, assignments=subjects_by_class,
                  error=error, values=values or {}, status=status)


@router.get("/app/ai")
def workshop(request: Request, user=Depends(require_teacher), db=Depends(get_db)):
    return workshop_list(request, user, db)


@router.post("/workshop", dependencies=[Depends(check_csrf)])
def create_lesson(request: Request, form=Depends(form_data), user=Depends(require_teacher), db=Depends(get_db)):
    target = clean(form, "target", 150)
    class_id, sep, subject = target.partition("|")
    if not sep:
        raise HTTPException(422, "Выберите класс и предмет.")
    cls = context_class(db, user, parse_number(class_id, 1, 999999999, "Выберите класс."), subject)
    topic = clean(form, "topic", 150)
    notes = clean(form, "notes", 1700, False)
    level = clean(form, "level", 15)
    if level not in LEVELS:
        raise HTTPException(422, "Выберите уровень.")
    minutes = parse_number(form.get("minutes"), 1, 45, "Укажите время от 1 до 45 минут.")
    attempts = parse_number(form.get("attempts"), 1, 3, "Укажите от 1 до 3 попыток.")
    kind = form.get("mode")
    if kind not in {"generate", "manual"}:
        raise HTTPException(422, "Выберите способ подготовки.")
    enforce_limit(db, f"draft:{user.id}", 6)
    recent = {"topic": topic, "notes": notes, "level": level, "target": target,
              "minutes": minutes, "attempts": attempts}
    material = form.get("material")
    material_text = ""
    if isinstance(material, UploadFile) and material.filename:
        try:
            material.file.seek(0)
            material_text = extract_file(material.filename, material.file.read(MAX_UPLOAD + 1))
        except ValueError as exc:
            return workshop_list(request, user, db, str(exc), recent, 422)
    # Retrieval runs entirely on the local copy of the public documents.
    sources = retrieve(db, subject, cls.grade, level, topic + " " + notes + " " + material_text[:1800])
    db.rollback()
    method = "manual" if kind == "manual" else AI_MODE
    fraction_demo = method == "mock" and subject == "Математика" and bool(
        re.search(r"дроб|знаменател", topic, re.I)
    )
    if method == "live":
        if form.get("public_context") != "yes":
            return workshop_list(request, user, db,
                                 "Подтвердите, что контекст для OrcaRouter содержит только публичные учебные материалы.",
                                 recent, 422)
        if re.search(r"(?i)\b[\w.+-]+@[\w.-]+\.[a-zа-я]{2,}\b|(?<!\d)(?:\+7|8)[ -]?\(?\d{3}\)?[ -]?\d{3}[ -]?\d{2}[ -]?\d{2}(?!\d)",
                     " ".join((topic, notes, material_text))):
            return workshop_list(request, user, db, "Удалите контактные данные из контекста и файла.", recent, 422)
        enforce_limit(db, f"llm:{user.id}", 5)
        try:
            draft = ai.generate_draft({
                "subject": subject, "grade": cls.grade, "level": LEVELS[level], "test_minutes": minutes,
                "topic": topic, "teacher_notes": notes, "material": material_text[:4500],
                "sources": [{"id": s["ref"], "text": s["text"]} for s in sources],
            })
        except ai.AIUnavailable as exc:
            return workshop_list(request, user, db, str(exc), recent, 503)
    else:
        draft = demo_draft(topic, fraction_demo)
    settings = LessonContent(
        **draft.model_dump(), minutes=minutes, attempts=attempts, level=level,
        shuffle=form.get("shuffle") == "yes", check_in=form.get("check_in") == "yes",
        generated_by=method, requires_revision=method != "live" and not fraction_demo,
    )
    lesson = Lesson(school_id=user.school_id, owner_id=user.id, class_id=cls.id, subject=subject)
    db.add(lesson)
    db.flush()
    db.add(LessonVersion(lesson_id=lesson.id, number=1, content=settings.model_dump(), sources=sources))
    db.commit()
    return redirect(f"/workshop/{lesson.id}/1")


def version_view(request, user, db, lesson, cls, version, settings, **context):
    numbers = db.scalars(select(LessonVersion.number).where(LessonVersion.lesson_id == lesson.id)
                         .order_by(LessonVersion.number.desc())).all()
    links = db.execute(select(Delivery, User.full_name)
                       .join(User, User.id == Delivery.student_id)
                       .where(Delivery.lesson_id == lesson.id, Delivery.version == version.number,
                              User.school_id == user.school_id)
                       .order_by(User.full_name)).all()
    return render(request, "edit", user=user, lesson=lesson, cls=cls, version=version,
                  settings=settings, versions=numbers, links=links, difficulty=SCORES, **context)


@router.get("/workshop/{lesson_id}/{number}")
def editor(lesson_id: int, number: int, request: Request,
           user=Depends(require_teacher), db=Depends(get_db)):
    return version_view(request, user, db, *load_version(db, user, lesson_id, number))


@router.post("/workshop/{lesson_id}/{number}", dependencies=[Depends(check_csrf)])
def revise(lesson_id: int, number: int, request: Request, form=Depends(form_data),
           user=Depends(require_teacher), db=Depends(get_db)):
    lesson, cls, version, original = load_version(db, user, lesson_id, number)
    item_ids = form.getlist("item_id")
    if not 3 <= len(item_ids) <= 9 or len(set(item_ids)) != len(item_ids):
        raise HTTPException(422, "Нужны от 3 до 9 разных вопросов.")
    if any(not isinstance(i, str) or not re.fullmatch(r"[a-z0-9]{1,16}", i) for i in item_ids):
        raise HTTPException(422, "Проверьте вопросы и повторите сохранение.")
    data = {
        "title": clean(form, "title", 180), "plan": clean(form, "plan", 5000),
        "cards": clean(form, "cards", 4100).splitlines(),
        "minutes": parse_number(form.get("minutes"), 1, 45, "Укажите допустимое время."),
        "attempts": parse_number(form.get("attempts"), 1, 3, "Укажите допустимое число попыток."),
        "level": form.get("level"), "shuffle": form.get("shuffle") == "yes",
        "check_in": form.get("check_in") == "yes", "generated_by": original.generated_by,
        "questions": [{
            "text": clean(form, f"text_{i}", 500),
            "options": [clean(form, f"option_{i}_{j}", 180) for j in range(3)],
            "correct": parse_number(form.get(f"correct_{i}"), 0, 2, "Отметьте верные ответы."),
            "skill": form.get(f"skill_{i}"), "difficulty": form.get(f"difficulty_{i}"),
            "misconception": clean(form, f"error_{i}", 500),
        } for i in item_ids],
    }
    data["cards"] = [c.strip() for c in data["cards"] if c.strip()]
    try:
        settings = LessonContent.model_validate(data)
    except ValidationError:
        return version_view(request, user, db, lesson, cls, version, original, status=422,
                            error="Проверьте варианты ответов, количество карточек и охват трёх учебных показателей.")
    settings.requires_revision = any(q.options == ["Вариант А", "Вариант Б", "Вариант В"]
                                     for q in settings.questions)
    latest = db.scalar(select(func.max(LessonVersion.number)).where(LessonVersion.lesson_id == lesson.id))
    db.add(LessonVersion(lesson_id=lesson.id, number=latest + 1, content=settings.model_dump(),
                         sources=version.sources))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Версию обновили в другой вкладке. Откройте комплект заново.") from exc
    return redirect(f"/workshop/{lesson.id}/{latest + 1}")


@router.post("/workshop/{lesson_id}/{number}/publish", dependencies=[Depends(check_csrf)])
def publish(lesson_id: int, number: int, request: Request, form=Depends(form_data),
            user=Depends(require_teacher), db=Depends(get_db)):
    lesson, cls, version, settings = load_version(db, user, lesson_id, number)
    if settings.requires_revision:
        raise HTTPException(422, "Замените примеры в черновике и сохраните новую версию.")
    if form.get("reviewed") != "yes":
        raise HTTPException(422, "Подтвердите, что проверили задания и ответы.")
    if db.scalar(select(Delivery.token).where(Delivery.lesson_id == lesson.id, Delivery.version == number).limit(1)):
        return redirect(f"/workshop/{lesson_id}/{number}#delivery")
    students = db.scalars(select(User.id).join(Enrollment, Enrollment.student_id == User.id)
                          .where(Enrollment.class_id == cls.id, User.school_id == user.school_id,
                                 User.role == "student", User.active.is_(True))).all()
    if not students:
        raise HTTPException(422, "В классе есть возможность выдачи только после добавления учеников.")
    expires = utcnow() + timedelta(days=7)
    for student in students:
        db.add(Delivery(token=secrets.token_urlsafe(24), lesson_id=lesson.id,
                        version=version.number, student_id=student, expires_at=expires))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if not db.scalar(select(Delivery.token).where(Delivery.lesson_id == lesson.id, Delivery.version == number).limit(1)):
            raise HTTPException(409, "Список получателей изменился. Обновите страницу.") from exc
    return redirect(f"/workshop/{lesson_id}/{number}#delivery")


def export_file(title, lines, extension):
    if extension == "pdf":
        body = pdf_bytes(title, lines)
        media = "application/pdf"
    elif extension == "docx":
        body = docx_bytes(title, lines)
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        raise HTTPException(404)
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="pedprofile.{extension}"'})


@router.get("/workshop/{lesson_id}/{number}/export/{extension}")
def export_lesson(lesson_id: int, number: int, extension: str, user=Depends(require_staff), db=Depends(get_db)):
    lesson, cls, _, settings = load_version(db, user, lesson_id, number)
    return export_file(settings.title, lesson_lines(settings, lesson.subject, cls.grade), extension)


@router.get("/workshop/{lesson_id}/{number}/preview")
def preview_lesson(lesson_id: int, number: int, request: Request,
                   user=Depends(require_teacher), db=Depends(get_db)):
    lesson, cls, version, settings = load_version(db, user, lesson_id, number)
    return render(request, "preview", user=user, lesson=lesson, cls=cls, version=version, settings=settings)


def delivery_for_user(db, user, token):
    if user.role != "student" or not re.fullmatch(r"[A-Za-z0-9_-]{32}", token):
        raise HTTPException(404, "Задание не найдено.")
    delivery = db.scalar(select(Delivery).join(Lesson, Lesson.id == Delivery.lesson_id).join(
        Enrollment, Enrollment.class_id == Lesson.class_id).where(
        Delivery.token == token, Delivery.student_id == user.id,
        Lesson.school_id == user.school_id, Enrollment.student_id == user.id,
    ))
    if delivery is None:
        raise HTTPException(404, "Задание не найдено.")
    version = db.get(LessonVersion, (delivery.lesson_id, delivery.version))
    return delivery, LessonContent.model_validate(version.content)


def student_entries(db, user):
    rows = db.execute(select(Delivery, LessonVersion.content).join(
        LessonVersion, (LessonVersion.lesson_id == Delivery.lesson_id) & (LessonVersion.number == Delivery.version)
    ).join(Lesson, Lesson.id == Delivery.lesson_id).join(Enrollment, Enrollment.class_id == Lesson.class_id)
        .where(Delivery.student_id == user.id, Lesson.school_id == user.school_id, Enrollment.student_id == user.id)
        .order_by(Delivery.expires_at.desc()).limit(100)).all()
    return [(delivery, LessonContent.model_validate(body)) for delivery, body in rows]


def deadline(delivery, attempt, settings):
    return min(delivery.expires_at, attempt.started_at + timedelta(minutes=settings.minutes))


def ordered_items(token, number, settings):
    items = list(enumerate(settings.questions))
    if settings.shuffle:
        Random(f"{token}:{number}").shuffle(items)
    return items


def previous_attempt(db, token):
    return db.scalar(select(Attempt).where(Attempt.token == token).order_by(Attempt.number.desc()).limit(1))


@router.get("/play/{token}")
def player(token: str, request: Request, user=Depends(require_user), db=Depends(get_db)):
    delivery, settings = delivery_for_user(db, user, token)
    attempt = previous_attempt(db, token)
    current_time = utcnow()
    active = attempt and attempt.submitted_at is None and deadline(delivery, attempt, settings) > current_time
    can_start = delivery.expires_at > current_time and (attempt is None or attempt.number < settings.attempts)
    items = ordered_items(token, attempt.number, settings) if active else []
    remaining = max(0, int((deadline(delivery, attempt, settings) - current_time).total_seconds()) + 1) if active else 0
    score = None
    if attempt and attempt.graded:
        score = sum(a == q.correct for a, q in zip(attempt.answers, settings.questions))
    has_graded_attempt = db.scalar(select(Attempt.number).where(Attempt.token == token, Attempt.graded.is_(True)).limit(1))
    return render(request, "player", user=user, delivery=delivery, settings=settings,
                  attempt=attempt, active=active, can_start=can_start, items=items, remaining=remaining,
                  score=score, ask_check_in=settings.check_in and not has_graded_attempt)


@router.post("/play/{token}/start", dependencies=[Depends(check_csrf)])
def start_attempt(token: str, user=Depends(require_user), db=Depends(get_db)):
    delivery, settings = delivery_for_user(db, user, token)
    latest = previous_attempt(db, token)
    now = utcnow()
    if latest and latest.submitted_at is None and deadline(delivery, latest, settings) > now:
        return redirect(f"/play/{token}")
    number = 1 if latest is None else latest.number + 1
    if delivery.expires_at <= now or number > settings.attempts:
        raise HTTPException(409, "Срок ссылки или лимит попыток истёк.")
    db.add(Attempt(token=token, number=number, started_at=now))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
    return redirect(f"/play/{token}")


@router.post("/play/{token}/submit", dependencies=[Depends(check_csrf)])
def submit_attempt(token: str, request: Request, form=Depends(form_data),
                   user=Depends(require_user), db=Depends(get_db)):
    delivery, settings = delivery_for_user(db, user, token)
    latest = previous_attempt(db, token)
    number = parse_number(form.get("number"), 1, 3, "Попытка не найдена.")
    if not latest or latest.number != number or latest.submitted_at is not None:
        return redirect(f"/play/{token}")
    now = utcnow()
    if deadline(delivery, latest, settings) <= now:
        raise HTTPException(409, "Время на выполнение этой попытки истекло.")
    answers = [parse_number(form[f"q_{i}"], 0, 2, "Проверьте ответы.") if f"q_{i}" in form else -1
               for i in range(len(settings.questions))]
    # A respondent contributes at most one optional pair of ratings per assignment.
    previous_grade = db.scalar(select(Attempt.number).where(Attempt.token == token, Attempt.graded.is_(True)).limit(1))
    self_ratings = {field: parse_number(form[field], 1, 5, "Проверьте ответы самооценки.")
                    if settings.check_in and not previous_grade and form.get(field) else None for field in CHECK_INS}
    db.execute(update(Attempt).where(Attempt.token == token, Attempt.number == number,
                                     Attempt.submitted_at.is_(None))
               .values(answers=answers, submitted_at=now, graded=True, **self_ratings))
    db.commit()
    return redirect(f"/play/{token}")


def analysis_view(request, user, db, lesson, cls, version, settings, **extra):
    stats = class_statistics(db, lesson.id, version.number, settings)
    return render(request, "analytics", user=user, lesson=lesson, cls=cls, version=version, settings=settings,
                  stats=stats, threshold=MIN_CHECK_IN, **extra)


@router.get("/workshop/{lesson_id}/{number}/analytics")
def analytics(lesson_id: int, number: int, request: Request, user=Depends(require_staff), db=Depends(get_db)):
    return analysis_view(request, user, db, *load_version(db, user, lesson_id, number))


@router.post("/workshop/{lesson_id}/{number}/advice", dependencies=[Depends(check_csrf)])
def class_advice(lesson_id: int, number: int, request: Request,
                 user=Depends(require_teacher), db=Depends(get_db)):
    lesson, cls, version, settings = load_version(db, user, lesson_id, number)
    stats = class_statistics(db, lesson_id, number, settings)
    if stats["completed"] < 5:
        raise HTTPException(422, "Для рекомендации нужно не менее пяти завершённых работ.")
    bands = {metric["label"]: rank_band(metric["value"]) for metric in stats["academic"].values()}
    if AI_MODE == "live":
        enforce_limit(db, f"llm:{user.id}", 5)
        try:
            advice = ai.advise(lesson.subject, cls.grade, bands)
        except ai.AIUnavailable as exc:
            return analysis_view(request, user, db, lesson, cls, version, settings, error=str(exc), status=503)
    else:
        lowest = min(stats["academic"].values(), key=lambda metric: metric["value"])
        advice = (f"Следующий урок начните с заданий по показателю «{lowest['label'].lower()}». "
                  "Разберите типичную ошибку из таблицы и завершите урок аналогичным заданием с изменённым условием.")
    return analysis_view(request, user, db, lesson, cls, version, settings, advice=advice)


@router.get("/workshop/{lesson_id}/{number}/report/{extension}")
def class_report(lesson_id: int, number: int, extension: str, user=Depends(require_staff), db=Depends(get_db)):
    lesson, cls, version, settings = load_version(db, user, lesson_id, number)
    stats = class_statistics(db, lesson_id, number, settings)
    lines = [f"{cls.name}. {lesson.subject}. Версия {version.number}.",
             f"Завершили {stats['completed']} из {stats['assigned']} получателей."]
    for item in stats["academic"].values():
        result = f"{item['value']:g} % ({item['numerator']} из {item['denominator']})" if item["value"] is not None else "нет данных"
        lines.append(f"{item['label']} – {result}.")
    for item in stats["check"].values():
        result = f"{item['value']:g} из 5 (ответили {item['count']})" if item["value"] is not None else "сводка пока недоступна"
        lines.append(f"{item['label']} – {result}.")
    lines.append("Предметные показатели рассчитаны по последней завершённой попытке каждого ученика.")
    if settings.check_in:
        lines.append("Самооценка добровольная. Сводка доступна после завершения сбора при наличии пяти ответов.")
    return export_file(settings.title, lines, extension)
