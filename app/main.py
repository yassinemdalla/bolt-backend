
# main.py — FastAPI Bolt prototype (improved)
import os
import time
from typing import Optional
from fastapi import FastAPI, Depends, HTTPException, Header
from sqlmodel import SQLModel, Session, create_engine, select
from . import models, schemas, crud, auth

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./bolt_prod.db")
engine = create_engine(DATABASE_URL, echo=False, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})

app = FastAPI(title="Bolt Clone - Backend")

@app.on_event("startup")
def on_startup():
    SQLModel.metadata.create_all(engine)

def get_session():
    with Session(engine) as session:
        yield session

@app.post("/register", response_model=schemas.TokenOut)
def register(payload: schemas.RegisterIn, session: Session = Depends(get_session)):
    user = crud.get_user_by_phone(session, payload.phone)
    if user:
        raise HTTPException(status_code=400, detail="Phone already registered")
    user = crud.create_user(session, payload.name, payload.phone, payload.is_driver)
    token = auth.create_access_token(user.id)
    return {"access_token": token, "token_type": "bearer"}

@app.post("/login", response_model=schemas.TokenOut)
def login(payload: schemas.LoginIn, session: Session = Depends(get_session)):
    user = crud.get_user_by_phone(session, payload.phone)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    token = auth.create_access_token(user.id)
    return {"access_token": token, "token_type": "bearer"}

@app.get("/health")
def health():
    return {"status": "ok", "time": time.time()}

from fastapi.security import OAuth2PasswordBearer
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/login")

def get_current_user(token: str = Depends(oauth2_scheme), session: Session = Depends(get_session)):
    user_id = auth.verify_token_get_user_id(token)
    user = crud.get_user(session, user_id)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid authentication")
    return user

@app.post("/driver/location")
def driver_update_location(loc: schemas.LocationUpdate, current_user: models.User = Depends(get_current_user), session: Session = Depends(get_session)):
    if not current_user.is_driver:
        raise HTTPException(status_code=403, detail="Only drivers")
    dp = crud.get_driver_profile(session, current_user.id)
    if not dp:
        dp = crud.create_driver_profile(session, current_user.id, loc.lat, loc.lon)
    else:
        dp.lat = loc.lat; dp.lon = loc.lon; dp.available = loc.available
        session.add(dp); session.commit()
    return {"status": "ok"}

@app.post("/rider/request_ride", response_model=schemas.RideOut)
def request_ride(payload: schemas.RequestRideIn, current_user: models.User = Depends(get_current_user), session: Session = Depends(get_session)):
    if current_user.is_driver:
        raise HTTPException(status_code=403, detail="Drivers cannot request rides")
    ride = crud.create_ride(session, current_user.id, payload)
    driver = crud.find_nearest_available_driver(session, payload.origin_lat, payload.origin_lon, max_km=10)
    if driver:
        crud.assign_driver_to_ride(session, ride.id, driver.user_id)
    return crud.get_ride_out(session, ride.id)

@app.post("/ride/{ride_id}/status")
def update_status(ride_id: int, payload: schemas.RideStatusUpdate, current_user: models.User = Depends(get_current_user), session: Session = Depends(get_session)):
    ride = crud.get_ride(session, ride_id)
    if not ride:
        raise HTTPException(status_code=404, detail="Ride not found")
    if current_user.id not in (ride.rider_id, ride.driver_id):
        raise HTTPException(status_code=403, detail="Not allowed")
    crud.update_ride_status(session, ride_id, payload.status)
    return {"status": "ok"}

@app.get("/drivers/nearby")
def nearby(lat: float, lon: float, radius_km: float = 5.0, current_user: models.User = Depends(get_current_user), session: Session = Depends(get_session)):
    results = crud.get_nearby_drivers(session, lat, lon, radius_km)
    return results
