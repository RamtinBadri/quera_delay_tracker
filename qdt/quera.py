import json
from http.cookies import CookieError, SimpleCookie
import math
import os
import re
import threading
import time
from datetime import datetime, timezone, timedelta

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


BASE_URL = "https://quera.org"
IRAN_TIMEZONE = timezone(timedelta(hours=3, minutes=30))
OUTPUT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE_DELAY_SECONDS = 0.5

PERSIAN_MONTHS = {
    "فروردین": 1,
    "اردیبهشت": 2,
    "خرداد": 3,
    "تیر": 4,
    "مرداد": 5,
    "شهریور": 6,
    "مهر": 7,
    "آبان": 8,
    "آذر": 9,
    "دی": 10,
    "بهمن": 11,
    "اسفند": 12,
}

STUDENT_ROLE_WORDS = ("دانشجو", "student")
STAFF_ROLE_WORDS = (
    "استاد",
    "دستیار",
    "مربی",
    "teacher",
    "instructor",
    "assistant",
    "professor",
    "staff",
)
STAFF_FLAG_KEYS = {
    "is_teacher",
    "is_ta",
    "is_assistant",
    "is_instructor",
    "is_staff",
}


def get_final_submissions_url(assignment_id: int) -> str:
    return f"{BASE_URL}/course/assignments/{assignment_id}/submissions/final"


_session_cookie = ""


def set_cookie(cookie: str) -> None:
    global _session_cookie
    _session_cookie = (cookie or "").strip()


def load_cookie() -> str:
    return _session_cookie or os.getenv("QUERA_COOKIE", "").strip()


def get_authenticated_session() -> requests.Session:
    cookie = load_cookie()

    if not cookie:
        raise RuntimeError("No Quera session found.")

    session = requests.Session()
    retry = Retry(
        total=5,
        status_forcelist=[429],
        allowed_methods=frozenset(["GET"]),
        respect_retry_after_header=True,
        backoff_factor=1,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)

    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/159.0.0.0 Safari/537.36"
        ),
        "Accept": (
            "text/html,application/xhtml+xml,"
            "application/xml;q=0.9,*/*;q=0.8"
        ),
        "Referer": "https://quera.org/",
    })

    parsed = SimpleCookie()
    try:
        parsed.load(cookie)
    except CookieError as error:
        raise ValueError("Invalid Quera cookie header.") from error
    if not parsed:
        raise ValueError("Invalid Quera cookie header.")
    for name, morsel in parsed.items():
        session.cookies.set(name, morsel.value, domain="quera.org", path="/", secure=True)

    return session


def normalize_persian_digits(text: str) -> str:
    persian_digits = "۰۱۲۳۴۵۶۷۸۹"
    arabic_digits = "٠١٢٣٤٥٦٧٨٩"

    result = ""

    for character in text:
        if character in persian_digits:
            result += str(persian_digits.index(character))
        elif character in arabic_digits:
            result += str(arabic_digits.index(character))
        else:
            result += character

    return result


