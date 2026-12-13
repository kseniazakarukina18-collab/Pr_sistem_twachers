"""Local account and class administration."""
import argparse
import getpass

from sqlalchemy import select

from .config import APP_ENV
from .corpus import SUBJECTS, index_corpus
from .database import Base, SessionLocal, engine
from .models import ClassGroup, Enrollment, TeachingAssignment, User
from .security import hash_password


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("init")
    new_user = sub.add_parser("user")
    new_user.add_argument("school", type=int)
    new_user.add_argument("role", choices=["teacher", "student", "deputy"])
    new_user.add_argument("email")
    new_user.add_argument("name")
    new_class = sub.add_parser("class")
    new_class.add_argument("school", type=int)
    new_class.add_argument("grade", type=int, choices=range(5, 10))
    new_class.add_argument("name")
    assign = sub.add_parser("teach")
    assign.add_argument("email")
    assign.add_argument("class_id", type=int)
    assign.add_argument("subject", choices=SUBJECTS)
    enroll = sub.add_parser("enroll")
    enroll.add_argument("email")
    enroll.add_argument("class_id", type=int)
    args = parser.parse_args()
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        if args.action == "init":
            index_corpus(db)
            print("База подготовлена. Режим:", APP_ENV)
            return
        if args.action == "user":
            email = args.email.strip().lower()
            name = args.name.strip()
            if "@" not in email or len(email) > 255 or email.endswith(("@demo.local", "@mvp-demo.invalid")):
                parser.error("Укажите другой адрес электронной почты")
            if not name or len(name) > 160 or args.school < 1:
                parser.error("Проверьте имя и номер школы")
            if db.scalar(select(User.id).where(User.email == email)):
                parser.error("Такой адрес уже используется")
            password = getpass.getpass("Пароль (12–256 символов): ")
            confirmation = getpass.getpass("Повторите пароль: ")
            if password != confirmation or not 12 <= len(password) <= 256:
                parser.error("Проверьте пароль и его подтверждение")
            db.add(User(school_id=args.school, role=args.role, email=email, full_name=name,
                        password_hash=hash_password(password)))
        elif args.action == "class":
            if not args.name.strip() or len(args.name) > 30 or args.school < 1:
                parser.error("Проверьте название класса и номер школы")
            cls = ClassGroup(school_id=args.school, name=args.name.strip(), grade=args.grade)
            db.add(cls)
            db.commit()
            print("ID класса:", cls.id)
            return
        else:
            user = db.scalar(select(User).where(User.email == args.email.strip().lower()))
            cls = db.get(ClassGroup, args.class_id)
            expected = "teacher" if args.action == "teach" else "student"
            if user is None or cls is None or user.school_id != cls.school_id or user.role != expected:
                parser.error("Проверьте школу, роль пользователя и идентификатор класса")
            if args.action == "teach":
                if db.get(TeachingAssignment, (user.id, cls.id, args.subject)) is None:
                    db.add(TeachingAssignment(teacher_id=user.id, class_id=cls.id, subject=args.subject))
            elif db.get(Enrollment, (user.id, cls.id)) is None:
                db.add(Enrollment(student_id=user.id, class_id=cls.id))
        db.commit()
        print("Сохранено.")


if __name__ == "__main__":
    main()
