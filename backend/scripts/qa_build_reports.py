"""Build FEATURE_TEST_RESULTS.xlsx and docs/qa_ui_checks.json from QA evidence."""

import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"

UI_CHECKS = [
    ("UI-01", "Authentication", "Login page renders email, password, show-password and sign-in controls", "PASS", "Rendered at /login with no console errors."),
    ("UI-02", "Authentication", "Invalid password is rejected with a clear inline message", "PASS", "Stayed on /login; 'Invalid email or password'; API returned 401."),
    ("UI-03", "Authentication", "Valid manager, agent and Superadmin logins enter the correct workspace", "PASS", "Ritesh -> /today, Anish -> /today (agent), Nexus -> /dashboard (Superadmin)."),
    ("UI-04", "Authentication", "Sign out clears the stored token and returns to /login", "PASS", "Account menu -> Sign out; ai-crm-token removed; /login rendered."),
    ("UI-05", "Navigation", "All 15 primary navigation routes load for a manager", "PASS", "No horizontal overflow or page-level HTTP/console errors at 565x564."),
    ("UI-06", "Navigation", "Role gating hides the admin console from managers and agents", "PASS", "Manager and agent navigation omit Administration; /admin is not linked."),
    ("UI-07", "Navigation", "Superadmin customer-data guard renders on business routes", "PASS", "/leads shows 'Customer data is restricted' and a back-to-monitoring action."),
    ("UI-08", "Navigation", "Canonical /leads route resolves", "FAIL", "Direct /leads returns the Next.js 404 page. No navigation item links to it, so impact is informational."),
    ("UI-09", "Dashboard", "Manager dashboard figures match database aggregates", "PASS", "6 members, open pipeline 11,00,000, won 14,40,000, win rate 50%, 6 renewals, 3 tenders, 18% margin."),
    ("UI-10", "Dashboard", "Agent dashboard is scoped to the agent's own work", "PASS", "Anish sees only own leads, deals, overdue items and personal revenue."),
    ("UI-11", "Team Cockpit", "Cockpit isolates each manager's team", "PASS", "Ritesh: 6 members, 11,00,000 pipeline. Karan: 6 members, 0 pipeline. Names are disjoint."),
    ("UI-12", "Today", "Today view prioritises overdue and due-soon work", "PASS", "Overdue, due-soon and next-best-action groups render with due dates."),
    ("UI-13", "My Performance", "My Performance renders momentum, personal metrics and trend", "PASS", "Momentum, active leads, interactions, pipeline, win rate and trend charts render."),
    ("UI-14", "Dashboard", "Global search returns scoped results and deep links", "PASS", "GET /dashboard/search returned 3 deals; /pipeline?deal=2 highlights the deal."),
    ("UI-15", "Notifications", "Notification centre renders alerts and mark-all-read works", "PASS", "POST /notifications/read-all -> 200; alert history remains visible as expected."),
    ("UI-16", "Leads", "Lead search and status filter work", "PASS", "Search narrowed the list; status tabs returned matching rows."),
    ("UI-17", "Leads", "Create lead form submits and persists the record", "PASS", "Keyboard submit created the lead and it appeared in the list."),
    ("UI-18", "Leads", "Create-lead submit button is reachable on short viewports", "FAIL", "At 565x564 the modal is 634px tall, the overlay does not scroll, and the submit sits at y=568 below the viewport."),
    ("UI-19", "Leads", "Lead detail renders summary, AI next-best action, timeline and activities", "PASS", "All sections rendered for lead 14 and lead 10."),
    ("UI-20", "Leads", "Lead status changes persist and reversals require a reason", "PASS", "new -> contacted -> new produced two PATCH 200s; reversal prompted for a required reason."),
    ("UI-21", "Leads", "Convert to solution deal creates a linked pipeline deal", "PASS", "Conversion created the opportunity and it appeared on the pipeline board."),
    ("UI-22", "Leads", "Lead summary shows the owner's name", "FAIL", "Renders 'Owner: User #2' instead of 'Ritesh Deshpande'."),
    ("UI-23", "Leads", "Timeline shows human-readable events", "FAIL", "Renders RECORD.CONVERTED, LeadStatus.CONVERTED, 'Opportunity Id: 10' and 'Owner Id: 2'."),
    ("UI-24", "Leads", "Lead CSV export downloads", "PASS", "clarity-leads-2026-12-04.csv downloaded (1,049 bytes)."),
    ("UI-25", "Contacts", "Contacts and companies list, search and edit modal render", "PASS", "3 contacts and 3 companies listed; Edit opened the contact form."),
    ("UI-26", "Contacts", "Contact edits persist", "PASS", "Role changed to 'IT Head QA' (PATCH 200) and reverted (PATCH 200)."),
    ("UI-27", "Contacts", "Contact edit modal is usable on short viewports", "PASS", "Overlay scrolls; Cancel and Save remain reachable."),
    ("UI-28", "Pipelines", "Board renders deals and the solution-type filter works", "PASS", "10 deals; filtering to cloud showed 3 matching deals."),
    ("UI-29", "Pipelines", "Stage changes persist from the board", "PASS", "PATCH /opportunities/10 -> 200; board refreshed."),
    ("UI-30", "Pipelines", "Edit-deal modal is usable on short viewports", "PASS", "Overlay scrolls 885px; Save moves from y=1336 to y=451."),
    ("UI-31", "Pipelines", "Deal deep link highlights the linked deal", "PASS", "/pipeline?deal=2 applies a focus ring to QA Cloud Deal 152349."),
    ("UI-32", "Activities", "Activity list, counters and create modal render", "PASS", "Open/completed counters and a 466px-tall create modal fit the viewport."),
    ("UI-33", "Activities", "Activity can be created and completed from the UI", "PASS", "POST /activities -> 201; completion checkbox moved the row to Completed."),
    ("UI-34", "Activities", "Attachment upload/delete works from the UI", "NOT TESTED", "API upload/download/delete verified; browser file picker not exercised."),
    ("UI-35", "Reports", "Generate report from the UI", "PASS", "POST /reports/generate?period=weekly -> 201 and the report rendered."),
    ("UI-36", "Reports", "Download report CSV", "PASS", "weekly-report.csv downloaded (4,240 bytes)."),
    ("UI-37", "Reports", "Report numbers match database aggregates", "PASS", "Leads 9, meetings 3, won revenue 14,40,000, pipeline 11,00,000, win rate 50%, renewals 6, tenders 3."),
    ("UI-38", "Reports", "Delete an archived report", "PASS", "DELETE /reports/14 -> 204; archive shrank."),
    ("UI-39", "AI Assistants", "Call notes produce a summary and follow-up tasks", "PASS", "Summary, objections, next actions and task suggestions rendered."),
    ("UI-40", "AI Assistants", "AI Assist page renders scoring, next-best-action and risk surfaces", "PASS", "Route loaded without console or HTTP errors."),
    ("UI-41", "Internal Chat", "Full encrypted chat flow works in the browser", "NOT TESTED", "Key exchange and ciphertext messaging verified by API; single-browser viewport cannot exercise two-party UI."),
    ("UI-42", "Internal Chat", "Conversation list is reachable below the md breakpoint", "FAIL", "At 565px the aside is display:none; the page shows only an empty 'Direct message' pane with no list or new-conversation control."),
    ("UI-43", "Internal Chat", "First load does not log avoidable errors", "FAIL", "GET /chat/keys/me returns 404 before keys exist, producing a console error on first visit."),
    ("UI-44", "My Profile", "Password mismatch is rejected with a clear message", "PASS", "'confirm_password: The new passwords do not match'; no request sent."),
    ("UI-45", "My Profile", "Password change succeeds and forces re-authentication", "NOT TESTED", "API test verified session revocation; UI flow deliberately not run to preserve seeded credentials."),
    ("UI-46", "My Profile", "Profile exposes active sessions and profile editing", "FAIL", "Page only renders the password form; the sessions API and profile-update capability are not surfaced."),
    ("UI-47", "Superadmin", "Admin overview and security events render", "PASS", "13 users, 2 teams, session and failed-login counters, audit feed."),
    ("UI-48", "Superadmin", "User directory search works", "PASS", "Searching 'Omkar' returned exactly one row."),
    ("UI-49", "Superadmin", "New-user modal is scrollable and complete", "PASS", "Panel is 508px tall with internal scroll (scrollHeight 1,036px); all fields present."),
    ("UI-50", "Superadmin", "Monitoring, Invitations, Teams & territories and Audit log tabs render", "PASS", "All four tabs rendered data without page errors."),
    ("UI-51", "Superadmin", "Admin console avoids forbidden polling", "FAIL", "Bell polls GET /notifications and /notifications/unread-count, which return 403 for Superadmin on every admin page."),
    ("UI-52", "Superadmin", "User administration actions run from the UI", "NOT TESTED", "Deactivate/reset/sessions/revoke were verified through the API and code review, not clicked in the browser."),
    ("UI-53", "Superadmin", "Invitations, teams and territories can be created from the UI", "NOT TESTED", "API create/update/deactivate verified; browser forms not exercised."),
    ("UI-54", "Onboarding", "Onboarding tour completes and persists", "PASS", "All 5 steps completed as Ritesh; PATCH /auth/onboarding succeeded."),
    ("UI-55", "Accessibility", "Modals expose dialog semantics and trap focus", "FAIL", "Modals lack role=dialog/aria-modal and do not trap Tab focus."),
    ("UI-56", "UX States", "Empty search results show a helpful empty state", "PASS", "Searching for another team's lead showed 'No leads match this view yet.'"),
    ("UI-57", "UX States", "Missing records show a not-found state", "PASS", "Opening a lead outside scope rendered 'Lead not found' with navigation intact."),
    ("UI-58", "UX States", "Explicit loading indicators are present on every async page", "NOT TESTED", "Pages rendered quickly; loading/skeleton states were not systematically inspected."),
]

