"""python -m app.importer dataset/original   (JSON preferred, CSV fallback)
Field names come from the competition brief; verify against the dataset README."""
import csv, json, os, sys
from pathlib import Path
from .db import Base, engine, Session, Restaurant, Dish

DIETS = {"veg": "veg", "vegetarian": "veg", "jain": "jain", "egg": "egg", "eggetarian": "egg",
         "nonveg": "nonveg", "non-veg": "nonveg", "non_veg": "nonveg"}

def read(folder, name):
    p = Path(folder) / f"{name}.json"
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        return data[name] if isinstance(data, dict) else data
    with open(p.with_suffix(".csv"), newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))

def flag(v):
    s = str(v).strip().lower()
    if s in ("true", "1", "yes"): return True
    if s in ("false", "0", "no"): return False
    raise ValueError(f"not a boolean: {v!r}")

def allergens(v):
    """None = unknown (blocked for allergic users). JSON [] or CSV 'none' = no allergens."""
    if v is None or v == "": return None
    parts = v if isinstance(v, list) else str(v).split(";")
    return [a.strip().lower() for a in parts if a.strip().lower() not in ("", "none")]

def load(folder):
    rs, ds = read(folder, "restaurants"), read(folder, "dishes")
    ids = {r["id"] for r in rs}
    errors = [f"duplicate {n} IDs" for n, rows in (("restaurant", rs), ("dish", ds)) if len({x['id'] for x in rows}) != len(rows)]
    errors += [f"{d['id']}: unknown restaurant {d['restaurant_id']}" for d in ds if d["restaurant_id"] not in ids]
    errors += [f"{d['id']}: unknown veg_type {d['veg_type']!r}" for d in ds if str(d["veg_type"]).strip().lower() not in DIETS]
    if errors: raise ValueError("\n".join(errors[:20]))
    fee = float(os.getenv("DELIVERY_FEE", 30))  # assumption: the brief lists no fee field
    Base.metadata.create_all(engine)
    with Session.begin() as s:
        for r in rs:
            s.merge(Restaurant(id=r["id"], name=r["name"], city=r["city"], cuisine=";".join(r["cuisine"]) if isinstance(r["cuisine"], list) else r["cuisine"],
                               description=r["description"], lat=float(r["lat"]), lon=float(r["lng"]), rating=float(r["rating"]),
                               open_hours=r["open_hours"], is_open=flag(r["is_open"]), price_band=str(r["price_band"]), delivery_fee=fee))
        s.flush()
        for d in ds:
            s.merge(Dish(id=d["id"], restaurant_id=d["restaurant_id"], name=d["name"], diet=DIETS[str(d["veg_type"]).strip().lower()],
                         jain=flag(d["jain_friendly"]), spice=int(d["spice_level"]), allergens=allergens(d["allergens"]),
                         price=float(d["price"]), prep_minutes=int(d["prep_minutes"]), rating=float(d["rating"])))
    return dict(restaurants=len(rs), dishes=len(ds), expected=dict(restaurants=120, dishes=3000),
                unknown_allergens=sum(allergens(d["allergens"]) is None for d in ds))

if __name__ == "__main__":
    report = load(sys.argv[1])
    intents = Path(sys.argv[1]) / "intents.json"
    if intents.exists(): report["intents_file_entries"] = len(json.loads(intents.read_text(encoding="utf-8")))
    Path("import_report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
