from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Boolean
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy.pool import StaticPool
from datetime import datetime, timezone
import os

DATABASE_URL = os.getenv("TRAFFIC_DATABASE_URL", "sqlite:///./traffic_system.db")

engine_options = {"connect_args": {"check_same_thread": False}}
if DATABASE_URL == "sqlite://":
    engine_options["poolclass"] = StaticPool
engine = create_engine(DATABASE_URL, **engine_options)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

class Violation(Base):
    __tablename__ = "violations"
    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    violation_type = Column(String, index=True) # "No Helmet", "Red Light", "Lane Violation"
    vehicle_type = Column(String) # "Car", "Bike", "Truck"
    lane_id = Column(Integer)
    confidence = Column(Float)

class TrafficLog(Base):
    __tablename__ = "traffic_logs"
    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    lane_id = Column(Integer)
    vehicle_count = Column(Integer)
    congestion_level = Column(Float) # 0.0 to 1.0

class AccidentEvent(Base):
    __tablename__ = "accident_events"
    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    location_x = Column(Integer)
    location_y = Column(Integer)
    severity = Column(String) # "Minor", "Major"
    resolved = Column(Boolean, default=False)

Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
