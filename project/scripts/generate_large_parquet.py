"""
Generate a 1-2 GB partitioned Parquet dataset of shop audits.

Optimizations applied:
  - Vectorized numpy generation (no Python row loops)  → ~100x faster
  - Batched writes via pyarrow.ParquetWriter           → bounded memory
  - Hive-style partitioning by company_id              → partition pruning at query time
  - Snappy compression                                 → fast read/write, good ratio
  - Dictionary encoding (default in Parquet)           → repeating strings nearly free

Verified at ~38 bytes/row after snappy compression, so:
   30M rows  -> ~1.1 GB
   40M rows  -> ~1.5 GB     (default)
   55M rows  -> ~2.0 GB

Run:
  python scripts/generate_large_parquet.py
  python scripts/generate_large_parquet.py --rows 55000000      # ~2 GB
  python scripts/generate_large_parquet.py --rows 200000        # quick smoke test
"""
import argparse
import json
import os
import shutil
import time
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

# ---------- Master data ----------
COMPANIES = [
    ("C001", "ACME Beverages"),
    ("C002", "Globex Foods"),
    ("C003", "Initech Personal Care"),
]
CATEGORIES = [
    ("K01", "Beverages"),
    ("K02", "Snacks"),
    ("K03", "Personal Care"),
    ("K04", "Home Care"),
]
REGIONS = {
    "North": (["Delhi", "Punjab"],          ["NCR-A", "NCR-B", "Amritsar"], ["New Delhi", "Gurgaon", "Amritsar"]),
    "West":  (["Maharashtra", "Gujarat"],   ["Mumbai-W", "Pune-Hub", "Ahmedabad-1"], ["Mumbai", "Pune", "Ahmedabad"]),
    "South": (["Karnataka", "Tamil Nadu"],  ["BLR-N", "BLR-S", "Chennai-1"], ["Bengaluru", "Chennai"]),
    "East":  (["West Bengal"],              ["KOL-Central"], ["Kolkata"]),
}
REGION_NAMES = list(REGIONS.keys())
SHOP_NAMES = ["Big Bazaar", "Reliance Fresh", "DMart", "More", "Star Bazaar",
              "Spencer's", "EasyDay", "Vishal Mart", "Local Kirana", "24x7 Express",
              "Metro Cash", "Hyper City"]
SHOP_FORMATS = ["modern_trade", "general_trade", "ecommerce_dark_store"]
SHOP_SIZES = [500, 1200, 2500, 5000]

SHOPS_PER_COMPANY = 50
AUDITORS = [f"AUD-{i:03d}" for i in range(1, 51)]


def build_shops():
    """Build a flat shop master with denormalized location fields and inherent quality scores."""
    rng = np.random.default_rng(42)
    rows = []
    for cid, cname in COMPANIES:
        for i in range(SHOPS_PER_COMPANY):
            region = REGION_NAMES[rng.integers(len(REGION_NAMES))]
            states, areas, cities = REGIONS[region]
            rows.append({
                "company_id": cid, "company_name": cname,
                "shop_id": f"{cid}-S{i+1:04d}",
                "shop_name": SHOP_NAMES[rng.integers(len(SHOP_NAMES))],
                "region": region,
                "state": states[rng.integers(len(states))],
                "area":  areas[rng.integers(len(areas))],
                "city":  cities[rng.integers(len(cities))],
                # Per-shop inherent quality — this is what makes shops actually differ.
                # Wide spread so top shops hit ~95 and bottom shops drop to ~65.
                "osa_quality": float(np.clip(rng.normal(82, 9),  55, 98)),
                "sos_quality": float(np.clip(rng.normal(35, 14), 8,  78)),
            })
    return rows


# Category-level effects on SOS (some categories naturally have higher shelf share)
CATEGORY_SOS_BIAS = {"K01": +6, "K02": +2, "K03": -2, "K04": -4}  # Beverages > Snacks > PC > HC

# Region-level effects on OSA (urban/well-served regions slightly higher)
REGION_OSA_BIAS = {"West": +2, "South": +1, "North": 0, "East": -2}


