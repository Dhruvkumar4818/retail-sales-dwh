"""Prepare staging files for Hive from the UCI Online Retail II CSV.

Staging keeps every source row (row count is preserved and checked by the tests). Only the
format is normalised so Hive can read it: pipe-delimited, ISO timestamps, integer customer IDs.

Reference data that the source does not contain is DERIVED here, deterministically, and is
labelled as such in docs/data_dictionary.md:
  * product category  - keyword rules on the product description (10 categories)
  * product list_price - the most common unit price of the product (its "shelf" price)
  * store / region     - one online "store" per customer country, grouped into 5 regions
  * calendar           - generated date dimension covering the data's date range

Outputs (data/staging/<table>/<file>.psv, no header) and data/staging/manifest.json.
"""
from __future__ import annotations

import json
import os
import re
import sys
import zipfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
STAGING = ROOT / "data" / "staging"
SRC_NAME = "online_retail_II.csv"
SEP = "|"

# ---------------------------------------------------------------- derived reference rules
CATEGORY_RULES: list[tuple[str, list[str]]] = [
    ("Christmas & Seasonal", ["CHRISTMAS", "XMAS", "ADVENT", "SANTA", "REINDEER", "SNOWFLAKE",
                              "EASTER", "HALLOWEEN", "BAUBLE", "NATIVITY", "STOCKING"]),
    ("Lighting & Candles", ["LIGHT", "LIGHTS", "LANTERN", "CANDLE", "CANDLES", "T-LIGHT",
                            "T-LIGHTS", "TEALIGHT", "LAMP", "NIGHTLIGHT", "INCENSE"]),
    ("Kitchen & Dining", ["MUG", "MUGS", "CUP", "CUPS", "SAUCER", "PLATE", "PLATES", "BOWL",
                          "BOWLS", "TEA", "TEAPOT", "CAKE", "CAKESTAND", "BAKING", "KITCHEN",
                          "SPOON", "SPOONS", "NAPKINS", "CUTLERY", "JUG", "BOTTLE", "LUNCH",
                          "TRAY", "COASTER", "COASTERS", "APRON", "CASES", "JAM", "EGG", "TUMBLER",
                          "GLASS", "PANTRY", "COOKIE", "CUTTER", "OVEN", "CHOPSTICKS", "BREAD"]),
    ("Bags & Storage", ["BAG", "BAGS", "BOX", "BOXES", "TIN", "TINS", "BASKET", "STORAGE",
                        "JAR", "CRATE", "HAMPER", "TISSUES", "DRAWER", "TRUNK", "SHOPPER"]),
    ("Stationery & Wrap", ["CARD", "CARDS", "PAPER", "WRAP", "NOTEBOOK", "PENCIL", "PENCILS",
                           "PEN", "PENS", "STICKER", "STICKERS", "TAPE", "ENVELOPE", "CALENDAR",
                           "BOOK", "CHALK", "RIBBON", "RIBBONS", "ERASER", "RULER", "JOURNAL",
                           "DIARY", "STAMP", "CRAYONS", "GIFT TAG", "TAGS", "CONFETTI"]),
    ("Toys & Games", ["TOY", "TOYS", "GAME", "GAMES", "PUZZLE", "DOLL", "DOLLY", "SPACEBOY",
                      "DOMINOES", "SKITTLES", "BALLOON", "BALLOONS", "PLAYHOUSE", "CHILDREN",
                      "CHILDS", "KIDS", "TEDDY", "SOLDIER", "BUNTING", "PARTY", "SNAKES",
                      "SKIPPING", "MAGIC", "JIGSAW", "RABBIT", "MONKEY"]),
    ("Garden & Outdoor", ["GARDEN", "PLANT", "PLANTER", "FLOWER", "BIRD", "BIRDHOUSE",
                          "WATERING", "PARASOL", "PICNIC", "SEED", "SEEDS", "HERB",
                          "WINDMILL", "GNOME", "SPADE", "TROWEL", "FEEDER", "BEACH"]),
    ("Jewellery & Fashion", ["NECKLACE", "NECKLACE,", "BRACELET", "EARRINGS", "RING", "HAIR",
                             "HAIRCLIP", "BROOCH", "PURSE", "UMBRELLA", "SCARF", "GLOVES",
                             "CHARM", "BEAD", "BEADS", "DIAMANTE", "HANDBAG", "SLIPPERS",
                             "SUNGLASSES", "COMPACT", "MIRROR"]),
    ("Home Decor", ["FRAME", "CLOCK", "SIGN", "CUSHION", "VASE", "DOORMAT", "HOOK", "HOOKS",
                    "DECORATION", "WALL", "HANGING", "ORNAMENT", "DOOR", "HEART", "WREATH",
                    "CHALKBOARD", "BLACKBOARD", "COAT", "RACK", "SHELF", "CABINET",
                    "THROW", "BLANKET", "QUILT", "CURTAIN", "TOWEL", "HOT WATER"]),
]
FALLBACK_CATEGORY = "Gifts & Other"

