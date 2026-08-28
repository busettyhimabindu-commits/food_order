import os
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker
from app.config import settings

Base = declarative_base()

def get_engine():
    db_url = settings.DATABASE_URL
    
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)
    elif db_url.startswith("mysql://") and not db_url.startswith("mysql+pymysql://"):
        db_url = db_url.replace("mysql://", "mysql+pymysql://", 1)
        
    try:
        engine = create_engine(db_url, pool_pre_ping=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_type = "PostgreSQL (Supabase)" if "postgres" in db_url else "MySQL"
        print(f"[Database] Successfully connected to {db_type} database!")
        return engine
    except Exception as e:
        print(f"[Database Notice] Primary database connection error: {e}")
        print("[Database Notice] Falling back to local SQLite database (sqlite:///./food_app.db)...")
        fallback_url = "sqlite:///./food_app.db"
        engine = create_engine(fallback_url, connect_args={"check_same_thread": False})
        return engine


engine = get_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

