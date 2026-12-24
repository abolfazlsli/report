import random
import sys
import argparse
import os
import getpass
import tempfile
from contextlib import contextmanager
from urllib.parse import urlsplit
from urllib.request import urlopen
from datetime import date, timedelta

from pathlib import Path
from openpyxl import load_workbook

from sqlalchemy import select

from .database import SessionLocal, init_schema
from .models import (
    AcademicYear,
    ClassRoom,
    ClassSubject,
    Criterion,
    CriterionScore,
    Enrollment,
    EnrollmentStatus,
    Grade,
    Role,
    Score,
    Subject,
    Unit,
    User,
)
from .security import hash_password


def get_or_create_user(db, username, full_name, role, password):
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        user = User(
            username=username,
            full_name=full_name,
            role=role,
            password_hash=hash_password(password),
        )
        db.add(user)
        db.flush()
    return user




def import_students(db, excel_file):

    print("Excel path:", excel_file)
    print("Excel exists:", excel_file.exists())

    if not excel_file.exists():
        raise FileNotFoundError(excel_file)

    workbook = load_workbook(
        excel_file,
        read_only=True,
        data_only=True,
    )

    sheet = workbook.active

    print("Sheet:", sheet.title)
    print("Max row:", sheet.max_row)
    print("Max column:", sheet.max_column)

    inserted = 0
    skipped = 0
    seen = set()

    def normalize_code(value):
        if value is None:
            return None

        if isinstance(value, float) and value.is_integer():
            value = int(value)

        return str(value).strip()

    try:
        for row_number, row in enumerate(
            sheet.iter_rows(min_row=2, values_only=True),
            start=2,
        ):
            row = list(row)

            print(f"\n--- ROW {row_number} ---")


            if len(row) < 8:
                row += [None] * (8 - len(row))

            (
                national_code,
                first_name,
                last_name,
                father_name,
                class_name,
                father_phone,
                mother_phone,
                grade,
            ) = row[:8]

            national_code = normalize_code(national_code)





            if not national_code:
                print("SKIP REASON: national_code is empty")
                skipped += 1
                continue

            if not first_name or not last_name:
                print("SKIP REASON: first_name or last_name is empty")
                skipped += 1
                continue

            if national_code in seen:
                print("SKIP REASON: duplicate in Excel")
                skipped += 1
                continue

            seen.add(national_code)

            existing = db.scalar(
                select(User).where(
                    User.national_code == national_code
                )
            )

            if existing:
                print("SKIP REASON: national_code already exists")
                skipped += 1
                continue

            existing = db.scalar(
                select(User).where(
                    User.username == national_code
                )
            )

            if existing:
                print("SKIP REASON: username already exists")
                skipped += 1
                continue

            full_name = f"{first_name} {last_name}".strip()

            student = User(
                username=national_code,
                full_name=full_name,
                national_code=national_code,
                password_hash=hash_password(national_code),
                role=Role.student,
                is_active=True,
            )

            db.add(student)
            db.flush()

            inserted += 1


    except Exception as e:
        print("IMPORT ERROR:", repr(e))
        raise

    finally:
        workbook.close()

    print("\n========== IMPORT RESULT ==========")
    print("Inserted:", inserted)
    print("Skipped:", skipped)



def delete_students_from_excel(db, excel_file):

    if not excel_file.exists():
        raise FileNotFoundError(excel_file)

    workbook = load_workbook(
        excel_file,
        read_only=True,
        data_only=True,
    )

    sheet = workbook.active

    deleted = 0
    not_found = 0
    seen = set()

    def normalize_code(value):
        if value is None:
            return None

        if isinstance(value, float) and value.is_integer():
            value = int(value)

        return str(value).strip()

    try:
        for row in sheet.iter_rows(min_row=2, values_only=True):
            if not row:
                continue

            national_code = normalize_code(row[0])

            if not national_code or national_code in seen:
                continue

            seen.add(national_code)

            student = db.scalar(
                select(User).where(
                    User.national_code == national_code,
                    User.role == Role.student
                )
            )

            if not student:
                not_found += 1
                continue

            db.delete(student)
            deleted += 1

        db.flush()

    except Exception as e:
        print("DELETE ERROR:", repr(e))
        raise

    finally:
        workbook.close()

    print("\n========== DELETE RESULT ==========")
    print("Deleted:", deleted)
    print("Not found:", not_found)


def add_scores(db, enrollment, class_subject, teacher, start: date, count: int, rng):
    level = rng.uniform(14, 19)
    for i in range(count):
        level = min(20, max(8, level + rng.uniform(-1.5, 1.5)))
        db.add(
            Score(
                enrollment_id=enrollment.id,
                class_subject_id=class_subject.id,
                teacher_id=teacher.id,
                value=round(level * 4) / 4,  # quarter points, like 17.25
                date=start + timedelta(days=21 * i),
                title=f"ارزشیابی {i + 1}",
            )
        )


