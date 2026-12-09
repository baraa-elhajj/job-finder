import re

from job_finder.model import CompensationInterval, JobType

api_url = "https://hn.algolia.com/api/v1/search_by_date"
item_url = "https://news.ycombinator.com/item?id="
thread_author = "whoishiring"
thread_title = "Ask HN: Who is hiring?"
# Hits per request; Algolia serves at most 1000. About half are replies.
max_hits_per_page = 1000
min_hits_per_page = 100
# Every whoishiring thread of the last few years: three a month.
threads_per_request = 100
fields = "comment_text,created_at_i,parent_id,story_id"

pipe = re.compile(r"\s*\|\s*")
# Headers without pipes: "Company - Role - Place", "Company -- Place", ...
dash = re.compile(r"\s+(?:-{1,2}|[–—])\s+")
# Not a post: a job seeker's "Location: ..." or "SEEKING WORK ...".
seeker = re.compile(r"(?:location\s*:|seeking\b)", re.IGNORECASE)
hiring = re.compile(
    r"\bhiring\b|\blooking for\b|\bjoin\b|\bapply\b|\bopenings?\b|"
    r"\b(?:roles?|positions?)\b",
    re.IGNORECASE,
)
# Header fields that are perks or conditions, not places.
not_place = re.compile(
    r"\b(?:equity|visa|relocation|benefits|salary|compensation|competitive|stipend|"
    r"bonus|sponsor\w*|citizens?|clearance|yoe|years?|experience|welcome|"
    r"commission\w*|funded|starts?|profitable|pmf|series\s+[a-e]|yc|rev(?:enue)?)\b",
    re.IGNORECASE,
)

remote_pattern = re.compile(r"\bremote\b", re.IGNORECASE)
not_remote_pattern = re.compile(r"\b(?:no|not)\s+remote\b", re.IGNORECASE)
on_site_pattern = re.compile(
    r"\b(?:on[- ]?site|in[- ](?:office|person)|hybrid)\b", re.IGNORECASE
)

job_type_patterns = {
    JobType.FULL_TIME: re.compile(r"\bfull[- ]?time\b|\bFTE?\b", re.IGNORECASE),
    JobType.PART_TIME: re.compile(r"\bpart[- ]?time\b", re.IGNORECASE),
    JobType.CONTRACT: re.compile(
        r"\bcontract(?:or|ors|ing)?\b|\bfreelanc\w*", re.IGNORECASE
    ),
    JobType.INTERNSHIP: re.compile(r"\bintern(?:s|ship|ships)?\b", re.IGNORECASE),
    JobType.TEMPORARY: re.compile(r"\btemp(?:orary)?\b", re.IGNORECASE),
}

role_pattern = re.compile(
    r"\b(?:engineers?|engineering|developers?|devs?|designers?|scientists?|"
    r"researchers?|architects?|analysts?|managers?|leads?|head|directors?|vp|"
    r"cto|ceo|coo|cfo|founding|founders?|sre|devops|devsecops|swe|"
    r"programmers?|administrators?|admins?|specialists?|consultants?|"
    r"technicians?|writers?|recruiters?|marketers?|marketing|sales|account|"
    r"executives?|operations|ops|support|success|counsel|accountants?|"
    r"interns?|internships?|roles?|positions?|staff|principal|senior|junior|"
    r"full[- ]?stack|back[- ]?end|front[- ]?end|ml|ai|mle|qa|testers?|"
    r"product|data|security|mobile|ios|android|hardware|firmware|embedded|"
    r"physicists?|chemists?|biologists?|mathematicians?|economists?|"
    r"technologists?|partners?|associates?|coordinators?|officers?|"
    r"representatives?|strategists?|owners?|generalists?|hackers?|coders?|"
    r"sysadmins?|setters?|sourcers?|affiliates?|builders?|tutors?|teachers?|"
    r"editors?|producers?|animators?|artists?|nurses?|doctors?|clinicians?|"
    r"multiple|various|several|many|all)\b",
    re.IGNORECASE,
)

