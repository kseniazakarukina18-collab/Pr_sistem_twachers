from contextlib import asynccontextmanager
from datetime import date

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import APP_NAME, DEMO, PRODUCTION, ROOT, SECRET_KEY, TRUSTED_HOSTS
from .corpus import index_corpus
from .database import Base, SessionLocal, engine, get_db
from .demo import seed_demo
from .models import ClassGroup, CommunityPost, Delivery, Lesson, LessonVersion, PlanItem, Resource, User
from .parser import MAX_UPLOAD
from .security import hash_password, token_digest, verify_password
from .web import (
    DEMO_USERS, LEGACY_DEMO_USERS, SESSION_HOURS, check_csrf, current_user, end_session, enforce_limit,
    redirect, render, require_staff, require_user, start_session, teacher_classes,
)
from .workshop import clean, lesson_scope, parse_number, router, student_entries

DUMMY_PASSWORD = hash_password("unavailable account")
BODY_LIMIT = MAX_UPLOAD + 128 * 1024


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        index_corpus(db)
        if DEMO:
            seed_demo(db)
    yield


app = FastAPI(title=APP_NAME, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, same_site="lax",
                   https_only=PRODUCTION, max_age=SESSION_HOURS * 3600, session_cookie="pedprofile")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=TRUSTED_HOSTS)
app.mount("/static", StaticFiles(directory=ROOT / "app/static"), name="static")
app.include_router(router)


@app.middleware("http")
async def protection(request: Request, call_next):
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        if not size.isascii() or not size.isdecimal() or len(size) > 10:
            return PlainTextResponse("Требуется заголовок Content-Length.", status_code=411)
        if int(size) > BODY_LIMIT:
            return PlainTextResponse("Размер запроса превышает 4 МБ.", status_code=413)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
        "img-src 'self' data:; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if PRODUCTION:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    if not request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "private, no-store"
    return response


