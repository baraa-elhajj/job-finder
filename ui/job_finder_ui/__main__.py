from __future__ import annotations

import argparse
import threading
import webbrowser

import uvicorn

from job_finder_ui.server import STATIC, app


def main() -> None:
    p = argparse.ArgumentParser(
        prog="job-finder-ui",
        description="Open the job-finder search page in your browser.",
    )
    p.add_argument("--port", type=int, default=8765, help="default 8765")
    p.add_argument(
        "--no-browser", action="store_true", help="start without opening a browser"
    )
    args = p.parse_args()
    if not STATIC.is_dir():
        print("The page isn't built yet: run 'npm run build' in ui/web first.")
    url = f"http://127.0.0.1:{args.port}"
    print(f"job-finder UI on {url} (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(1, webbrowser.open, [url]).start()
    uvicorn.run(app(), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