REGION_BY_COUNTRY = {
    "UK & Ireland": ["United Kingdom", "EIRE", "Channel Islands", "Isle of Man"],
    "Western Europe": ["France", "Germany", "Netherlands", "Belgium", "Switzerland", "Austria",
                       "Luxembourg"],
    "Northern Europe": ["Norway", "Sweden", "Denmark", "Finland", "Iceland", "Lithuania"],
    "Southern & Eastern Europe": ["Spain", "Portugal", "Italy", "Greece", "Malta", "Cyprus",
                                  "Poland", "Czech Republic", "European Community", "Bulgaria",
                                  "Croatia", "Slovenia", "Hungary", "Romania"],
}
OTHER_REGION = "Rest of World"

MERCH_CODE = re.compile(r"^\d{5}|^DCGS|^GIFT_|^SP\d", re.IGNORECASE)


def category_for(description: str) -> str:
    words = set(re.findall(r"[A-Z][A-Z\-]*", description.upper()))
    text = description.upper()
    for name, keys in CATEGORY_RULES:
        for k in keys:
            if (" " in k and k in text) or k in words:
                return name
    return FALLBACK_CATEGORY


def region_for(country: str) -> str:
    for region, countries in REGION_BY_COUNTRY.items():
        if country in countries:
            return region
    return OTHER_REGION


def clean_text(s: pd.Series) -> pd.Series:
    return (s.astype(str).str.replace(r"[|\r\n\t]", " ", regex=True)
            .str.replace(r"\s+", " ", regex=True).str.strip())


def find_source() -> Path:
    csv = RAW / SRC_NAME
    if csv.exists():
        return csv
    zips = sorted(RAW.glob("*.zip"))
    if os.environ.get("RETAIL_ZIP"):
        zips.insert(0, Path(os.environ["RETAIL_ZIP"]))
    for z in zips:
        if z.exists():
            with zipfile.ZipFile(z) as zf:
                if SRC_NAME in zf.namelist():
                    print(f"Extracting {SRC_NAME} from {z}")
                    zf.extract(SRC_NAME, RAW)
                    return csv
    sys.exit(f"Dataset not found: put {SRC_NAME} (or its zip) in data/raw/ or set RETAIL_ZIP")


def write_psv(df: pd.DataFrame, table: str) -> None:
    out = STAGING / table
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*"):
        old.unlink()
    df.to_csv(out / f"{table}.psv", sep=SEP, header=False, index=False, lineterminator="\n")
    print(f"  {table:<10} {len(df):>9,} rows -> data/staging/{table}/{table}.psv")


