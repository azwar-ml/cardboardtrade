# Native Windows pilot

Put a checkout or copy of the project in a user-owned folder. Install **Node.js 24** and **Python 3.12** for Windows. Ensure `node.exe`, `npm.cmd`, and the Python launcher `py.exe` are on PATH. Check `node --version` and `py -3.12 --version` from PowerShell.

Place a verified SQLite backup and its associated files under `frontend/data` or pass their directory with `-DataDir`. From the project root, run the setup and start commands.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start-local.ps1 -Pilot -Setup
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start-local.ps1 -Pilot
```

Setup installs dependencies, runs migrations against the selected SQLite copy, and builds the frontend. It creates `frontend/.env.local` with first-login credentials if the file is absent. Existing accounts keep their passwords. Use the start command on later runs. Add `-Rebuild` if you want to force a new build.

Open the [private console](http://127.0.0.1:3580/console/login). The API listens on port 8580. **Ctrl+C** in PowerShell stops the services started by this launcher. Logs are in `.tmp/windows-pilot`.

Pilot mode uses the store profile, mock email, providers disabled and a 9% initial floor. Pass `-PilotMinimumMargin` to change the pilot default within 7–12%. Supplier Managers and Super Admins manage overrides in **Product margins**. Only a single designated draft can be approved under pilot mode.

For an existing SQLite data directory, pass the same `-DataDir 'C:\path with spaces\data'` to both commands. Stop any old applications using it and keep an independent backup of the SQLite database and its source files before running setup. The launcher starts only when both pilot ports are free and the database already exists.
