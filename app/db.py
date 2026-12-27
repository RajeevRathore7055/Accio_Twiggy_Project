import os
from pathlib import Path
from sqlalchemy import create_engine, Column as C, Integer as I, String as S, Float as F, Boolean as B, JSON, ForeignKey as FK, CheckConstraint
from sqlalchemy.orm import declarative_base, sessionmaker

def _load_env_var(name):
    if name in os.environ:
        return os.environ[name]
    root = Path(__file__).resolve().parent.parent
    for fname in (".env.local", ".env"):
        p = root / fname
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == name:
                return v.strip().strip('"').strip("'")
    return None

URL = _load_env_var("DATABASE_URL") or "sqlite:///twiggy.db"
if URL.startswith("postgres://"):
    URL = "postgresql+psycopg2://" + URL[len("postgres://"):]
elif URL.startswith("postgresql://"):
    URL = "postgresql+psycopg2://" + URL[len("postgresql://"):]
engine = create_engine(URL, pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)
Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    id = C(I, primary_key=True); email = C(S, unique=True, nullable=False); password = C(S)
    diet = C(S, default="nonveg"); allergens = C(JSON, default=list); city = C(S, default="")
    address = C(S, default=""); budget = C(F, default=500); lat = C(F); lon = C(F)
    cart_version = C(I, default=0, nullable=False)

class Restaurant(Base):
    __tablename__ = "restaurants"
    id = C(S, primary_key=True); name = C(S, nullable=False); city = C(S, index=True); cuisine = C(S)
    rating = C(F); lat = C(F); lon = C(F); is_open = C(B, default=False); delivery_fee = C(F, default=0)
    description = C(S); open_hours = C(JSON); price_band = C(S)

class Dish(Base):
    __tablename__ = "dishes"
    id = C(S, primary_key=True); restaurant_id = C(FK("restaurants.id"), index=True, nullable=False)
    name = C(S); price = C(F, nullable=False); diet = C(S); jain = C(B, default=False)
    spice = C(I); allergens = C(JSON(none_as_null=True)); prep_minutes = C(I); available = C(B, default=True); rating = C(F)

class CartItem(Base):
    __tablename__ = "cart_items"
    user_id = C(FK("users.id"), primary_key=True); dish_id = C(FK("dishes.id"), primary_key=True)
    quantity = C(I, CheckConstraint("quantity > 0"), nullable=False)

class Confirmation(Base):
    __tablename__ = "confirmations"
    id = C(S, primary_key=True); user_id = C(FK("users.id"), nullable=False); cart_version = C(I)
    total = C(F); expires = C(F); used = C(B, default=False, nullable=False)

class Order(Base):
    __tablename__ = "orders"
    id = C(S, primary_key=True); user_id = C(FK("users.id"), index=True, nullable=False)
    restaurant_id = C(FK("restaurants.id")); items = C(JSON); total = C(F); eta = C(I)
    status = C(S, index=True); history = C(JSON); updated = C(F)
