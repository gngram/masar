# Masar QA Test Specifications & Execution Reports

This directory holds standardized test specifications (`.docx`, following the **`UTP-TII-EQKD-001` Rev 0.4** atomic single-purpose test-card template) and companion interactive **Excel Test Reports** (`.xlsx`) for the **Masar Production Traceability Platform**.

## Directory Structure

```text
test-specs/
├── README.md
├── admin-control/
│   ├── pen-pu-admin-test-spec.docx                        # MASAR-TS-ADM-PEN-001 (25 atomic tests)
│   └── pen-pu-admin-test-report.xlsx                      # Interactive Excel execution report (Summary + Test Report + Defect Log)
└── PUs/
    └── antifragment-shelter/
        ├── antifragment-shelter-test-spec.docx            # MASAR-TS-PU-SHL-001 (51 atomic tests)
        └── antifragment-shelter-test-report.xlsx          # Interactive Excel execution report (Summary + Test Report + Defect Log)
```

## Template Structure (`.docx`)
- Title Block & Metadata Table (`Document ID`, `Version`, `Date`, `Product`, `Scope`, `Department`, `Classification`)
- Document Control (`Table 1: Revision History`, `Table 2: Approval Sign-Off`) & Table of Contents
- Sections 1–4: Purpose & Scope, Acronyms, Overview & Graphical Units, Test Flow / Accounts / Conditions / Matrix
- Section 5: Hyperlinked Master Table of Tests (`<UNIT>_TEST_<AREA>_<NN>`)
- Section 6: Atomic single-purpose Heading 3 Test Cards (7-row vertical table + `↑ Back to Table of Tests`)
- Section 7: Traceability, Failure Handling & Re-Test Matrix
- Appendix A: Attachable Test Report Summary | Appendix B: Open Items & Observations

## Excel Test Reports (`.xlsx`)
- **`Summary`** — Auto-calculated KPI dashboard (`Total`, `PASS`, `FAIL`, `BLOCKED`, `N/A`, `Not Executed`, `Completion %`, `Pass Rate %`) and per-stage breakdown using `COUNTIF` / `COUNTIFS` formulas.
- **`Test Report`** — All atomic tests 1:1 with the `.docx`, frozen header, AutoFilter, `Status` dropdown (`Not Executed,PASS,FAIL,BLOCKED,N/A`), and color-coded conditional formatting.
- **`Defect Log`** — Ready-to-use log with Severity (`Blocker,Critical,Major,Minor`) and Status (`Open,In Progress,Fixed,Verified,Closed`) dropdowns.

## Base Environment Defaults
- **Base URL:** `http://localhost:8081` (use HTTPS origin for mobile WebRTC camera testing)
- **Default Demo Password:** `password` (all `@masar.demo` accounts)
- **Automated Baseline Suite:** `PYTHONDONTWRITEBYTECODE=1 bash scripts/run_ci.sh`