def main() -> None:
    src = find_source()
    print(f"Reading {src.relative_to(ROOT)}")
    raw = pd.read_csv(src, dtype=str, keep_default_na=False, encoding="utf-8")
    expected = ["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price",
                "Customer ID", "Country"]
    if list(raw.columns) != expected:
        sys.exit(f"Unexpected columns {list(raw.columns)}")

    # ---- staging sales: one row per source row, format-normalised only
    sales = pd.DataFrame({
        "row_id": range(1, len(raw) + 1),
        "invoice": clean_text(raw["Invoice"]),
        "stock_code": clean_text(raw["StockCode"]).str.upper(),
        "description": clean_text(raw["Description"]).str.upper(),
        "quantity": raw["Quantity"].str.strip(),
        "invoice_ts": pd.to_datetime(raw["InvoiceDate"]).dt.strftime("%Y-%m-%d %H:%M:%S"),
        "price": raw["Price"].str.strip(),
        "customer_id": raw["Customer ID"].str.replace(r"\.0$", "", regex=True).str.strip(),
        "country": clean_text(raw["Country"]),
    })

    # ---- derived product reference: modal description, modal price, keyword category
    qty = pd.to_numeric(sales["quantity"])
    price = pd.to_numeric(sales["price"])
    valid = (qty > 0) & (price > 0) & ~sales["invoice"].str.startswith("C")
    named = sales[sales["description"] != ""]
    desc = (named.groupby(["stock_code", "description"]).size().reset_index(name="n")
            .sort_values(["stock_code", "n", "description"], ascending=[True, False, True])
            .drop_duplicates("stock_code").set_index("stock_code")["description"])
    priced = pd.DataFrame({"stock_code": sales.loc[valid, "stock_code"], "price": price[valid]})
    list_price = (priced.groupby(["stock_code", "price"]).size().reset_index(name="n")
                  .sort_values(["stock_code", "n", "price"], ascending=[True, False, False])
                  .drop_duplicates("stock_code").set_index("stock_code")["price"])
    codes = sorted(sales["stock_code"].unique())
    products = pd.DataFrame({"stock_code": codes})
    products.insert(0, "product_id", range(1, len(products) + 1))
    products["description"] = products["stock_code"].map(desc).fillna("UNKNOWN PRODUCT")
    products["category"] = products["description"].map(category_for)
    products["list_price"] = products["stock_code"].map(list_price).fillna(0).round(2)
    products["is_merchandise"] = (products["stock_code"].str.match(MERCH_CODE)
                                  & (products["list_price"] > 0)).map({True: "true", False: "false"})
    products.loc[products["is_merchandise"] == "false", "category"] = "Non-merchandise"

    # ---- derived store reference: one online store per country, 5 regions
    countries = sorted(sales["country"].unique())
    stores = pd.DataFrame({"country": countries})
    stores.insert(0, "store_id", range(1, len(stores) + 1))
    stores.insert(1, "store_name", stores["country"] + " Online")
    stores["region"] = stores["country"].map(region_for)

    # ---- calendar for the full months covered by the data
    ts = pd.to_datetime(sales["invoice_ts"])
    days = pd.date_range(ts.min().normalize().replace(day=1),
                         (ts.max() + pd.offsets.MonthEnd(0)).normalize(), freq="D")
    cal = pd.DataFrame({
        "date_key": days.strftime("%Y%m%d").astype(int),
        "full_date": days.strftime("%Y-%m-%d"),
        "year": days.year, "quarter": days.quarter, "month": days.month,
        "month_name": days.strftime("%B"), "day_of_month": days.day,
        "day_of_week": days.day_of_week + 1, "day_name": days.strftime("%A"),
        "week_of_year": days.isocalendar().week.astype(int).values,
        "is_weekend": ["true" if d >= 5 else "false" for d in days.day_of_week],
    })

    print("Writing staging files")
    write_psv(sales, "sales")
    write_psv(products, "products")
    write_psv(stores, "stores")
    write_psv(cal, "calendar")

    manifest = {
        "source_file": src.name, "source_rows": int(len(raw)),
        "products": int(len(products)),
        "merchandise_products": int((products["is_merchandise"] == "true").sum()),
        "stores": int(len(stores)), "regions": int(stores["region"].nunique()),
        "calendar_days": int(len(cal)),
        "categories": sorted(products.loc[products["is_merchandise"] == "true", "category"].unique()),
        "min_ts": ts.min().isoformat(), "max_ts": ts.max().isoformat(),
    }
    (STAGING / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
