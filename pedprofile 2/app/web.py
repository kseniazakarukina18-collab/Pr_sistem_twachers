import hmac
import secrets
from datetime import timedelta
from time import time

from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from .config import AI_MODE, APP_NAME, DEMO, ROOT
from .content import CHECK_INS, SKILLS, SOURCE_LABELS
from .corpus import LEVELS, SUBJECTS
from .database import get_db
from .models import BrowserSession, ClassGroup, RequestLimit, TeachingAssignment, User, utcnow
from .security import token_digest

SESSION_HOURS = 8
ROLE_LABELS = {"teacher": "Учитель", "deputy": "Администратор школы", "student": "Ученик"}
DEMO_USERS = {
    "teacher": ("teacher@mvp-demo.invalid", "Учитель"),
    "deputy": ("deputy@mvp-demo.invalid", "Завуч"),
    **{f"student{i}": (f"student{i}@mvp-demo.invalid", f"Ученик {i}") for i in range(1, 6)},
}
LEGACY_DEMO_USERS = {"teacher@demo.local", "deputy@demo.local", "student@demo.local"}
templates = Jinja2Templates(directory=ROOT / "app/templates")
templates.env.globals.update(
    app_name=APP_NAME, role_labels=ROLE_LABELS, demo=DEMO, demo_users=DEMO_USERS,
    levels=LEVELS, skills=SKILLS, check_ins=CHECK_INS, source_labels=SOURCE_LABELS,
    ai_mode=AI_MODE, subjects=SUBJECTS,
)


def redirect(path):
    return RedirectResponse(path, status_code=303)


def render(request, name, status=200, **values):
    return templates.TemplateResponse(request, name + ".html", values, status_code=status)


def csrf_token(request):
    return request.session.setdefault("csrf", secrets.token_urlsafe(24))


templates.env.globals["csrf_token"] = csrf_token


async def check_csrf(request: Request):
    provided = (await request.form(max_fields=180, max_files=1)).get("csrf")
    expected = request.session.get("csrf")
    if not expected or not isinstance(provided, str) or not hmac.compare_digest(
        expected.encode(), provided.encode()
    ):
        raise HTTPException(403, "Форма устарела. Обновите страницу.")


def current_user(request: Request, db: Session = Depends(get_db)):
    auth = request.session.get("auth")
    if not auth:
        return None
    user = db.scalar(select(User).join(BrowserSession).where(
        BrowserSession.digest == token_digest(auth), BrowserSession.expires_at > utcnow(),
        User.active.is_(True),
    ))
    if user is None or user.role not in ROLE_LABELS or user.email in LEGACY_DEMO_USERS:
        return None
    if not DEMO and user.email.endswith("@mvp-demo.invalid"):
        return None
    return user


def require_user(request: Request, user: User | None = Depends(current_user)):
    if user is None:
        # Keep the destination server-generated and only for the personal player.
        destination = request.url.path
        safe_path = destination if destination.startswith("/play/") and len(destination) < 70 else "/app"
        request.session["next"] = safe_path
        raise HTTPException(303, headers={"Location": "/login"})
    return user


def require_staff(user: User = Depends(require_user)):
    if user.role not in {"teacher", "deputy"}:
        raise HTTPException(403, "Раздел доступен сотрудникам школы.")
    return user


def require_teacher(user: User = Depends(require_user)):
    if user.role != "teacher":
        raise HTTPException(403, "Действие доступно учителю.")
    return user


def end_session(request, db):
    old = request.session.get("auth")
    if old:
        db.execute(delete(BrowserSession).where(BrowserSession.digest == token_digest(old)))
    request.session.clear()


def start_session(request, user, db):
    destination = request.session.get("next", "/app")
    end_session(request, db)
    db.execute(delete(BrowserSession).where(BrowserSession.expires_at <= utcnow()))
    token = secrets.token_urlsafe(32)
    db.add(BrowserSession(digest=token_digest(token), user_id=user.id,
                          expires_at=utcnow() + timedelta(hours=SESSION_HOURS)))
    db.commit()
    request.session["auth"] = token
    return redirect(destination)


def enforce_limit(db: Session, bucket: str, limit: int, seconds=60):
    epoch = int(time())
    window = epoch - epoch % seconds
    insert = sqlite_insert if db.bind.dialect.name == "sqlite" else pg_insert
    table = RequestLimit.__table__
    statement = insert(table).values(bucket=bucket, window=window, hits=1)
    statement = statement.on_conflict_do_update(
        index_elements=[table.c.bucket, table.c.window],
        set_={"hits": table.c.hits + 1}, where=table.c.hits < limit,
    ).returning(table.c.hits)
    hits = db.scalar(statement)
    db.execute(delete(RequestLimit).where(RequestLimit.window < epoch - 7200))
    db.commit()
    if hits is None:
        retry = window + seconds - epoch
        raise HTTPException(429, f"Достигнут лимит запросов. Повторите через {retry} с.",
                            headers={"Retry-After": str(retry)})


def teacher_classes(db, user):
    return db.execute(
        select(ClassGroup, TeachingAssignment.subject).join(TeachingAssignment)
        .where(TeachingAssignment.teacher_id == user.id, ClassGroup.school_id == user.school_id)
        .order_by(ClassGroup.grade, ClassGroup.name, TeachingAssignment.subject)
    ).all()


def context_class(db, user, class_id, subject):
    cls = db.scalar(select(ClassGroup).join(TeachingAssignment).where(
        ClassGroup.id == class_id, ClassGroup.school_id == user.school_id,
        TeachingAssignment.teacher_id == user.id, TeachingAssignment.subject == subject,
    ))
    if cls is None:
        raise HTTPException(404, "Предмет и класс отсутствуют в назначениях учителя.")
    return cls
