# SiteOps — Python/Jinja

## Local setup without Docker (recommended for laptop use)

Install Python 3.10 or newer from https://www.python.org/downloads/.
On Windows, enable “Add Python to PATH” during installation.
Clone/download this repository and extract it to a writable folder.

- **Windows:** double-click `Start-SiteOps.bat`.
- **macOS:** double-click `Start-SiteOps.command`, or run `python3 start.py` in Terminal.
- **Linux:** run `python3 start.py` (your Python installation needs the `venv` module).

The launcher creates `.venv`, installs dependencies on first run, starts Waitress,
and opens http://localhost:8089. Initial setup requires internet; subsequent runs
reuse installed dependencies. Keep the terminal window open; Ctrl+C stops the app.
If the port is occupied, use `python3 start.py --port 8090` (Windows: `py -3 start.py --port 8090`).

Local data is separate from the source code:

- Windows: `%LOCALAPPDATA%\SiteOps\portal.sqlite`
- macOS: `~/Library/Application Support/SiteOps/portal.sqlite`
- Linux: `~/.local/share/siteops/portal.sqlite` (respects `XDG_DATA_HOME`)

Use `SITEOPS_DATA_DIR` to choose another storage folder. Code updates do not remove
this database. This is a **separate database from Docker**: the first local launch
starts empty. Upload site and CO workbooks using the steps below. Stop the app
before copying its SQLite file for a backup. No synchronization is performed.

Run local tests after initial setup:

```sh
.venv/bin/python -m unittest test_app test_start -v
```

On Windows use `.venv\Scripts\python -m unittest test_app test_start -v`.

## Optional Docker setup

Install Docker Desktop, copy this `python-portal` directory, then run:

```sh
docker compose up --build -d
```

Open http://localhost:8088. A new Docker volume starts with an empty database;
no bundled site or CO data is automatically imported. Existing volumes retain
all their data when rebuilding. Each laptop is independent; there is no sync.

1. On Overview, upload a site XLSB/XLSX workbook and select its reporting month.
   The workbook must have a Mastersheet tab with the supported NAME/SubRegion
   schema. Upload the cumulative workbook again as the month progresses.
2. On COs & team leads, upload an XLSX or UTF-8 CSV contact sheet. Download the
   CSV template or use the original master sheet's CO/email/cell headers in E/F/S.
   Review the preview and confirm to add the contacts.
3. Add COs and team leads manually as needed. Edit CO details to set
   their team lead. Open a site to assign its CO and team lead.
4. Record Site PM, configure DG maintenance hours, and enter cumulative runtime.

Monthly uploads retain individual snapshots and their raw readings, with an
explicit reporting month. Re-uploading does not add the snapshots together or
duplicate sites. Select earlier snapshots on Overview. Manually edited site
metadata and assignments are preserved. Site workbook uploads never create COs. They assign existing contacts to unassigned sites using a unique normalized CO name, or contact details where the name is absent. Ambiguous matches remain unassigned; existing assignments are preserved. Upload the CO directory before the monthly workbook to enable matching.
Formulas use the workbook's cached values and are not recalculated by the portal.

CO previews group names case-insensitively, normalize whitespace, and choose the
most frequent phone/email in repeated rows. Only the first number in a cell is
used; phones get a leading 0. Existing CO names are skipped rather than changing
manual details or assignments. Missing values and conflicting source details
are visible in the preview. Edit/delete COs from the directory. All relationships
use internal UUIDs. Uploading COs never assigns team leads or sites automatically.
Previews expire after one day and can be confirmed only once.

Flask, Jinja, Gunicorn, and SQLite run in Docker. SQLite is stored at
`/data/portal.sqlite` in the persistent `portal_data` volume. The published port
binds only to the local laptop. No login is required. Do not use
`docker compose down -v` unless you intend to delete the local database.

Site PM is due one calendar month after completion, clamped for shorter months.
DG configuration requires only the service interval (for example, 200 hours).
Cumulative hours start from zero when tracking begins and must not decrease.
Existing meter offsets and service history remain valid internally. Recording
DG service resets the allowance at the captured meter. Site lists show days and
hours remaining. DG entries default to today in Pakistan time.

Run regression checks (uses separate temporary databases):

```sh
docker compose exec -T portal python -m unittest test_app -v
```

Legacy seed files are excluded from the Docker image and are not needed for a
fresh installation. The older JavaScript project is separate and unused.

Click Below site target to see all Critical and Below target sites. Export Excel
downloads all filtered sites, across every page, with site ID, percentage
availability, team lead, CO, power status and status. Report context is included.
