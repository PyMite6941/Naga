# Normal Python. Change it, and run the program again
import csv
import statistics
from pathlib import Path

DATA = Path("data/weather.csv")


def months():
    with DATA.open(encoding="utf-8", newline="") as file:
        return [{"month": row["month"], "rain": float(row["rain"]), "sun": float(row["sun"])} for row in csv.DictReader(file)]


def summary(column):
    numbers = [row[column] for row in months()]
    return {"average": statistics.mean(numbers), "middle": statistics.median(numbers), "spread": statistics.stdev(numbers)}
