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
    chat_id = os.environ["TELEGRAM_CHAT_ID"].strip()
    data = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": "true",
    }).encode()
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    with urllib.request.urlopen(url, data=data, timeout=30) as resp:
        result = json.loads(resp.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError(f"Telegram refused the message: {result}")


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
    open_shows = [
        s for s in shows
        if str(s.get("status", "")).replace(" ", "").lower() in OPEN_STATUSES
        and str(s.get("date", "")) >= today
    ]

    summary = (
        f"BD release mode: {movie.get('bdReleaseMode')}, "
        f"now showing: {movie.get('isNowShowing')}, "
        f"local release date: {movie.get('localReleaseDate')}, "
        f"bookable shows: {len(open_shows)} (of {len(shows)} listed)"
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

    lines = ["🚨 AVENGERS: DOOMSDAY TICKETS ARE OPEN at Star Cineplex! 🚨", ""]
    for branch, shows in sorted(by_branch.items()):
        shows.sort(key=lambda s: (s.get("date", ""), s.get("time", "")))
        first = shows[0]
        lines.append(
            f"• {branch}: {len(shows)} show(s), first on "
            f"{first.get('date')} at {first.get('time')} ({first.get('format', '')})"
        )
    lines += ["", f"Book now: {MOVIE_PAGE}"]
    return "\n".join(lines)


def main():
    test_mode = os.environ.get("TEST_MODE", "").lower() == "true"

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

    print(summary)

    if is_open:
        send_telegram(build_alert(open_shows))
        print("ALERT SENT")
        # Tell the workflow to switch itself off so you don't get spammed.
        with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as f:
            f.write("alert_sent=true\n")
    elif test_mode:
        send_telegram(
            "✅ Test run: your Doomsday ticket bot is working!\n\n"
            "Tickets are NOT open yet. I'll keep checking every few minutes "
            "and message you here the moment booking opens.\n\n"
            f"Current status: {summary}"
        )
        print("Test message sent")
    else:
        print("Not open yet. No message sent.")


if __name__ == "__main__":
    main()
