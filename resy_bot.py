#!/usr/bin/env python3
"""
Resy Auto-Booking Bot

Automatically books a restaurant reservation on Resy at a scheduled time.
Useful for sniping hard-to-get reservations the moment they become available.

Usage:
    1. Fill in config.json with your credentials and booking details.
    2. Run: python3 resy_bot.py
    3. The bot will wait until the configured snipe time and attempt to book.
"""

import json
import sys
import time
from datetime import datetime, timezone, timedelta
from urllib.parse import urlencode

try:
    import requests
except ImportError:
    print("ERROR: 'requests' library is required. Install it with: pip install requests")
    sys.exit(1)

CONFIG_FILE = "config.json"

BASE_URL = "https://api.resy.com"
FIND_URL = f"{BASE_URL}/4/find"
DETAILS_URL = f"{BASE_URL}/3/details"
BOOK_URL = f"{BASE_URL}/3/book"

PACIFIC = timezone(timedelta(hours=-7))  # PDT (March = daylight saving time)


def load_config():
    try:
        with open(CONFIG_FILE) as f:
            config = json.load(f)
    except FileNotFoundError:
        print(f"ERROR: {CONFIG_FILE} not found. Copy config.example.json and fill in your details.")
        sys.exit(1)

    required = ["api_key", "auth_token", "venue_id", "date", "party_size", "preferred_times"]
    missing = [k for k in required if not config.get(k)]
    if missing:
        print(f"ERROR: Missing required config fields: {', '.join(missing)}")
        sys.exit(1)

    return config


def get_headers(config):
    return {
        "Authorization": f'ResyAPI api_key="{config["api_key"]}"',
        "x-resy-auth-token": config["auth_token"],
        "Origin": "https://widgets.resy.com",
        "Referer": "https://widgets.resy.com/",
    }


def find_reservations(config):
    """Step 1: Find available reservation slots for the venue."""
    params = {
        "lat": 0,
        "long": 0,
        "day": config["date"],
        "party_size": config["party_size"],
        "venue_id": config["venue_id"],
    }
    headers = get_headers(config)
    resp = requests.get(FIND_URL, params=params, headers=headers, timeout=10)
    resp.raise_for_status()
    return resp.json()


def pick_best_slot(find_data, preferred_times):
    """Select the best matching slot from available results based on preferred times."""
    results = find_data.get("results", {})
    venues = results.get("venues", [])
    if not venues:
        return None

    # Collect all available slots across venues
    all_slots = []
    for venue in venues:
        slots = venue.get("slots", [])
        all_slots.extend(slots)

    if not all_slots:
        return None

    # Try to match preferred times in priority order
    for pref_time in preferred_times:
        for slot in all_slots:
            slot_config = slot.get("config", {})
            slot_time = slot_config.get("time_slot", "")
            slot_type = slot_config.get("type", "")
            # Match by time prefix (e.g., "19:00" matches "19:00:00")
            if slot_time.startswith(pref_time):
                print(f"  Matched preferred time: {slot_time} (type: {slot_type})")
                return slot

    # If no preferred time matches, take the first available slot
    first = all_slots[0]
    slot_config = first.get("config", {})
    print(f"  No preferred time match. Using first available: {slot_config.get('time_slot', '?')}")
    return first


def get_details(config, slot):
    """Step 2: Get booking details and the book_token for a specific slot."""
    slot_config = slot.get("config", {})
    config_id = slot_config.get("id") or slot_config.get("token", {}).get("config_id")

    if not config_id:
        # Try to extract config_id from the token
        token = slot_config.get("token")
        if isinstance(token, str):
            config_id = token
        else:
            print("ERROR: Could not extract config_id from slot data.")
            print(f"  Slot config keys: {list(slot_config.keys())}")
            return None

    params = {
        "config_id": config_id,
        "day": config["date"],
        "party_size": config["party_size"],
    }
    headers = get_headers(config)
    resp = requests.get(DETAILS_URL, params=params, headers=headers, timeout=10)
    resp.raise_for_status()
    return resp.json()


def extract_book_token(details_data):
    """Extract the book_token from the details response."""
    book_token = details_data.get("book_token", {})
    if isinstance(book_token, dict):
        return book_token.get("value")
    return book_token


def extract_payment_method_id(details_data):
    """Extract payment method ID from the details response."""
    user = details_data.get("user", {})
    payment_methods = user.get("payment_methods", [])
    if payment_methods:
        return payment_methods[0].get("id")
    return None


def book_reservation(config, book_token, payment_method_id):
    """Step 3: Book the reservation using the book_token."""
    headers = get_headers(config)
    headers["Content-Type"] = "application/x-www-form-urlencoded"

    # Use configured payment ID if available, otherwise use the one from details
    pm_id = config.get("payment_method_id") or payment_method_id

    struct_payment = json.dumps({"id": pm_id})

    data = urlencode({
        "book_token": book_token,
        "struct_payment_method": struct_payment,
    })

    resp = requests.post(BOOK_URL, data=data, headers=headers, timeout=10)
    resp.raise_for_status()
    return resp.json()


