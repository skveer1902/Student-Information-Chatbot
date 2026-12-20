import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

load_dotenv()

# DATABASE_URL wins if set (e.g. sqlite:///./chatbot.db for local runs and tests).
# Otherwise build the MySQL URL from the MYSQL_* variables.
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    DATABASE_URL = "mysql+mysqlconnector://{u}:{p}@{h}:{port}/{db}".format(
        u=os.getenv("MYSQL_USER"),
        p=os.getenv("MYSQL_PASSWORD"),
        h=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=os.getenv("MYSQL_PORT", "3306"),
        db=os.getenv("MYSQL_DB"),
    )

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
