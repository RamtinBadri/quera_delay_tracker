if __name__ == "__main__":
    from . import _ensure_dependencies

    _ensure_dependencies()
    from .app import run

    run()
