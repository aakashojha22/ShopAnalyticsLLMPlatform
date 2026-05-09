"""
Generate sample shop_audits data matching the architecture plan schema.
Produces:
  - sample_shop_audits.csv  (200 rows)
  - sample_companies.csv
  - sample_users.csv
  - sample_user_company_access.csv
"""
import csv
import json
import random
import uuid
from datetime import date, timedelta

random.seed(42)

# ---- Master data ----
companies = [
    {"company_id": "C001", "company_name": "ACME Beverages"},
    {"company_id": "C002", "company_name": "Globex Foods"},
    {"company_id": "C003", "company_name": "Initech Personal Care"},
]

categories = [
    {"category_id": "K01", "category_name": "Beverages"},
    {"category_id": "K02", "category_name": "Snacks"},
    {"category_id": "K03", "category_name": "Personal Care"},
    {"category_id": "K04", "category_name": "Home Care"},
]

regions = {
    "North": {"states": ["Delhi", "Punjab"], "areas": ["NCR-A", "NCR-B", "Amritsar"], "cities": ["New Delhi", "Gurgaon", "Amritsar"]},
    "West":  {"states": ["Maharashtra", "Gujarat"], "areas": ["Mumbai-W", "Pune-Hub", "Ahmedabad-1"], "cities": ["Mumbai", "Pune", "Ahmedabad"]},
    "South": {"states": ["Karnataka", "Tamil Nadu"], "areas": ["BLR-N", "BLR-S", "Chennai-1"], "cities": ["Bengaluru", "Chennai"]},
    "East":  {"states": ["West Bengal"], "areas": ["KOL-Central"], "cities": ["Kolkata"]},
}

# Manager hierarchy per company
def make_managers(prefix):
    l1 = [f"{prefix}-CEO"]
    l2 = [f"{prefix}-VP-{r}" for r in regions]
    l3 = [f"{prefix}-RM-{i}" for i in range(1, 9)]
    l4 = [f"{prefix}-AM-{i}" for i in range(1, 21)]
    return l1, l2, l3, l4

mgr_pool = {c["company_id"]: make_managers(c["company_id"]) for c in companies}

# Auditor users (not the same as login users)
auditors = [f"AUD-{i:03d}" for i in range(1, 21)]

# Login users (business + admin)
users = [
    {"user_id": "U001", "email": "admin@example.com",   "role": "admin",         "full_name": "Admin User"},
    {"user_id": "U002", "email": "alice@acme.com",      "role": "business_user", "full_name": "Alice Sharma"},
    {"user_id": "U003", "email": "bob@globex.com",      "role": "business_user", "full_name": "Bob Iyer"},
    {"user_id": "U004", "email": "carol@multi.com",     "role": "business_user", "full_name": "Carol Mehta"},
]

# Who can see what
access = [
    {"user_id": "U002", "company_id": "C001"},
    {"user_id": "U003", "company_id": "C002"},
    {"user_id": "U004", "company_id": "C001"},
    {"user_id": "U004", "company_id": "C003"},
]

# ---- Generate audits ----
shops_per_company = 12
shop_names_pool = ["Big Bazaar", "Reliance Fresh", "DMart", "More", "Star Bazaar",
                   "Spencer's", "EasyDay", "Vishal Mart", "Local Kirana", "24x7 Express",
                   "Metro Cash", "Hyper City"]

def gen_shops():
    shops = []
    for c in companies:
        for i in range(shops_per_company):
            region = random.choice(list(regions.keys()))
            r = regions[region]
            shops.append({
                "company_id": c["company_id"],
                "company_name": c["company_name"],
                "shop_id": f"{c['company_id']}-S{i+1:03d}",
                "shop_name": random.choice(shop_names_pool),
                "region": region,
                "state": random.choice(r["states"]),
                "city": random.choice(r["cities"]),
                "area": random.choice(r["areas"]),
            })
    return shops

shops = gen_shops()

# 200 audit rows
rows = []
start = date(2026, 1, 1)
for _ in range(200):
    shop = random.choice(shops)
    cat = random.choice(categories)
    cid = shop["company_id"]
    l1, l2, l3, l4 = mgr_pool[cid]
    audit_d = start + timedelta(days=random.randint(0, 120))

    # OSA biased high but with variation; SOS more spread
    osa = round(min(100, max(40, random.gauss(85, 8))), 2)
    sos = round(min(100, max(5, random.gauss(35, 12))), 2)

    rows.append({
        "audit_id": str(uuid.uuid4()),
        "company_id": cid,
        "company_name": shop["company_name"],
        "shop_id": shop["shop_id"],
        "shop_name": shop["shop_name"],
        "category_id": cat["category_id"],
        "category_name": cat["category_name"],
        "user_id": random.choice(auditors),
        "audit_date": audit_d.isoformat(),
        "manager_level_1": random.choice(l1),
        "manager_level_2": random.choice(l2),
        "manager_level_3": random.choice(l3),
        "manager_level_4": random.choice(l4),
        "region": shop["region"],
        "area": shop["area"],
        "city": shop["city"],
        "state": shop["state"],
        "shop_meta": json.dumps({
            "format": random.choice(["modern_trade", "general_trade", "ecommerce_dark_store"]),
            "size_sqft": random.choice([500, 1200, 2500, 5000]),
        }),
        "osa": osa,
        "sos": sos,
    })

# ---- Write files ----
def write_csv(path, rows, fieldnames):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

audit_fields = list(rows[0].keys())
write_csv("sample_shop_audits.csv", rows, audit_fields)
write_csv("sample_companies.csv", companies, ["company_id", "company_name"])
write_csv("sample_users.csv", users, ["user_id", "email", "role", "full_name"])
write_csv("sample_user_company_access.csv", access, ["user_id", "company_id"])

print(f"Wrote {len(rows)} audit rows.")
print(f"Companies: {len(companies)}  Users: {len(users)}  Access rows: {len(access)}")
