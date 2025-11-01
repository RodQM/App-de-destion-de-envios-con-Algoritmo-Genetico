# database.py
from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

# URL de conexión: crea un archivo local llamado "envios.db"
DATABASE_URL = "sqlite:///./envios.db"

# Motor de conexión a SQLite
engine = create_engine(
    DATABASE_URL, connect_args={"check_same_thread": False}
)

# Sesión de conexión
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Base que usarán los modelos
Base = declarative_base()
