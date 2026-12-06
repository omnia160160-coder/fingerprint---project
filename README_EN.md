# OBSIDIAN FORENSIC — Portable Edition

A research fingerprint analysis, comparison and candidate-search system with a
full PostgreSQL database and web interface. This edition is **fully portable**:
Python, Node.js and PostgreSQL are bundled inside the folder. No installation,
no internet connection and no coding commands are required.

> **Scientific notice:** Every similarity score is an algorithmic feature
> indicator used for ranking, not proof of identity and not a forensic
> conclusion. All bundled fingerprint images are synthetic and generated for
> this project.

---

## Quick start

1. Copy the **entire folder** to the other computer (not individual files).
2. Open the folder and double-click:

   **`Start.bat`**

3. A console window shows startup progress and your browser opens at:

   **http://127.0.0.1:3000**

4. Sign in with one of the demo accounts:

   | Role | Email | Password |
   |---|---|---|
   | Administrator | `admin@obsidianforensic.dev` | `Admin#2026` |
   | Analyst | `analyst@obsidianforensic.dev` | `Analyst#2026` |
   | Viewer | `viewer@obsidianforensic.dev` | `Viewer#2026` |

> Keep the launcher window open while using the application. To stop cleanly,
> press `Ctrl+C` or run `Stop.bat`.

---

## Stopping

- Press **`Ctrl+C`** in the launcher window, or
- Double-click **`Stop.bat`**.

The web interface, API and PostgreSQL are stopped in order.

---

## Rebuilding the demo data

Run **`Reset_Data.bat`** and type `y` to confirm.

This deletes the local database and stored images, then regenerates the
synthetic corpus (12 specimens, analyses, comparisons, a search job and PDF
reports). It can take several minutes.

---

## Included functionality

- Login, sessions and role-based access.
- Fingerprint upload, validation, analysis and record management.
- Real computer-vision pipeline: grayscale/normalisation, segmentation,
  orientation/coherence, ridge frequency, Gabor enhancement, adaptive
  binarisation, skeletonisation and crossing-number minutiae extraction.
- Quality assessment and rule-based Loop / Whorl / Arch / Unknown patterns.
- Pair comparison with rigid alignment, Hungarian assignment and explainable
  score components.
- Top-K candidate search over the local database.
- Reports, audit log, retention settings and bilingual encyclopedia.
- PDF reports generated from the stored analysis/comparison/search records.

---

## Folder layout

```
Fingerprint_System_Portable\
├── Start.bat              ← direct launcher
├── Stop.bat               ← stop all services
├── Reset_Data.bat         ← rebuild the demo data
├── launcher.py            ← service supervisor (invoked automatically)
├── backend\               ← FastAPI + Alembic source
├── web\                   ← pre-built Next.js standalone frontend
├── runtime\
│   ├── python\            ← portable Python 3.10 + all packages
│   ├── node\              ← portable Node.js
│   └── pgsql\             ← portable PostgreSQL 16
├── data\
│   ├── pgdata\            ← local database cluster
│   ├── storage\           ← private image/asset store
│   └── samples\           ← synthetic fingerprint images
├── docs\                  ← technical documentation
└── logs\                  ← runtime logs
```

---

## Requirements

- Windows 10 or Windows 11 (64-bit).
- About 1 GB of free disk space.
- RAM: 4 GB minimum, 8 GB recommended. Image analysis needs more memory than
  the web interface alone.
- Python, Node.js, PostgreSQL and Docker are **not** required.
- No internet connection is required after copying the folder.

> If analysis of a large image reports an out-of-memory error, close other
> heavy applications and try again. All other functions and the database work
> offline.

> Do not run the application from inside a ZIP archive. Extract the whole
> folder first.

---

## Ports

| Service | Port |
|---|---|
| Web interface | `3000` |
| API | `8000` |
| PostgreSQL | `55432` |

If one of these ports is already in use, the launcher reports a clear error.
Close the conflicting application and start again.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| Window opens and closes immediately | Run `Start.bat` from inside the folder and make sure everything was copied. |
| "Portable folder is incomplete" | Copy the whole folder again; do not move `runtime` or `data` separately. |
| Port already in use | Run `Stop.bat`, or close the program using port 3000/8000/55432. |
| Browser did not open | Open `http://127.0.0.1:3000` manually. |
| Database error | Check `logs\postgres.log` and `logs\backend.err.log`. |
| Corrupt data / clean demo | Run `Reset_Data.bat`. |
| SmartScreen blocks the launcher | Choose "More info" → "Run anyway" (the files are local and unsigned). |

Detailed logs are written to the `logs` folder.

---

## Sharing

- Stop the application (`Stop.bat`) before copying or sending the folder, so
  the database is consistent.
- The folder is self-contained; it can be copied to a USB drive or shared as a
  folder. It is intentionally not zipped here.
- It works from any path because all runtime paths are resolved relative to the
  folder.
- Avoid moving `data\pgdata` between copies while the server is running.

---

## Privacy notes

- All bundled demonstration data are **synthetic** and labelled
  `SYNTHETIC-OBSIDIAN`.
- The database and images stay on the local machine; nothing is sent to an
  external service.
- Real biometric data require a lawful basis, a data-protection review and
  independent examiner oversight. This research system is not a certified AFIS
  or a forensic identification tool.

---

## Technical notes

- Frontend: Next.js 14 (App Router), pre-built in `standalone` mode and served
  by the bundled Node runtime.
- Backend: FastAPI + SQLAlchemy 2 + Alembic.
- Vision: OpenCV, NumPy, SciPy, scikit-image, Pillow.
- Database: PostgreSQL 16, user `postgres`, local `trust` authentication bound
  to `127.0.0.1` only.
- The session signing secret is generated locally and stored in
  `data\secret.key`.
- All startup commands are contained in `launcher.py`; the user only needs the
  `.bat` files.
