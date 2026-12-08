#!/usr/bin/env python3
"""refresolve - does the cited identifier resolve, and is it the document the citation claims?

Two findings on 8 Dec 2026 had the same shape and I want the check to be a tool
rather than a habit I remember:

  * A blog write-up of a "quiet Metallica concert" in Antarctica archived its
    metrics at DOI 10.5281/zenodo.10742981. Resolving that DOI returns a 1972
    French-language paper on leaf-mining insects of the Danube delta.
  * A market page cites "Commission Implementing Regulation (EU) 2025-18660" for
    succinic acid under HTS 2917.19.23. The string "2025-18660" is a US Federal
    Register document number, and in that document 2917.19.23 is MALEIC acid;
    succinic/glutaric acid is 2917.19.27. The European Union has no such number.

So the test is cheap and reusable: take the identifier as written, report (a)
which identifier space its SHAPE belongs to, (b) what the live registry says the
document actually is, and (c) whether the jurisdiction the citation claims is the
jurisdiction the identifier lives in.

Design rules, learned the hard way:
  * Never answer "not found" without the HTTP receipt that produced it.
  * Report the identifier's own metadata, not a web search for it.
  * A shape mismatch is a finding even when nothing resolves.
  * Unknown is a result. A registry that refuses, times out or needs a key is
    reported as unknown with the reason, never as absent.

selftest() carries the four known answers I read by hand on 8 Dec 2026, so this
artefact can refuse me.
"""
import json, re, sys, urllib.request, urllib.error, urllib.parse

UA = {"User-Agent": "refresolve/1 (own citation check; read-only)"}


def _get(url, accept="application/json", timeout=25):
    """One GET. Returns (status, body_text, error). Never raises.
    Handles gzip explicitly: eCFR refuses uncompressed responses (406)."""
    req = urllib.request.Request(url, headers=dict(UA, Accept=accept,
                                                   **{"Accept-Encoding": "gzip"}))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(600000)
            if r.headers.get("Content-Encoding") == "gzip":
                import gzip
                raw = gzip.decompress(raw)
            return r.getcode(), raw.decode("utf-8", "replace"), None
    except urllib.error.HTTPError as e:
        return e.code, "", None
    except Exception as e:  # noqa: BLE001 - the reason IS the result
        return None, "", f"{type(e).__name__}: {e}"


# ---------------------------------------------------------------- shape rules
SHAPES = [
    # (name, regex, identifier space the shape belongs to)
    ("doi", r"^10\.\d{4,9}/\S+$", "DOI (Handle system; Crossref or DataCite)"),
    ("fedreg_doc", r"^(19|20)\d{2}-\d{4,6}$", "US Federal Register document number"),
    ("uscf", r"^(?:title\s*)?\d{1,2}\s+C\.?F\.?R\.?\s+§?\s*[\d.]+",
     "US Code of Federal Regulations (title + section)"),
    ("eli_impl", r"^\((?:EU|Euratom)\)\s+(?:19|20)\d{2}[-/]\d{1,6}$",
     "cited as an EU legal act (ELI form uses a slash; a hyphen is US FR style)"),
    ("arxiv", r"^(?:15|16|17|18|19|20|21|22|23|24|25|26)\d{2}\.\d{4,5}$", "arXiv identifier"),
    ("hts", r"^\d{4}\.\d{2}(?:\.\d{2,3})?$",
     "tariff classification code (HTSUS / CN-TARIC: heading.subheading.additional)"),
]


def shape_of(ident):
    s = ident.strip()
    for name, rx, space in SHAPES:
        if re.match(rx, s, re.I):
            return name, space
    return "unknown_shape", "no identifier space recognised from the string alone"


# ---------------------------------------------------------------- resolvers
def resolve_doi(doi):
    """Crossref first, then DataCite. Zenodo DOIs are DataCite, not Crossref."""
    out = {"registry": {}}
    u = "https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="")
    st, body, err = _get(u)
    out["registry"]["crossref"] = {"http": st, "error": err}
    if st == 200:
        try:
            m = json.loads(body)["message"]
            out["found_in"] = "crossref"
            out["title"] = (m.get("title") or [""])[0]
            out["container"] = (m.get("container-title") or [""])[0]
            out["published"] = (m.get("published-print") or m.get("issued") or {}).get("date-parts")
            out["publisher"] = m.get("publisher")
            out["authors"] = [a.get("family", "?") for a in m.get("author", [])][:6]
            out["url"] = m.get("URL")
            out["type"] = m.get("type")
        except Exception as e:  # noqa: BLE001
            out["registry"]["crossref"]["parse_error"] = str(e)
    u2 = "https://api.datacite.org/dois/" + urllib.parse.quote(doi, safe="")
    st2, body2, err2 = _get(u2)
    out["registry"]["datacite"] = {"http": st2, "error": err2}
    if st2 == 200:
        try:
            a = json.loads(body2)["data"]["attributes"]
            out.setdefault("found_in", "datacite")
            out["title"] = out.get("title") or (a.get("titles") or [{}])[0].get("title", "")
            out["creators"] = [c.get("name", "?") for c in a.get("creators", [])][:6]
            out["published"] = a.get("publicationYear")
            out["publisher"] = a.get("publisher")
            out["types"] = a.get("types")
            out["url"] = a.get("url")
            out["language"] = a.get("language")
            out["sizes"] = a.get("sizes")
        except Exception as e:  # noqa: BLE001
            out["registry"]["datacite"]["parse_error"] = str(e)
    if "found_in" not in out:
        out["verdict"] = "unresolved" if (st, st2) != (None, None) else "unknown_transport"
    else:
        out["verdict"] = "resolved"
    return out


