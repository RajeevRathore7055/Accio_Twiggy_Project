"""All business rules. REST and MCP both call this; user_id comes only from the token."""
import math, os, secrets, time
from sqlalchemy import update
from .db import Session, User, Restaurant, Dish, CartItem, Confirmation, Order

FLOW = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
OK_DIETS = {"veg": {"veg", "jain"}, "eggetarian": {"veg", "jain", "egg"}, "nonveg": {"veg", "jain", "egg", "nonveg"}}
HIGH_VALUE = 2000

class Rejected(ValueError): pass

ALIASES = {"peanuts": {"peanut"}, "tree_nuts": {"tree_nut"}, "nuts": {"peanut", "tree_nut"},
           "eggs": {"egg"}, "milk": {"dairy"}, "lactose": {"dairy"}, "soya": {"soy"}, "wheat": {"gluten"}}

def norm(items):
    """Compare allergens in one spelling without changing stored data."""
    out = set()
    for a in items:
        key = a.strip().lower().replace(" ", "_").replace("-", "_")
        out |= ALIASES.get(key, {key})
    return out

def check_dish(u, d, r):
    if not r.is_open: raise Rejected(f"{r.name} is closed")
    if not d.available: raise Rejected(f"{d.name} is unavailable")
    if u.diet == "jain":
        if d.jain is not True: raise Rejected(f"{d.name} is not marked Jain")
    elif d.diet not in OK_DIETS[u.diet]:
        raise Rejected(f"{d.name} does not fit a {u.diet} diet")
    if u.allergens:
        if d.allergens is None: raise Rejected(f"{d.name}: allergen information unknown")
        hit = norm(u.allergens) & norm(d.allergens)
        if hit: raise Rejected(f"{d.name} contains {', '.join(sorted(hit))}")

def eta(u, r, prep):
    """Prep + straight-line distance at DELIVERY_KMPH. None if it can't be computed."""
    if prep is None or None in (u.lat, u.lon, r.lat, r.lon): return None
    a, b, c, d = map(math.radians, (u.lat, u.lon, r.lat, r.lon))
    h = math.sin((c-a)/2)**2 + math.cos(a)*math.cos(c)*math.sin((d-b)/2)**2
    return math.ceil(prep + 12742*math.asin(math.sqrt(h)) / float(os.getenv("DELIVERY_KMPH", 20)) * 60)

def get_menu(uid, restaurant_id, max_price=None, max_spice=None, min_spice=None):
    with Session() as s:
        u, r = s.get(User, uid), s.get(Restaurant, restaurant_id)
        if not r: raise Rejected("Restaurant not found")
        out = []
        for d in s.query(Dish).filter_by(restaurant_id=r.id):
            try: check_dish(u, d, r)
            except Rejected: continue
            if max_price is not None and d.price > max_price: continue
            if max_spice is not None and (d.spice is None or d.spice > max_spice): continue
            if min_spice is not None and (d.spice is None or d.spice < min_spice): continue
            out.append(dict(dish_id=d.id, name=d.name, price=d.price, diet=d.diet, jain=d.jain,
                            spice=d.spice, allergens=d.allergens, eta_minutes=eta(u, r, d.prep_minutes)))
        return out

def search_restaurants(uid, city=None, cuisine=None, min_rating=0, max_price=None, max_eta=None):
    with Session() as s:
        city = city or s.get(User, uid).city
        q = s.query(Restaurant).filter(Restaurant.is_open.is_(True), Restaurant.rating >= min_rating)
        if city: q = q.filter(Restaurant.city.ilike(city))
        if cuisine: q = q.filter(Restaurant.cuisine.ilike(f"%{cuisine}%"))
        found = q.order_by(Restaurant.rating.desc()).all()
    out = []
    for r in found:
        dishes = get_menu(uid, r.id, max_price)
        if max_eta is not None:
            dishes = [d for d in dishes if d["eta_minutes"] is not None and d["eta_minutes"] <= max_eta]
        if dishes: out.append(dict(restaurant_id=r.id, name=r.name, cuisine=r.cuisine, rating=r.rating, matching_dishes=len(dishes)))
        if len(out) == 20: break
    return out

def _cart(s, uid):
    u = s.get(User, uid)
    rows = s.query(CartItem, Dish, Restaurant).join(Dish, Dish.id == CartItem.dish_id)\
        .join(Restaurant, Restaurant.id == Dish.restaurant_id).filter(CartItem.user_id == uid).all()
    items = [dict(dish_id=d.id, name=d.name, price=d.price, quantity=c.quantity) for c, d, _ in rows]
    sub = sum(i["price"]*i["quantity"] for i in items)
    fee = rows[0][2].delivery_fee if rows else 0
    return u, rows, dict(items=items, subtotal=sub, delivery_fee=fee, total=round(sub+fee, 2), over_budget=sub+fee > u.budget)

