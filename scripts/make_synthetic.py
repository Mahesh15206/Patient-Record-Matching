"""Generate ~200k synthetic patient records from 5 source systems, a late batch, and a separate truth file.

    python scripts/make_synthetic.py                      # -> data/raw/generated/
    python scripts/make_synthetic.py --people 2000 --out /tmp/small

No real people: names come from Faker's en_IN word lists, everything else is random. Same seed -> same bytes.

Output (all git-ignored, recreated by this script):
  sources/clinic.csv     first/middle/last, dob YYYY-MM-DD, "+91 98450 12345"
  sources/lab.csv        "LAST, First" in one field, dob DD/MM/YYYY, sex Male/Female, masked insurance no
  sources/pharmacy.csv   "First Last", dob MM-DD-YYYY, separate pincode
  sources/insurer.csv    UPPERCASE given/family, dob "03 Apr 1990", gender coded 1/2
  sources/hospital.jsonl 5th source (kickoff requirement): nested JSON, ISO datetimes, EXTRA FIELD email
  late_batch/<source>.*  records that arrive after the main load (kickoff requirement), same formats
  truth.csv              record_id, true_entity_id, household_id, source, is_late  (evaluation only)

People live in households, so lookalikes are realistic: twins (same surname, DOB, address and phone, different
first name, half with the same initial), families (same surname, address and landline, different DOB; some
sons share the father's first name), and namesakes (unrelated people with the same name and birth year). Records carry the noise listed in NOISE below.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from faker import Faker

SOURCES = ["clinic", "lab", "pharmacy", "insurer", "hospital"]
SOURCE_WEIGHTS = [24, 22, 22, 18, 14]
ID_COLUMN = {"clinic": "patient_id", "lab": "lab_ref", "pharmacy": "rx_id", "insurer": "member_ref", "hospital": "mrn"}
EXTENSION = {s: ".csv" for s in SOURCES} | {"hospital": ".jsonl"}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MAIN_START, LATE_CUTOFF, LATE_END = date(2019, 1, 1), date(2026, 7, 1), date(2026, 12, 1)

# Per-record noise probabilities (a record is one person's entry in one source system).
NOISE = {
    "typo_first": 0.12, "typo_last": 0.12, "nickname": 0.10, "initial_only": 0.04, "swap_names": 0.05,
    "dob_swap_day_month": 0.06, "dob_year_typo": 0.03, "dob_missing": 0.06, "gender_missing": 0.03,
    "phone_missing": 0.20, "address_missing": 0.12, "member_missing": 0.40, "email_missing": 0.35,
    "middle_dropped": 0.50, "sparse_record": 0.04,
}
NICKNAMES = {
    "william": "bill", "robert": "bob", "michael": "mike", "james": "jim", "thomas": "tom", "joseph": "joe",
    "elizabeth": "liz", "margaret": "maggie", "katherine": "kate", "daniel": "dan", "matthew": "matt",
    "anthony": "tony", "steven": "steve", "andrew": "andy", "rebecca": "becky", "susan": "sue",
    "abhishek": "abhi", "venkatesh": "venky", "deepak": "deepu", "chandrasekhar": "chandu",
}
EXTRA_FIRST_M = ["william", "robert", "michael", "james", "thomas", "joseph", "daniel", "matthew", "anthony",
                 "steven", "andrew", "abhishek", "venkatesh", "deepak", "chandrasekhar"]
EXTRA_FIRST_F = ["elizabeth", "margaret", "katherine", "rebecca", "susan"]
STREET_TYPES = ["road", "street", "nagar", "colony", "lane", "layout", "main road", "cross"]
ABBREV = {"road": "rd", "street": "st", "colony": "clny", "apartment": "apt", "main road": "main rd"}


@dataclass
class Person:
    entity: str
    household: str
    first: str
    middle: str
    last: str
    gender: str
    dob: date
    phone: str
    address: str
    member: str
    email: str
    old_address: str | None = None
    moved_on: date | None = None
    old_phone: str | None = None
    phone_changed_on: date | None = None
    records: list = field(default_factory=list)


class Generator:
    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        fk = Faker("en_IN")
        Faker.seed(seed)
        fk.seed_instance(seed)
        self.fk = fk
        pool = lambda f, n: sorted({f().lower().split()[0] for _ in range(n)})  # noqa: E731
        self.first_m = pool(fk.first_name_male, 30000) + EXTRA_FIRST_M
        self.first_f = pool(fk.first_name_female, 30000) + EXTRA_FIRST_F
        self.last = pool(fk.last_name, 30000)
        self.cities = sorted({fk.city().lower() for _ in range(3000)})
        # popular names are far more common than rare ones (Zipf-like), which creates realistic namesakes
        self.rng.shuffle(self.first_m), self.rng.shuffle(self.first_f), self.rng.shuffle(self.last)
        self.w_first_m = [1 / (i + 1) ** 0.9 for i in range(len(self.first_m))]
        self.w_first_f = [1 / (i + 1) ** 0.9 for i in range(len(self.first_f))]
        self.w_last = [1 / (i + 1) ** 0.8 for i in range(len(self.last))]
        self.counters = {s: 0 for s in SOURCES}
        self.n_people = 0

    # ---- people ----
    def first_name(self, gender: str) -> str:
        if gender == "M":
            return self.rng.choices(self.first_m, self.w_first_m)[0]
        return self.rng.choices(self.first_f, self.w_first_f)[0]

    def phone(self) -> str:
        return f"{self.rng.choice('6789')}{self.rng.randrange(10**8, 10**9)}"

    def address(self) -> str:
        street = f"{self.fk.last_name().lower()} {self.rng.choice(STREET_TYPES)}"
        return (f"{self.rng.randrange(1, 999)}, {street}, {self.rng.choice(self.cities)} "
                f"{self.rng.randrange(110001, 855999)}")

    def dob(self, lo_age: int = 8, hi_age: int = 90) -> date:
        return date(2026, 1, 1) - timedelta(days=self.rng.randrange(365 * lo_age + 1, 365 * hi_age))

    def person(self, household: str, **fixed) -> Person:
        self.n_people += 1
        gender = fixed.pop("gender", self.rng.choice("MF"))
        first = fixed.pop("first", self.first_name(gender))
        last = fixed.pop("last", self.rng.choices(self.last, self.w_last)[0])
        p = Person(
            entity=f"P{self.n_people:07d}", household=household, first=first,
            middle=self.rng.choice(["", "", "", "", "kumar", "devi", "lal", "rao", "k", "s", "m"]),
            last=last, gender=gender, dob=fixed.pop("dob", self.dob()), phone=fixed.pop("phone", self.phone()),
            address=fixed.pop("address", self.address()), member=f"{self.rng.randrange(10**11, 10**12)}",
            email="",
        )
        p.email = self.email(p)
        if self.rng.random() < 0.30:            # moved house: older records carry the old address
            p.old_address = self.address()
            p.moved_on = MAIN_START + timedelta(days=self.rng.randrange(200, 2400))
        if self.rng.random() < 0.15:            # changed mobile number
            p.old_phone = self.phone()
            p.phone_changed_on = MAIN_START + timedelta(days=self.rng.randrange(200, 2400))
        return p

    def email(self, p: Person) -> str:
        style = self.rng.random()
        user = (f"{p.first}.{p.last}" if style < 0.4 else f"{p.first}{p.dob.year % 100:02d}" if style < 0.7
                else f"{p.first[0]}{p.last}{self.rng.randrange(1, 999)}")
        return f"{user}@{self.rng.choice(['gmail.com', 'yahoo.co.in', 'outlook.com', 'rediffmail.com'])}"

    def households(self, n_people: int) -> list[Person]:
        people: list[Person] = []
        h = 0
        while len(people) < n_people:
            h += 1
            hid = f"H{h:07d}"
            kind = self.rng.random()
            if kind < 0.05:                      # twins: same surname, DOB, address, phone
                a = self.person(hid)
                b = self.person(hid, last=a.last, dob=a.dob, address=a.address, phone=a.phone,
                                gender=self.rng.choice([a.gender, "M", "F"]))
                same_initial = self.rng.random() < 0.5      # half of twins share a first initial
                for _ in range(500):                         # bounded: a rare initial may have no other name
                    if b.first != a.first and (not same_initial or b.first[0] == a.first[0]):
                        break
                    b.first = self.first_name(b.gender)
                while b.first == a.first:
                    b.first = self.first_name(b.gender)
                people += [a, b]
            elif kind < 0.25:                    # family at one address: shared surname, address, landline
                head = self.person(hid, dob=self.dob(30, 80))
                members = [head]
                for _ in range(self.rng.randint(1, 3)):
                    m = self.person(hid, last=head.last, address=head.address,
                                    phone=head.phone if self.rng.random() < 0.6 else self.phone(),
                                    dob=self.dob(8, 60))
                    if head.gender == "M" and m.gender == "M" and self.rng.random() < 0.15:
                        m.first = head.first               # "junior": same name as the father
                    else:
                        while m.first in {x.first for x in members}:
                            m.first = self.first_name(m.gender)
                    members.append(m)
                people += members
            elif kind < 0.28 and people:         # namesake: same name and birth year, unrelated person
                other = self.rng.choice(people[-500:])
                same_year = date(other.dob.year, self.rng.randint(1, 12), self.rng.randint(1, 28))
                people.append(self.person(hid, first=other.first, last=other.last, gender=other.gender,
                                          dob=same_year))
            else:
                people.append(self.person(hid))
        return people

    # ---- records ----
    def typo(self, s: str) -> str:
        if len(s) < 4:
            return s
        i = self.rng.randrange(1, len(s) - 1)
        op = self.rng.random()
        if op < 0.33:
            return s[:i] + s[i + 1:]
        if op < 0.66:
            return s[:i] + self.rng.choice("aeiourstnlmhy") + s[i + 1:]
        return s[:i - 1] + s[i] + s[i - 1] + s[i + 1:]

    def noisy(self, p: Person, when: date) -> dict:
        r, n = self.rng.random, NOISE
        first, last, middle = p.first, p.last, p.middle
        if r() < n["nickname"] and first in NICKNAMES:
            first = NICKNAMES[first]
        if r() < n["typo_first"]:
            first = self.typo(first)
        if r() < n["typo_last"]:
            last = self.typo(last)
        if r() < n["initial_only"]:
            first = first[0]
        if r() < n["middle_dropped"]:
            middle = ""
        if r() < n["swap_names"]:
            first, last = last, first
        dob: date | None = p.dob
        if r() < n["dob_swap_day_month"] and dob.day <= 12:
            dob = date(dob.year, dob.day, dob.month)
        if r() < n["dob_year_typo"]:
            dob = date(dob.year + self.rng.choice([-1, 1]), dob.month, min(dob.day, 28))
        if r() < n["dob_missing"]:
            dob = None
        address = p.old_address if p.old_address and when < p.moved_on else p.address
        phone = p.old_phone if p.old_phone and when < p.phone_changed_on else p.phone
        if r() < n["sparse_record"]:              # walk-in record: little more than a name
            dob, phone, address = (dob if r() < 0.3 else None), None, None
        return {
            "first": first, "middle": middle, "last": last, "dob": dob,
            "gender": None if r() < n["gender_missing"] else p.gender,
            "phone": None if r() < n["phone_missing"] else phone,
            "address": None if r() < n["address_missing"] else address,
            "member": None if r() < n["member_missing"] else p.member,
            "email": None if r() < n["email_missing"] else p.email, "when": when,
        }

    def row(self, source: str, rid: str, x: dict) -> dict | str:
        d, g, ph, addr = x["dob"], x["gender"], x["phone"], x["address"]
        title = lambda s: s.title() if s else ""  # noqa: E731
        if source == "clinic":
            return {"patient_id": rid, "first_name": title(x["first"]), "middle_name": title(x["middle"]),
                    "last_name": title(x["last"]), "dob": d.isoformat() if d else "", "gender": g or "",
                    "phone": f"+91 {ph[:5]} {ph[5:]}" if ph else "",
                    "address": addr or "", "member_id": x["member"] or "", "visit_date": x["when"].isoformat()}
        if source == "lab":
            return {"lab_ref": rid, "patient_name": f"{x['last'].upper()}, {title(x['first'])}",
                    "date_of_birth": d.strftime("%d/%m/%Y") if d else "",
                    "sex": {"M": "Male", "F": "Female"}.get(g, ""), "mobile": ph or "",
                    "addr": addr or "", "insurance_no": f"XXXXXXXX{x['member'][-4:]}" if x["member"] else "",
                    "collected_on": x["when"].strftime("%d/%m/%Y")}
        if source == "pharmacy":
            line, pin = (addr.rsplit(" ", 1) if addr else ("", ""))
            for full, short in ABBREV.items():
                line = line.replace(full, short)
            return {"rx_id": rid, "name": f"{title(x['first'])} {title(x['last'])}",
                    "birth_date": d.strftime("%m-%d-%Y") if d else "", "gender": (g or "").lower(),
                    "contact": ph or "", "address": line, "pincode": pin, "record_date": x["when"].isoformat()}
        if source == "insurer":
            return {"member_ref": rid, "given_name": x["first"].upper(), "family_name": x["last"].upper(),
                    "dob": f"{d.day:02d} {MONTHS[d.month - 1]} {d.year}" if d else "",
                    "gender_code": {"M": "1", "F": "2"}.get(g, ""), "phone_no": ph or "",
                    "address_line": addr or "", "member_number": x["member"] or "",
                    "updated_at": x["when"].isoformat()}
        line, pin = (addr.rsplit(" ", 1) if addr else (None, None))
        return json.dumps({
            "mrn": rid,
            "patient": {"name": {"given": title(x["first"]), "family": title(x["last"])},
                        "birthDate": f"{d.isoformat()}T00:00:00" if d else None,
                        "sex": {"M": "male", "F": "female"}.get(g)},
            "contact": {"mobile": f"+91-{ph[:5]}-{ph[5:]}" if ph else None, "email": x["email"]},
            "address": {"line": line, "pin": pin},
            "insurance": {"memberId": x["member"]},
            "admittedOn": f"{x['when'].isoformat()}T{self.rng.randrange(0, 24):02d}:00:00",
        }, ensure_ascii=False)

    def add_records(self, p: Person, n: int, start: date, end: date, late: bool, out: dict, truth: list) -> None:
        span = (end - start).days
        for _ in range(n):
            source = self.rng.choices(SOURCES, SOURCE_WEIGHTS)[0]
            self.counters[source] += 1
            prefix = {"clinic": "C", "lab": "L", "pharmacy": "RX", "insurer": "M", "hospital": "H"}[source]
            rid = f"{prefix}{self.counters[source]:07d}"
            out[source].append(self.row(source, rid, self.noisy(p, start + timedelta(days=self.rng.randrange(span)))))
            truth.append((f"{source}:{rid}", p.entity, p.household, source, int(late)))


def _write(folder: Path, rows: dict) -> dict[str, int]:
    folder.mkdir(parents=True, exist_ok=True)
    for source, data in rows.items():
        path = folder / f"{source}{EXTENSION[source]}"
        if source == "hospital":
            path.write_text("".join(line + "\n" for line in data), encoding="utf-8")
        else:
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(data[0].keys()))
                w.writeheader()
                w.writerows(data)
    return {s: len(v) for s, v in rows.items()}


def generate(n_people: int, out_dir: Path, seed: int = 42, late_fraction: float = 0.03) -> dict:
    """Write sources/, late_batch/ and truth.csv under out_dir. Returns record counts."""
    gen = Generator(seed)
    people = gen.households(n_people)
    main: dict[str, list] = {s: [] for s in SOURCES}
    late: dict[str, list] = {s: [] for s in SOURCES}
    truth: list[tuple] = []
    for p in people:
        n = gen.rng.choices([1, 2, 3, 4, 5, 6, 7], weights=[8, 14, 22, 24, 16, 10, 6])[0]
        gen.add_records(p, n, MAIN_START, LATE_CUTOFF, False, main, truth)
    # late batch: new visits of existing patients, plus patients never seen before
    for p in gen.rng.sample(people, int(len(people) * late_fraction)):
        gen.add_records(p, gen.rng.randint(1, 2), LATE_CUTOFF, LATE_END, True, late, truth)
    newcomers = gen.households(int(n_people * late_fraction / 3))
    for p in newcomers:
        p.household = "L" + p.household
        gen.add_records(p, gen.rng.randint(1, 3), LATE_CUTOFF, LATE_END, True, late, truth)

    counts = {"main": _write(out_dir / "sources", main), "late_batch": _write(out_dir / "late_batch", late)}
    with open(out_dir / "truth.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["record_id", "true_entity_id", "household_id", "source", "is_late"])
        w.writerows(truth)
    counts["people"] = len(people) + len(newcomers)
    counts["households"] = len({p.household for p in people + newcomers})
    return counts


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--people", type=int, default=52_000, help="~52k people -> ~200k main records")
    ap.add_argument("--out", default="data/raw/generated")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    c = generate(args.people, Path(args.out), args.seed)
    print(f"main: {sum(c['main'].values())} records {c['main']}")
    print(f"late batch: {sum(c['late_batch'].values())} records {c['late_batch']}")
    print(f"people: {c['people']}, households: {c['households']}")
