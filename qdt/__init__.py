import os
import subprocess
import sys


def _ensure_dependencies() -> None:
    try:
        import bs4
        import playwright
        import requests
    except ImportError:
        requirements = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "requirements.txt",
        )
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "-r", requirements]
        )

    subprocess.check_call(
        [sys.executable, "-m", "playwright", "install", "chromium"]
    )


_ensure_dependencies()
