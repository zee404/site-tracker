# SiteOps — Python/Jinja

## Fresh setup on any laptop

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
2. On COs & engineers, upload an XLSX or UTF-8 CSV contact sheet. Download the
   CSV template or use the original master sheet's CO/email/cell headers in E/F/S.
   Review the preview and confirm to add the contacts.
3. Add COs, engineers, and team leads manually as needed. Edit CO details to set
   their team lead. Open a site to assign its CO, engineer, and team lead.
4. Record Site PM, configure DG maintenance hours, and enter cumulative runtime.

Monthly uploads retain individual snapshots and their raw readings, with an
explicit reporting month. Re-uploading does not add the snapshots together or
duplicate sites. Select earlier snapshots on Overview. Manually edited site
metadata and assignments are preserved. Site workbook uploads never create COs.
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
DG baseline is the starting meter; the interval is the maintenance allowance.
Cumulative hours are measured since baseline and must not decrease. Recording
DG service resets the allowance at the captured meter. Site lists show days and
hours remaining. DG entries default to today in Pakistan time.

Run regression checks (uses separate temporary databases):

```sh
docker compose exec -T portal python -m unittest test_app -v
```

Legacy seed files are excluded from the Docker image and are not needed for a
fresh installation. The older JavaScript project is separate and unused.