DEFECTS = [
    ("D-01", "Medium", "Leads", "Create-lead modal submit is unreachable on short viewports",
     "Set viewport to 565x564, open Leads, click '+ New lead'. The panel is 634px tall inside a non-scrolling fixed grid overlay; 'Create lead' renders at y=568.",
     "Modal scrolls or is capped to the viewport so the primary action is always reachable.",
     "Primary action is 4px below the viewport and cannot be scrolled into view; only Enter submits.",
     "frontend/app/page.tsx:278-279 (fixed inset-0 grid place-items-center, no overflow)."),
    ("D-02", "Medium", "Internal Chat", "Conversation list is inaccessible below the md breakpoint",
     "Open /chat at 565px width after signing in.",
     "A drawer, back button or stacked master-detail view lets users pick and start conversations.",
     "The sidebar is display:none and the content pane shows only an empty 'Direct message' view.",
     "frontend/app/chat/page.tsx (hidden aside at <md; no mobile alternative)."),
    ("D-03", "Low", "Superadmin", "Superadmin console polls endpoints forbidden to its role",
     "Sign in as Nexus and open /admin; inspect the console/network panel.",
     "No failed requests; the bell is hidden or reads a security-scoped endpoint.",
     "GET /notifications?limit=8 and /notifications/unread-count return 403 on every admin page.",
     "frontend/components/app-shell.tsx bell visibility; backend notifications router is business_only."),
    ("D-04", "Low", "Leads", "Lead owner is rendered as an internal ID",
     "Open any lead detail page and read the Lead summary.",
     "'Ritesh Deshpande'.",
     "'Owner: User #2'.",
     "frontend/app/leads/[id]/page.tsx summary owner rendering."),
    ("D-05", "Low", "Leads", "Timeline exposes raw enum names and database IDs",
     "Open a converted lead and read the customer timeline.",
     "'Record converted', 'Status: Converted', 'Opportunity: <name>'.",
     "RECORD.CONVERTED, LeadStatus.CONVERTED, 'Opportunity Id: 10', 'Owner Id: 2'.",
     "frontend timeline event label/detail formatting."),
    ("D-06", "Low", "Internal Chat", "First visit logs a 404 for the chat key",
     "Open /chat for an account with no registered keys and watch the network panel.",
     "Key bootstrap endpoint returns an empty state (200/204) or the client skips the call.",
     "GET /api/v1/chat/keys/me -> 404 before keys exist.",
     "frontend/app/chat/page.tsx key bootstrap; backend chat keys GET."),
    ("D-07", "Low", "Accessibility", "Modals lack dialog semantics and focus management",
     "Open any modal and inspect the markup, then press Tab repeatedly.",
     "role=dialog, aria-modal, labelled title, focus trapped inside, Escape closes.",
     "Plain divs; focus can move behind the overlay; no Escape handling observed.",
     "Shared modal wrappers in leads, pipeline, contacts, activities and admin pages."),
    ("D-08", "Informational", "Navigation", "Canonical /leads path is not implemented",
     "Enter http://localhost:3000/leads directly.",
     "The leads list resolves (or redirects to /).",
     "Next.js 404 page. No in-app link points to /leads, so users are unaffected.",
     "frontend/app routing (list lives at /)."),
    ("D-09", "Low", "My Profile", "Profile page does not expose sessions or profile editing",
     "Open /profile as any role.",
     "Users can view/revoke active sessions and edit name, phone and job title.",
     "Only the change-password form is rendered; supporting APIs exist.",
     "frontend/app/profile/page.tsx."),
]


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


