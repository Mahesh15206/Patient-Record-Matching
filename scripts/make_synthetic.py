"""Generate synthetic patient records from 4 sources with realistic noise, plus true entity labels.

Used for development before the real data arrives, for tests, and for query-plan evidence on ~200k rows.

    python scripts/make_synthetic.py --people 50000 --out data/raw/synthetic

Each source uses different column names and formats (on purpose, to exercise the adapters):
  clinic    first_name/last_name, dob YYYY-MM-DD
  lab       "LAST, FIRST" in one field, dob DD/MM/YYYY
  pharmacy  "First Last" in one field, dob MM-DD-YYYY, separate pincode
  insurer   given/family name, dob "03 Apr 1990", gender coded 1/2
"""
from __future__ import annotations

import argparse
import csv
import random
from datetime import date, timedelta
from pathlib import Path

FIRST_M = ["rahul", "amit", "suresh", "ramesh", "vikram", "arjun", "rohit", "sanjay", "anil", "rajesh", "kiran",
           "mahesh", "venkatesh", "deepak", "abhishek", "john", "william", "robert", "michael", "james", "thomas",
           "david", "richard", "joseph", "charles", "daniel", "matthew", "anthony", "steven", "andrew", "ravi",
           "srinivas", "naveen", "prakash", "manoj", "ajay", "vijay", "harish", "ganesh", "karthik"]
FIRST_F = ["priya", "anjali", "kavya", "lakshmi", "sneha", "divya", "pooja", "swathi", "meena", "radha",
           "elizabeth", "mary", "patricia", "jennifer", "linda", "susan", "margaret", "katherine", "sandra",
           "deborah", "rebecca", "sarah", "nisha", "rekha", "sunita", "geeta", "anita", "shalini", "bhavana", "keerthi"]
LAST = ["sharma", "reddy", "rao", "kumar", "singh", "patel", "nair", "iyer", "gupta", "verma", "naidu", "menon",
        "joshi", "desai", "mehta", "chowdary", "varma", "pillai", "das", "bose", "smith", "johnson", "williams",
        "brown", "jones", "miller", "davis", "wilson", "anderson", "taylor", "thomas", "moore", "martin",
        "thompson", "white", "harris", "clark", "lewis", "walker", "hall", "agarwal", "banerjee", "mukherjee",
        "srivastava", "tiwari", "pandey", "mishra", "yadav", "jain", "shah", "kapoor", "malhotra", "bhat",
        "hegde", "shetty", "kulkarni", "deshpande", "goud", "achari", "krishnan"]
NICK = {"william": "bill", "robert": "bob", "michael": "mike", "james": "jim", "thomas": "tom", "richard": "dick",
        "joseph": "joe", "elizabeth": "liz", "margaret": "maggie", "katherine": "kate", "daniel": "dan",
        "matthew": "matt", "anthony": "tony", "steven": "steve", "andrew": "andy", "deborah": "debbie",
        "rebecca": "becky", "abhishek": "abhi", "venkatesh": "venky", "deepak": "deepu", "susan": "sue"}
STREETS = ["mg road", "station road", "temple street", "gandhi nagar", "nehru colony", "park avenue",
           "lake view road", "main road", "church street", "market lane", "sector 4", "jubilee hills road"]
CITIES = [("hyderabad", "5000"), ("bangalore", "5600"), ("chennai", "6000"), ("mumbai", "4000"),
          ("pune", "4110"), ("delhi", "1100"), ("kochi", "6820"), ("vizag", "5300")]