@app.exception_handler(StarletteHTTPException)
async def friendly_error(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 303:
        return redirect(exc.headers.get("Location", "/"))
    messages = {400: "Проверьте поля и размер файла.", 403: "Действие недоступно.", 404: "Страница не найдена.",
                422: "Проверьте поля формы.", 429: "Достигнут лимит запросов."}
    message = exc.detail if isinstance(exc.detail, str) and not exc.detail.isascii() else messages.get(exc.status_code, "Запрос не выполнен.")
    response = render(request, "error", status=exc.status_code, code=exc.status_code, message=message)
    response.headers.update(exc.headers or {})
    return response


@app.exception_handler(RequestValidationError)
async def form_error(request, _exc):
    return render(request, "error", status=422, code=422, message="Проверьте поля формы.")


@app.get("/")
def home(request: Request, user=Depends(current_user)):
    return render(request, "landing", user=user)


@app.get("/login")
def login_page(request: Request, user=Depends(current_user)):
    return render(request, "login", user=user)


@app.post("/login", dependencies=[Depends(check_csrf)])
def login(request: Request, email: str = Form(max_length=255), password: str = Form(max_length=256),
          db=Depends(get_db)):
    address = token_digest(request.client.host if request.client else "unknown")[:40]
    enforce_limit(db, f"login:{address}", 14, seconds=300)
    email = email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    verified = verify_password(password, user.password_hash if user else DUMMY_PASSWORD)
    demo_identity = DEMO and email in {entry[0] for entry in DEMO_USERS.values()}
    regular_identity = email not in LEGACY_DEMO_USERS and not email.endswith("@mvp-demo.invalid")
    if not (user and user.active and verified and (demo_identity or regular_identity) and
            user.role in {"teacher", "student", "deputy"}):
        return render(request, "login", error="Проверьте адрес и пароль.", status=401)
    return start_session(request, user, db)


@app.post("/demo", dependencies=[Depends(check_csrf)])
def demo_login(request: Request, identity: str = Form(max_length=20), db=Depends(get_db)):
    if not DEMO or identity not in DEMO_USERS:
        raise HTTPException(404)
    from .demo import DEMO_SCHOOL

    user = db.scalar(select(User).where(User.email == DEMO_USERS[identity][0],
                                      User.school_id == DEMO_SCHOOL, User.active.is_(True)))
    if user is None:
        raise HTTPException(404)
    return start_session(request, user, db)


@app.post("/logout", dependencies=[Depends(check_csrf)])
def logout(request: Request, db=Depends(get_db)):
    end_session(request, db)
    db.commit()
    return redirect("/")


def published_versions(db, user):
    assigned_lessons = set((cls.id, subject) for cls, subject in teacher_classes(db, user))         if user.role == "teacher" else None
    published = select(Delivery.lesson_id, Delivery.version).distinct().subquery()
    permitted = lesson_scope(db, user).subquery()
    rows = db.execute(select(Lesson, LessonVersion, ClassGroup).join(
        permitted, permitted.c.id == Lesson.id
    ).join(ClassGroup, ClassGroup.id == Lesson.class_id).join(
        published, published.c.lesson_id == Lesson.id
    ).join(LessonVersion, (LessonVersion.lesson_id == Lesson.id) &
           (LessonVersion.number == published.c.version))
        .where(ClassGroup.school_id == user.school_id)
        .order_by(Lesson.id.desc(), LessonVersion.number.desc()).limit(100)).all()
    return [row for row in rows if assigned_lessons is None or
            (row.Lesson.class_id, row.Lesson.subject) in assigned_lessons]


@app.get("/app")
def dashboard(request: Request, user=Depends(require_user), db=Depends(get_db)):
    if user.role == "student":
        return render(request, "dashboard", user=user, invitations=student_entries(db, user))
    published = published_versions(db, user)
    classes = {cls.id for cls, _ in teacher_classes(db, user)} if user.role == "teacher" else set(
        db.scalars(select(ClassGroup.id).where(ClassGroup.school_id == user.school_id)))
    plans = db.scalars(select(PlanItem).where(PlanItem.owner_id == user.id,
                                             PlanItem.school_id == user.school_id)
                       .order_by(PlanItem.due_date).limit(4)).all()
    return render(request, "dashboard", user=user, reports=published[:4], classes_count=len(classes),
                  report_count=len(published), plans=plans)


@app.get("/app/analytics")
@app.get("/app/documents")
@app.get("/app/documents/summary")
def reports(request: Request, user=Depends(require_staff), db=Depends(get_db)):
    return render(request, "reports", user=user, reports=published_versions(db, user))


@app.get("/app/planning")
def planning(request: Request, user=Depends(require_user), db=Depends(get_db)):
    plans = db.scalars(select(PlanItem).where(PlanItem.owner_id == user.id,
                                             PlanItem.school_id == user.school_id)
                       .order_by(PlanItem.due_date, PlanItem.id.desc()).limit(100)).all()
    return render(request, "planning", user=user, plans=plans)


@app.post("/planning", dependencies=[Depends(check_csrf)])
@app.post("/planning/{item_id}", dependencies=[Depends(check_csrf)])
async def save_plan(request: Request, item_id: int | None = None, user=Depends(require_user), db=Depends(get_db)):
    form = await request.form()
    title = clean(form, "title", 200)
    notes = clean(form, "notes", 4000, False)
    kind = clean(form, "kind", 40)
    due = clean(form, "date", 10, False)
    try:
        due_date = date.fromisoformat(due) if due else None
    except ValueError as exc:
        raise HTTPException(422, "Проверьте дату.") from exc
    if item_id is None:
        item = PlanItem(school_id=user.school_id, owner_id=user.id)
        db.add(item)
    else:
        item = db.scalar(select(PlanItem).where(
            PlanItem.id == item_id, PlanItem.school_id == user.school_id, PlanItem.owner_id == user.id))
        if item is None:
            raise HTTPException(404)
    item.title, item.notes, item.kind, item.due_date = title, notes, kind, due_date
    db.commit()
    return redirect("/app/planning")


@app.get("/app/library")
@app.get("/app/community")
def staff_materials(request: Request, user=Depends(require_staff), db=Depends(get_db)):
    library = request.url.path.endswith("/library")
    model = Resource if library else CommunityPost
    entries = db.scalars(select(model).where(model.school_id == user.school_id)
                         .order_by(model.created_at.desc()).limit(100)).all()
    return render(request, "materials", user=user, library=library, entries=entries)


@app.post("/resources", dependencies=[Depends(check_csrf)])
@app.post("/community", dependencies=[Depends(check_csrf)])
async def add_material(request: Request, user=Depends(require_staff), db=Depends(get_db)):
    form = await request.form()
    title = clean(form, "title", 200)
    body = clean(form, "body", 5000)
    label = clean(form, "label", 80)
    if request.url.path == "/resources":
        grade = parse_number(form.get("grade") or "0", 0, 11, "Проверьте номер класса.")
        model = Resource(title=title, body=body, subject=label, grade=grade or None,
                         school_id=user.school_id, author_id=user.id)
        destination = "/app/library"
    else:
        model = CommunityPost(title=title, body=body, topic=label, school_id=user.school_id, author_id=user.id)
        destination = "/app/community"
    db.add(model)
    db.commit()
    return redirect(destination)


@app.get("/health")
def health(db=Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
