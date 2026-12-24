import csv
import json
import os
import tempfile
from datetime import datetime, timezone

from . import quera


SUMMARY_COLUMNS = [
    ("ردیف", "row"),
    ("شماره دانشجویی", "student_number"),
    ("نام دانشجو", "student_name"),
    ("زمان ارسال", "submitted_at"),
    ("زمان ارسال (ISO)", "submitted_at_iso"),
    ("مهلت تحویل (ISO)", "deadline_iso"),
    ("پایان مهلت اضافه (ISO)", "hard_deadline_iso"),
    ("تاخیر (ثانیه)", "delay_seconds"),
    ("تاخیر (ساعت)", "delay_hours"),
    ("میزان تاخیر", "delay"),
    ("وضعیت", "status"),
    ("تعداد ارسال", "submission_count"),
    ("تاخیر مجاز باقی‌مانده (ساعت)", "remaining_allowed_hours"),
    ("تاخیر مجاز باقی‌مانده (دقیقه)", "remaining_allowed_minutes"),
]

COURSE_SUMMARY_COLUMNS = [
    ("ردیف", "row"),
    ("شماره دانشجویی", "student_number"),
    ("نام دانشجو", "student_name"),
    ("تعداد تمرین ارسال‌شده", "submitted_assignments"),
    ("تعداد ارسال", "submission_count"),
    ("تاخیر (ثانیه)", "delay_seconds"),
    ("تاخیر (ساعت)", "delay_hours"),
    ("میزان تاخیر", "delay"),
    ("وضعیت", "status"),
    ("تاخیر مجاز باقی‌مانده (ساعت)", "remaining_allowed_hours"),
    ("تاخیر مجاز باقی‌مانده (دقیقه)", "remaining_allowed_minutes"),
]


def _remaining_allowed_fields(delay_seconds, allowed_delay_hours: float) -> dict:
    remaining_minutes = allowed_delay_hours * 60 - (delay_seconds or 0) / 60
    return {
        "remaining_allowed_hours": round(remaining_minutes / 60, 2),
        "remaining_allowed_minutes": round(remaining_minutes, 2),
    }


def build_summary_rows(
    submissions: list[dict],
    deadline: datetime,
    hard_deadline: datetime,
    allowed_delay_hours: float = 0,
) -> list[dict]:
    groups: dict[tuple, list[dict]] = {}

    for submission in submissions:
        key = quera._student_key(
            submission.get("user_id"),
            submission.get("student_name"),
        )
        groups.setdefault(key, []).append(submission)

    deadline_iso = quera.format_iso_local(deadline)
    hard_deadline_iso = quera.format_iso_local(hard_deadline)

    rows = []

    for key, subs in groups.items():
        best = max(
            subs,
            key=lambda item: (
                item["delay_seconds"]
                if item["delay_seconds"] is not None
                else -1,
                item["submitted_dt"] or datetime.min.replace(tzinfo=timezone.utc),
            ),
        )

        delay_seconds = best["delay_seconds"]

        if delay_seconds is None:
            status = "نامشخص"
        elif delay_seconds > 0:
            status = "با تأخیر"
        else:
            status = "بدون تأخیر"

        rows.append({
            "student_key": key,
            "student_number": best.get("student_number") or "",
            "student_name": best.get("student_name") or "",
            "submitted_at": best.get("submitted_at") or "",
            "submitted_at_iso": best.get("submitted_at_iso") or "",
            "deadline_iso": deadline_iso,
            "hard_deadline_iso": hard_deadline_iso,
            "delay_seconds": delay_seconds,
            "delay_hours": best.get("delay_hours"),
            "delay": best.get("delay") or "",
            "status": status,
            "submission_count": len(subs),
            "sort_delay": delay_seconds or 0,
            **_remaining_allowed_fields(delay_seconds, allowed_delay_hours),
        })

    rows.sort(
        key=lambda item: (
            -item["sort_delay"],
            item["student_name"],
        )
    )

    for index, row in enumerate(rows, start=1):
        row["row"] = index

    return rows


