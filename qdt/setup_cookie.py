import os
import sys
import time

from playwright.sync_api import sync_playwright

BASE_URL = "https://quera.org"
LOGIN_URL = f"{BASE_URL}/accounts/login/"
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE_DIR = os.path.join(PROJECT_DIR, "browser-profile")
COOKIE_MARKER = "QUERA_COOKIE="
LOGIN_TIMEOUT_SECONDS = 5 * 60
EXIT_CANCELLED = 2


def _close(context) -> None:
    try:
        context.close()
    except Exception:
        pass


def main(emit_cookie: bool = False) -> int:
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            PROFILE_DIR,
            headless=False,
        )
        page = context.pages[0] if context.pages else context.new_page()

        try:
            page.goto(LOGIN_URL, wait_until="domcontentloaded")
        except Exception as error:
            _close(context)
            if "closed" in str(error).lower():
                return EXIT_CANCELLED
            return 1

        deadline = time.time() + LOGIN_TIMEOUT_SECONDS
        cookies = []
        while time.time() < deadline:
            if page.is_closed():
                _close(context)
                return EXIT_CANCELLED

            try:
                cookies = [
                    cookie
                    for cookie in context.cookies()
                    if (
                        (cookie["domain"].lstrip(".").lower() == "quera.org"
                         or cookie["domain"].lstrip(".").lower().endswith(".quera.org"))
                        and cookie["value"]
                    )
                ]
                current_url = page.url
            except Exception:
                _close(context)
                return EXIT_CANCELLED

            if cookies and "/accounts/login" not in current_url:
                break

            time.sleep(1)

        try:
            logged_in = bool(cookies) and "/accounts/login" not in page.url
        except Exception:
            _close(context)
            return EXIT_CANCELLED
        _close(context)

    if not logged_in:
        return 1

    cookie_header = "; ".join(
        f"{cookie['name']}={cookie['value']}" for cookie in cookies
    )

    if emit_cookie:
        print(f"{COOKIE_MARKER}{cookie_header}")
    return 0


if __name__ == "__main__":
    emit = "--print-cookie" in sys.argv[1:]
    raise SystemExit(main(emit))
