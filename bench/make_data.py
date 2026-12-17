"""Generate a deterministic, clean order export used by the benchmark.

Every value is synthetic. The columns mimic a Pakistani e-commerce/COD export:
identifiers that look numeric (CNIC, mobile numbers, payment references),
kids' size ranges, house numbers with slashes, money with two decimals and
Urdu delivery addresses.
"""
from __future__ import annotations

import csv
import random
import sys
from datetime import date, timedelta

CITIES = [("Lahore", "لاہور"), ("Karachi", "کراچی"), ("Islamabad", "اسلام آباد"),
          ("Rawalpindi", "راولپنڈی"), ("Faisalabad", "فیصل آباد"),
          ("Multan", "ملتان"), ("Peshawar", "پشاور")]
AREAS = ["گلبرگ", "ماڈل ٹاؤن", "جوہر ٹاؤن", "صدر", "گلشن اقبال", "ستیانہ روڈ"]
SIZES = ["2-3", "3-4", "5-6", "7-8", "9-10", "11-12", "13-14", "S", "M", "L", "XL"]
HOUSE = ["12/3", "45", "7/1", "12-A", "3/4", "101", "15/2", "8/11", "B-17", "6/9"]
HEADER = ["order_id", "order_date", "customer_cnic", "mobile", "whatsapp", "city",
          "address_ur", "size", "house_no", "payment_ref", "amount", "qty"]


def generate(n: int = 2000, seed: int = 7) -> list[list[str]]:
    rng = random.Random(seed)
    rows = []
    start = date(2026, 11, 1)
    seq = 0
    for i in range(n):
        d = start + timedelta(days=rng.randrange(45))
        city_en, city_ur = rng.choice(CITIES)
        mobile = "03" + str(rng.choice([0, 1, 2, 3, 4])) + "".join(rng.choices("0123456789", k=8))
        whatsapp = "+92" + mobile[1:] if rng.random() < 0.7 else ""
        cnic = str(rng.choice([3, 4, 6, 1])) + "".join(rng.choices("0123456789", k=12))
        seq += rng.randint(1, 40)
        payment_ref = d.strftime("%Y%m%d") + f"{seq:010d}"        # 18 digits
        house = rng.choice(HOUSE)
        addr = f"مکان {house}، {rng.choice(AREAS)}، {city_ur}"
        amount = f"{rng.choice([990, 1250, 1499, 2350, 3999, 750]) + rng.choice([0, 0, 0.5, 0.25]):.2f}"
        rows.append([f"ORD-{i + 1:06d}", d.isoformat(), cnic, mobile, whatsapp, city_en,
                     addr, rng.choice(SIZES), house, payment_ref, amount, str(rng.randint(1, 4))])
    return rows


def main(path: str, n: int = 2000) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(HEADER)
        w.writerows(generate(n))


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 2000)
