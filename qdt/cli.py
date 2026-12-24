from . import _ensure_dependencies

if __name__ == "__main__":
    _ensure_dependencies()

from . import reports
from .quera import fetch_course_detail, fetch_courses, get_authenticated_session
from .reports import generate_course_report


def main() -> None:
    try:
        session = get_authenticated_session()
        courses = fetch_courses(session)
    except RuntimeError as error:
        print(error)
        return

    for course in courses:
        print(f"{course['id']}: {course['name']}")

    try:
        course_id = int(input("Enter course ID: "))
    except ValueError:
        print("Invalid course ID. Please enter a number.")
        return

    try:
        detail = fetch_course_detail(session, course_id)
        items = reports.course_assignments(detail)
    except RuntimeError as error:
        print(error)
        return

    summary_path = reports._output_path(
        None, "", f"course_delay_summary_{course_id}.csv"
    )
    cached = reports._load_cache(reports._cache_path(summary_path), course_id)

    for item in items:
        suffix = " [cached]" if item["id"] in cached else ""
        print(f"{item['id']}: {item['name']}{suffix}")

    raw = input(
        "Assignment IDs to refresh (comma-separated, blank = none): "
    ).strip()
    refresh_ids = []
    if raw:
        try:
            refresh_ids = [
                int(part) for part in raw.replace(",", " ").split()
            ]
        except ValueError:
            print("Invalid assignment IDs.")
            return

    try:
        result = generate_course_report(course_id, refresh_ids=refresh_ids or None)
    except RuntimeError as error:
        print(error)
        return

    print(f"\nStudents: {result['students']}")
    print(
        f"On time: {result['on_time']} | "
        f"Late: {result['late']} | "
        f"Assignments: {result['assignments']}"
    )
    print(f"\nSummary CSV: {result['summary_path']}")


if __name__ == "__main__":
    main()