def jalali_to_gregorian(
    jalali_year: int,
    jalali_month: int,
    jalali_day: int
) -> tuple[int, int, int]:

    year = jalali_year + 1595

    days = (
        -355668
        + 365 * year
        + (year // 33) * 8
        + ((year % 33 + 3) // 4)
        + jalali_day
        + (
            (jalali_month - 1) * 31
            if jalali_month < 7
            else (jalali_month - 7) * 30 + 186
        )
    )

    gregorian_year = 400 * (days // 146097)
    days %= 146097

    if days > 36524:
        days -= 1
        gregorian_year += 100 * (days // 36524)
        days %= 36524

        if days >= 365:
            days += 1

    gregorian_year += 4 * (days // 1461)
    days %= 1461

    if days > 365:
        gregorian_year += (days - 1) // 365
        days = (days - 1) % 365

    gregorian_day = days + 1

    leap_year = (
        gregorian_year % 4 == 0
        and (
            gregorian_year % 100 != 0
            or gregorian_year % 400 == 0
        )
    )

    month_days = [
        0,
        31,
        29 if leap_year else 28,
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    ]

    gregorian_month = 0

    while (
        gregorian_month < 13
        and gregorian_day > month_days[gregorian_month]
    ):
        gregorian_day -= month_days[gregorian_month]
        gregorian_month += 1

    return gregorian_year, gregorian_month, gregorian_day


def parse_submission_date(raw_date: str) -> datetime | None:
    text = normalize_persian_digits(raw_date.strip())

    pattern = (
        r"(\d{1,2})\s+([^\s]+)\s+(\d{3,4})"
        r"\s+ساعت\s+(\d{1,2}):(\d{1,2})"
    )

    match = re.search(pattern, text)

    if not match:
        return None

    day = int(match.group(1))
    month_name = match.group(2)
    year = int(match.group(3))
    hour = int(match.group(4))
    minute = int(match.group(5))

    month = PERSIAN_MONTHS.get(month_name)

    if month is None:
        return None

    gregorian_year, gregorian_month, gregorian_day = (
        jalali_to_gregorian(year, month, day)
    )

    try:
        iran_datetime = datetime(
            gregorian_year,
            gregorian_month,
            gregorian_day,
            hour,
            minute,
            tzinfo=IRAN_TIMEZONE,
        )

        return iran_datetime.astimezone(timezone.utc)

    except ValueError:
        return None


def extract_deadline(html: str) -> datetime | None:
    soup = BeautifulSoup(html, "html.parser")

    pattern = re.compile(
        r"(?:var|let|const)\s+finish_time\s*="
        r"\s*new\s+Date\s*\(['\"]([^'\"]+)['\"]\)"
    )

    for script in soup.find_all("script"):
        script_text = script.get_text()

        match = pattern.search(script_text)

        if match:
            raw_deadline = match.group(1)

            try:
                deadline = datetime.fromisoformat(
                    raw_deadline.replace("Z", "+00:00")
                )

                if deadline.tzinfo is None:
                    deadline = deadline.replace(
                        tzinfo=timezone.utc
                    )

                return deadline.astimezone(timezone.utc)

            except ValueError:
                continue

    return None


def extract_extra_time_seconds(html: str) -> int:
    match = re.search(
        r"(?:var|let|const)\s+extra_time\s*=\s*([0-9]+)",
        html,
    )

    return int(match.group(1)) if match else 0


def format_delay_text(delay_seconds: int) -> str:
    if delay_seconds <= 0:
        return "بدون تأخیر"

    rounded_hours = math.ceil(delay_seconds / 3600)

    days = rounded_hours // 24
    hours = rounded_hours % 24

    if days and hours:
        return f"{days} روز و {hours} ساعت"
    if days:
        return f"{days} روز"
    return f"{hours} ساعت"


def format_iso_local(moment: datetime) -> str:
    return moment.astimezone(IRAN_TIMEZONE).strftime("%Y-%m-%d %H:%M:%S")


def _normalize_header(text: str) -> str:
    text = text.replace("‌", "").replace("‏", "").replace("‎", "")
    return re.sub(r"\s+", "", text)


def detect_columns(table) -> dict | None:
    for row in table.find_all("tr"):
        if row.get("data-submission_id"):
            continue

        cells = row.find_all(["th", "td"], recursive=False)
        headers = [
            _normalize_header(cell.get_text(" ", strip=True))
            for cell in cells
        ]

        time_idx = next(
            (
                index
                for index, header in enumerate(headers)
                if "زمانارسال" in header
            ),
            None,
        )

        if time_idx is None:
            continue

        columns = {
            "time": time_idx,
            "name": None,
            "number": None,
            "title": None,
            "score": None,
        }

        for index, header in enumerate(headers):
            if index == time_idx:
                continue

            if columns["number"] is None and "شمارهدانشج" in header:
                columns["number"] = index
            elif columns["score"] is None and (
                ("نمره" in header and "ضریب" not in header)
                or "امتیاز" in header
            ):
                columns["score"] = index
            elif columns["title"] is None and any(
                keyword in header
                for keyword in ("سوال", "مسئله", "تمرین", "پروژه", "عنوان")
            ):
                columns["title"] = index
            elif columns["name"] is None and any(
                keyword in header
                for keyword in ("دانشجو", "نام", "کاربر")
            ):
                columns["name"] = index

        return columns

    return None


def _cell(cells, index):
    if index is None or index < 0 or index >= len(cells):
        return None
    return cells[index]


def parse_submissions(
    html: str,
    deadline: datetime
) -> list[dict]:

    soup = BeautifulSoup(html, "html.parser")
    rows = soup.select("tr[data-submission_id]")

    columns = None
    if rows:
        table = rows[0].find_parent("table")
        if table is not None:
            columns = detect_columns(table)

    submissions = []

    for row in rows:
        cells = row.find_all("td", recursive=False)

        if columns:
            time_cell = _cell(cells, columns["time"])
            if time_cell is None:
                continue

            name_cell = _cell(cells, columns["name"])
            title_cell = _cell(cells, columns["title"])
            number_cell = _cell(cells, columns["number"])
            score_cell = _cell(cells, columns["score"])

            student_link = name_cell.find("a") if name_cell else None
            assignment_link = title_cell.find("a") if title_cell else None

            submitted_at = time_cell.get_text(" ", strip=True)
            student_number = (
                number_cell.get_text(strip=True) if number_cell else ""
            )
            student_name = (
                student_link.get_text(strip=True)
                if student_link
                else (name_cell.get_text(strip=True) if name_cell else None)
            )
            assignment_title = (
                assignment_link.get_text(strip=True)
                if assignment_link
                else (title_cell.get_text(strip=True) if title_cell else None)
            )
            score = score_cell.get_text(" ", strip=True) if score_cell else ""
        else:
            if len(cells) < 5:
                continue

            student_link = cells[1].find("a")
            assignment_link = cells[2].find("a")

            submitted_at = cells[3].get_text(" ", strip=True)
            student_number = cells[0].get_text(strip=True)
            student_name = (
                student_link.get_text(strip=True)
                if student_link
                else None
            )
            assignment_title = (
                assignment_link.get_text(strip=True)
                if assignment_link
                else None
            )
            score = cells[4].get_text(" ", strip=True)

        if not student_number and student_name and student_name.isdigit():
            student_number = student_name

        submitted_dt = parse_submission_date(submitted_at)

        if submitted_dt is None:
            delay_seconds, delay_text = None, "نامشخص"
            submitted_at_iso = ""
            delay_hours = ""
        else:
            delay_seconds = max(
                0,
                int((submitted_dt - deadline).total_seconds())
            )
            delay_text = format_delay_text(delay_seconds)
            submitted_at_iso = format_iso_local(submitted_dt)
            delay_hours = round(delay_seconds / 3600, 2)

        submission = {
            "submission_id": row.get("data-submission_id"),
            "problem_id": row.get("data-problem_id"),
            "user_id": row.get("data-user_id"),
            "student_number": student_number,
            "student_name": student_name,
            "assignment_title": assignment_title,
            "submitted_at": submitted_at,
            "submitted_dt": submitted_dt,
            "submitted_at_iso": submitted_at_iso,
            "score": score,
            "delay_seconds": delay_seconds,
            "delay_hours": delay_hours,
            "delay": delay_text,
        }

        submissions.append(submission)

    return submissions


def _student_key(user_id, name) -> tuple:
    if user_id not in (None, "", "None"):
        return ("id", str(user_id))
    return ("name", " ".join((name or "").split()))


_keep_alive_thread = None
_keep_alive_session = None


def start_keep_alive(session: requests.Session) -> None:
    global _keep_alive_thread, _keep_alive_session
    _keep_alive_session = session

    if _keep_alive_thread is not None and _keep_alive_thread.is_alive():
        return

    interval = int(os.getenv("QUERA_KEEPALIVE_SECONDS", "600"))

    def ping() -> None:
        while True:
            time.sleep(interval)
            try:
                response = _keep_alive_session.get(
                    f"{BASE_URL}/profile/",
                    timeout=20,
                    allow_redirects=True,
                )
                if (
                    "/accounts/login" in response.url
                    or response.status_code in (401, 403)
                ):
                    print("\nKeep-alive: Quera session expired.")
                    return
            except requests.RequestException:
                pass

    _keep_alive_thread = threading.Thread(target=ping, daemon=True)
    _keep_alive_thread.start()


def extract_max_page(html: str) -> int:
    soup = BeautifulSoup(html, "html.parser")
    pages = []
    for link in soup.select("a[href]"):
        match = re.search(r"[?&]page=(\d+)", link.get("href", ""))
        if match:
            pages.append(int(match.group(1)))
    return max(pages, default=1)


def fetch_assignment_data(
    session: requests.Session,
    assignment_id: int,
    fallback_deadline: datetime | None = None,
) -> dict:
    url = get_final_submissions_url(assignment_id)

    try:
        response = session.get(
            url,
            timeout=20,
            allow_redirects=True
        )

        response.raise_for_status()

    except requests.RequestException as error:
        raise RuntimeError(f"Request failed: {error}")

    if "/login" in response.url:
        raise RuntimeError(
            "Authentication failed. Run setup_cookie.py to log in again."
        )

    deadline = extract_deadline(response.text) or fallback_deadline

    if deadline is None:
        raise RuntimeError(
            "Could not extract assignment deadline. "
            "The page structure may have changed."
        )

    extra_time_seconds = extract_extra_time_seconds(response.text)
    hard_deadline = deadline + timedelta(seconds=extra_time_seconds)

    print(f"\nDeadline (UTC): {deadline}")
    print(f"Deadline (Iran): {format_iso_local(deadline)}")

    if extra_time_seconds:
        print(
            "Hard deadline (Iran): "
            f"{format_iso_local(hard_deadline)}"
        )

    submissions = parse_submissions(response.text, deadline)
    seen_ids = {
        item["submission_id"]
        for item in submissions
        if item["submission_id"]
    }

    max_page = extract_max_page(response.text)
    page = 2
    while page <= max_page:
        try:
            page_response = session.get(
                url,
                params={"page": page},
                timeout=20,
                allow_redirects=True,
            )
            page_response.raise_for_status()
        except requests.RequestException as error:
            raise RuntimeError(f"Failed to fetch page {page}: {error}")

        if "/login" in page_response.url:
            raise RuntimeError("Authentication failed while paginating.")

        new_rows = [
            item
            for item in parse_submissions(page_response.text, deadline)
            if not item["submission_id"]
            or item["submission_id"] not in seen_ids
        ]
        if not new_rows:
            break

        for item in new_rows:
            if item["submission_id"]:
                seen_ids.add(item["submission_id"])
        submissions.extend(new_rows)
        page += 1
        time.sleep(PAGE_DELAY_SECONDS)

    print(f"\nFound {len(submissions)} final submission rows.")

    return {
        "deadline": deadline,
        "hard_deadline": hard_deadline,
        "submissions": submissions,
    }


def _extract_next_data(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    tag = soup.find("script", id="__NEXT_DATA__")

    if not tag:
        return {}

    try:
        data = json.loads(tag.string or tag.get_text())
    except (TypeError, json.JSONDecodeError):
        return {}

    props = (data.get("props") or {}).get("pageProps") or {}
    return props if isinstance(props, dict) else {}


def parse_iso_datetime(raw) -> datetime | None:
    if not raw:
        return None

    text = str(raw).strip()

    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None

    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)

    if moment.year >= 9999:
        return None

    return moment.astimezone(timezone.utc)


def fetch_courses(session: requests.Session) -> list[dict]:
    edges = []

    for params in ({"status": "all"}, None):
        try:
            response = session.get(
                f"{BASE_URL}/course",
                params=params,
                timeout=20,
                allow_redirects=True,
            )
            response.raise_for_status()
        except requests.RequestException as error:
            raise RuntimeError(f"Request failed: {error}")

        if "/login" in response.url:
            raise RuntimeError(
                "Authentication failed. Run setup_cookie.py to log in again."
            )

        props = _extract_next_data(response.text)
        course_root = props.get("course", props) or {}
        courses_block = course_root.get("courses") or {}
        edges = courses_block.get("edges") or []

        if edges:
            break

    courses = []

    for edge in edges:
        node = (edge or {}).get("node") or {}
        course_id = node.get("id")

        if course_id is None:
            continue

        courses.append({
            "id": course_id,
            "name": node.get("name") or f"Course {course_id}",
            "is_archived": bool(node.get("is_archived")),
        })

    return courses


def fetch_course_detail(
    session: requests.Session,
    course_id: int,
) -> dict:
    try:
        response = session.get(
            f"{BASE_URL}/course/{course_id}",
            timeout=20,
            allow_redirects=True,
        )
        response.raise_for_status()
    except requests.RequestException as error:
        raise RuntimeError(f"Request failed: {error}")

    if "/login" in response.url:
        raise RuntimeError(
            "Authentication failed. Run setup_cookie.py to log in again."
        )

    props = _extract_next_data(response.text)
    course = props.get("course", props)

    if not isinstance(course, dict):
        raise RuntimeError(
            "Could not read course data. The page structure may have changed."
        )

    return course


def _collect_role_texts(value, in_role: bool = False) -> list[str]:
    texts = []

    if isinstance(value, dict):
        for key, nested in value.items():
            lowered = str(key).lower()
            is_role = in_role or any(
                token in lowered
                for token in ("role", "pao", "permission", "access", "membership")
            )

            if is_role and isinstance(nested, bool):
                continue

            texts.extend(_collect_role_texts(nested, is_role))
    elif isinstance(value, list):
        for nested in value:
            texts.extend(_collect_role_texts(nested, in_role))
    elif in_role and value is not None:
        texts.append(str(value))

    return texts


def _collect_role_flags(value) -> tuple[bool, bool]:
    student_flag = False
    staff_flag = False

    if isinstance(value, dict):
        for key, nested in value.items():
            lowered = str(key).lower()

            if lowered == "is_student" and bool(nested):
                student_flag = True
            if lowered in STAFF_FLAG_KEYS and bool(nested):
                staff_flag = True

            nested_student, nested_staff = _collect_role_flags(nested)
            student_flag = student_flag or nested_student
            staff_flag = staff_flag or nested_staff
    elif isinstance(value, list):
        for nested in value:
            nested_student, nested_staff = _collect_role_flags(nested)
            student_flag = student_flag or nested_student
            staff_flag = staff_flag or nested_staff

    return student_flag, staff_flag


def classify_user_role(item: dict) -> str:
    if not isinstance(item, dict):
        return "unknown"

    texts = _collect_role_texts(item)
    flag_student, flag_staff = _collect_role_flags(item)

    student_hit = flag_student
    staff_hit = flag_staff

    for text in texts:
        lowered = text.lower()

        if any(word in lowered for word in STUDENT_ROLE_WORDS):
            student_hit = True

        if (
            any(word in lowered for word in STAFF_ROLE_WORDS)
            or re.search(r"\bta\b", lowered)
        ):
            staff_hit = True

    if student_hit and not staff_hit:
        return "student"
    if staff_hit and not student_hit:
        return "staff"
    return "unknown"


def _course_roster(course: dict) -> list[dict]:
    users = course.get("course_users")

    if isinstance(users, dict):
        users = users.get("edges") or users.get("nodes") or []

    if not isinstance(users, list):
        return []

    roster = []

    for item in users:
        if isinstance(item, dict) and "node" in item and isinstance(item["node"], dict):
            item = item["node"]
        if isinstance(item, dict):
            roster.append(item)

    return roster


def _roster_user_identity(item: dict) -> tuple[set[str], set[str]]:
    ids: set[str] = set()
    names: set[str] = set()

    def add_ids(value: dict):
        for key in ("id", "pk", "user_id"):
            if value.get(key) not in (None, ""):
                ids.add(str(value[key]))

    def add_names(value: dict):
        for key in ("full_name", "name", "display_name", "student_name"):
            if isinstance(value.get(key), str) and value[key].strip():
                names.add(_normalize_header(value[key]))

    def collect(value):
        if isinstance(value, dict):
            for key in ("full_name", "name", "display_name", "student_name"):
                if isinstance(value.get(key), str) and value[key].strip():
                    names.add(_normalize_header(value[key]))
            for nested in value.values():
                if isinstance(nested, (dict, list)):
                    collect(nested)
        elif isinstance(value, list):
            for nested in value:
                if isinstance(nested, (dict, list)):
                    collect(nested)

    nested_user = item.get("user")
    if not isinstance(nested_user, dict):
        nested_user = item.get("account")
    if not isinstance(nested_user, dict):
        nested_user = item

    add_ids(nested_user)
    add_names(nested_user)
    collect(item)
    return ids, names


def filter_student_submissions(
    submissions: list[dict],
    course: dict,
) -> tuple[list[dict], dict]:
    roster = _course_roster(course)
    classified = [classify_user_role(item) for item in roster]

    if roster:
        if not any(role != "unknown" for role in classified):
            return submissions, {
                "roster": len(roster),
                "role_info_found": False,
                "filtered_out": 0,
            }

        student_ids: set[str] = set()
        student_names: set[str] = set()

        for item, role in zip(roster, classified):
            if role != "student":
                continue
            ids, names = _roster_user_identity(item)
            student_ids.update(ids)
            student_names.update(names)

        kept = []
        filtered_out = 0

        for submission in submissions:
            user_id = submission.get("user_id")
            name = _normalize_header(submission.get("student_name") or "")

            if (
                (user_id not in (None, "") and str(user_id) in student_ids)
                or (name and name in student_names)
            ):
                kept.append(submission)
            else:
                filtered_out += 1

        if not kept and submissions:
            return submissions, {
                "roster": len(roster),
                "role_info_found": True,
                "filtered_out": 0,
                "warning": (
                    "No submissions matched the student roster; "
                    "included all submissions."
                ),
            }

        return kept, {
            "roster": len(roster),
            "role_info_found": True,
            "filtered_out": filtered_out,
        }

    return submissions, {
        "roster": 0,
        "role_info_found": False,
        "filtered_out": 0,
    }