SOURCES = ["clinic", "lab", "pharmacy", "insurer"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def typo(s: str, rng: random.Random) -> str:
    if len(s) < 3:
        return s
    i = rng.randrange(1, len(s) - 1)
    op = rng.random()
    if op < 0.33:
        return s[:i] + s[i + 1:]                                   # deletion
    if op < 0.66:
        return s[:i] + rng.choice("aeiourstnlm") + s[i + 1:]       # substitution
    return s[:i - 1] + s[i] + s[i - 1] + s[i + 1:]                  # transposition


def make_person(pid: int, rng: random.Random, family: dict | None = None) -> dict:
    gender = rng.choice("MF")
    first = rng.choice(FIRST_M if gender == "M" else FIRST_F)
    city, pin_prefix = rng.choice(CITIES)
    person = {
        "entity": f"E{pid:07d}",
        "first": first,
        "middle": rng.choice(["", "", "", "k", "s", "kumar", "devi"]),
        "last": rng.choice(LAST),
        "gender": gender,
        "dob": date(1935, 1, 1) + timedelta(days=rng.randrange(0, 365 * 85)),
        "phone": f"{rng.choice('6789')}{rng.randrange(10**8, 10**9)}",
        "address": f"{rng.randrange(1, 999)} {rng.choice(STREETS)} {city} {pin_prefix}{rng.randrange(10, 99)}",
        "member": f"{rng.randrange(10**9, 10**10)}",
    }
    if family:   # twin / sibling: same surname, DOB (twins), address and phone; different first name
        for k in ("last", "address", "phone"):
            person[k] = family[k]
        if rng.random() < 0.6:
            person["dob"] = family["dob"]
        while person["first"] == family["first"]:
            person["first"] = rng.choice(FIRST_M if gender == "M" else FIRST_F)
    return person


def noisy(p: dict, rng: random.Random) -> dict:
    r = dict(p)
    if rng.random() < 0.15:
        r["first"] = typo(r["first"], rng)
    if rng.random() < 0.15:
        r["last"] = typo(r["last"], rng)
    if rng.random() < 0.10 and r["first"] in NICK:
        r["first"] = NICK[r["first"]]
    if rng.random() < 0.05:
        r["first"], r["last"] = r["last"], r["first"]
    if rng.random() < 0.08 and r["dob"].day <= 12:
        r["dob"] = date(r["dob"].year, r["dob"].day, r["dob"].month)        # day/month swapped
    if rng.random() < 0.04:
        d = r["dob"]
        r["dob"] = date(d.year + rng.choice([-1, 1]), d.month, min(d.day, 28))   # wrong birth year
    if rng.random() < 0.07:
        r["dob"] = None
    if rng.random() < 0.20:
        r["phone"] = None
    elif rng.random() < 0.05:
        r["phone"] = f"{rng.choice('6789')}{rng.randrange(10**8, 10**9)}"   # changed number
    if rng.random() < 0.15:
        city, pin_prefix = rng.choice(CITIES)
        r["address"] = f"{rng.randrange(1, 999)} {rng.choice(STREETS)} {city} {pin_prefix}{rng.randrange(10, 99)}"
    if rng.random() < 0.15:
        r["address"] = None
    if rng.random() < 0.40:
        r["member"] = None
    if rng.random() < 0.03:
        r["gender"] = None
    r["record_date"] = date(2019, 1, 1) + timedelta(days=rng.randrange(0, 365 * 6))
    return r


def fmt_row(source: str, rid: int, r: dict) -> dict:
    d, g = r["dob"], r["gender"]
    if source == "clinic":
        return {"patient_id": rid, "first_name": r["first"].title(), "middle_name": r["middle"].title(),
                "last_name": r["last"].title(), "dob": d.isoformat() if d else "", "gender": g or "",
                "phone": f"+91 {r['phone'][:5]} {r['phone'][5:]}" if r["phone"] else "",
                "address": r["address"] or "", "member_id": r["member"] or "",
                "visit_date": r["record_date"].isoformat(), "true_entity_id": r["entity"]}
    if source == "lab":
        return {"lab_ref": rid, "patient_name": f"{r['last'].upper()}, {r['first'].title()}",
                "date_of_birth": d.strftime("%d/%m/%Y") if d else "",
                "sex": {"M": "Male", "F": "Female"}.get(g, ""), "mobile": r["phone"] or "",
                "addr": r["address"] or "", "insurance_no": f"XXXXXX{r['member'][-4:]}" if r["member"] else "",
                "collected_on": r["record_date"].strftime("%d/%m/%Y"), "true_entity_id": r["entity"]}
    if source == "pharmacy":
        addr = r["address"] or ""
        pin = addr.split()[-1] if addr else ""
        return {"rx_id": rid, "name": f"{r['first'].title()} {r['last'].title()}",
                "birth_date": d.strftime("%m-%d-%Y") if d else "", "gender": (g or "").lower(),
                "contact": r["phone"] or "", "address": " ".join(addr.split()[:-1]), "pincode": pin,
                "record_date": r["record_date"].isoformat(), "true_entity_id": r["entity"]}
    return {"member_ref": rid, "given_name": r["first"].upper(), "family_name": r["last"].upper(),
            "dob": f"{d.day:02d} {MONTHS[d.month - 1]} {d.year}" if d else "",
            "gender_code": {"M": 1, "F": 2}.get(g, ""), "phone_no": r["phone"] or "",
            "address_line": r["address"] or "", "member_number": r["member"] or "",
            "updated_at": r["record_date"].isoformat(), "true_entity_id": r["entity"]}


def generate(n_people: int, out_dir: Path, seed: int = 42, id_offset: int = 0) -> dict[str, int]:
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows: dict[str, list[dict]] = {s: [] for s in SOURCES}
    counters = {s: id_offset for s in SOURCES}
    people: list[dict] = []
    for pid in range(n_people):
        family = people[-1] if people and rng.random() < 0.03 else None
        people.append(make_person(pid + id_offset, rng, family))
    for p in people:
        n_records = rng.choices([1, 2, 3, 4, 5, 6], weights=[10, 15, 25, 25, 15, 10])[0]
        for _ in range(n_records):
            src = rng.choice(SOURCES)
            counters[src] += 1
            rows[src].append(fmt_row(src, counters[src], noisy(p, rng)))
    for src, data in rows.items():
        with open(out_dir / f"{src}.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(data[0].keys()))
            w.writeheader()
            w.writerows(data)
    return {s: len(v) for s, v in rows.items()}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--people", type=int, default=50_000)
    ap.add_argument("--out", default="data/raw/synthetic")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--id-offset", type=int, default=0, help="start record and entity ids here (for a late batch)")
    args = ap.parse_args()
    counts = generate(args.people, Path(args.out), args.seed, args.id_offset)
    print(f"wrote {sum(counts.values())} records: {counts}")
