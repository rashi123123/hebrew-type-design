# Standalone foundry architecture

The CLI accepts text contracts and original drawing records. SQLite stores the prompt, working brief, versioned geometry, rendered artifacts, decisions and build receipts inside the private project. Its transaction binds the mutation, request identifier, parent revisions and branch head. A single project can be resumed by another host without giving that host all earlier private text.

1. **Brief and drawing.** `fontstudio/knowledge.py` selects exercises from `references/design/` using the contract. `parameters.py` resolves bounded landmark relationships and local optical exceptions. `drawing.py` projects them into editable UFOs. The same resolved values determine lock impact and partial changes.
2. **Design review.** `workflow.py` stores each control sketch, proof and comparison. `directions.py` samples normalized silhouettes on an 18×18 grid. At least two control letters per pair must differ at four or more samples. This detects many cosmetic variations. Structural merit and legibility still require inspection. `review.py` binds observations to the exact stored target. The two human decisions precede any alphabet expansion.
3. **Compilation.** `metrics.py` derives family-wide line and clipping metrics. `build.py` uses ufoLib2, Designspace, FontTools and ufo2ft to build static TrueType, CFF OpenType, WOFF2 and, with multiple compatible masters, variable TrueType and WOFF2. Source, contract, runtime, ICU and validation code enter the private build-cache key.
4. **Binary QA.** `bidi.py` obtains visual runs from local ICU when available. HarfBuzz shapes the runs. Reports use the compiled cmap and actual glyph positions. `qa_layout.py` locates ink, advances, marks and overlaps. `geometry.py` samples contours and sections. `qa_rubric.py` orders optical findings by intended use and optional weight overrides. Each diagnostic has a typed evidence record and a location in the report. The optional compatibility pass stores its own per-file results.
5. **Specimen and handoff.** `proof.py` generates self-contained HTML from compiled project bytes. Copied feedback includes the exact project, branch, proof and revision. A handoff still requires separate authority for named artifacts, embedding and the intended recipient. Local design approval confers no distribution authority.

## Existing projects

Open existing databases in place with `resume`. Old contracts retain their original character coverage. New coverage and line-metric settings are opt-in. Existing absolute token coordinates, archived proofs, feedback without a context field and recorded human decisions remain readable. Fresh builds apply the current compiler and QA, and can produce different bytes and findings. Historical receipts and QA refer to their original bytes. Use a new branch for a new delivery and obtain its own evidence.

New Balanced or Professional presentations require the recorded observations described in the review guide. For an existing unfinished set, review its current drawings, correct them, and present the revised set. A historical decision already attached to a presented revision stays associated with that revision. A change to the effort route after presentation uses a new scope with its reason. The original standalone studio still excludes external outline material.

## Verification

Activate the locked Python environment and run from the standalone checkout.

```sh
python studio.py doctor --check
python -m unittest discover -s tests -v
python -m examples.compare_directions ../fresh-shelf-study
```

The last command opens a new fictional project and prints the three-way proof and three before/after links. It ends at direction selection. The [professional review guide](review.md) describes project commands. [The use-case corpus](../../benchmarks/cases.json) exercises six original briefs, words and reading contexts. The source checkout’s GitHub Actions matrix covers the three wheel locks on CPython 3.12. Separate dependency-free checks cover the installer boundary and intake on adjacent Python versions.

Browser tests use an optional development-only Node package. After preparing the browsers, the test itself runs offline and rejects HTTP requests. Use Node 20 or later.

```sh
npm ci --prefix tests --ignore-scripts --omit=optional
node tests/node_modules/playwright/cli.js install chromium webkit
python -m tests.browser_fixture ../synthetic-browser-proofs
node tests/browser_specimen.cjs ../synthetic-browser-proofs chromium
node tests/browser_specimen.cjs ../synthetic-browser-proofs webkit
```
