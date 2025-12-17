import json
import os
import sys
import requests
from urllib.parse import urlparse
from tqdm import tqdm
from datetime import datetime
import time
import hashlib
import threading
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from colorama import Fore, Style, init as colorama_init


THROTTLE_BASE_DELAY = 2      # seconds
THROTTLE_MAX_DELAY = 60      # seconds

DEFAULT_WORKERS = 4

SUCCESS_LOG = "success.log"
ERROR_LOG = "error.log"

MAX_RETRIES = 3
RETRY_DELAY = 3
CHUNK_SIZE = 1024 * 1024  # 1MB

# Colours
colorama_init(autoreset=True)

# Global state for throttling
throttle_lock = threading.Lock()
current_throttle_delay = 0

# Global progress bar
progress_lock = threading.Lock()
global_progress_bar = None

# Logging helpers
def info(msg):
    print(f"{Fore.CYAN}ℹ {msg}{Style.RESET_ALL}")

def success(msg):
    print(f"{Fore.GREEN}✔ {msg}{Style.RESET_ALL}")

def warning(msg):
    print(f"{Fore.YELLOW}⚠ {msg}{Style.RESET_ALL}")

def error(msg):
    print(f"{Fore.RED}✖ {msg}{Style.RESET_ALL}")

# Arguments
def parse_args():
    parser = argparse.ArgumentParser(
        prog="download_media.py",
        description=(
            "Download media files from a JSON export containing a "
            "'Saved Media' list (e.g. Snapchat memories).\n\n"
            "Supports resumable downloads, retries, adaptive throttling, "
            "parallel execution, and retrying failed downloads."
        ),
        formatter_class=argparse.RawTextHelpFormatter,
        epilog=(
            "Examples:\n"
            "  Sequential download (safe default):\n"
            "    python download_media.py data.json\n\n"
            "  Parallel download:\n"
            "    python download_media.py data.json -p\n\n"
            "  Parallel with custom workers:\n"
            "    python download_media.py data.json -p -w 3\n\n"
            "  Retry failed downloads:\n"
            "    python download_media.py -r\n\n"
            "  Retry failed downloads in parallel:\n"
            "    python download_media.py -r -p -w 2\n"
        ),
    )

    parser.add_argument("json_file", nargs="?", help="Path to JSON file")

    parser.add_argument("-r", "--retry-errors", action="store_true",
                        help="Retry downloads listed in error.log")

    parser.add_argument("-p", "--parallel", action="store_true",
                        help="Enable parallel downloads")

    parser.add_argument("-w", "--workers", type=int, default=DEFAULT_WORKERS,
                        help=f"Number of parallel workers (default: {DEFAULT_WORKERS})")

    return parser.parse_args()

def init_global_progress(total):
    global global_progress_bar
    global_progress_bar = tqdm(total=total, desc="Overall Progress", position=0)


def advance_global_progress():
    with progress_lock:
        if global_progress_bar:
            global_progress_bar.update(1)


def close_global_progress():
    if global_progress_bar:
        global_progress_bar.close()


def throttle_sleep():
    if current_throttle_delay > 0:
        time.sleep(current_throttle_delay)


def increase_throttle(retry_after=None):
    global current_throttle_delay
    with throttle_lock:
        if retry_after:
            current_throttle_delay = min(int(retry_after), THROTTLE_MAX_DELAY)
        else:
            current_throttle_delay = (
                THROTTLE_BASE_DELAY if current_throttle_delay == 0
                else min(current_throttle_delay * 2, THROTTLE_MAX_DELAY)
            )


def decrease_throttle():
    global current_throttle_delay
    with throttle_lock:
        current_throttle_delay = max(current_throttle_delay // 2, 0)

def download_with_resume(url, filepath):
    throttle_sleep()

    headers = {}
    downloaded = 0

    if os.path.exists(filepath):
        downloaded = os.path.getsize(filepath)
        headers["Range"] = f"bytes={downloaded}-"

    with requests.get(url, stream=True, headers=headers, timeout=30) as response:

        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After")
            increase_throttle(retry_after)
            raise requests.HTTPError("429 Too Many Requests")

        response.raise_for_status()

        decrease_throttle()

        total = response.headers.get("content-length")
        total = int(total) + downloaded if total else None

        mode = "ab" if downloaded else "wb"

        with open(filepath, mode) as f, tqdm(
            total=total,
            initial=downloaded,
            unit="B",
            unit_scale=True,
            desc=os.path.basename(filepath),
            leave=False,
        ) as bar:
            for chunk in response.iter_content(CHUNK_SIZE):
                if chunk:
                    f.write(chunk)
                    bar.update(len(chunk))


def generate_filename(media):
    date_str = media.get("date", "unknown").replace(" ", "_").replace(":", "-")
    media_type = media.get("media_type", "media").lower()

    url = media.get("url") or media.get("Media Download Url")
    if not url:
        raise KeyError("Missing media download URL")

    import hashlib
    url_hash = hashlib.sha1(url.encode()).hexdigest()[:8]

    if media_type == "video":
        ext = ".mp4"
    else:
        ext = ".jpg"

    return f"{date_str}_{media_type}_{url_hash}{ext}"


def ensure_directory(path):
    os.makedirs(path, exist_ok=True)


def parse_date(date_str):
    """
    Supports Snapchat date formats such as:
    - 2025-12-16 11:52:41 UTC
    - 2025-12-16 11:52:41
    - 2025-12-16
    """
    if not date_str:
        raise ValueError("Missing date")

    date_str = date_str.strip()

    # Remove trailing timezone text like "UTC"
    if date_str.endswith("UTC"):
        date_str = date_str[:-3].strip()

    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
    ]

    for fmt in formats:
        try:
            dt = datetime.strptime(date_str, fmt)
            return dt.strftime("%Y"), dt.strftime("%m")
        except ValueError:
            continue

    raise ValueError(f"Unsupported date format: {date_str}")

