# How the corpus was collected

## Search

Date: 17 December 2026. Source: the GitHub code search API (`GET /search/code`, 100 results per
query). Queries for the `arazzo` version field:

| Query |
|---|
| `arazzo: 1.0 extension:yaml` |
| `arazzo: 1.1 extension:yaml` |
| `arazzo: 1.0 extension:yml` |
| `arazzo: "1.0 extension:yaml` |
| `arazzo: '1.0 extension:yaml` |
| `"arazzo": "1.0 extension:json` |
| `"arazzo": "1.1 extension:json` |

The API rejected one of the queries with unbalanced quotes, and the JSON queries returned no
usable files, so all candidates are YAML files. GitHub code search does not index every
repository, so the corpus is a sample, not a census.

The queries returned 284 distinct hits. 256 of them could be retrieved at download time; they are
listed in `candidates.csv` with repository, path, Git blob SHA and URL.

## Selection

`prototype/evaluate.py` applies these rules in order and records the outcome for every candidate
in `results/selection.csv`:

1. **Test fixture**: excluded if the repository or path contains a test, fixture, test-data,
   conformance, invalid or negative folder or name. Such files are often deliberately invalid or
   synthetic. This also removes some real examples stored in test folders.
2. **Does not parse**: excluded if the file is not valid YAML or JSON.
3. **Invalid**: excluded if the document is invalid against the official JSON Schema of its
   version: Arazzo 1.0 schema, revision 2025-10-15; Arazzo 1.1 schema, revision 2026-04-15
   (`prototype/schemas/`).
4. **Duplicate**: excluded if an earlier candidate has the same content (as a JSON value).

## Result

| Stage | Files |
|---|---|
| Candidates | 256 |
| Excluded: test fixture | 124 |
| Excluded: invalid against the official schema | 28 |
| Excluded: duplicate | 5 |
| **Included** | **99** |

The 99 documents come from 26 repositories: 78 use Arazzo 1.0 and 21 use Arazzo 1.1. They contain
167 workflows and 429 steps.

## Why the files themselves are not in this repository

The documents belong to their authors and come under different licences, some under none. This
repository therefore lists them instead of copying them. `fetch_corpus.py` downloads each one by
its Git blob SHA, which identifies the exact content that was analysed, even if the file has
changed or moved since.