api = load_json(DOCS / "qa_results.json")
db_verify = load_json(DOCS / "qa_db_verification.json")
db_checks = db_verify["checks"]

ui_rows = [
    {"id": i, "module": m, "feature": f, "status": s, "detail": d}
    for i, m, f, s, d in UI_CHECKS
]

with open(DOCS / "qa_ui_checks.json", "w", encoding="utf-8") as fh:
    json.dump({"generated_at": datetime.now(timezone.utc).isoformat(), "checks": ui_rows}, fh, indent=2)

with open(DOCS / "qa_defects.json", "w", encoding="utf-8") as fh:
    json.dump(
        [
            {"id": i, "severity": sev, "module": m, "title": t, "reproduction": r,
             "expected": e, "actual": a, "location": loc}
            for i, sev, m, t, r, e, a, loc in DEFECTS
        ],
        fh,
        indent=2,
    )

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)
TITLE_FONT = Font(bold=True, size=15, color="1F3864")
THIN = Side(style="thin", color="D9D9D9")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
STATUS_FILL = {
    "PASS": PatternFill("solid", fgColor="E2EFDA"),
    "FAIL": PatternFill("solid", fgColor="FCE4E4"),
    "BLOCKED": PatternFill("solid", fgColor="FFF2CC"),
    "NOT TESTED": PatternFill("solid", fgColor="EDEDED"),
}
SEVERITY_FILL = {
    "Critical": PatternFill("solid", fgColor="C00000"),
    "High": PatternFill("solid", fgColor="F4B084"),
    "Medium": PatternFill("solid", fgColor="FFD966"),
    "Low": PatternFill("solid", fgColor="DDEBF7"),
    "Informational": PatternFill("solid", fgColor="EDEDED"),
}


