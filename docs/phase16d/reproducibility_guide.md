# Reproduce the verification

Use the local codex/phase16d-final checkpoint. The frozen parent is cd42ae0 and the pre-access lock is fb67851. Compare [runtime](runtime.json), [source and model hashes](freeze.json) and [source file digests](dataset_eligibility_report.json) before interpreting results. The graph artifacts, external files and disposable databases are not committed. A checkout may convert line endings. File pins describe original workspace bytes.

## Audit and schedule

The original input folder contained test_public.jsonl, tool_errors.jsonl, tau-bench-main.zip, train.jsonl, dev.jsonl and openapi-directory-main.zip. The two Phase 16A projections are out/phase16a-verified/development.jsonl and reserved.jsonl. The following optional offline command reads these files, never imports archive code and writes aggregate comparisons to a fresh destination. Use only with authorization for those files. Redoing the audit is unnecessary for reading published results.

```powershell
python -B backend/scripts/phase16d_audit.py "<local-input-directory>" out/audit-reproduction
```

Compare both generated JSON files with the originals. Comparisons count affected rows, with within-source repeats counted after the first occurrence. The archive parser reads named test declarations using Python AST. Legacy, train and dev comparisons access public instructions only. Numeric literals, split markers and selected ID patterns are normalized for text similarity. The audit does not establish licensing or answer correctness.

The one-time script phase16d_results.py checks the pins, requires an empty accepted set and uses exclusive creation of schedule.json. Do not remove the marker or run a second final evaluation. Check that the schedule's eligibility SHA-256 matches the report bytes and that all final estimates are null. Historical charts can be regenerated in a scratch checkout with Python and Matplotlib using `python -B backend/scripts/phase16d_figures.py`. They use aggregate evidence only.

## Technical checks

The backend used a temporary code copy and PostgreSQL 16 with pgvector, random private credentials, a unique loopback port and migrations at head. Never point integration tests at an existing development database. In the isolated copy the Phase 3 archive fixture path was mapped to the existing local archive. APP_ENV was testing, LLM_PROVIDER was mock, and SCAP_SOAK was 1. The full run used the following arguments.

```bash
python -m pytest -p no:cacheprovider tests tests_integration -q --tb=short -rs \
  --deselect=tests/test_phase16c1.py::test_groups_and_oracle \
  '--deselect=tests/test_phase16c1.py::test_unknown_is_not_failure_or_success[queued_commit]' \
  '--deselect=tests/test_phase16c1.py::test_unknown_is_not_failure_or_success[broken_stream]'
python scripts/validate_v2_migration.py
```

Deployment checks ran with `python -B -m unittest discover -s deploy` from the repository root. The temporary frontend copy used installed modules with telemetry disabled, a production Next.js build and the checked-in frontend/checks/phase11.js against a loopback preview on port 39219. Playwright mocked API and health requests and blocked unrelated traffic. Both the preview and database processes were stopped. Temporary copies were retained locally.
