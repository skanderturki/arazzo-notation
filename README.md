# arazzo-notation

Two ways to draw [Arazzo](https://spec.openapis.org/arazzo/v1.1.0.html) API workflows, and a
comparison of them on a corpus of public Arazzo documents.

Arazzo, from the OpenAPI Initiative, describes multi-step API workflows as YAML or JSON. The
specification defines no graphical notation. This repository contains:

- **A native notation (approach A).** A visual language whose abstract syntax is the Arazzo
  object model itself, with a run overlay that shows one execution on the diagram.
- **A UML mapping (approach B).** UML activity diagrams with an Arazzo profile. A model-to-text
  transformation regenerates Arazzo from the UML model.
- **Prototype implementations of both mappings**, the corpus list and the evaluation scripts.

Both target Arazzo 1.1.0.

![Symbols of the native notation](figures/native-notation-legend.png)

## Example

The same login workflow, three steps, in both notations:

| Native notation | UML activity diagram with the Arazzo profile |
|---|---|
| ![Native notation](figures/native-notation-login.png) | ![UML](figures/uml-login.png) |

A run with a wrong password, overlaid on each diagram. The native notation shows which criterion
failed; UML can only mark the whole guard:

| Native notation | UML |
|---|---|
| ![Run overlay, native](figures/native-notation-run-overlay.png) | ![Run overlay, UML](figures/uml-run-overlay.png) |

## Repository layout

```
prototype/            the two mappings and the evaluation
  arazzo_io.py        loading, validation against the official schemas, canonical form
  common.py           shared helpers: data references, reusable objects, effective actions
  native_map.py       approach A: model = Arazzo object model; diagram derivation
  uml_map.py          approach B: Arazzo to UML activity model, and model-to-text back to Arazzo
  compare.py          round-trip classification: identical, equivalent, different
  evaluate.py         runs everything on the corpus and writes results/
  schemas/            official Arazzo 1.0 and 1.1 JSON Schemas
  tests/              the login example and the official "buy now, pay later" example
corpus/
  candidates.csv      every file found: repository, path, Git blob SHA, URL
  SEARCH.md           search queries, date and selection rules
  fetch_corpus.py     downloads the candidates by blob SHA into corpus/raw/
results/              output of evaluate.py
  selection.csv       every candidate with its status (included, or why excluded)
  documents.csv       per document: version, size, round-trip result for A and B
  workflows.csv       per workflow: diagram size in both notations
  summary.json        totals
  diagram-size.png    diagram size per workflow
figures/              the figures, as TikZ sources (.tex), PDF and PNG
```

## Reproducing the results

Requires Python 3.12.

```
pip install -r requirements.txt
cd corpus
python fetch_corpus.py        # set GITHUB_TOKEN to avoid the API rate limit
cd ../prototype
python evaluate.py
```

The corpus files are not stored here. They belong to their authors and come under various
licences, so `fetch_corpus.py` downloads them from GitHub by blob SHA, which yields exactly the
analysed content. A file whose repository has since been deleted or made private cannot be
fetched; `evaluate.py` then marks it as "not fetched" in `results/selection.csv`.

The figures compile with pdflatex (packages `tikz`, `amssymb`, `xcolor`, `lmodern`):
`pdflatex figures/native-notation-login.tex`.

## Results (corpus of December 2026)

| | Native notation (A) | UML with Arazzo profile (B) |
|---|---|---|
| Round trip, 99 documents | 99 identical | 97 identical, 2 equivalent (an empty `outputs` map is dropped) |
| Diagram nodes, 167 workflows | 938 | 3,084 |
| Diagram edges, 167 workflows | 1,551 | 2,255 |
| Elements per workflow, B relative to A | | median 2.1 (1.5 to 3.8) |
| Code size of the mapping (lines) | 72 | 306 |

Both mappings share 57 lines of helpers. In every document, the UML-to-Arazzo transformation
recovered the original step order from the control flow alone.

The corpus holds 99 documents from 26 repositories (78 for Arazzo 1.0, 21 for 1.1), with 167
workflows and 429 steps. See `corpus/SEARCH.md` for how it was built.

## Mapping decisions on open points of the specification

The Arazzo 1.1.0 specification leaves some execution semantics open. Both prototypes settle them
in the same way:

- Step actions come first, followed by the workflow-level actions they do not override.
- If a step has success actions but none matches, the next step runs.
- If a step has failure actions but none matches, the workflow takes the default end.
- A step without success criteria succeeds.

## Licence

Apache License 2.0, see [LICENSE](LICENSE). Third-party material (the official Arazzo schemas
and one official example) is listed in [NOTICE](NOTICE).

## Citation

See [CITATION.cff](CITATION.cff).