def get_unique_filepath(filepath):
    directory, filename = os.path.split(filepath)
    base, ext = os.path.splitext(filename)

    counter = 1
    candidate = filepath
    while os.path.exists(candidate):
        candidate = os.path.join(directory, f"{base}_{counter}{ext}")
        counter += 1

    return candidate


def log_success(entry):
    with open(SUCCESS_LOG, "a") as f:
        f.write(entry + "\n")


def log_error(entry_dict):
    error(f"Error downloading: {entry_dict.get('date')} | {entry_dict.get('url')} | Error: {entry_dict.get('error')}")
    with open(ERROR_LOG, "a") as f:
        f.write(json.dumps(entry_dict) + "\n")


def download_with_retries(url, filepath):
    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            if attempt > 1:
                info(f"Retrying ({attempt}/{MAX_RETRIES}): {os.path.basename(filepath)}")

            download_with_resume(url, filepath)

            if attempt > 1:
                success(f"Recovered after retry ({attempt}) → {os.path.basename(filepath)}")
                log_success(
                    f"[RETRY-SUCCESS] {filepath} | {url} | attempt {attempt}"
                )

            return

        except Exception as e:
            last_error = e
            warning(f"Attempt {attempt} failed for {os.path.basename(filepath)}: {e}")
            time.sleep(RETRY_DELAY)

    raise last_error



def process_download(entry):
    try:
        year, month = parse_date(entry["date"])
        folder = os.path.join(year, month)
        ensure_directory(folder)

        filename = generate_filename(entry)
        filepath = get_unique_filepath(os.path.join(folder, filename))

        download_with_retries(entry["url"], filepath)

        log_success(f"[{entry['date']}] SUCCESS | {filepath} | {entry['url']}")

    finally:
        advance_global_progress()


def run_entries(entries, parallel=False, workers=DEFAULT_WORKERS):
    init_global_progress(len(entries))

    try:
        if not parallel:
            for entry in entries:
                try:
                    process_download(entry)
                except Exception as e:
                    entry["error"] = str(e)
                    log_error(entry)
            return

        info(f"Running with {workers} parallel workers...\n")

        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(process_download, e): e for e in entries}

            for future in as_completed(futures):
                entry = futures[future]
                try:
                    future.result()
                except Exception as e:
                    entry["error"] = str(e)
                    log_error(entry)

    finally:
        close_global_progress()

def run_from_json(json_file, parallel=False, workers=DEFAULT_WORKERS):
    with open(json_file, "r") as f:
        data = json.load(f)

    entries = []
    for media in data.get("Saved Media", []):
        entries.append({
            "date": media.get("Date"),
            "media_type": media.get("Media Type"),
            "url": media.get("Media Download Url"),
            "download_link": media.get("Download Link")
        })

    run_entries(entries, parallel, workers)


def retry_errors(parallel=False, workers=DEFAULT_WORKERS):
    if not os.path.exists(ERROR_LOG):
        error("No error.log found.")
        return

    with open(ERROR_LOG, "r") as f:
        entries = [json.loads(line) for line in f if line.strip()]

    os.rename(ERROR_LOG, ERROR_LOG + ".bak")
    run_entries(entries, parallel, workers)

if __name__ == "__main__":
    args = parse_args()

    if args.retry_errors:
        retry_errors(
            parallel=args.parallel,
            workers=args.workers
        )
    elif args.json_file:
        run_from_json(
            args.json_file,
            parallel=args.parallel,
            workers=args.workers
        )
    else:
        error("Error: You must provide a JSON file or use --retry-errors")
        sys.exit(1)