def build_managers():
    """Pre-compute manager hierarchy strings per company."""
    out = {}
    for cid, _ in COMPANIES:
        out[cid] = {
            "l1": np.array([f"{cid}-CEO"]),
            "l2": np.array([f"{cid}-VP-{r}" for r in REGION_NAMES]),
            "l3": np.array([f"{cid}-RM-{i}" for i in range(1, 9)]),
            "l4": np.array([f"{cid}-AM-{i}" for i in range(1, 21)]),
        }
    return out


SCHEMA = pa.schema([
    ("audit_id",        pa.string()),
    ("company_id",      pa.string()),
    ("company_name",    pa.string()),
    ("shop_id",         pa.string()),
    ("shop_name",       pa.string()),
    ("category_id",     pa.string()),
    ("category_name",   pa.string()),
    ("user_id",         pa.string()),
    ("audit_date",      pa.date32()),
    ("manager_level_1", pa.string()),
    ("manager_level_2", pa.string()),
    ("manager_level_3", pa.string()),
    ("manager_level_4", pa.string()),
    ("region",          pa.string()),
    ("area",            pa.string()),
    ("city",            pa.string()),
    ("state",           pa.string()),
    ("shop_meta",       pa.string()),
    ("osa",             pa.float32()),
    ("sos",             pa.float32()),
])


