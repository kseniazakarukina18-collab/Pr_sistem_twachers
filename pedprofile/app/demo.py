import secrets

from sqlalchemy import select

from .corpus import SUBJECTS
from .models import ClassGroup, CommunityPost, Enrollment, PlanItem, Resource, TeachingAssignment, User
from .security import hash_password
from .web import DEMO_USERS

DEMO_SCHOOL = 1000001

def seed_demo(db):
    teacher_email = DEMO_USERS["teacher"][0]
    if db.scalar(select(User.id).where(User.email == teacher_email)):
        return
    cls = ClassGroup(school_id=DEMO_SCHOOL, name="7 «А»", grade=7, student_count=5)
    db.add(cls)
    db.flush()
    # Demo accounts have unusable random passwords. Sign-in is explicit and available only in demo mode.
    teachers = []
    for identity, (email, label) in DEMO_USERS.items():
        role = "student" if identity.startswith("student") else identity
        name = {"teacher": "Анна Смирнова", "deputy": "Елена Волкова"}.get(identity, label)
        user = User(email=email, role=role, school_id=DEMO_SCHOOL, full_name=name,
                    password_hash=hash_password(secrets.token_urlsafe(30)))
        db.add(user)
        db.flush()
        if role == "student":
            db.add(Enrollment(student_id=user.id, class_id=cls.id))
        elif role == "teacher":
            teachers.append(user.id)
    (teacher_id,) = teachers
    db.add_all(TeachingAssignment(teacher_id=teacher_id, class_id=cls.id, subject=s) for s in SUBJECTS)
    db.add(PlanItem(school_id=DEMO_SCHOOL, owner_id=teacher_id, title="Повторить действия с дробями",
                    kind="Подготовка", notes="Сравнить способы приведения к общему знаменателю."))
    db.add(Resource(school_id=DEMO_SCHOOL, author_id=teacher_id, title="Выходной билет",
                    subject="Межпредметное", grade=7, body="Запишите правило, приведите пример и укажите, что осталось непонятным."))
    db.add(CommunityPost(school_id=DEMO_SCHOOL, author_id=teacher_id, title="Как проверять понимание темы на уроке?",
                         body="Обсудим задания для короткой проверки понимания.", topic="Обмен практиками"))
    db.commit()
