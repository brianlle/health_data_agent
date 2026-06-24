"""
setup_db.py — Builds a small SQLite database of synthetic global health data.

Schema (five tables covering demographics, disease burden, interventions,
and health facility data):

  countries(iso_code, country_name, region, sub_region, income_group)

  health_indicators(country_code, year, indicator, value, unit)
    — disease burden + headline indicators, long-format

  demographics(country_code, year, population_total, population_urban_pct,
               median_age_years, fertility_rate)
    — population + age structure

  interventions(intervention_id, country_code, intervention_name,
                intervention_type, target_condition, start_year, end_year,
                coverage_pct, funding_source)
    — vaccination campaigns, screening programs, treatment initiatives

  health_facilities(country_code, year, facility_type, count,
                    beds_per_10k, physicians_per_10k)
    — capacity by country and facility type

Indicators in health_indicators:
  - malaria_mortality_per_100k
  - dtp3_vaccination_coverage_pct
  - measles_vaccination_coverage_pct
  - health_spending_per_capita_usd
  - maternal_mortality_per_100k
  - life_expectancy_years
  - under5_mortality_per_1k

The numbers are synthetic but follow plausible regional patterns and trends.
This is NOT real data — see source attribution in setup_db output.
"""

import sqlite3
import random
from pathlib import Path

random.seed(42)

DB_PATH = Path(__file__).parent / "health.db"


# ----------------------------------------------------------------------
# Country reference data (20 countries across diverse regions / income groups)
# ----------------------------------------------------------------------
COUNTRIES = [
    # (iso, name, region, sub_region, income_group)
    ("NGA", "Nigeria",        "Africa",  "Sub-Saharan Africa", "Lower-middle"),
    ("KEN", "Kenya",          "Africa",  "Sub-Saharan Africa", "Lower-middle"),
    ("ETH", "Ethiopia",       "Africa",  "Sub-Saharan Africa", "Low"),
    ("ZAF", "South Africa",   "Africa",  "Sub-Saharan Africa", "Upper-middle"),
    ("UGA", "Uganda",         "Africa",  "Sub-Saharan Africa", "Low"),
    ("IND", "India",          "Asia",    "Southern Asia",      "Lower-middle"),
    ("PAK", "Pakistan",       "Asia",    "Southern Asia",      "Lower-middle"),
    ("BGD", "Bangladesh",     "Asia",    "Southern Asia",      "Lower-middle"),
    ("IDN", "Indonesia",      "Asia",    "Southeast Asia",     "Upper-middle"),
    ("VNM", "Vietnam",        "Asia",    "Southeast Asia",     "Lower-middle"),
    ("THA", "Thailand",       "Asia",    "Southeast Asia",     "Upper-middle"),
    ("PHL", "Philippines",    "Asia",    "Southeast Asia",     "Lower-middle"),
    ("BRA", "Brazil",         "Americas","South America",      "Upper-middle"),
    ("MEX", "Mexico",         "Americas","Central America",    "Upper-middle"),
    ("PER", "Peru",           "Americas","South America",      "Upper-middle"),
    ("USA", "United States",  "Americas","North America",      "High"),
    ("GBR", "United Kingdom", "Europe",  "Northern Europe",    "High"),
    ("DEU", "Germany",        "Europe",  "Western Europe",     "High"),
    ("FRA", "France",         "Europe",  "Western Europe",     "High"),
    ("JPN", "Japan",          "Asia",    "Eastern Asia",       "High"),
]

YEARS = list(range(2010, 2026))


# ----------------------------------------------------------------------
# Indicator generation
# Each indicator has a per-country baseline + year-over-year trend +
# small noise. Patterns chosen to be plausible: malaria is high in SSA
# and falling; vaccination is rising globally; health spending differs
# dramatically by income group.
# ----------------------------------------------------------------------

def _malaria_baseline(country):
    iso, _, region, _, income = country
    if region != "Africa":
        return 0.5  # near-zero baseline outside Africa
    if income == "Low":
        return 95.0
    return 55.0   # lower-middle/upper-middle Africa


def _vaccination_baseline(country, vaccine):
    _, _, _, _, income = country
    base = {"High": 95, "Upper-middle": 88, "Lower-middle": 78, "Low": 65}[income]
    return base + (3 if vaccine == "dtp3" else -2)   # measles slightly lower


def _spending_baseline(country):
    _, _, _, _, income = country
    return {"High": 4500, "Upper-middle": 900, "Lower-middle": 200, "Low": 60}[income]


def _maternal_baseline(country):
    _, _, _, _, income = country
    return {"High": 8, "Upper-middle": 60, "Lower-middle": 180, "Low": 480}[income]


