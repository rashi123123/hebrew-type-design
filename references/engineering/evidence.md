# Evidence-driven design and delivery

A partial alphabet can be inspected as soon as its drawing can compile. Run `studio.py diagnostic PROJECT`, optionally with `--drawing OWNER_ONLY.json`. The private HTML identifies missing coverage and blocking findings. A direction selection, approval, build, rights attestation and package each refer to distinct state in the project history.

## Choose what to test

For Quick lettering or refinement, declare `"quick_directions": 1` or `2` in the brief. Submit one first-round sketch for each declared direction. Choose a real rendered direction, change its outlines, then seek separate approval on the refined proof. Existing Quick contracts and three-direction explorations retain the revised-set requirement. Balanced and Professional retain the full exploration. All modes use the same file-authorization steps.

`studio.py design-guide PROJECT --glyphs הד --style humanist` selects cases for the brief, glyphs and requested style. An optional repeatable `--rule` narrows the result to observed diagnostics. Each case supplies the glyph relationship, correction hypothesis, risks, proof sizes, and a legitimate exception. These records are authored teaching exercises. Design judgment stays with the reviewer. [Rendered case sheets at native size](../design/case-proofs.html) · [Repair commands and approval binding](../design/repair.md)

A repair tests at most eight candidate changes. The CLI limits a repair transaction, including complete-family compilation, to 120 seconds. A timeout rolls back an unfinished transaction. Resume before retrying with the same request identifier. Broader exploration belongs in a new explicit request. For a blinded trial use `studio.py reader-study PROJECT`, optionally `--from-revision REV` to compare two Regular masters. Keep the administrator key private. Use `reader-score PROJECT --key KEY.json --responses ANSWERS.json` on owner-only files. [Specimen and reader protocol](../specimen-review.md)

## Professional compatibility gate

After `build`, send `check-tools` the current build ID and `"tools": ["ots","freetype","fontbakery","webfont"]` using the normal project, branch, head and request envelope. Run `studio.py compatibility PROJECT` to read the per-artifact rows. Each result records the original SHA-256. SFNT-only validators also record their exact validator-input SHA-256.

| Required evidence | Scope |
| --- | --- |
| OTS | Original bytes of each static TTF, OTF and WOFF2 and both variable formats. |
| FreeType | Rasterize the declared characters at requested sizes. A WOFF2 record identifies its deterministic FontTools SFNT decoding. |
| FontBakery | Local universal profile on every SFNT and every decompressed WOFF2. The report retains native levels, check IDs and skip reasons. FAIL, ERROR, interrupted runs and missing executables block professional handoff. WARN remains visible. The profile runs offline. Network name searches, version checks and comparison to a custom vendor-ID configuration are outside this gate. |
| Local browser | Load both original WOFF2 and sibling delivery TTF from exact byte arrays, then compare ink pixels and advances on the brief words at declared sizes. Include variable endpoints, intermediate and named locations. Report browser version, dimensions and reference hash. Raw web-container testing is applicable only to WOFF2. |

A browser can load a font face and still stall when painting a glyph. The webfont gate requires completed pixel and advance comparisons for the delivered bytes. A timeout fails that artifact.

Generic delivery names can leave filename-conditioned FontBakery checks unexecuted. A second required pass validates the same bytes under temporary aliases derived from the embedded style name. It checks style flags and angles per file and RIBBI name linking across the siblings of each format. The original-name findings remain visible. An upright font can legitimately skip the italic-only naming rule. The manifest binds both runs to the delivery bytes.

The five row states are `pass`, `fail`, `not_applicable`, `unavailable`, and `not_run`. A required row must pass for its actual build and file. The only gate-level inapplicability is the browser web-container probe for SFNT. A native FontBakery SKIP is recorded separately with its condition. No free-text exception overrides a failed or missing required validator. The earlier reporting format needs a fresh `check-tools` run. Rechecking a historical handoff can return it to metadata review if the evidence changes. Old receipts remain in history.

The Python runtime lock covers building and internal QA. External validators are separately provisioned for Professional release work. The local run used FontBakery 1.1.0, OTS 9.2.0, FreeType 2.12.0 and Playwright 1.62.1. Place `ots-sanitize` on PATH or install its Python binding, install `fontbakery` and `freetype-py` in the active interpreter, and supply Node, Playwright and an installed browser. From the source checkout `npm ci --prefix tests --ignore-scripts --omit=optional` uses the checked-in npm lock. For an installed kit, point `NODE_PATH` to the provisioned node_modules. `STUDIO_WEB_ENGINE` selects chromium, webkit or firefox. `STUDIO_BROWSER` selects an explicit matching executable. Browser contexts run offline. Valid font files alone cannot provide creative approval or distribution authority.

## Verify a local installation

From a Git checkout, run `python -m unittest discover -s tests -v`. To rebuild the installation archive and exercise a clean install offline, run `python benchmarks/install_smoke.py /path/to/wheelhouse` with the hash-locked wheels for your platform. The smoke test opens a fictional project and checks the design guide, proof page and reader study.
