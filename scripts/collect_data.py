#!/usr/bin/env python3
"""
scripts/collect_data.py
Standalone data collection script.
Runs one or more ingestion cycles from the CPCB API.
Run: python scripts/collect_data.py
     python scripts/collect_data.py --state "Delhi" --city "Delhi"
     python scripts/collect_data.py --loop --interval 30
"""

import sys
import os
import argparse
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.database import init_database
from data.ingestion import run_ingestion
from utils.logging_config import setup_logging

setup_logging()


def main():
    parser = argparse.ArgumentParser(description="Bharat Air Intelligence — Data Collector")
    parser.add_argument("--state", help="Filter by state name", default=None)
    parser.add_argument("--city",  help="Filter by city name",  default=None)
    parser.add_argument("--loop",  action="store_true", help="Run continuously")
    parser.add_argument("--interval", type=int, default=30, help="Minutes between runs (default 30)")
    args = parser.parse_args()

    print("Initialising database…")
    init_database()

    while True:
        print(f"\n{'='*50}")
        from datetime import datetime
        print(f"Collection run at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC")
        print(f"State filter: {args.state or 'All'} | City filter: {args.city or 'All'}")
        print(f"{'='*50}")

        result = run_ingestion(state=args.state, city=args.city)

        print(f"Status:      {result.status}")
        print(f"Fetched:     {result.total_fetched}")
        print(f"New records: {result.new_records}")
        print(f"Duplicates:  {result.duplicate_records}")
        print(f"Invalid:     {result.invalid_records}")
        if result.error:
            print(f"Error:       {result.error}")

        if not args.loop:
            break

        print(f"\nNext collection in {args.interval} minutes…  (Ctrl+C to stop)")
        time.sleep(args.interval * 60)


if __name__ == "__main__":
    main()