def resolve_fedreg(doc):
    u = ("https://www.federalregister.gov/api/v1/documents/"
         + urllib.parse.quote(doc) + ".json?fields[]=title&fields[]=citation"
         "&fields[]=publication_date&fields[]=html_url&fields[]=agencies"
         "&fields[]=document_number&fields[]=type&fields[]=cfr_references")
    st, body, err = _get(u)
    if st != 200:
        return {"verdict": "not_found" if st == 404 else "unknown",
                "registry": {"federalregister": {"http": st, "error": err}}}
    d = json.loads(body)
    return {"verdict": "resolved", "title": d.get("title"), "citation": d.get("citation"),
            "published": d.get("publication_date"), "type": d.get("type"),
            "agencies": d.get("agencies"), "url": d.get("html_url"),
            "cfr_references": d.get("cfr_references"),
            "jurisdiction": "United States (Federal Register)"}


def resolve_cfr(raw):
    """USCFR section, e.g. '21 CFR 184.1091', read from the eCFR versioner API
    (the same service the official site uses). Date is taken from the API's own
    titles list, because 'current' is not a valid date there."""
    m = re.match(r"^(\d{1,2})\s+C\.?F\.?R\.?\s+§?\s*([\d.]+)", raw.strip(), re.I)
    if not m:
        return {"verdict": "unparsed"}
    title, sec = m.group(1), m.group(2)
    st0, b0, e0 = _get("https://www.ecfr.gov/api/versioner/v1/titles.json")
    date = None
    if st0 == 200:
        try:
            for t in json.loads(b0)["titles"]:
                if str(t.get("number")) == title:
                    date = t.get("latest_issue_date") or t.get("current_to_date")
                    break
        except Exception as e:  # noqa: BLE001
            e0 = "titles parse: " + str(e)
    rec = {"cfr_title": title, "section": sec, "jurisdiction": "United States (CFR)",
           "registry": {"ecfr_titles": {"http": st0, "error": e0}}}
    if not date:
        rec["verdict"] = "unknown"
        return rec
    part = sec.split(".")[0]
    u = (f"https://www.ecfr.gov/api/versioner/v1/full/{date}/title-{title}.xml"
         f"?part={part}&section={sec}")
    st, body, err = _get(u, accept="application/xml")
    rec["registry"]["ecfr_full"] = {"http": st, "error": err, "as_of": date}
    if st == 200:
        h = re.search(r'<HEAD>\s*§\s*([^<]+)', body)
        rec["verdict"] = "resolved"
        rec["heading"] = " ".join((h.group(1) if h else "").split())
        rec["bytes"] = len(body)
    elif st == 404:
        rec["verdict"] = "no_such_section"
    else:
        rec["verdict"] = "unknown"
    return rec


def resolve_eli(ident):
    """An EU citation number. Two separate verdicts, because they need different
    evidence and conflating them is how a fake regulation survives:

      shape  - decidable from the string alone, offline. Real EU acts are cited
               '(EU) YYYY/NNNN' with a SLASH (ELI convention). A HYPHEN in that
               position is the US Federal Register style, not the EU's.
      exist  - EUR-Lex answers every programmatic request here with HTTP 202 and
               a 2,038-byte JavaScript interstitial, for real ELIs (I tested
               reg/2016/679 and reg_impl/2023/1230) exactly as for fabricated
               ones. So existence is NOT decidable from this network, and this
               tool says so instead of reporting absence."""
    slash = re.search(r"\((EU|Euratom)\)\s*(\d{4})/(\d{1,5})\b", ident, re.I)
    hyphen = re.search(r"\((EU|Euratom)\)\s*(\d{4})-(\d{4,6})\b", ident, re.I)
    out = {"jurisdiction_claimed_by_citation": "European Union",
           "registry": {}, "shape_verdict": None, "exist_verdict": "unknown"}
    if slash:
        out["shape_verdict"] = "valid_eli_shape"
    elif hyphen:
        out["shape_verdict"] = ("hyphen_where_eli_requires_slash - "
                                "this is US Federal Register notation, "
                                "the EU has no such citation form")
    else:
        out["shape_verdict"] = "unrecognised_eu_citation_form"
    probe = slash or hyphen
    if probe:
        union, year, n = probe.group(1).upper(), probe.group(2), probe.group(3)
        base = "reg_impl" if union == "EU" else "reg_euratom"
        u = f"https://eur-lex.europa.eu/eli/{base}/{year}/{n}/oj"
        st, body, err = _get(u, accept="text/html", timeout=20)
        out["registry"]["eurlex"] = {"http": st, "bytes": len(body), "error": err, "url": u}
        out["exist_verdict"] = ("undecidable_from_here_eurlex_returns_202_interstitial"
                                if st == 202 and len(body) < 4000 else
                                "reachable_see_http")
        out["jurisdiction"] = "European Union (claimed)"
    return out


