"""
Star Cineplex ticket alert for Avengers: Doomsday.

Checks Star Cineplex's own booking data and sends you a Telegram message
the moment any show of the movie goes on sale, at any branch.

Needs two secrets (set in GitHub -> Settings -> Secrets -> Actions):
  TELEGRAM_BOT_TOKEN  - from @BotFather
  TELEGRAM_CHAT_ID    - your own Telegram ID number (from @userinfobot)

Uses only Python's built-in libraries, so nothing needs installing.
"""

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

MOVIE_SLUG = "avengers-doomsday"
MOVIE_PAGE = f"https://starcineplex.com/movies/{MOVIE_SLUG}"
API = "https://api.kichole.com"

# Show statuses that mean "you can buy tickets now".
OPEN_STATUSES = {"selling", "open", "onsale", "on-sale", "available", "published"}

DHAKA = timezone(timedelta(hours=6))
HEADERS = {
    "User-Agent": "Mozilla/5.0 (ticket-alert-bot)",
    "Accept": "application/json",
    "Origin": "https://starcineplex.com",
    "Referer": "https://starcineplex.com/",
}


def get_json(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def send_telegram(text):
    token = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    # One or more chat IDs / @channel names, separated by commas.
    chat_ids = [c.strip() for c in os.environ["TELEGRAM_CHAT_ID"].split(",") if c.strip()]
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    sent = 0
    for chat_id in chat_ids:
        data = urllib.parse.urlencode({
            "chat_id": chat_id,
            "text": text,
            "disable_web_page_preview": "true",
        }).encode()
        try:
            with urllib.request.urlopen(url, data=data, timeout=30) as resp:
                result = json.loads(resp.read().decode("utf-8"))
            if result.get("ok"):
                sent += 1
            else:
                print(f"Telegram refused chat {chat_id}: {result}")
        except Exception as e:
            # Usually means that person hasn't pressed Start on the bot yet.
            print(f"Could not message chat {chat_id}: {e}")
    if sent == 0:
        raise RuntimeError("Telegram message could not be delivered to anyone")


def name_en(value):
    if isinstance(value, dict):
        return value.get("en") or value.get("bn") or "?"
    return str(value or "?")


def check():
    """Returns (is_open, status_summary, open_shows)."""
    movie = get_json(f"{API}/catalog/api/movies/{MOVIE_SLUG}")
    movie_id = movie["id"]
    shows = get_json(f"{API}/inventory/api/shows?movieId={movie_id}")
    if isinstance(shows, dict):
        shows = shows.get("items") or shows.get("data") or []

    today = datetime.now(DHAKA).strftime("%Y-%m-%d")
    target = os.environ.get("TARGET_DATE", "").strip()  # e.g. 2026-12-20, empty = any date
    min_seats = int(os.environ.get("MIN_SEATS", "1") or 1)  # ignore sold-out shows
    open_shows = [
        s for s in shows
        if str(s.get("status", "")).replace(" ", "").lower() in OPEN_STATUSES
        and str(s.get("date", "")) >= today
        and (not target or str(s.get("date", "")) == target)
        and int(s.get("availableSeats") or 0) >= min_seats
    ]
    target_listed = [s for s in shows if not target or str(s.get("date", "")) == target]

    summary = (
        f"watching date: {target or 'any'}, "
        f"shows listed for it: {len(target_listed)}, "
        f"bookable now: {len(open_shows)}"
    )
    return len(open_shows) > 0, summary, open_shows


def build_alert(open_shows):
    try:
        venues = get_json(f"{API}/catalog/api/venues")
        if isinstance(venues, dict):
            venues = venues.get("items") or venues.get("data") or []
        venue_names = {v["id"]: name_en(v.get("name")) for v in venues}
    except Exception:
        venue_names = {}

    by_branch = {}
    for s in open_shows:
        branch = venue_names.get(s.get("venueId"), "A Star Cineplex branch")
        by_branch.setdefault(branch, []).append(s)

    target = os.environ.get("TARGET_DATE", "").strip()
    when = f" for {target}" if target else ""
    lines = [f"🚨 AVENGERS: DOOMSDAY TICKETS{when.upper()} ARE OPEN at Star Cineplex! 🚨", ""]
    for branch, shows in sorted(by_branch.items()):
        shows.sort(key=lambda s: (s.get("date", ""), s.get("time", "")))
        first = shows[0]
        seats = sum(int(s.get("availableSeats") or 0) for s in shows)
        lines.append(
            f"• {branch}: {len(shows)} show(s), first on "
            f"{first.get('date')} at {first.get('time')} ({first.get('format', '')}), "
            f"{seats} seats left"
        )
    lines += ["", f"Book now: {MOVIE_PAGE}"]
    return "\n".join(lines)


def main():
    test_mode = os.environ.get("TEST_MODE", "").lower() == "true"
    # Keep re-checking inside one run so gaps between GitHub runs are covered.
    loop_minutes = 0 if test_mode else float(os.environ.get("LOOP_MINUTES", "0") or 0)
    interval = int(os.environ.get("CHECK_EVERY_SECONDS", "30") or 30)
    deadline = time.time() + loop_minutes * 60

    while True:
        try:
            is_open, summary, open_shows = check()
        except Exception as e:
            print(f"Could not check Star Cineplex: {e}")
            if test_mode:
                send_telegram(
                    "⚠️ Test run: the bot could NOT reach the Star Cineplex booking data.\n"
                    f"Error: {e}"
                )
                sys.exit(1)
            is_open, summary, open_shows = False, "check failed", []

        print(datetime.now(DHAKA).strftime("%H:%M:%S"), summary)
        if is_open or time.time() + interval > deadline:
            break
        time.sleep(interval)

    if is_open:
        send_telegram(build_alert(open_shows))
        print("ALERT SENT")
        # Tell the workflow to switch itself off so you don't get spammed.
        with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as f:
            f.write("alert_sent=true\n")
    elif test_mode:
        send_telegram(
            "✅ Test run: your Doomsday ticket bot is working!\n\n"
            "Tickets are NOT open yet. I'll keep checking every 30 seconds "
            "and message you here the moment booking opens.\n\n"
            f"Current status: {summary}"
        )
        print("Test message sent")
    else:
        print("Not open yet. No message sent.")


if __name__ == "__main__":
    main()
