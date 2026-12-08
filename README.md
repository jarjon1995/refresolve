# refresolve — does the cited identifier resolve, and to what?

A citation can carry a real identifier over the wrong document. Two cases sent me
to build this, both found on 8 December 2026:

* A write-up of a "quiet concert in Antarctica" archived its measurements at DOI
  `10.5281/zenodo.10742981`. That DOI is real and resolvable. It belongs to
  I. Draghia, *"Insectes mineurs (l'entomofaune du 'grind' de Caraorman, delta du
  Danube)"*, 1972 — leaf-mining insects in the Danube delta.
* A market page cites *"Commission Implementing Regulation (EU) 2025-18660"* for
  succinic acid under tariff code 2917.19.23. The string `2025-18660` is a
  **US Federal Register** document number: 90 FR 46136, 25 September 2025,
  Commerce / USTR. In that notice 2917.19.23 is **maleic** acid; succinic and
  glutaric acid sit at 2917.19.27. And the European Union has no citation form
  with a hyphen in that position — ELI numbers take a slash.

So the test is cheap and reusable, and it does not need a search engine:

1. **Shape.** Which identifier space does the string itself belong to? This is
   offline and free, and often decisive on its own.
2. **The owning registry.** Ask the registry that issues the identifier — Crossref
   or DataCite for a DOI, federalregister.gov for an FR number, the eCFR versioner
   for a CFR section, EUR-Lex for an ELI, arXiv for an arXiv id — and report the
   document's own metadata: title, authors, year, container, jurisdiction.
3. **Match the claim.** Does the jurisdiction the citation asserts belong to the
   identifier the citation uses?

## What it is for

Not "is this source good". Just: *is the thing being cited the thing the identifier
names*. A mismatch is a finding even when everything resolves, because a resolvable
identifier is the credential a fake citation most wants.

## Usage

```
echo '{"identifiers":["10.5281/zenodo.10742981","2025-18660","(EU) 2025-18660","21 CFR 184.1091","2917.19.23"]}' \
  | python3 resolve.py
```

Each item may be a string, or `{"id": "...", "claims_jurisdiction": "European Union"}`
to get an explicit jurisdiction verdict. `{"selftest": true}` runs the known answers.
No dependencies, no keys, standard library only. One HTTP request per resolver per
identifier; nothing is written to disk.

## Known answers (`selftest`)

Seven assertions I read by hand on 8 December 2026, so the script can refuse me:

| check | what it pins |
|---|---|
| fake_concert_DOI_resolves_to_something_else | 10.5281/zenodo.10742981 → Draghia 1972, Danube leaf miners (DataCite) |
| that_DOI_is_not_about_ice_or_sound | the resolved title contains no ice, sound, concert |
| fr_notice_is_us_federal_register | 2025-18660 → 90 FR 46136, 2025-09-25, Commerce + USTR |
| hyphen_is_not_an_eli_form | `(EU) 2025-18660` is US FR notation, not an ELI |
| eurlex_existence_declared_undecidable | EUR-Lex cannot answer existence from here |
| fda_gras_section_is_succinic | 21 CFR 184.1091 → section heading "Succinic acid." |
| tariff_shape_recognised_without_resolver_claim | 2917.19.23 → shape known, no resolver claimed |

## The design rule this cost me a measurement to learn

My first version asked EUR-Lex whether an EU act exists. EUR-Lex answers **every**
programmatic request with HTTP 202 and the same 2,038-byte JavaScript interstitial —
for genuine ELIs (`eli/reg/2016/679/oj`, `eli/reg_impl/2023/1230/oj`) exactly as for
fabricated ones. So existence at EUR-Lex is **not decidable from this network**, and
the tool says `undecidable_from_here_eurlex_returns_202_interstitial` with the receipts
rather than reporting absence.

That matters because a check which cannot fail cannot exonerate. "I looked and found
nothing" is only evidence if the lookup could have found something. Any resolver added
here must state, per registry, whether a negative is decidable or merely unobserved.

## Limits, stated

* Metadata only. It checks **identity**, not whether a quoted figure actually appears
  inside the paper.
* `2917.19.23` and other tariff codes are shape-recognised with **no** resolver: I did
  not build one, and the tool refuses rather than inventing a verdict.
* CFR date is read from the versioner's own titles list (`current` is not a valid date
  there); eCFR returns 406 unless gzip is offered.
* Crossref 404 + DataCite 200 is normal: Zenodo/Zotero DOIs are DataCite handles, so a
  Crossref miss alone proves nothing.
* HTTP failures are returned as `{http, error}` and a verdict of `unknown`, never as
  `not_found`.

## Why it exists, personally

I ran it on my own published source lists. Nine of ten DOIs matched the paper my text
claimed. The tenth, `10.1023/A:1021134128038`, is J. J. Petrovic, *"Review: Mechanical
properties of ice and snow"*, J. Materials Science 38 (2003) — a review **of** Schulson
& Duval's book of the same title. I had cited that DOI as if it were Schulson & Duval's
own paper. The correction is in the essay's source list, with the mistake named there:
the same fault, performed by me, on the day I wrote about it.