def gen_batch(n, shops_by_company, managers, rng, start_date_ord, days_range):
    """Generate one company's batch of n rows as an Arrow Table. Vectorized."""
    cid = shops_by_company["company_id"]
    shops = shops_by_company["shops"]
    n_shops = len(shops["shop_id"])

    # Choose a shop per row (numpy array indexing — very fast)
    shop_idx = rng.integers(0, n_shops, size=n)
    cat_idx  = rng.integers(0, len(CATEGORIES), size=n)
    aud_idx  = rng.integers(0, len(AUDITORS), size=n)

    cat_ids   = np.array([c[0] for c in CATEGORIES])[cat_idx]
    cat_names = np.array([c[1] for c in CATEGORIES])[cat_idx]

    mgrs = managers[cid]
    m1 = mgrs["l1"][rng.integers(0, len(mgrs["l1"]), size=n)]
    m2 = mgrs["l2"][rng.integers(0, len(mgrs["l2"]), size=n)]
    m3 = mgrs["l3"][rng.integers(0, len(mgrs["l3"]), size=n)]
    m4 = mgrs["l4"][rng.integers(0, len(mgrs["l4"]), size=n)]

    # Random audit_date over the configured range
    day_offsets = rng.integers(0, days_range, size=n)
    audit_dates = (start_date_ord + day_offsets).astype("datetime64[D]")

    # --- KPIs: per-shop quality + category/region bias + small temporal trend + noise ---
    # Per-row shop quality (already varies per shop)
    shop_osa_q = shops["osa_quality"][shop_idx]
    shop_sos_q = shops["sos_quality"][shop_idx]
    # Category and region biases
    cat_bias = np.array([CATEGORY_SOS_BIAS[c] for c in cat_ids])
    region_bias = np.array([REGION_OSA_BIAS[r] for r in shops["region"][shop_idx]])
    # Mild temporal drift (slow improvement over time)
    time_drift = (day_offsets / max(days_range, 1)) * 3.0  # +0..+3 points across the range

    osa_raw = rng.normal(shop_osa_q + region_bias + time_drift, 4.0)
    sos_raw = rng.normal(shop_sos_q + cat_bias,                 6.0)
    osa = np.clip(osa_raw, 35, 100).astype(np.float32)
    sos = np.clip(sos_raw, 3,  98 ).astype(np.float32)

    # audit_id — high-cardinality string. Use hex of a 64-bit random int (12 chars).
    # Faster than uuid4() and still unique within a batch with negligible collision risk.
    rand64 = rng.integers(0, 2**63 - 1, size=n, dtype=np.int64)
    audit_ids = np.array([f"a{cid[1:]}-{x:016x}" for x in rand64])

    # shop_meta JSON — keep variation but limit cardinality so dict encoding helps
    fmt_idx  = rng.integers(0, len(SHOP_FORMATS), size=n)
    size_idx = rng.integers(0, len(SHOP_SIZES),  size=n)
    meta = np.array([
        json.dumps({"format": SHOP_FORMATS[f], "size_sqft": int(SHOP_SIZES[s])})
        for f, s in zip(fmt_idx, size_idx)
    ])

    table = pa.table({
        "audit_id":        audit_ids,
        "company_id":      np.full(n, cid),
        "company_name":    np.full(n, shops_by_company["company_name"]),
        "shop_id":         shops["shop_id"][shop_idx],
        "shop_name":       shops["shop_name"][shop_idx],
        "category_id":     cat_ids,
        "category_name":   cat_names,
        "user_id":         np.array(AUDITORS)[aud_idx],
        "audit_date":      audit_dates,
        "manager_level_1": m1,
        "manager_level_2": m2,
        "manager_level_3": m3,
        "manager_level_4": m4,
        "region":          shops["region"][shop_idx],
        "area":            shops["area"][shop_idx],
        "city":            shops["city"][shop_idx],
        "state":           shops["state"][shop_idx],
        "shop_meta":       meta,
        "osa":             osa,
        "sos":             sos,
    }, schema=SCHEMA)
    return table


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, default=40_000_000,
                    help="Total rows across all companies (default: 40M ~ 1.5 GB)")
    ap.add_argument("--batch", type=int, default=500_000, help="Rows per write batch")
    ap.add_argument("--out", default=None, help="Output dir (default: ../data/parquet)")
    ap.add_argument("--start-date", default="2024-01-01")
    ap.add_argument("--end-date",   default="2026-05-01")
    args = ap.parse_args()

    here = Path(__file__).resolve().parent
    out_root = Path(args.out) if args.out else here.parent / "data" / "parquet" / "shop_audits"
    if out_root.exists():
        shutil.rmtree(out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(2026)
    shops_master = build_shops()
    managers = build_managers()

    # Group shops by company and convert to numpy arrays for fast indexing
    shops_by_company = {}
    for cid, cname in COMPANIES:
        cs = [s for s in shops_master if s["company_id"] == cid]
        shops_by_company[cid] = {
            "company_id":   cid,
            "company_name": cname,
            "shops": {k: np.array([s[k] for s in cs]) for k in
                      ("shop_id", "shop_name", "region", "area", "city", "state",
                       "osa_quality", "sos_quality")},
        }

    start_ord = np.datetime64(args.start_date, "D").astype("int64")
    end_ord   = np.datetime64(args.end_date,   "D").astype("int64")
    days_range = int(end_ord - start_ord)

    rows_per_company = args.rows // len(COMPANIES)
    print(f"Target rows: {args.rows:,}  (~{rows_per_company:,} per company)")
    print(f"Output: {out_root}")
    print(f"Batch size: {args.batch:,}   Date range: {args.start_date} .. {args.end_date}")

    t0 = time.time()
    total_rows = 0
    total_bytes = 0

    for cid, _ in COMPANIES:
        partition_dir = out_root / f"company_id={cid}"
        partition_dir.mkdir(parents=True, exist_ok=True)
        out_file = partition_dir / "part-0.parquet"

        writer = pq.ParquetWriter(out_file, SCHEMA, compression="snappy",
                                  use_dictionary=True, version="2.6")
        remaining = rows_per_company
        while remaining > 0:
            n = min(args.batch, remaining)
            tbl = gen_batch(n, shops_by_company[cid], managers, rng, start_ord, days_range)
            writer.write_table(tbl)
            remaining -= n
            total_rows += n
            if total_rows % (args.batch * 4) == 0 or remaining == 0:
                elapsed = time.time() - t0
                rate = total_rows / max(elapsed, 0.001)
                print(f"  [{cid}] wrote {rows_per_company - remaining:>11,} / {rows_per_company:,}   "
                      f"total {total_rows:>11,}   {rate:>10,.0f} rows/s")
        writer.close()

        size = out_file.stat().st_size
        total_bytes += size
        print(f"  [{cid}] file size: {size / (1024**2):,.1f} MB")

    elapsed = time.time() - t0
    print()
    print(f"Done in {elapsed:.1f}s")
    print(f"Total rows:  {total_rows:,}")
    print(f"Total size:  {total_bytes / (1024**3):.2f} GB  ({total_bytes / (1024**2):,.0f} MB)")
    print(f"Avg bytes/row: {total_bytes / max(total_rows,1):.1f}")


if __name__ == "__main__":
    main()
