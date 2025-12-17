# Snapchat Media Downloader Script

A robust Python CLI tool for downloading media files from a JSON file containing a `Saved Media` list (e.g. Snapchat exports).

The script is designed to be safe, resumable, and rate-limit friendly while remaining fast and easy to use.

## Quick tip

Check out [this guide](https://help.snapchat.com/hc/en-us/articles/7012305371156-How-do-I-download-my-data-from-Snapchat) on how to download your data from Snapchat. Be sure to select `Export all memories` and `Export JSON Files`.

In my experience, exporting memories alone didn’t always work reliably. What worked best for me was selecting:
- All Memories
- JSON Files
- Chat History
- Export Chat Media
- Export Shared Stories

After choosing all of these options, downloading media via the JSON files became much more reliable. One possible reason for earlier issues could be that multiple users were downloading data at the same time.

## ✨ Features

- 📥 Download media from `Media Download Url`
- ▶️ Resume interrupted downloads (HTTP Range support)
- 🔁 Automatic retry logic on failures
- 🚦 Adaptive throttling on HTTP `429 Too Many Requests`
- 📊 Per-file progress bars
- 📈 Global progress bar (overall completion)
- ⚡ Optional parallel downloads
- 📂 Organize downloads by **Year / Month**
- 🧾 Structured success and error logging
- 🔁 Retry failed downloads later from `error.log`
- 🐍 Python `venv` support
- 💻 macOS CLI friendly

## 🧰 Requirements

- macOS
- Python **3.9+**
- Internet connection

Check your Python version:

```bash
python3 --version

```

## Project structure

media-downloader/
├── download_media.py
├── requirements.txt
└── README.md


## 🐍 Virtual Environment Setup (venv)
### Create a Virtual Environment

From the project directory:

```
python3 -m venv venv
```

### Activate the Virtual Environment

```
source venv/bin/activate
```
Your terminal prompt should now start with (venv).

### Install dependencies
```
pip install --upgrade pip
pip install -r requirements.txt
```

### Dependencies
Defined in requirements.txt:
```
requests>=2.31.0
tqdm>=4.66.0
colorama>=0.4.6
```

## 📄 JSON Input Format
The input JSON must contain a Saved Media array.

Example:
```
{
  "Saved Media": [
    {
      "Date": "2025-12-16 11:52:41 UTC",
      "Media Type": "Video",
      "Location": "Latitude, Longitude: 59.973637, 10.93224",
      "Download Link": "https://app.snapchat.com/...",
      "Media Download Url": "https://us-east1-aws.api.snapchat.com/..."
    }
  ]
}

```

## ▶️ Running the Script
Navigate to the directory where you want the media downloaded:
```
cd /path/to/download/location
```

### Sequential (default, safest)
Run the script:
```
python download_media.py data.json
```

### Parallel downloads
Enable parallel mode (default: 4 workers):
```
python download_media.py data.json --parallel
```

Custom worker count:
```
python download_media.py data.json --parallel --workers 6
```

⚠️ Recommended range: 2–4 workers for Snapchat media.

All files will be downloaded into the current directory, organized by date.

## 🔁 Retry Failed Downloads

If some downloads failed, retry them later:

### Sequential retry
```
python download_media.py --retry-errors
```

### Parallel retry
```
python download_media.py --retry-errors --parallel --workers 3
```

Reads from error.log

Old error log is preserved as error.log.bak

Successfully retried items move to success.log

## Resume Interrupted Downloads

Partial files are detected automatically

Downloads resume from the last byte using HTTP Range

No need to delete partial files

Works if the server supports byte-range requests (most do)

## Logs
Two log files are created in the directory where the script is run.
✅ success.log
Contains successful downloads:
```
[2023-10-01] SUCCESS | 2023/10/photo.jpg | https://example.com/media/photo.jpg
```

❌ error.log

Contains failed downloads:
```
{"date":"2023-10-01","url":"https://example.com/media/photo.jpg","download_link":"https://example.com/page","error":"Timeout"}

```

## 🧹 Deactivate the Virtual Environment
When finished:
```
deactivate
```

## How to Use the Retry Feature
🔹 After a failed run
Just execute:
```
python download_media.py --retry-errors
```
What happens:

Reads error.log

Retries each failed download

Successful retries → success.log

Still failing → new error.log

Old error log is preserved as error.log.bak