def _life_expectancy_baseline(country):
    _, _, _, _, income = country
    return {"High": 81, "Upper-middle": 75, "Lower-middle": 69, "Low": 63}[income]


def _under5_mortality_baseline(country):
    _, _, _, _, income = country
    return {"High": 4, "Upper-middle": 14, "Lower-middle": 38, "Low": 70}[income]


def generate_rows():
    """Yield (country_code, year, indicator, value, unit) rows."""
    for country in COUNTRIES:
        iso = country[0]
        for year_idx, year in enumerate(YEARS):
            # Time fraction from 0 (2010) to 1 (2024) for trend modeling
            t = year_idx / (len(YEARS) - 1)

            # Malaria mortality: declining
            base = _malaria_baseline(country)
            value = max(0.1, base * (1 - 0.55 * t) + random.gauss(0, base * 0.04))
            yield (iso, year, "malaria_mortality_per_100k", round(value, 2), "per_100k")

            # DTP3 vaccination coverage: rising
            base = _vaccination_baseline(country, "dtp3")
            value = min(99.0, base + 10 * t + random.gauss(0, 1.5))
            yield (iso, year, "dtp3_vaccination_coverage_pct", round(value, 1), "percent")

            # Measles vaccination coverage: rising
            base = _vaccination_baseline(country, "measles")
            value = min(99.0, base + 9 * t + random.gauss(0, 1.5))
            yield (iso, year, "measles_vaccination_coverage_pct", round(value, 1), "percent")

            # Health spending per capita: rising (faster in growing economies)
            base = _spending_baseline(country)
            growth = 1 + (0.7 if country[4] in ("Lower-middle", "Upper-middle") else 0.35) * t
            value = base * growth * (1 + random.gauss(0, 0.04))
            yield (iso, year, "health_spending_per_capita_usd", round(value, 0), "usd")

            # Maternal mortality: declining
            base = _maternal_baseline(country)
            value = max(2, base * (1 - 0.45 * t) + random.gauss(0, base * 0.05))
            yield (iso, year, "maternal_mortality_per_100k", round(value, 1), "per_100k_live_births")

            # Life expectancy: slowly rising
            base = _life_expectancy_baseline(country)
            value = base + 2.5 * t + random.gauss(0, 0.3)
            yield (iso, year, "life_expectancy_years", round(value, 1), "years")

            # Under-5 mortality: declining
            base = _under5_mortality_baseline(country)
            value = max(2, base * (1 - 0.50 * t) + random.gauss(0, base * 0.05))
            yield (iso, year, "under5_mortality_per_1k", round(value, 1), "per_1k_live_births")


# ----------------------------------------------------------------------
# Demographics — population + age structure
# ----------------------------------------------------------------------
def _population_baseline(country):
    iso = country[0]
    # Rough order-of-magnitude population baselines (2010), in millions
    pop = {
        "IND": 1230, "USA": 309, "IDN": 240, "BRA": 195, "PAK": 178,
        "NGA": 159, "BGD": 152, "JPN": 128, "MEX": 114, "PHL": 93,
        "ETH": 87,  "VNM": 87,  "DEU": 81,  "THA": 67,  "FRA": 65,
        "GBR": 63,  "ZAF": 51,  "KEN": 41,  "UGA": 33,  "PER": 29,
    }.get(iso, 50)
    return pop * 1_000_000


def _urban_baseline(country):
    _, _, _, _, income = country
    return {"High": 80, "Upper-middle": 65, "Lower-middle": 45, "Low": 25}[income]


def _median_age_baseline(country):
    _, _, _, _, income = country
    return {"High": 41, "Upper-middle": 31, "Lower-middle": 25, "Low": 20}[income]


def _fertility_baseline(country):
    _, _, _, _, income = country
    return {"High": 1.6, "Upper-middle": 2.1, "Lower-middle": 2.9, "Low": 4.5}[income]


def generate_demographics():
    """Yield (country_code, year, pop_total, pop_urban_pct, median_age, fertility)."""
    for country in COUNTRIES:
        iso = country[0]
        base_pop = _population_baseline(country)
        for year_idx, year in enumerate(YEARS):
            t = year_idx / (len(YEARS) - 1)
            # Population grows ~1.5%/year in LMICs, ~0.3%/year in HICs
            growth_rate = 1.5 if country[4] in ("Lower-middle", "Low") else 0.3
            pop = int(base_pop * (1 + growth_rate / 100) ** year_idx)
            urban = min(95, _urban_baseline(country) + 12 * t + random.gauss(0, 1))
            age = _median_age_baseline(country) + 3 * t + random.gauss(0, 0.3)
            fertility = max(1.2, _fertility_baseline(country) - 0.7 * t + random.gauss(0, 0.1))
            yield (iso, year, pop, round(urban, 1), round(age, 1), round(fertility, 2))