def _atomic_write(path, write, encoding):
    directory = os.path.dirname(os.path.abspath(path))
    handle = tempfile.NamedTemporaryFile(mode="w", encoding=encoding, newline="", dir=directory, delete=False)
    temp_path = handle.name
    try:
        with handle:
            write(handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    except BaseException:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        raise


def _safe_csv_cell(value):
    if isinstance(value, str) and value.lstrip(" \t\r\n")[:1] in ("=", "+", "-", "@"):
        return "'" + value.lstrip(" \t\r\n")
    return value


def write_csv_report(
    path: str,
    columns: list[tuple[str, str]],
    rows: list[dict],
) -> None:
    def write(handle):
        writer = csv.writer(handle)
        writer.writerow([header for header, _ in columns])
        for row in rows:
            writer.writerow([_safe_csv_cell(row.get(key, "")) for _, key in columns])

    _atomic_write(path, write, "utf-8-sig")


def _output_path(
    output_dir: str | None,
    output_name: str,
    default_summary: str,
) -> str:
    destination = output_dir or quera.OUTPUT_DIR
    os.makedirs(destination, exist_ok=True)

    base_name = output_name.strip()
    if base_name.lower().endswith(".csv"):
        base_name = base_name[:-4]

    summary_name = f"{base_name}_summary.csv" if base_name else default_summary
    return os.path.join(destination, summary_name)


def _cache_path(summary_path: str) -> str:
    return os.path.splitext(summary_path)[0] + ".cache.json"


def _load_cache(path: str, course_id: int) -> dict[int, dict]:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}

    if not isinstance(data, dict) or data.get("course_id") != course_id:
        return {}

    entries = {}
    for key, entry in (data.get("assignments") or {}).items():
        if not isinstance(entry, dict) or not isinstance(entry.get("rows"), list):
            continue
        try:
            assignment_id = int(key)
        except (TypeError, ValueError):
            continue
        rows = entry["rows"]
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("student_key"), list):
                row["student_key"] = tuple(row["student_key"])
        entries[assignment_id] = {
            "name": entry.get("name") or str(assignment_id),
            "rows": rows,
        }

    return entries


def _save_cache(path: str, course_id: int, entries: dict[int, dict]) -> None:
    data = {
        "course_id": course_id,
        "assignments": {
            str(assignment_id): {
                "name": entry.get("name") or str(assignment_id),
                "rows": entry["rows"],
            }
            for assignment_id, entry in entries.items()
        },
    }
    _atomic_write(
        path,
        lambda handle: json.dump(data, handle, ensure_ascii=False, indent=1),
        "utf-8",
    )


def fetch_submissions(
    assignment_id: int,
    output_dir: str | None = None,
    output_name: str = "",
    allowed_delay_hours: float = 0,
) -> dict:
    session = quera.get_authenticated_session()
    quera.start_keep_alive(session)
    data = quera.fetch_assignment_data(session, assignment_id)

    submissions = data["submissions"]
    deadline = data["deadline"]
    hard_deadline = data["hard_deadline"]

    summary_rows = build_summary_rows(
        submissions,
        deadline,
        hard_deadline,
        allowed_delay_hours=allowed_delay_hours,
    )
    summary_path = _output_path(
        output_dir,
        output_name,
        f"delay_summary_{assignment_id}.csv",
    )

    write_csv_report(summary_path, SUMMARY_COLUMNS, summary_rows)

    late = sum(1 for row in summary_rows if row["status"] == "با تأخیر")
    on_time = sum(1 for row in summary_rows if row["status"] == "بدون تأخیر")
    unknown = len(summary_rows) - late - on_time

    return {
        "students": len(summary_rows),
        "on_time": on_time,
        "late": late,
        "unknown": unknown,
        "summary_path": summary_path,
    }


def build_course_summary_rows(
    assignment_summaries: list[tuple[int, dict, list[dict]]],
    allowed_delay_hours: float = 0,
) -> list[dict]:
    students: dict[tuple, dict] = {}

    for _, _, summary_rows in assignment_summaries:
        for row in summary_rows:
            key = row["student_key"]

            if key not in students:
                students[key] = {
                    "student_number": row["student_number"],
                    "student_name": row["student_name"],
                    "delay_seconds": 0,
                    "submitted_assignments": 0,
                    "submission_count": 0,
                }

            entry = students[key]

            if not entry["student_number"] and row["student_number"]:
                entry["student_number"] = row["student_number"]

            if not entry["student_name"] and row["student_name"]:
                entry["student_name"] = row["student_name"]

            entry["delay_seconds"] += row["delay_seconds"] or 0
            entry["submitted_assignments"] += 1
            entry["submission_count"] += row["submission_count"]

    rows = []

    for entry in students.values():
        delay_seconds = entry["delay_seconds"]
        rows.append({
            "student_number": entry["student_number"],
            "student_name": entry["student_name"],
            "submitted_assignments": entry["submitted_assignments"],
            "submission_count": entry["submission_count"],
            "delay_seconds": delay_seconds,
            "delay_hours": round(delay_seconds / 3600, 2),
            "delay": quera.format_delay_text(delay_seconds),
            "status": "با تأخیر" if delay_seconds > 0 else "بدون تأخیر",
            **_remaining_allowed_fields(delay_seconds, allowed_delay_hours),
        })

    rows.sort(key=lambda item: (-item["delay_seconds"], item["student_name"]))

    for index, row in enumerate(rows, start=1):
        row["row"] = index

    return rows