def style_header(ws, row=1):
    for cell in ws[row]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(vertical="center")
        cell.border = BORDER


def add_table(ws, name, n_rows, n_cols):
    if n_rows < 1:
        return
    ref = f"A1:{get_column_letter(n_cols)}{n_rows + 1}"
    table = Table(displayName=name, ref=ref)
    table.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=True)
    ws.add_table(table)


wb = Workbook()

# ---------------------------------------------------------------- Summary
ws = wb.active
ws.title = "Summary"
ws["A1"] = "Clarity AI CRM - Feature Test Results"
ws["A1"].font = TITLE_FONT
ws["A2"] = f"Generated {datetime.now(timezone.utc).strftime('%d %b %Y, %H:%M UTC')} | Environment: local development | API: http://127.0.0.1:8000/api/v1 | UI: http://localhost:3000"
ws["A2"].font = Font(size=9, italic=True, color="595959")

row = 4
ws.cell(row=row, column=1, value="Suite").font = Font(bold=True)
ws.cell(row=row, column=2, value="PASS").font = Font(bold=True)
ws.cell(row=row, column=3, value="FAIL").font = Font(bold=True)
ws.cell(row=row, column=4, value="BLOCKED").font = Font(bold=True)
ws.cell(row=row, column=5, value="NOT TESTED").font = Font(bold=True)
ws.cell(row=row, column=6, value="TOTAL").font = Font(bold=True)
for col in range(1, 7):
    ws.cell(row=row, column=col).fill = HEADER_FILL
    ws.cell(row=row, column=col).font = HEADER_FONT
    ws.cell(row=row, column=col).border = BORDER

suites = [
    ("API / functional checks", [r for r in api]),
    ("Database verification", [{"status": "PASS" if c["ok"] else "FAIL"} for c in db_checks]),
    ("Browser UI / UX checks", ui_rows),
]
totals = {"PASS": 0, "FAIL": 0, "BLOCKED": 0, "NOT TESTED": 0}
row += 1
for label, rows in suites:
    counts = {"PASS": 0, "FAIL": 0, "BLOCKED": 0, "NOT TESTED": 0}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        totals[r["status"]] += 1
    ws.cell(row=row, column=1, value=label)
    for idx, key in enumerate(["PASS", "FAIL", "BLOCKED", "NOT TESTED"], start=2):
        ws.cell(row=row, column=idx, value=counts[key])
    ws.cell(row=row, column=6, value=len(rows))
    for col in range(1, 7):
        ws.cell(row=row, column=col).border = BORDER
    row += 1

