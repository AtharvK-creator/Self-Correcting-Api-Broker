# Local demonstration

This uses synthetic development fixtures only. It never opens Phase 16D files. It requires the existing out/phase16b1 artifacts, a non-root Linux or WSL user, the project's installed Python environment, PostgreSQL 16 with pgvector, and GNU time. The launcher creates a fresh private test cluster, runs migrations, applies write barriers and stops the server on exit.

```bash
cd backend
export PATH=/usr/lib/postgresql/16/bin:$PATH
bash scripts/accelerated.sh demo
```

Inspect the printed trial results and the new output directory. The six arms each receive four commands. Look for B0 verifying a numeric correction, B1 reusing same-operation history, B5 transferring a granted sibling recipe and rejection of the ambiguous alias with one call. The worker prints selected arms only. The [preflight receipt](isolation.json) covers all 24 jobs and five tested barriers. Demo fixtures deliberately contain compatible evidence. This is a functional smoke test and cannot substantiate a final success rate.
