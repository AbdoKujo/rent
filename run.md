# Run rent on a fresh Windows PC

This guide is for the Python edition in this repository. `run.ps1` installs the required runtimes and dependencies, then starts the local app and opens the dashboard.

## What you need

- Windows 10 or 11, an internet connection, and access to the project folder.
- Windows Package Manager (`winget`). It is normally installed with **App Installer** on current Windows versions.
- Permission to install apps. Windows may show a UAC prompt.
- A modern browser.

The script does not download the rent source code. On the new PC, first put the complete project folder there. If you have access to the private GitHub repository, download its ZIP in a browser or use Git to clone it. Check that the folder contains `backend`, `frontend`, and `run.ps1`.

## Automatic setup and start

1. Open the project folder in File Explorer.
2. Open PowerShell in that folder: right-click an empty area and choose **Open in Terminal**.
3. Run:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\run.ps1
   ```

4. Approve any Windows installer prompts. The script installs Python 3.12 and Node.js LTS if missing, installs `uv`, then installs the backend packages, Playwright Chromium, and dashboard packages.
5. Wait for the message that rent is running. Two PowerShell windows remain open: one for the API and worker, one for the dashboard. The browser opens at **http://localhost:5173**.

Rent runs in **local mode**: no login or PostgreSQL setup is required. Its SQLite database and documents are kept outside the project at `%LOCALAPPDATA%\rent`.

## Starting again

The script deliberately stops if it finds an existing database, because starting the worker can process pending applications. Back up the database and pre-flight the worker on a copy before proceeding. After that check, start with:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run.ps1 -AllowExistingData
```

The script asks you to type `START` before opening existing data. To start without opening a browser window, add `-SkipBrowserOpen`.

## Stop rent

Press **Ctrl+C** in each of the two rent PowerShell windows, or close those windows. Keep the PC awake while you expect rent to check listings; Windows sleep pauses local crawling.

## Troubleshooting

- **`winget` is not recognized:** install or update **App Installer** from the Microsoft Store, close PowerShell, open it again in the project folder, and rerun the command.
- **Python or Node.js was just installed but is not found:** close that PowerShell window, open a new one in the project folder, and rerun the script.
- **A port is already in use:** close the app using port 8000 or 5173, then rerun.
- **The API or dashboard does not start:** read the error in its PowerShell window. The script leaves the windows open so the message is visible.
- **Node.js is older than version 20:** install or upgrade Node.js LTS, then rerun.
- **Applications and browser replies:** the browser extension is a separate install. Follow [extension.md](./extension.md). Do not enable automatic sending until your searches, message, and application settings are reviewed.

The project also has a browser edition on a separate branch. This guide runs the Python edition in the current project folder.
