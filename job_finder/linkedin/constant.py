import re

from job_finder.model import CompensationInterval

jobs_per_page = 10
max_results = 1000

search_delay = (3, 7)
"""Seconds to wait between search pages: a random number in this range."""
detail_delay = (2, 5)
"""Seconds to wait between job pages: a random number in this range."""
retry_waits = (30, 60, 120)
"""Seconds to wait before each retry after a 429; LinkedIn sends no Retry-After."""
max_retry_after = 300
"""The longest Retry-After to honour, so a run can't stall for hours."""
empty_page = "<!DOCTYPE html>\n\n<!---->"

headers = {
    "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
    "accept-language": "en-US,en;q=0.9",
    "user-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
}

currencies = {"$": "USD", "CA$": "CAD", "£": "GBP", "€": "EUR", "₹": "INR"}

pay_intervals = {
    "/hr": CompensationInterval.HOURLY,
    "/mo": CompensationInterval.MONTHLY,
    "/yr": CompensationInterval.YEARLY,
}

remote_keywords = ["remote", "work from home", "wfh"]

lower_limit, upper_limit = 1000, 700000
hourly_threshold, monthly_threshold = 350, 30000
salary_range = re.compile(
    r"\$(?<!CAD \$)(?!(?:\d(?:\.\d+)?|[\d,.]+[kK])\s*to\b)"
    r"(\d+(?:,\d+)?(?:\.\d+)?)([kK]?)\s*(?:[-—–]|to)\s*\$?(\d+(?:,\d+)?(?:\.\d+)?)([kK]?)"
    r"(?![.,]?\d|(?i:[mb]|\s*(?:mm|[mb]illion))\b)"
)