def _assignment_candidates(
    course: dict,
) -> tuple[list[tuple[int, dict, datetime]], list[str]]:
    candidates = []
    skipped = []

    for assignment in course.get("assignments") or []:
        if not isinstance(assignment, dict):
            continue

        assignment_id = assignment.get("pk") or assignment.get("id")
        if assignment_id is None:
            continue

        finish_time = quera.parse_iso_datetime(assignment.get("finish_time"))
        if finish_time is None:
            skipped.append(assignment.get("name") or str(assignment_id))
            continue

        candidates.append((int(assignment_id), assignment, finish_time))

    return candidates, skipped


def course_assignments(course: dict) -> list[dict]:
    candidates, _ = _assignment_candidates(course)
    return [
        {
            "id": assignment_id,
            "name": assignment.get("name") or f"Assignment {assignment_id}",
        }
        for assignment_id, assignment, _ in candidates
    ]


def generate_course_report(
    course_id: int,
    output_dir: str | None = None,
    output_name: str = "",
    allowed_delay_hours: float = 0,
    assignment_ids: list[int] | None = None,
    refresh_ids: list[int] | None = None,
    progress=None,
) -> dict:
    session = quera.get_authenticated_session()
    quera.start_keep_alive(session)
    course = quera.fetch_course_detail(session, course_id)

    candidates, skipped = _assignment_candidates(course)

    if assignment_ids is not None:
        selected_ids = {int(item) for item in assignment_ids}
        candidates = [
            item for item in candidates
            if item[0] in selected_ids
        ]

    if not candidates:
        raise RuntimeError(
            "No assignments with deadlines found in this course."
        )

    summary_path = _output_path(
        output_dir,
        output_name,
        f"course_delay_summary_{course_id}.csv",
    )
    cache_path = _cache_path(summary_path)
    cached = _load_cache(cache_path, course_id)
    refresh_ids = {int(item) for item in (refresh_ids or [])}

    assignment_summaries = []
    total_submissions = 0
    failures = []
    role_info_found = False
    warnings = []
    cached_count = 0
    fetched_count = 0

    for index, (assignment_id, assignment, fallback_deadline) in enumerate(candidates, start=1):
        title = assignment.get("name") or f"Assignment {assignment_id}"

        if assignment_id in cached and assignment_id not in refresh_ids:
            entry = cached[assignment_id]
            assignment_summaries.append(
                (assignment_id, assignment, entry["rows"])
            )
            cached_count += 1
            continue

        if progress:
            progress(f"Fetching assignment {index}/{len(candidates)}: {title}")

        try:
            data = quera.fetch_assignment_data(
                session,
                assignment_id,
                fallback_deadline=fallback_deadline,
            )
        except RuntimeError as error:
            if "login" in str(error).lower() or "authentication" in str(error).lower():
                raise
            failures.append({"assignment": title, "error": str(error)})
            print(f"Skipping {title}: {error}")
            continue

        submissions, filter_info = quera.filter_student_submissions(
            data["submissions"],
            course,
        )

        if filter_info.get("role_info_found"):
            role_info_found = True
        if filter_info.get("warning"):
            warnings.append(filter_info["warning"])

        summary_rows = build_summary_rows(
            submissions,
            data["deadline"],
            data["hard_deadline"],
        )
        cached[assignment_id] = {"name": title, "rows": summary_rows}
        assignment_summaries.append((assignment_id, assignment, summary_rows))
        total_submissions += len(submissions)
        fetched_count += 1

    if not assignment_summaries:
        raise RuntimeError("Could not fetch submissions for any assignment.")

    if fetched_count:
        _save_cache(cache_path, course_id, cached)
    if cached_count and not fetched_count:
        role_info_found = True

    course_summary_rows = build_course_summary_rows(
        assignment_summaries,
        allowed_delay_hours=allowed_delay_hours,
    )

    write_csv_report(summary_path, COURSE_SUMMARY_COLUMNS, course_summary_rows)

    late = sum(1 for row in course_summary_rows if row["status"] == "با تأخیر")
    on_time = len(course_summary_rows) - late

    return {
        "students": len(course_summary_rows),
        "late": late,
        "on_time": on_time,
        "assignments": len(assignment_summaries),
        "cached_assignments": cached_count,
        "fetched_assignments": fetched_count,
        "skipped_assignments": len(skipped),
        "failures": failures,
        "total_submissions": total_submissions,
        "role_info_found": role_info_found,
        "warnings": warnings,
        "summary_path": summary_path,
    }
