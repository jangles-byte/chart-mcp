"""Invents demo data from nothing. No real records of any kind."""
import csv
import datetime as dt
import math
import random
import sys
from pathlib import Path


def shop(out, days=540, seed=4):
    r = random.Random(seed)
    stores = {"Harbor": (1.3, 41.88, -87.63, "Illinois"), "Mill Street": (1.0, 39.74, -104.99, "Colorado"), "Orchard": (.75, 47.61, -122.33, "Washington"),
              "Station": (1.15, 40.71, -74.0, "New York"), "Old Town": (.6, 29.95, -90.07, "Louisiana")}
    items = {"Espresso": (3.2, 9), "Latte": (4.8, 14), "Cold brew": (4.5, 7), "Tea": (3.0, 5), "Pastry": (3.9, 8), "Sandwich": (8.5, 4)}
    d0 = dt.date(2025, 1, 1)
    with open(out / "coffee_shops.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "store", "state", "lat", "lon", "item", "units", "price", "revenue", "temperature", "wait_minutes", "rating", "promo"])
        for i in range(days):
            d = d0 + dt.timedelta(days=i)
            temp = 12 + 12 * math.sin((i - 100) / 365 * 2 * math.pi) + r.gauss(0, 3)
            wk = [1, .95, .97, 1.02, 1.2, 1.45, 1.25][d.weekday()]
            lift = 1.35 if i >= 330 else 1.0          # planted: a lasting jump on day 330
            for s, (k, la, lo, stt) in stores.items():
                promo = r.random() < .12
                for it, (p, u) in items.items():
                    t = 1 + (.035 if it == "Cold brew" else -.012 if it in ("Latte", "Tea") else 0) * (temp - 12)
                    n = max(0, round(r.gauss(u * k * wk * max(.1, t) * (1.3 if promo else 1) * (lift if s == "Harbor" else 1), 1.6)))
                    if i == 200 and s == "Station":
                        n *= 5                          # planted: one very odd day
                    price = round(p * (.85 if promo else 1), 2)
                    wait = max(.5, r.gauss(2 + n * .18, 1))
                    w.writerow([d, s, stt, la, lo, it, n, price, round(n * price, 2), round(temp, 1), round(wait, 1), max(1, min(5, round(5 - wait * .28 + r.gauss(0, .5)))), "yes" if promo else "no"])


def trades(out, seed=9):
    r, p = random.Random(seed), 100.0
    with open(out / "made_up_prices.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "open", "high", "low", "close", "volume"])
        t = dt.datetime(2025, 3, 3)
        for i in range(700):
            o = p
            vol = .6 + .5 * abs(math.sin(i / 40))
            path = [o := o + r.gauss(.01, vol) for _ in range(6)]
            c = path[-1]
            w.writerow([t + dt.timedelta(hours=i), round(p, 2), round(max(path + [p]), 2), round(min(path + [p]), 2), round(c, 2), int(900 + 600 * vol + r.expovariate(1 / 400))])
            p = c


def countries(out, seed=2):
    r = random.Random(seed)
    names = "United States,Canada,Mexico,Brazil,Argentina,United Kingdom,France,Germany,Spain,Italy,Poland,Sweden,Norway,Turkey,Egypt,Nigeria,Kenya,South Africa,India,China,Japan,South Korea,Indonesia,Australia,New Zealand,Russia,Iran,Pakistan,Vietnam,Morocco".split(",")
    with open(out / "made_up_countries.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["country", "region_code", "score", "visitors", "growth"])
        for n in names:
            s = r.uniform(20, 95)
            w.writerow([n, r.choice("ABCD"), round(s, 1), int(s ** 2 * r.uniform(5, 60)), round(r.gauss(2, 3), 2)])


def moves(out, seed=5):
    r, places = random.Random(seed), ["Search", "Social", "Email", "Direct"]
    mid, end = ["Home page", "Product", "Pricing", "Blog"], ["Signed up", "Left", "Came back"]
    with open(out / "made_up_visits.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source", "page", "outcome", "device", "minutes", "chance", "signed_up"])
        for _ in range(3000):
            a = r.choices(places, [5, 3, 2, 2])[0]
            b = r.choices(mid, [4, 3, 2, 3 if a == "Social" else 1])[0]
            p = {"Pricing": .5, "Product": .35, "Home page": .15, "Blog": .08}[b] * (1.3 if a == "Email" else 1)
            q = min(.97, max(.02, r.gauss(p, .06)))
            hit = r.random() < p
            w.writerow([a, b, "Signed up" if hit else r.choices(end[1:], [3, 1])[0], r.choice(["phone", "phone", "laptop", "tablet"]), round(r.expovariate(1 / 4), 1), round(q, 3), int(hit)])


def clinic(out, seed=8):
    """Timed visits, targets, several yes/no columns, counties and trips: the kinds of column the other files don't have."""
    r = random.Random(seed)
    with open(out / "made_up_deliveries.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["left_at", "driver", "county_fips", "from_lat", "from_lon", "to_lat", "to_lon", "parcels", "target", "profit", "fragile", "express", "signed_for", "insured"])
        t, depots = dt.datetime(2026, 2, 2, 6), [(41.88, -87.63), (39.74, -104.99), (33.75, -84.39)]
        for _ in range(1500):
            t += dt.timedelta(minutes=r.expovariate(1 / 28))
            a, rush = r.choice(depots), t.hour in (8, 9, 17, 18)
            express = r.random() < (.6 if rush else .2)
            n = max(1, round(r.gauss(22 if rush else 12, 4)))
            w.writerow([t.isoformat(" ", "minutes"), r.choice(["Ada", "Bo", "Cy", "Dee"]), r.choice([17031, 8031, 13121, 17043, 8005, 13089, 48201, 6037, 36061, 53033]), a[0], a[1], round(a[0] + r.gauss(0, 3), 3), round(a[1] + r.gauss(0, 5), 3),
                        n, 15, round(r.gauss(n * 1.5 - 16, 12), 2), *("yes" if q else "no" for q in (r.random() < .25, express, r.random() < (.8 if express else .4), r.random() < .3))])


def weather(out, seed=6):
    """Wind from a compass direction, on the hour."""
    r, t = random.Random(seed), dt.datetime(2025, 10, 1)
    with open(out / "made_up_weather.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "station", "wind_direction", "wind_speed", "pressure", "humidity"])
        for i in range(2400):
            west = r.random() < .65
            d = (r.gauss(250, 28) if west else r.gauss(60, 45)) % 360
            p = 1012 + 8 * math.sin(i / 60) + r.gauss(0, 1.5)
            w.writerow([t + dt.timedelta(hours=i), r.choice(["Pier", "Ridge", "Airfield"]), round(d), round(max(0, r.gauss(16 if west else 8, 4)), 1), round(p, 1), None if r.random() < .06 else round(min(100, max(20, 70 - (p - 1012) * 2 + r.gauss(0, 8))))])


def members(out, seed=11):
    """Members who join, come back or don't, answer a survey, and get sorted by a pretend model."""
    r, d0, rows = random.Random(seed), dt.date(2025, 1, 1), []
    for m in range(420):
        start, loyal, club = r.randrange(330), r.betavariate(1.6, 2.4), r.choice(["North", "South", "Lakeside", "Uptown"])
        kind = "regular" if loyal > .55 else "now and then" if loyal > .25 else "one-off"
        t = start
        while t < 360:
            guess = kind if r.random() < .74 else r.choice(["regular", "now and then", "one-off"])
            mood = min(5, max(1, round(r.gauss(2.6 + 2 * loyal + (.5 if club == "Lakeside" else 0), 1))))
            rows.append([d0 + dt.timedelta(days=t), f"M{m:04d}", club, ["1 strongly disagree", "2 disagree", "3 neither", "4 agree", "5 strongly agree"][mood - 1], guess, kind, round(r.gauss(48, 14))])
            if r.random() > .45 + loyal * .52:
                break
            t += max(1, round(r.expovariate(1 / (40 - 26 * loyal))))
    rows.sort(key=lambda q: q[0])
    with open(out / "made_up_members.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["visited", "member_id", "club", "would_recommend", "predicted_type", "actual_type", "minutes"])
        w.writerows(rows)


def main(out=None):
    out = Path(out or Path(__file__).parent / "out")
    out.mkdir(parents=True, exist_ok=True)
    shop(out), trades(out), countries(out), moves(out), clinic(out), weather(out), members(out)
    print("wrote", ", ".join(sorted(p.name for p in out.glob("*.csv"))))


if __name__ == "__main__":
    main(*sys.argv[1:])
