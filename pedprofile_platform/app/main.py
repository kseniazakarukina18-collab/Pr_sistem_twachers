from datetime import date
from fastapi import FastAPI, Request, Depends, Form, HTTPException
from fastapi.responses import RedirectResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import select, func
from .database import Base, engine, get_db, SessionLocal
from .models import User, ClassGroup, Assessment, PlanItem, Resource, CommunityPost
from .security import hash_password, verify_password
from .config import APP_NAME, SECRET_KEY
from .ai import generate_methodical_answer

app = FastAPI(title=APP_NAME)
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, same_site="lax", https_only=False)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if not db.scalar(select(User).where(User.email == "teacher@demo.local")):
            db.add_all([
                User(email="teacher@demo.local", full_name="Анна Смирнова", password_hash=hash_password("Teacher123!"), role="teacher"),
                User(email="deputy@demo.local", full_name="Елена Волкова", password_hash=hash_password("Deputy123!"), role="deputy"),
                User(email="student@demo.local", full_name="Алексей Петров", password_hash=hash_password("Student123!"), role="student"),
            ])
            db.flush()
            cls = ClassGroup(school_id=1, name="7 «А»", grade=7, student_count=26)
            db.add(cls); db.flush()
            for subj, title, score, rate in [("Математика", "Дроби и действия с ними", 74, 92), ("Русский язык", "Причастный оборот", 81, 96), ("История", "Россия в XVI веке", 68, 88), ("Биология", "Строение клетки", 77, 90)]:
                db.add(Assessment(school_id=1, class_id=cls.id, subject=subj, title=title, average_score=score, completion_rate=rate))
            teacher = db.scalar(select(User).where(User.email == "teacher@demo.local"))
            db.add_all([
                PlanItem(school_id=1, owner_id=teacher.id, title="Подготовить разноуровневые задания по дробям", kind="Подготовка", due_date=date.today(), notes="Базовый, тренировочный и повышенный уровни"),
                PlanItem(school_id=1, owner_id=teacher.id, title="Повторная диагностика 7 «А»", kind="Диагностика", due_date=date.today(), notes="Сравнить динамику по учебным целям"),
                Resource(school_id=1, author_id=teacher.id, title="Шаблон выходного билета", subject="Межпредметное", grade=5, body="1. Что сегодня понял?\n2. Что осталось непонятным?\n3. Приведи пример применения."),
                CommunityPost(school_id=1, author_id=teacher.id, title="Как вы объясняете сложные темы через короткие задания?", body="Поделитесь приёмами, которые помогают проверить понимание каждого ученика за 3–5 минут.", topic="Обмен практиками")
            ])
            db.commit()
    finally: db.close()

def current_user(request: Request, db: Session = Depends(get_db)):
    uid = request.session.get("user_id")
    if not uid: return None
    user = db.get(User, uid)
    return user if user and user.active else None

def require_user(request: Request, db: Session = Depends(get_db)):
    user = current_user(request, db)
    if not user: raise HTTPException(status_code=401, detail="Требуется вход")
    return user

def render(request, user, db, page="dashboard", **extra):
    school_id = user.school_id
    classes = db.scalars(select(ClassGroup).where(ClassGroup.school_id == school_id).order_by(ClassGroup.grade)).all()
    assessments = db.scalars(select(Assessment).where(Assessment.school_id == school_id).order_by(Assessment.created_at.desc())).all()
    plans = db.scalars(select(PlanItem).where(PlanItem.school_id == school_id).order_by(PlanItem.due_date)).all()
    resources = db.scalars(select(Resource).where(Resource.school_id == school_id).order_by(Resource.created_at.desc())).all()
    posts = db.scalars(select(CommunityPost).where(CommunityPost.school_id == school_id).order_by(CommunityPost.created_at.desc())).all()
    stats = {"classes": len(classes), "students": sum(c.student_count for c in classes), "assessments": len(assessments), "average": round(sum(a.average_score for a in assessments)/len(assessments)) if assessments else 0}
    return templates.TemplateResponse("app.html", {"request":request,"user":user,"page":page,"classes":classes,"assessments":assessments,"plans":plans,"resources":resources,"posts":posts,"stats":stats,"app_name":APP_NAME, **extra})