link_only = re.compile(
    r"(?:https?://)?(?:www\.)?[\w-]+(?:\.[\w-]+)+(?:/\S*)?", re.IGNORECASE
)
# "Topcalls ( https://www.topcalls.ai )": the link beside a company's name.
bare_link = re.compile(r"\(?\s*https?://\S+\s*\)?")
apply_link = re.compile(
    r"jobs|careers?|apply|hiring|greenhouse\.io|lever\.co|ashbyhq\.com|"
    r"workable\.com|bamboohr\.com|recruitee\.com|breezy\.hr|workatastartup\.com|"
    r"wellfound\.com|rippling\.com|personio\.|teamtailor\.com|smartrecruiters\.com|"
    r"jobvite\.com|notion\.site|myworkdayjobs\.com|linkedin\.com/jobs|tally\.so|"
    r"forms\.gle|typeform\.com",
    re.IGNORECASE,
)

currency_codes = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY", "₹": "INR"}
amount_pattern = re.compile(
    r"(?P<code>USD|EUR|GBP|CAD|AUD|CHF|SEK|NOK|DKK|JPY|INR|SGD|NZD)?\s?"
    r"(?P<symbol>[$€£¥₹])?\s?"
    r"(?P<number>\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s?(?P<k>[kK])?"
    r"(?!\s?(?:%|years?|yrs?|\+?\s?yoe|people|employees|engineers|days?|months?))",
)
pay_hint = re.compile(
    r"[$€£¥₹]|\b(?:USD|EUR|GBP|CAD|AUD|CHF|SEK|NOK|DKK|JPY|INR|SGD|NZD)\b|"
    r"\d\s?[kK]\b|\b(?:salary|comp|compensation|pay|OTE|base)\b",
    re.IGNORECASE,
)
# Pay that isn't the salary, e.g. "€10k signing bonus".
not_salary = re.compile(r"\b(?:sign(?:ing|-on)|relocation|referral)\b", re.I)
# Between the two amounts of a range: "$80k - $100k", "80 to 100k".
range_join = re.compile(r"\s*(?:-{1,2}|[–—]|to)\s*", re.IGNORECASE)
currency_code = re.compile(
    r"\b(USD|EUR|GBP|CAD|AUD|CHF|SEK|NOK|DKK|JPY|INR|SGD|NZD)\b", re.IGNORECASE
)
pay_intervals = {
    CompensationInterval.HOURLY: re.compile(
        r"/\s?(?:hr|hour|h)\b|\bper hour\b|\bhourly\b|\ban hour\b", re.IGNORECASE
    ),
    CompensationInterval.MONTHLY: re.compile(
        r"/\s?(?:mo|month)\b|\bper month\b|\bmonthly\b|\ba month\b", re.IGNORECASE
    ),
}

# Other spellings of the same place, to match a location to post headers.
place_aliases = {
    "usa": ["us", "u.s.", "u.s.a.", "united states", "america"],
    "us": ["usa", "u.s.", "u.s.a.", "united states", "america"],
    "united states": ["us", "usa", "u.s.", "u.s.a."],
    "uk": ["united kingdom", "england", "london"],
    "united kingdom": ["uk", "england"],
    "uae": ["united arab emirates", "dubai", "abu dhabi"],
    "united arab emirates": ["uae", "dubai", "abu dhabi"],
    "new york": ["nyc", "ny"],
    "new york city": ["nyc", "new york"],
    "nyc": ["new york"],
    "san francisco": ["sf", "bay area"],
    "sf": ["san francisco", "bay area"],
    "bay area": ["sf", "san francisco"],
    "los angeles": ["la"],
    "washington, dc": ["dc"],
    "europe": ["eu", "emea"],
    "eu": ["europe", "emea"],
}
