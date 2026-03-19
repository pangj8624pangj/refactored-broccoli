# Resy Auto-Booking Bot

Automatically snipes restaurant reservations on [Resy](https://resy.com) at a scheduled time.

## Setup

### 1. Install dependencies

```bash
pip install requests
```

### 2. Get your Resy credentials

You need two credentials from your Resy account. Log into [resy.com](https://resy.com), then open your browser's Developer Tools (F12) → Network tab.

- **API Key**: Click on any `api.resy.com` request → look at the `Authorization` request header. It looks like: `ResyAPI api_key="YOUR_KEY_HERE"`
- **Auth Token**: In the same request headers, find `x-resy-auth-token`. Alternatively, check Application → Cookies → `authToken`.

### 3. Find the venue ID

Go to the restaurant's page on Resy. Open Developer Tools → Network tab. Search for reservations and look at the request to `api.resy.com/4/find` — the `venue_id` parameter is in the query string.

### 4. Configure

```bash
cp config.example.json config.json
```

Edit `config.json`:

| Field | Description |
|-------|-------------|
| `api_key` | Your Resy API key |
| `auth_token` | Your `x-resy-auth-token` value |
| `venue_id` | Restaurant's venue ID |
| `date` | Reservation date (`YYYY-MM-DD`) |
| `party_size` | Number of guests |
| `preferred_times` | Priority-ordered list of times (`"HH:MM"` in 24h format) |
| `snipe_date` | Date to run the snipe (`YYYY-MM-DD`) |
| `snipe_time` | Time to start booking attempts (`HH:MM` in Pacific) |
| `payment_method_id` | Optional — auto-detected if left blank |
| `max_retries` | Number of booking attempts (default: 10) |
| `retry_interval_seconds` | Seconds between retries (default: 1.0) |

### 5. Run

```bash
python3 resy_bot.py
```

The bot will wait until the configured `snipe_time`, then rapidly attempt to book your preferred time slot.

## How it works

1. **Wait** until the snipe time (e.g., 6:00 AM Pacific when new reservations drop)
2. **Find** available slots via the Resy `/find` API
3. **Match** your preferred time from the priority list
4. **Get details** and a booking token via the `/details` API
5. **Book** the reservation via the `/book` API
6. **Retry** if unsuccessful, up to the configured max retries
