from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from crowd.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True, pool_size=2, max_overflow=2, pool_recycle=120, connect_args={"prepare_threshold":None,"connect_timeout":8})
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

from sqlalchemy import event
@event.listens_for(engine,"begin")
def schema(connection):
    connection.exec_driver_sql("SET LOCAL search_path TO crowd_practice")