# ----------------------------------------------------------------------
# Interventions — selected vaccination / screening / treatment campaigns
# ----------------------------------------------------------------------
INTERVENTION_TEMPLATES = [
    # (name, type, target_condition, funding_source, base_coverage)
    ("Routine DTP3 immunization",       "vaccination", "DTP",          "national",  85),
    ("Measles vaccination campaign",     "vaccination", "Measles",      "WHO",       80),
    ("BCG vaccination at birth",         "vaccination", "Tuberculosis", "national",  88),
    ("Insecticide-treated bednet dist.", "prevention",  "Malaria",      "Global Fund", 65),
    ("Antiretroviral therapy program",   "treatment",   "HIV/AIDS",     "PEPFAR",    72),
    ("Cervical cancer screening",        "screening",   "Cervical cancer", "national", 45),
    ("Hypertension management program",  "treatment",   "Hypertension", "national",  55),
    ("Newborn screening program",        "screening",   "Congenital disorders", "national", 60),
]


def generate_interventions():
    """Yield interventions — not every country has every intervention."""
    intervention_id = 1
    for country in COUNTRIES:
        iso, _, _, _, income = country
        # Each country has 4-6 interventions
        n = random.randint(4, 6)
        chosen = random.sample(INTERVENTION_TEMPLATES, n)
        for (name, itype, condition, funder, base_coverage) in chosen:
            # Income shifts both coverage and funding source
            coverage_adj = {"High": 15, "Upper-middle": 5, "Lower-middle": -3, "Low": -12}[income]
            coverage = max(20, min(99, base_coverage + coverage_adj + random.gauss(0, 4)))
            # HICs more likely to fund their own programs
            if income == "High" and funder in ("WHO", "Global Fund", "PEPFAR"):
                funder = "national"
            start_year = random.choice([2010, 2012, 2014, 2016, 2018])
            end_year = None  # most are still active
            yield (
                intervention_id, iso, name, itype, condition,
                start_year, end_year, round(coverage, 1), funder,
            )
            intervention_id += 1


# ----------------------------------------------------------------------
# Health facilities — capacity by country, year, and facility type
# ----------------------------------------------------------------------
FACILITY_TYPES = ["hospital", "clinic", "health_post"]


def _facility_baseline(country, facility_type):
    """Approximate facilities per million population, by income group."""
    _, _, _, _, income = country
    if facility_type == "hospital":
        per_million = {"High": 30, "Upper-middle": 18, "Lower-middle": 8, "Low": 3}[income]
    elif facility_type == "clinic":
        per_million = {"High": 120, "Upper-middle": 80, "Lower-middle": 50, "Low": 25}[income]
    else:   # health_post
        per_million = {"High": 0, "Upper-middle": 30, "Lower-middle": 80, "Low": 110}[income]
    return per_million


def _beds_baseline(country):
    _, _, _, _, income = country
    return {"High": 55, "Upper-middle": 28, "Lower-middle": 12, "Low": 7}[income]


def _physicians_baseline(country):
    _, _, _, _, income = country
    return {"High": 40, "Upper-middle": 22, "Lower-middle": 8, "Low": 2}[income]


def generate_facilities():
    """Yield (country_code, year, facility_type, count, beds_per_10k, physicians_per_10k)."""
    # Approximate population (millions) for facility counts
    pop_millions = {
        "IND": 1300, "USA": 330, "IDN": 270, "BRA": 215, "PAK": 220,
        "NGA": 215, "BGD": 165, "JPN": 125, "MEX": 130, "PHL": 110,
        "ETH": 120, "VNM": 100, "DEU": 84,  "THA": 70,  "FRA": 67,
        "GBR": 67,  "ZAF": 60,  "KEN": 54,  "UGA": 47,  "PER": 33,
    }
    for country in COUNTRIES:
        iso = country[0]
        pop_m = pop_millions.get(iso, 50)
        for year in YEARS:
            for ftype in FACILITY_TYPES:
                per_million = _facility_baseline(country, ftype)
                count = max(0, int(per_million * pop_m + random.gauss(0, per_million * pop_m * 0.05)))
                beds = max(2, _beds_baseline(country) + random.gauss(0, 2))
                phys = max(0.5, _physicians_baseline(country) + random.gauss(0, 1.5))
                yield (iso, year, ftype, count, round(beds, 1), round(phys, 1))


