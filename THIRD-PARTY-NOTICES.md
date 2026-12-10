# Third-party notices

## Bundled interface fonts

`ui-fonts/` contains the unmodified Regular and Medium WOFF2 files distributed by IBM for IBM Plex Sans Hebrew. Copyright © 2017 IBM Corp., with the Reserved Font Name “Plex”. The full SIL Open Font License 1.1 accompanies the files in `ui-fonts/OFL.txt`.

Upstream revision `ba3013d72a8419a22c758cc51c44e04ac7ea565b` contains the matching WOFF2 files. The shipped OFL notice retains the complete license and reserved name. [IBM font files at that revision](https://github.com/IBM/plex/tree/ba3013d72a8419a22c758cc51c44e04ac7ea565b/packages/plex-sans-hebrew/fonts/complete/woff2) · [IBM license at that revision](https://github.com/IBM/plex/blob/ba3013d72a8419a22c758cc51c44e04ac7ea565b/packages/plex-sans-hebrew/LICENSE.txt) · [file checksums](fontstudio/ui_font.py)

Both bundled files identify their font version as 1.3, name IBM Corp. in their 2019 embedded copyright and identify Bold Monday as manufacturer. The bundled OFL text names IBM in 2017 and reserves “Plex”. Keep both original forms of notice.

The static lettering on the README cover is rendered with these fonts. The proof page uses these fonts for its interface and includes their notice alongside the MIT notice for the page code. The fonts delivered to a project recipient are built from the project's drawings. Keep the IBM notice with copies of the interface fonts.

## Separately installed dependencies

The installer obtains Python wheels for fontTools, ufoLib2, ufo2ft, uharfbuzz, Brotli and their dependencies. Those distributions retain their own licenses and component notices. The Python interpreter and wheels are installed separately from the skill archive. Package versions, wheel hashes and license information are in the [dependency inventory](dependencies.json). If distributing wheels or a Python runtime yourself, review the notices in those distributions.

## Teaching material and technical references

The Hebrew exercises, fictional briefs, editable example drawings and rendered teaching sheets in this repository are project contributions covered by [the MIT license](LICENSE). Some examples were authored with AI assistance. The design guide links its case sheets to their editable drawing sources. [Case records](references/design/cases.json)

The technical references consulted for character properties, layout and shaping are the Unicode Consortium’s Hebrew chapter and UAX #9 and #15, Microsoft’s OpenType specification and the HarfBuzz manual. The examples in the guide were written for this project. [Unicode Hebrew chapter](https://www.unicode.org/versions/Unicode17.0.0/core-spec/chapter-9/) · [UAX #9](https://www.unicode.org/reports/tr9/) · [UAX #15](https://www.unicode.org/reports/tr15/) · [OpenType](https://learn.microsoft.com/en-us/typography/opentype/spec/) · [HarfBuzz](https://harfbuzz.github.io/)

## Optional development and validation tools

These tools are obtained separately. Keep their upstream license notices with any redistributed copies.

| Separately provided resource | Provenance, license and use |
| --- | --- |
| ICU | The Unicode Consortium and contributors. The OS supplies the library used for bidi runs. Retain upstream Unicode and component notices with redistributed ICU. [ICU license](https://github.com/unicode-org/icu/blob/main/LICENSE) |
| OTS and ots-python | OTS authors and Cosimo Lupo. The installed 9.2.0 distribution's BSD-style LICENSE covers the sanitizer. Invoked locally on temporary copies. [Upstream](https://github.com/googlefonts/ots-python) |
| FreeType and freetype-py | The FreeType Project provides FTL or GPL licensing options. Nicolas P. Rougier and contributors provide the BSD-licensed Python binding. Checked the installed binding's LICENSE.txt. Used for optional raster probes. [FreeType licenses](https://freetype.org/license.html) · [binding](https://github.com/rougier/freetype-py) |
| FontBakery | FontBakery contributors. Verified Apache-2.0 in the installed distribution. Runs the universal profile locally with networking checks disabled. [Source](https://github.com/fonttools/fontbakery) |
| Playwright and playwright-core | Microsoft Corporation. Verified the installed packages' Apache-2.0 LICENSE files and separate notices. The test-only npm lock records distribution integrity. Its optional macOS fsevents 2.3.2 dependency is MIT, credited to Philipp Dunkel, Ben Noordhuis, Elan Shankar and Paul Miller. CI omits optional packages. Browser distributions retain their own notices. [Playwright](https://github.com/microsoft/playwright) · [fsevents license](https://github.com/fsevents/fsevents/blob/v2.3.2/LICENSE) |
| librsvg | GNOME contributors. The optional regeneration of the study PNGs uses the independently installed command-line renderer. Its COPYING.LIB and package declare LGPL-2.1-or-later. [Source](https://gitlab.gnome.org/GNOME/librsvg) |
| CI actions | GitHub, Inc. and contributors. The workflow references checkout and setup-python by commit. Their MIT notices apply to the external actions. [checkout license at the pinned revision](https://github.com/actions/checkout/blob/11bd71901bbe5b1630ceea73d27597364c9af683/LICENSE) · [setup-python license at the pinned revision](https://github.com/actions/setup-python/blob/a26af69be951a213d495a4c3e4e4022e16d87065/LICENSE) |