def view_cart(uid):
    with Session() as s: return _cart(s, uid)[2]

def set_item(uid, dish_id, quantity):
    """quantity is the new total for the dish; 0 removes it."""
    if not 0 <= quantity <= 50: raise Rejected("Quantity must be 0-50")
    with Session.begin() as s:
        u, rows, _ = _cart(s, uid)
        item = s.get(CartItem, (uid, dish_id))
        if quantity == 0:
            if item: s.delete(item)
        else:
            d = s.get(Dish, dish_id)
            if not d: raise Rejected("Dish not found")
            check_dish(u, d, s.get(Restaurant, d.restaurant_id))
            if rows and rows[0][2].id != d.restaurant_id: raise Rejected("Cart holds another restaurant; remove it first")
            if item: item.quantity = quantity
            else: s.add(CartItem(user_id=uid, dish_id=dish_id, quantity=quantity))
        u.cart_version += 1
    return view_cart(uid)

def _validated(s, uid):
    u, rows, cart = _cart(s, uid)
    if not rows: raise Rejected("Cart is empty")
    for _, d, r in rows: check_dish(u, d, r)
    return u, rows, cart

def preview_order(uid):
    with Session.begin() as s:
        u, rows, cart = _validated(s, uid)
        cid = secrets.token_urlsafe(24)
        s.add(Confirmation(id=cid, user_id=uid, cart_version=u.cart_version, total=cart["total"], expires=time.time()+300))
    return dict(cart, confirmation_id=cid, needs_high_value_confirmation=cart["total"] > HIGH_VALUE)

def place_order(uid, confirmation_id, confirm_high_value=False):
    with Session.begin() as s:
        c = s.get(Confirmation, confirmation_id)
        if not c or c.user_id != uid: raise Rejected("Invalid confirmation ID")
        if c.used or c.expires < time.time(): raise Rejected("Confirmation used or expired")
        u, rows, cart = _validated(s, uid)
        if u.cart_version != c.cart_version or cart["total"] != c.total: raise Rejected("Cart or price changed; preview again")
        if c.total > HIGH_VALUE and not confirm_high_value: raise Rejected("Total above 2000: ask the customer to confirm again")
        # atomic consume: only one concurrent caller can match used=False
        n = s.execute(update(Confirmation).where(Confirmation.id == c.id, Confirmation.used.is_(False)).values(used=True)).rowcount
        if n != 1: raise Rejected("Confirmation already used")
        etas = [eta(u, r, d.prep_minutes) for _, d, r in rows]
        now = time.time()
        o = Order(id=secrets.token_hex(8), user_id=uid, restaurant_id=rows[0][2].id, items=cart["items"], total=c.total,
                  eta=None if None in etas else max(etas), status="PLACED", history=[["PLACED", now]], updated=now)
        s.add(o)
        for item, _, _ in rows: s.delete(item)
        u.cart_version += 1
    return _view(o)

def _view(o):
    return dict(order_id=o.id, status=o.status, total=o.total, items=o.items, eta_minutes=o.eta, history=o.history)

def _own(s, uid, oid):
    o = s.get(Order, oid)
    if not o or o.user_id != uid: raise Rejected("Order not found")
    return o

def track_order(uid, order_id):
    with Session() as s: return _view(_own(s, uid, order_id))

def history(uid):
    with Session() as s: return [_view(o) for o in s.query(Order).filter_by(user_id=uid).order_by(Order.updated.desc())]

def _move(s, o, new):
    now = time.time()
    n = s.execute(update(Order).where(Order.id == o.id, Order.status == o.status)
                  .values(status=new, history=o.history + [[new, now]], updated=now)).rowcount
    if n != 1: raise Rejected("Order status changed; try again")

def cancel_order(uid, order_id):
    with Session.begin() as s:
        o = _own(s, uid, order_id)
        if o.status not in FLOW[:2]: raise Rejected(f"Cannot cancel an order that is {o.status}")
        _move(s, o, "CANCELLED")
    return track_order(uid, order_id)

def tick(interval):
    with Session.begin() as s:
        for o in s.query(Order).filter(Order.status.in_(FLOW[:-1]), Order.updated <= time.time()-interval):
            try: _move(s, o, FLOW[FLOW.index(o.status)+1])
            except Rejected: pass