ws.cell(row=row, column=1, value="TOTAL").font = Font(bold=True)
for idx, key in enumerate(["PASS", "FAIL", "BLOCKED", "NOT TESTED"], start=2):
    cell = ws.cell(row=row, column=idx, value=totals[key])
    cell.font = Font(bold=True)
ws.cell(row=row, column=6, value=sum(totals.values())).font = Font(bold=True)
for col in range(1, 7):
    ws.cell(row=row, column=col).border = BORDER

row += 2
ws.cell(row=row, column=1, value="Coverage by module").font = Font(bold=True, size=12)
row += 1
module_counts = {}
for r in api:
    key = r["module"]
    module_counts.setdefault(key, {"PASS": 0, "FAIL": 0, "BLOCKED": 0, "NOT TESTED": 0})
    module_counts[key][r["status"]] += 1
for r in ui_rows:
    key = r["module"]
    module_counts.setdefault(key, {"PASS": 0, "FAIL": 0, "BLOCKED": 0, "NOT TESTED": 0})
    module_counts[key][r["status"]] += 1
module_counts["Database verification"] = {
    "PASS": sum(1 for c in db_checks if c["ok"]),
    "FAIL": sum(1 for c in db_checks if not c["ok"]),
    "BLOCKED": 0,
    "NOT TESTED": 0,
}
ws.cell(row=row, column=1, value="Module").font = Font(bold=True)
for idx, key in enumerate(["PASS", "FAIL", "BLOCKED", "NOT TESTED", "Total"], start=2):
    ws.cell(row=row, column=idx, value=key).font = Font(bold=True)
for col in range(1, 7):
    ws.cell(row=row, column=col).fill = HEADER_FILL
    ws.cell(row=row, column=col).font = HEADER_FONT
row += 1
for module in sorted(module_counts):
    c = module_counts[module]
    ws.cell(row=row, column=1, value=module)
    for idx, key in enumerate(["PASS", "FAIL", "BLOCKED", "NOT TESTED"], start=2):
        ws.cell(row=row, column=idx, value=c[key])
    ws.cell(row=row, column=6, value=sum(c.values()))
    for col in range(1, 7):
        ws.cell(row=row, column=col).border = BORDER
    row += 1

row += 2
ws.cell(row=row, column=1, value="Verdict").font = Font(bold=True, size=12)
row += 1
ws.cell(row=row, column=1, value=(
    "Core CRM, authorization, tenant isolation, encrypted chat, reporting and Superadmin monitoring are functional. "
    "160/160 API checks, 17/17 database checks and 43/58 UI checks passed (220/235 overall). The 9 UI failures are "
    "presentation/accessibility issues: 2 Medium (short-viewport create-lead modal; mobile chat list), 6 Low and "
    "1 Informational. No customer-data leak, privilege escalation, or broken core workflow was found."
))
ws.cell(row=row, column=1).alignment = Alignment(wrap_text=True, vertical="top")
ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
ws.row_dimensions[row].height = 58

for col, width in zip("ABCDEF", [34, 12, 12, 12, 14, 12]):
    ws.column_dimensions[col].width = width

# ---------------------------------------------------------------- API checks
ws = wb.create_sheet("API Checks")
headers = ["ID", "Module", "Feature / check", "Category", "Status", "Detail", "Duration (ms)", "Recorded at"]
ws.append(headers)
style_header(ws)
for r in api:
    ws.append([r["id"], r["module"], r["feature"], r["category"], r["status"], r["detail"], r["duration_ms"], r["recorded_at"]])
    ws.cell(row=ws.max_row, column=5).fill = STATUS_FILL.get(r["status"], PatternFill())
for r in ws.iter_rows(min_row=2, max_row=ws.max_row):
    for cell in r:
        cell.border = BORDER
        cell.alignment = Alignment(wrap_text=True, vertical="top")
add_table(ws, "ApiChecks", len(api), len(headers))
for col, width in zip("ABCDEFGH", [9, 20, 62, 13, 11, 48, 13, 22]):
    ws.column_dimensions[col].width = width
ws.freeze_panes = "A2"

# ---------------------------------------------------------------- DB checks
ws = wb.create_sheet("Database Checks")
headers = ["#", "Database check", "Status", "Detail"]
ws.append(headers)
style_header(ws)
for idx, c in enumerate(db_checks, start=1):
    ws.append([idx, c["name"], "PASS" if c["ok"] else "FAIL", json.dumps(c["detail"], default=str)[:300]])
    ws.cell(row=ws.max_row, column=3).fill = STATUS_FILL["PASS" if c["ok"] else "FAIL"]
