from .quera import fetch_courses, get_authenticated_session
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
        result = generate_course_report(course_id)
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