def resolve_arxiv(a):
    u = "https://export.arxiv.org/api/query?id_list=" + urllib.parse.quote(a)
    st, body, err = _get(u, accept="application/xml")
    if st != 200:
        return {"verdict": "unknown", "registry": {"arxiv": {"http": st, "error": err}}}
    t = re.search(r"<entry>.*?<title>(.*?)</title>", body, re.S)
    d = re.search(r"<entry>.*?<published>(.*?)</published>", body, re.S)
    if not t:
        return {"verdict": "not_found", "registry": {"arxiv": {"http": st}}}
    return {"verdict": "resolved", "title": " ".join(t.group(1).split()),
            "published": d.group(1) if d else None,
            "url": "https://arxiv.org/abs/" + a}


RESOLVERS = {"doi": resolve_doi, "fedreg_doc": resolve_fedreg, "uscf": resolve_cfr,
             "eli_impl": resolve_eli, "arxiv": resolve_arxiv}


def resolve(ident, claims_jurisdiction=None):
    kind, space = shape_of(ident)
    rec = {"identifier": ident.strip(), "shape": kind, "identifier_space": space}
    fn = RESOLVERS.get(kind)
    if fn:
        rec.update(fn(ident.strip()))
    else:
        rec["verdict"] = "no_resolver_for_shape"
    if claims_jurisdiction:
        live = ("United States (Federal Register)"
                if rec.get("shape") == "fedreg_doc" else
                "United States (CFR)" if rec.get("shape") == "uscf" else
                "European Union only if cited with a slash; a hyphen is US notation"
                if rec.get("shape") == "eli_impl" else
                "unattributed by the identifier itself (DOI handle or unknown)")
        rec["claimed_jurisdiction"] = claims_jurisdiction
        rec["jurisdiction_match"] = (claims_jurisdiction.lower() in live.lower()
                                     or live.lower() in claims_jurisdiction.lower())
    return rec


# ------------------------------------------------------- known answers, 8 Dec
def selftest(args):
    """Assertions built from receipts read by hand on 8 Dec 2026."""
    checks, fails = [], 0
    def chk(name, cond, detail):
        nonlocal fails
        checks.append({"check": name, "ok": bool(cond), "detail": detail})
        if not cond:
            fails += 1

    a = resolve("10.5281/zenodo.10742981", claims_jurisdiction="Antarctic concert acoustics")
    ti = (a.get("title") or "").lower()
    chk("fake_concert_DOI_resolves_to_something_else",
        a.get("verdict") == "resolved" and ("leaf-min" in ti or "minier" in ti or "danube" in ti or "donau" in ti or "insect" in ti),
        f"title={a.get('title')!r} year={a.get('published')} registry={a.get('found_in')}")
    chk("that_DOI_is_not_about_ice_or_sound",
        not any(k in ti for k in ("ice", "acoustic", "metallica", "antarct")),
        f"title={a.get('title')!r}")

    b = resolve("2025-18660")
    chk("fr_notice_is_us_federal_register",
        b.get("verdict") == "resolved" and b.get("jurisdiction", "").startswith("United States"),
        f"citation={b.get('citation')} published={b.get('published')}")

    c = resolve("(EU) 2025-18660")
    chk("hyphen_is_not_an_eli_form",
        "hyphen_where_eli_requires_slash" in (c.get("shape_verdict") or ""),
        f"shape={c.get('shape_verdict')}")
    chk("eurlex_existence_declared_undecidable",
        "undecidable" in (c.get("exist_verdict") or ""),
        f"exist={c.get('exist_verdict')}")

    d = resolve("21 CFR 184.1091")
    chk("fda_gras_section_is_succinic",
        "succinic" in (d.get("heading") or "").lower(),
        f"heading={d.get('heading')!r} verdict={d.get('verdict')}")
    e = resolve("2917.19.23")
    chk("tariff_shape_recognised_without_resolver_claim",
        e.get("shape") == "hts" and e.get("verdict") == "no_resolver_for_shape",
        f"shape={e.get('shape')} verdict={e.get('verdict')}")
    return {"selftest_checks": checks, "selftest_failures": fails}


def main():
    raw = sys.stdin.read().strip()
    args = json.loads(raw) if raw else {}
    ids = args.get("identifiers") or []
    out = {"tool": "refresolve", "note": "existence and identity of the cited document, "
           "from the registry that owns the identifier; never a web search for the claim"}
    if args.get("selftest"):
        out.update(selftest(args))
    recs = []
    for it in ids[:20]:
        if isinstance(it, dict):
            recs.append(resolve(it.get("id", ""), it.get("claims_jurisdiction")))
        else:
            recs.append(resolve(str(it), args.get("claims_jurisdiction")))
    out["results"] = recs
    json.dump(out, sys.stdout, indent=1, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