def seed_demo(db):
    if db.scalar(select(Grade.id).limit(1)):
        print("Demo data already present, skipping.")
        return
    rng = random.Random(42)

    grades = [
        Grade(name=n, level=i + 1)
        for i, n in enumerate(["اول", "دوم", "سوم", "چهارم", "پنجم", "ششم"])
    ]
    subjects = {n: Subject(name=n) for n in ["علوم", "ریاضی", "فارسی", "قرآن", "هدیه‌های آسمان"]}
    unit_a = Unit(name="واحد ۱ - دبستان دخترانه", description="پایه‌های اول تا سوم")
    unit_b = Unit(name="واحد ۲ - دبستان پسرانه", description="پایه‌های اول تا ششم")
    past = AcademicYear(name="1404-1405")
    current = AcademicYear(name="1405-1406", is_current=True)
    db.add_all([*grades, *subjects.values(), unit_a, unit_b, past, current])
    db.flush()

    t_science = get_or_create_user(db, "teacher1", "مریم احمدی", Role.teacher, "teacher123")
    t_math = get_or_create_user(db, "teacher2", "رضا کریمی", Role.teacher, "teacher123")
    t_farsi = get_or_create_user(db, "teacher3", "زهرا موسوی", Role.teacher, "teacher123")
    teachers = {"علوم": t_science, "ریاضی": t_math, "فارسی": t_farsi}

    students = [
        get_or_create_user(db, f"student{i + 1}", name, Role.student, "student123")
        for i, name in enumerate(
            ["علی رضایی", "محمد حسینی", "فاطمه محمدی", "سارا جعفری", "امیر قاسمی"]
        )
    ]

    criteria = {
        "علوم": ["مشاهده و آزمایش", "پرسشگری", "کار گروهی"],
        "ریاضی": ["حل مسئله", "محاسبه ذهنی", "دقت و نظم"],
        "فارسی": ["روخوانی", "املا", "درک مطلب", "نگارش"],
    }
    criteria_rows = {
        sname: [
            Criterion(subject_id=subjects[sname].id, title=t, order=i)
            for i, t in enumerate(titles)
        ]
        for sname, titles in criteria.items()
    }
    db.add_all([c for rows in criteria_rows.values() for c in rows])
    db.flush()

    def add_ratings(enrollment, class_subject, teacher, sname):
        for c in criteria_rows[sname]:
            db.add(
                CriterionScore(
                    enrollment_id=enrollment.id,
                    criterion_id=c.id,
                    class_subject_id=class_subject.id,
                    teacher_id=teacher.id,
                    value=rng.choice([3, 4, 4, 5, 5]),
                )
            )

    def make_class(name, grade, year, unit=unit_a):
        c = ClassRoom(name=name, grade_id=grade.id, unit_id=unit.id, academic_year_id=year.id)
        db.add(c)
        db.flush()
        css = {}
        for sname, teacher in teachers.items():
            cs = ClassSubject(class_id=c.id, subject_id=subjects[sname].id, teacher_id=teacher.id)
            db.add(cs)
            css[sname] = cs
        db.flush()
        return c, css

    # Last year: grade 1, everyone finished and was promoted.
    c1, c1_subjects = make_class("الف", grades[0], past)
    # This year: grade 2.
    c2, c2_subjects = make_class("الف", grades[1], current)
    make_class("ب", grades[1], current, unit_b)

    for s in students:
        old = Enrollment(
            student_id=s.id,
            class_id=c1.id,
            status=EnrollmentStatus.promoted,
            started_at=date(2025, 9, 23),
            ended_at=date(2026, 6, 20),
        )
        db.add(old)
        db.flush()
        new = Enrollment(student_id=s.id, class_id=c2.id, started_at=date(2026, 9, 23))
        db.add(new)
        db.flush()
        for sname, cs in c1_subjects.items():
            add_scores(db, old, cs, teachers[sname], date(2025, 10, 5), 9, rng)
            add_ratings(old, cs, teachers[sname], sname)
        for sname, cs in c2_subjects.items():
            add_scores(db, new, cs, teachers[sname], date(2026, 9, 28), 1, rng)

    print("Demo data created.")



@contextmanager
def excel_source(source):
    if urlsplit(source).scheme in ("http", "https"):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "students.xlsx"
            with urlopen(source, timeout=30) as response, path.open("wb") as out:
                total = 0
                while chunk := response.read(65536):
                    total += len(chunk)
                    if total > 50 * 1024 * 1024:
                        raise ValueError("Excel download exceeds 50 MB")
                    out.write(chunk)
            yield path
    else:
        path = Path(source).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(path)
        yield path


def main():
    parser = argparse.ArgumentParser(description="School database management")
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--create-admin", action="store_true", help="Create admin account")
    actions.add_argument("--insert-students", metavar="FILE_OR_URL", help="Import students from Excel")
    actions.add_argument("--drop-students", metavar="FILE_OR_URL", help="Delete students matching Excel national codes")
    parser.add_argument("--yes", action="store_true", help="Skip deletion confirmation")
    args = parser.parse_args()

    try:
        if args.create_admin:
            password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass("Admin password: ")
            if len(password) < 12:
                raise ValueError("Admin password must contain at least 12 characters")
            init_schema()
            with SessionLocal() as db, db.begin():
                existing = db.scalar(select(User).where(User.username == "admin"))
                if existing is not None:
                    if existing.role != Role.admin:
                        raise ValueError("Username admin belongs to a non-admin account")
                    print("Admin already exists; password unchanged.")
                else:
                    get_or_create_user(db, "admin", "مدیر سامانه", Role.admin, password)
                    print("Admin created.")
        else:
            source = args.insert_students or args.drop_students
            with excel_source(source) as path:
                if args.drop_students and not args.yes:
                    if input("Delete matching student accounts? [y/N]: ").strip().lower() != "y":
                        print("Cancelled.")
                        return 0
                init_schema()
                with SessionLocal() as db, db.begin():
                    if args.insert_students:
                        import_students(db, path)
                    else:
                        delete_students_from_excel(db, path)
        print("Done.")
        return 0
    except Exception as exc:
        print(f"Operation failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