for r in ws.iter_rows(min_row=2, max_row=ws.max_row):
    for cell in r:
        cell.border = BORDER
        cell.alignment = Alignment(wrap_text=True, vertical="top")
add_table(ws, "DbChecks", len(db_checks), len(headers))
for col, width in zip("ABCD", [5, 58, 10, 70]):
    ws.column_dimensions[col].width = width

# ---------------------------------------------------------------- UI checks
ws = wb.create_sheet("UI UX Checks")
headers = ["ID", "Module", "Check", "Status", "Evidence / observed behaviour"]
ws.append(headers)
style_header(ws)
for r in ui_rows:
    ws.append([r["id"], r["module"], r["feature"], r["status"], r["detail"]])
    ws.cell(row=ws.max_row, column=4).fill = STATUS_FILL.get(r["status"], PatternFill())
for r in ws.iter_rows(min_row=2, max_row=ws.max_row):
    for cell in r:
        cell.border = BORDER
        cell.alignment = Alignment(wrap_text=True, vertical="top")
add_table(ws, "UiChecks", len(ui_rows), len(headers))
for col, width in zip("ABCDE", [8, 18, 60, 12, 75]):
    ws.column_dimensions[col].width = width
ws.freeze_panes = "A2"

# ---------------------------------------------------------------- Defects
ws = wb.create_sheet("Defects")
headers = ["ID", "Severity", "Module", "Defect", "Reproduction", "Expected", "Actual", "Likely location"]
ws.append(headers)
style_header(ws)
for d in DEFECTS:
    ws.append(list(d))
    fill = SEVERITY_FILL.get(d[1])
    if fill:
        ws.cell(row=ws.max_row, column=2).fill = fill
for r in ws.iter_rows(min_row=2, max_row=ws.max_row):
    for cell in r:
        cell.border = BORDER
        cell.alignment = Alignment(wrap_text=True, vertical="top")
add_table(ws, "Defects", len(DEFECTS), len(headers))
for col, width in zip("ABCDEFGH", [7, 13, 15, 38, 55, 40, 42, 42]):
    ws.column_dimensions[col].width = width
ws.freeze_panes = "A2"

# ---------------------------------------------------------------- Environment
ws = wb.create_sheet("Environment")
ws["A1"] = "Test environment and evidence"
ws["A1"].font = TITLE_FONT
env_rows = [
    ("Application", "Clarity AI CRM (B2B IT solutions: hardware, software licensing, cloud, cybersecurity, managed services, AMC/tender)"),
    ("Backend", "FastAPI on http://127.0.0.1:8000, API prefix /api/v1, Alembic head 0016_it_solution_fields"),
    ("Frontend", "Next.js on http://localhost:3000 (development build)"),
    ("Database", "PostgreSQL 18, database ai-crm, 13 seeded accounts"),
    ("Browser", "Chromium in OpenCode desktop app; viewport 565x564 (short-viewport pass for responsive checks)"),
    ("Pre-reset backup", "backups/ai-crm_pre_reset_20261204_204322.dump (839,575 bytes, pg_dump custom format)"),
    ("API evidence", "docs/qa_results.json, docs/qa_results_summary.json, docs/qa_run_log.txt"),
    ("Database evidence", "docs/qa_db_verification.json, docs/qa_seed_summary.json"),
    ("UI evidence", "docs/qa_ui_checks.json, docs/qa_defects.json, browser screenshots under .cache/opencode/browser-exports"),
    ("Accounts verified", "nexus@clarity.com (Superadmin), ritesh.deshpande@clarity.com (Manager), karan.khabale@clarity.com (Manager), 10 agents @clarity.com"),
    ("Scope exclusions", "Concurrency/load, external email delivery, external AI provider, production TLS/hosting"),
]
row = 3
for k, v in env_rows:
    ws.cell(row=row, column=1, value=k).font = Font(bold=True)
    ws.cell(row=row, column=2, value=v).alignment = Alignment(wrap_text=True, vertical="top")
    row += 1
ws.column_dimensions["A"].width = 24
ws.column_dimensions["B"].width = 110

out = ROOT / "FEATURE_TEST_RESULTS.xlsx"
wb.save(out)
print("wrote", out)
print("totals", totals, "grand", sum(totals.values()))
