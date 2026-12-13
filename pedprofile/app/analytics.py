from collections import defaultdict

from sqlalchemy import select

from .content import CHECK_INS, SKILLS
from .models import Attempt, Delivery, utcnow

MIN_CHECK_IN = 5


def rank_band(value):
    if value is None:
        return "нет данных"
    if value < 60:
        return "меньше 60%"
    if value < 80:
        return "60–79%"
    return "80–100%"


def class_statistics(db, lesson_id, version, settings):
    attempts = db.execute(
        select(Attempt, Delivery.student_id).join(Delivery)
        .where(Delivery.lesson_id == lesson_id, Delivery.version == version, Attempt.graded.is_(True))
        .order_by(Attempt.number)
    ).all()
    deliveries = db.scalars(select(Delivery).where(
        Delivery.lesson_id == lesson_id, Delivery.version == version,
    )).all()
    first, latest = {}, {}
    for attempt, student_id in attempts:
        first.setdefault(student_id, attempt)
        latest[student_id] = attempt

    results = defaultdict(list)
    items = []
    for index, question in enumerate(settings.questions):
        correct_count = sum(a.answers[index] == question.correct for a in latest.values())
        total = len(latest)
        results[question.skill].append((correct_count, total))
        if total:
            items.append((index + 1, question.text, correct_count, total, question.misconception))

    metrics = {}
    for skill, label in SKILLS.items():
        numerator = sum(x for x, _ in results[skill])
        denominator = sum(y for _, y in results[skill])
        metrics[skill] = {"label": label, "denominator": denominator, "numerator": numerator,
                          "value": round(numerator * 100 / denominator, 1) if denominator else None}

    end_of_collection = all(
        d.student_id in first or d.expires_at <= utcnow() for d in deliveries
    )
    check = {}
    if settings.check_in:
        for field, label in CHECK_INS.items():
            ratings = [getattr(a, field) for a in first.values() if getattr(a, field) is not None]
            ready = end_of_collection and len(ratings) >= MIN_CHECK_IN
            check[field] = {"label": label, "count": len(ratings) if ready else None,
                            "value": round(sum(ratings) / len(ratings), 1) if ready else None}

    return {"academic": metrics, "check": check, "items": items, "assigned": len(deliveries),
            "completed": len(latest), "graded_attempts": len(attempts)}