# ----------------------------------------------------------------------
# Build the database
# ----------------------------------------------------------------------
def build():
    if DB_PATH.exists():
        DB_PATH.unlink()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE countries (
            iso_code     TEXT PRIMARY KEY,
            country_name TEXT NOT NULL,
            region       TEXT NOT NULL,
            sub_region   TEXT NOT NULL,
            income_group TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE health_indicators (
            country_code TEXT NOT NULL,
            year         INTEGER NOT NULL,
            indicator    TEXT NOT NULL,
            value        REAL NOT NULL,
            unit         TEXT NOT NULL,
            PRIMARY KEY (country_code, year, indicator),
            FOREIGN KEY (country_code) REFERENCES countries(iso_code)
        )
    """)
    cur.execute("CREATE INDEX idx_indicator ON health_indicators(indicator)")
    cur.execute("CREATE INDEX idx_year ON health_indicators(year)")

    cur.execute("""
        CREATE TABLE demographics (
            country_code        TEXT NOT NULL,
            year                INTEGER NOT NULL,
            population_total    INTEGER NOT NULL,
            population_urban_pct REAL NOT NULL,
            median_age_years    REAL NOT NULL,
            fertility_rate      REAL NOT NULL,
            PRIMARY KEY (country_code, year),
            FOREIGN KEY (country_code) REFERENCES countries(iso_code)
        )
    """)

    cur.execute("""
        CREATE TABLE interventions (
            intervention_id   INTEGER PRIMARY KEY,
            country_code      TEXT NOT NULL,
            intervention_name TEXT NOT NULL,
            intervention_type TEXT NOT NULL,
            target_condition  TEXT NOT NULL,
            start_year        INTEGER NOT NULL,
            end_year          INTEGER,
            coverage_pct      REAL NOT NULL,
            funding_source    TEXT NOT NULL,
            FOREIGN KEY (country_code) REFERENCES countries(iso_code)
        )
    """)
    cur.execute("CREATE INDEX idx_interv_country ON interventions(country_code)")
    cur.execute("CREATE INDEX idx_interv_type ON interventions(intervention_type)")

    cur.execute("""
        CREATE TABLE health_facilities (
            country_code         TEXT NOT NULL,
            year                 INTEGER NOT NULL,
            facility_type        TEXT NOT NULL,
            count                INTEGER NOT NULL,
            beds_per_10k         REAL NOT NULL,
            physicians_per_10k   REAL NOT NULL,
            PRIMARY KEY (country_code, year, facility_type),
            FOREIGN KEY (country_code) REFERENCES countries(iso_code)
        )
    """)

    cur.executemany(
        "INSERT INTO countries VALUES (?,?,?,?,?)", COUNTRIES
    )
    cur.executemany(
        "INSERT INTO health_indicators VALUES (?,?,?,?,?)",
        list(generate_rows()),
    )
    cur.executemany(
        "INSERT INTO demographics VALUES (?,?,?,?,?,?)",
        list(generate_demographics()),
    )
    cur.executemany(
        "INSERT INTO interventions VALUES (?,?,?,?,?,?,?,?,?)",
        list(generate_interventions()),
    )
    cur.executemany(
        "INSERT INTO health_facilities VALUES (?,?,?,?,?,?)",
        list(generate_facilities()),
    )

    conn.commit()

    n_countries = cur.execute("SELECT COUNT(*) FROM countries").fetchone()[0]
    n_indicators_rows = cur.execute("SELECT COUNT(*) FROM health_indicators").fetchone()[0]
    n_demographics = cur.execute("SELECT COUNT(*) FROM demographics").fetchone()[0]
    n_interventions = cur.execute("SELECT COUNT(*) FROM interventions").fetchone()[0]
    n_facilities = cur.execute("SELECT COUNT(*) FROM health_facilities").fetchone()[0]
    n_indicators = cur.execute(
        "SELECT COUNT(DISTINCT indicator) FROM health_indicators"
    ).fetchone()[0]

    print(f"Built {DB_PATH}")
    print(f"  countries:           {n_countries}")
    print(f"  health_indicators:   {n_indicators_rows:,} rows ({n_indicators} distinct indicators)")
    print(f"  demographics:        {n_demographics:,} rows")
    print(f"  interventions:       {n_interventions:,} rows")
    print(f"  health_facilities:   {n_facilities:,} rows")
    print(f"  years covered:       {min(YEARS)}–{max(YEARS)}")
    print()
    print("NOTE: Data is SYNTHETIC for demo purposes only. Patterns are")
    print("      directionally realistic but values should not be used")
    print("      for any actual analysis.")

    conn.close()


if __name__ == "__main__":
    build()