@app.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    user = current_user(request, db)
    if user: return RedirectResponse("/app", status_code=303)
    return templates.TemplateResponse("landing.html", {"request":request,"app_name":APP_NAME})

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request): return templates.TemplateResponse("login.html", {"request":request,"error":None,"app_name":APP_NAME})

@app.post("/login")
def login(request: Request, email: str=Form(...), password: str=Form(...), db: Session=Depends(get_db)):
    user = db.scalar(select(User).where(User.email == email.lower().strip()))
    if not user or not user.active or not verify_password(password, user.password_hash):
        return templates.TemplateResponse("login.html", {"request":request,"error":"Не удалось войти. Проверьте данные.","app_name":APP_NAME}, status_code=400)
    request.session.clear(); request.session["user_id"] = user.id
    return RedirectResponse("/app", status_code=303)

@app.post("/logout")
def logout(request: Request): request.session.clear(); return RedirectResponse("/", status_code=303)

@app.get("/app", response_class=HTMLResponse)
def dashboard(request: Request, user: User=Depends(require_user), db: Session=Depends(get_db)):
    return render(request,user,db)

@app.get("/app/{page}", response_class=HTMLResponse)
def section(page: str, request: Request, user: User=Depends(require_user), db: Session=Depends(get_db)):
    if page not in {"analytics","planning","documents","library","community","ai"}: raise HTTPException(404)
    if page == "analytics" and user.role == "student": raise HTTPException(403)
    return render(request,user,db,page)

@app.post("/planning")
def add_plan(request: Request, title: str=Form(...), kind: str=Form("Урок"), due_date: str=Form(""), notes: str=Form(""), user: User=Depends(require_user), db: Session=Depends(get_db)):
    item = PlanItem(school_id=user.school_id, owner_id=user.id, title=title[:200], kind=kind[:40], due_date=date.fromisoformat(due_date) if due_date else None, notes=notes[:4000])
    db.add(item); db.commit(); return RedirectResponse("/app/planning", status_code=303)

@app.post("/resources")
def add_resource(request: Request, title: str=Form(...), subject: str=Form("Общее"), grade: int=Form(0), body: str=Form(...), user: User=Depends(require_user), db: Session=Depends(get_db)):
    if user.role == "student": raise HTTPException(403)
    db.add(Resource(school_id=user.school_id,author_id=user.id,title=title[:200],subject=subject[:100],grade=grade or None,body=body[:12000])); db.commit()
    return RedirectResponse("/app/library", status_code=303)

@app.post("/community")
def add_post(request: Request, title: str=Form(...), topic: str=Form("Обсуждение"), body: str=Form(...), user: User=Depends(require_user), db: Session=Depends(get_db)):
    if user.role == "student": raise HTTPException(403)
    db.add(CommunityPost(school_id=user.school_id,author_id=user.id,title=title[:200],topic=topic[:80],body=body[:5000])); db.commit()
    return RedirectResponse("/app/community", status_code=303)

@app.post("/ai", response_class=HTMLResponse)
async def ai_assist(request: Request, prompt: str=Form(...), user: User=Depends(require_user), db: Session=Depends(get_db)):
    if user.role == "student": raise HTTPException(403)
    answer = await generate_methodical_answer(prompt[:4000])
    return render(request,user,db,"ai",ai_answer=answer,ai_prompt=prompt)

@app.get("/app/documents/summary", response_class=HTMLResponse)
def print_summary(request: Request, user: User=Depends(require_user), db: Session=Depends(get_db)):
    assessments = db.scalars(select(Assessment).where(Assessment.school_id==user.school_id)).all()
    classes = db.scalars(select(ClassGroup).where(ClassGroup.school_id==user.school_id)).all()
    return templates.TemplateResponse("print_report.html",{"request":request,"user":user,"assessments":assessments,"classes":classes,"today":date.today()})

@app.get("/health")
def health(): return {"status":"ok","service":APP_NAME}
