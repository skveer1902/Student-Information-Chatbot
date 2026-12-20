"""Create the tables and load the sample CSVs from /data.

Usage (from backend/app):
    python load_data.py              # uses DATABASE_URL or the MYSQL_* settings
"""

import csv
import os

from database import SessionLocal, engine
from models import Admin, AcademicCalendar, Base, Faculty, IDCard, Student, Tuition

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "data")

FILES = [
    ("students.csv", Student),
    ("tuition.csv", Tuition),
    ("id_card.csv", IDCard),
    ("calendar.csv", AcademicCalendar),
    ("faculty.csv", Faculty),
    ("university_admins.csv", Admin),
]

NUMERIC = {"gpa", "amount_due", "attendance"}


def read_csv(path):
    with open(path, encoding="utf-8-sig") as f:
        sample = f.readline()
        f.seek(0)
        delimiter = ";" if sample.count(";") > sample.count(",") else ","
        for row in csv.DictReader(f, delimiter=delimiter):
            clean = {}
            for key, value in row.items():
                key = key.strip().lower()
                value = value.strip() if value is not None else None
                if key in NUMERIC and value:
                    value = float(value)
                clean[key] = None if value == "" else value
            yield clean


def load(data_dir: str = DATA_DIR) -> dict:
    Base.metadata.create_all(bind=engine)
    counts = {}
    with SessionLocal() as db:
        for filename, model in FILES:
            columns = {c.name for c in model.__table__.columns}
            if model is AcademicCalendar:
                columns.discard("id")  # CSV ids are text ("ID0001"); the table auto-numbers
            db.query(model).delete()
            unique = [c.name for c in model.__table__.columns if c.unique or c.primary_key]
            seen = {name: set() for name in unique}
            rows, skipped = [], 0
            for r in read_csv(os.path.join(data_dir, filename)):
                values = {k: v for k, v in r.items() if k in columns}
                if any(values.get(n) is not None and values.get(n) in seen[n] for n in unique):
                    skipped += 1  # sample data has a few duplicate emails; keep the first
                    continue
                for n in unique:
                    seen[n].add(values.get(n))
                rows.append(model(**values))
            db.add_all(rows)
            counts[model.__tablename__] = len(rows)
            if skipped:
                print(f"{filename}: skipped {skipped} duplicate row(s)")
        db.commit()
    return counts


if __name__ == "__main__":
    for table, n in load().items():
        print(f"{table}: {n} rows")
