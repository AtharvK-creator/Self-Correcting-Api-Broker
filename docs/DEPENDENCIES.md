# SCAB 2.0.0 • dependency and redistribution review

This is a source release. It includes dependency declarations and lock metadata. It excludes installed libraries, Python wheels, container images, model weights, imported datasets and external API specifications. The [MIT License](../LICENSE) applies to original SCAB material owned by the author. Third-party copyright, license and attribution requirements remain in effect. Keep license notices with redistributed software.

## Tested installation

Use Python 3.12 in an isolated virtual environment with backend/requirements.production.txt. The workshop needs PostgreSQL 16 binaries and the matching pgvector server extension separately. The pgvector Python package supplies the client adapter. The frontend uses Node 22, npm 11 and frontend/package-lock.json. Use npm ci to retain the reviewed resolution. The development requirements allow wider versions and do not provide the same reproducibility as the release pins.

### Node2Vec compatibility

- node2vec 0.4.6 declares MIT. Its package metadata requires NetworkX 2.5 through the 2.x line, NumPy 1.19.5 through the 1.x line, Gensim 4.1.2 through the 4.x line, Joblib 1.x and tqdm 4.x. See [package metadata](https://pypi.org/project/node2vec/0.4.6/).
- The tested pins include networkx 2.8.8, numpy 1.26.4, gensim 4.4.0 and scipy 1.17.1. The package imports pkg_resources. On the earlier machine setup setuptools 58.2.0 attempted to use a removed Python API. Recent setuptools releases can omit pkg_resources entirely. The release pins setuptools 80.9.0 and verifies import in a fresh Python 3.12 environment without a shim.
- A deprecation warning remains. Run pip check and the integration suite before changing Python, setuptools or the graph stack. Pinning the existing dependency introduces no new graph algorithm. See the [setuptools history](https://setuptools.pypa.io/en/latest/history.html).
- The release keeps Recharts 2.15.4 for compatibility with the verified console. npm marks this line inactive. Evaluate an upgrade separately with chart, layout and accessibility regression tests.

## Notices and boundaries

See the [metadata inventory](DEPENDENCY_INVENTORY.md) for the Python package set and npm lockfile entries including platform-specific, optional and development packages. Installed distribution metadata may use broad family labels. Package metadata alone is insufficient for a binary redistribution decision.

| Component | Observed terms or consideration |
|---|---|
| Node2Vec, Next.js, React, Cytoscape | MIT declarations. Retain applicable copyright and license notices when distributing copies. |
| NetworkX, NumPy and SciPy | BSD-family declarations. Native wheels can bundle additional libraries with separate notices. |
| Gensim | LGPL-2.1-only. Review library source, modifications and relinking obligations before distributing bundled software. |
| psycopg2-binary | LGPL with an exception. Its binary wheel can bundle libpq and libssl. Review the [driver installation guidance](https://www.psycopg.org/docs/install.html) before production distribution. |
| certifi, tqdm and axe-core | MPL or mixed terms appear in the inventory. Review the applicable file-level notices and modifications. |
| Frontend native image dependencies | Platform lock entries can include LGPL and Apache terms. Review sharp and libvips for the target system before packaging. |
| caniuse-lite | CC-BY-4.0 metadata. Check attribution if distributing its data. |
| PostgreSQL, pgvector extension, OS images, gateway | Separately obtained runtime components. Check the chosen image digests, component licenses and notices independently. |

No release artifact contains third-party graph records, raw incident logs or private service definitions. The workshop uses project-authored synthetic commands and local simulated responses. The research documentation contains aggregate study results. Source references and aggregate counts do not establish rights to redistribute the original inputs.

Before shipping a hosted frontend, container or binary, produce a notice bundle for the actual artifacts, inspect bundled fonts and native libraries, and perform a current vulnerability and license review. In the GitHub workflow, pushing a version tag runs checks. Container publication additionally requires a manual dispatch against a version tag with publish_images enabled. Do not opt in without separately reviewing distribution and cost.
