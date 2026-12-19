#!/usr/bin/env python3
"""
scripts/verify_cpcb_api.py
Quick standalone script to verify CPCB API connectivity and show schema.
Run: python scripts/verify_cpcb_api.py
"""

import sys
import os

# Allow importing from project root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from integrations.cpcb_client import CPCBClient
from config.settings import CPCB_API_KEY, masked_key


def main():
    print("=" * 60)
    print("Bharat Air Intelligence — CPCB API Verification")
    print("=" * 60)

    if not CPCB_API_KEY:
        print("❌ DATA_GOV_API_KEY is not set in .env")
        print("   Copy .env.example to .env and add your key.")
        sys.exit(1)

    print(f"API Key: {masked_key(CPCB_API_KEY)}")
    print("Running health check…\n")

    client = CPCBClient()
    status = client.health_check()

    print(f"Connected:      {'✅' if status.connected else '❌'} {status.connected}")
    print(f"Authenticated:  {'✅' if status.authenticated else '❌'} {status.authenticated}")
    print(f"Response Time:  {status.response_time_ms:.0f}ms")
    print(f"Records in API: {status.records_available:,}")
    print(f"Checked At:     {status.checked_at}")

    if status.error_message:
        print(f"\n⚠️  Error: {status.error_message}")

    if status.fields_discovered:
        print(f"\nFields discovered in API response:")
        for field in status.fields_discovered:
            print(f"  - {field}")

    if status.authenticated:
        print("\nFetching sample records…")
        samples, err = client.fetch_sample(5)
        if err:
            print(f"⚠️  Sample fetch error: {err}")
        else:
            print(f"\nSample record (first of {len(samples)}):")
            if samples:
                for k, v in samples[0].items():
                    if not k.startswith("_"):
                        print(f"  {k}: {v}")

    client.close()
    print("\n" + "=" * 60)
    print("Verification complete.")


if __name__ == "__main__":
    main()