def wait_until(target_dt):
    """Sleep until the target datetime, printing countdown updates."""
    while True:
        now = datetime.now(PACIFIC)
        remaining = (target_dt - now).total_seconds()
        if remaining <= 0:
            break
        if remaining > 60:
            mins = int(remaining // 60)
            print(f"  Waiting... {mins} minute(s) remaining. (Current time: {now.strftime('%H:%M:%S %Z')})")
            time.sleep(min(remaining - 1, 30))
        elif remaining > 5:
            print(f"  {int(remaining)} seconds remaining...")
            time.sleep(1)
        else:
            # Final countdown - tight loop for precision
            time.sleep(0.1)


def attempt_booking(config, max_retries=10, retry_interval=1.0):
    """Attempt to find and book a reservation with retries."""
    preferred_times = config.get("preferred_times", [])

    for attempt in range(1, max_retries + 1):
        print(f"\n--- Attempt {attempt}/{max_retries} ---")

        # Step 1: Find available slots
        print("Step 1: Searching for available reservations...")
        try:
            find_data = find_reservations(config)
        except requests.exceptions.HTTPError as e:
            print(f"  Find request failed: {e}")
            if attempt < max_retries:
                time.sleep(retry_interval)
            continue

        # Pick best slot
        slot = pick_best_slot(find_data, preferred_times)
        if not slot:
            print("  No available slots found.")
            if attempt < max_retries:
                time.sleep(retry_interval)
            continue

        # Step 2: Get booking details
        print("Step 2: Fetching booking details...")
        try:
            details = get_details(config, slot)
        except requests.exceptions.HTTPError as e:
            print(f"  Details request failed: {e}")
            if attempt < max_retries:
                time.sleep(retry_interval)
            continue

        if not details:
            if attempt < max_retries:
                time.sleep(retry_interval)
            continue

        book_token = extract_book_token(details)
        if not book_token:
            print("  ERROR: No book_token found in details response.")
            if attempt < max_retries:
                time.sleep(retry_interval)
            continue

        payment_method_id = extract_payment_method_id(details)
        if not payment_method_id and not config.get("payment_method_id"):
            print("  WARNING: No payment method found. Booking may fail.")

        # Step 3: Book it!
        print("Step 3: Booking reservation...")
        try:
            result = book_reservation(config, book_token, payment_method_id)
            print("\n*** RESERVATION BOOKED SUCCESSFULLY! ***")
            resy_token = result.get("resy_token", "N/A")
            print(f"  Confirmation token: {resy_token}")
            return True
        except requests.exceptions.HTTPError as e:
            print(f"  Booking failed: {e}")
            try:
                error_body = e.response.json()
                print(f"  Error details: {json.dumps(error_body, indent=2)}")
            except Exception:
                print(f"  Response text: {e.response.text[:500]}")
            if attempt < max_retries:
                time.sleep(retry_interval)

    print("\n*** FAILED: Could not book reservation after all attempts. ***")
    return False


def main():
    print("=" * 60)
    print("  Resy Auto-Booking Bot")
    print("=" * 60)

    config = load_config()

    print(f"\nTarget restaurant (venue_id): {config['venue_id']}")
    print(f"Date: {config['date']}")
    print(f"Party size: {config['party_size']}")
    print(f"Preferred times: {config['preferred_times']}")

    # Determine snipe time
    snipe_time = config.get("snipe_time", "06:00")
    snipe_hour, snipe_minute = map(int, snipe_time.split(":"))
    snipe_date = config.get("snipe_date", datetime.now(PACIFIC).strftime("%Y-%m-%d"))

    target_dt = datetime(
        *map(int, snipe_date.split("-")),
        snipe_hour, snipe_minute, 0, 0,
        tzinfo=PACIFIC,
    )

    now = datetime.now(PACIFIC)
    print(f"\nCurrent time (Pacific): {now.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    print(f"Snipe time (Pacific):   {target_dt.strftime('%Y-%m-%d %H:%M:%S %Z')}")

    if target_dt > now:
        remaining = (target_dt - now).total_seconds()
        print(f"\nWaiting {int(remaining // 60)} minutes until snipe time...")
        wait_until(target_dt)
        print("\n>>> SNIPE TIME REACHED! Starting booking attempts... <<<\n")
    else:
        print("\nSnipe time already passed. Starting booking attempts immediately...\n")

    retry_count = config.get("max_retries", 10)
    retry_interval = config.get("retry_interval_seconds", 1.0)

    success = attempt_booking(config, max_retries=retry_count, retry_interval=retry_interval)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
