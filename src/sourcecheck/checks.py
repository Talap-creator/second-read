"""Source Check: an evidence card about an expert or a pitch author.

It gathers verifiable public signals, each with a link, and says plainly what
it could not check. It NEVER outputs a verdict like "fake" or "real":
absence of a signal is common for real people (new jobs, private profiles,
non-academics), and a wrong accusation can harm someone.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from urllib.parse import quote_plus, urljoin, urlparse

import httpx

# Wikimedia and others require a descriptive User-Agent with a project URL.
UA = {"User-Agent": os.environ.get("SOURCECHECK_UA",
      "source-check/0.1 (+https://github.com/Talap-creator/second-read; open-source journalism verification tool)")}
TIMEOUT = 12.0
FREE_MAIL = set("""gmail.com googlemail.com yahoo.com yahoo.co.uk outlook.com hotmail.com live.com msn.com aol.com
icloud.com me.com mac.com proton.me protonmail.com gmx.com gmx.de mail.com yandex.ru yandex.com mail.ru zoho.com
tutanota.com fastmail.com hey.com qq.com 163.com""".split())
SECOND_LEVEL = {"co.uk", "ac.uk", "gov.uk", "org.uk", "com.au", "edu.au", "co.nz", "co.jp", "ac.jp", "com.br",
                "edu.kz", "gov.kz", "com.kz", "co.in", "ac.in", "co.za", "ac.za"}
STAFF_PATHS = ["", "about", "about-us", "team", "our-team", "staff", "people", "leadership", "contact", "experts"]

DISCLAIMER = ("This card lists public signals, not a verdict. A missing signal is not evidence that a person is fake: "
              "many real experts have no ORCID, no staff page or a personal email. Verify by direct contact "
              "(call the organization's main line, not a number supplied in the pitch) before publishing.")


@dataclass
class Signal:
    check: str
    status: str            # observed | not_observed | could_not_check
    fact: str
    links: list[str] = field(default_factory=list)


@dataclass
class Card:
    name: str
    org: str | None
    email: str | None
    org_url: str | None
    signals: list[Signal] = field(default_factory=list)
    manual: list[tuple[str, str]] = field(default_factory=list)
    disclaimer: str = DISCLAIMER

    def to_dict(self):
        return asdict(self)


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return re.sub(r"\s+", " ", "".join(c for c in s if not unicodedata.combining(c))).lower().strip()


@lru_cache(maxsize=1)
def _psl():
    import tldextract

    # bundled Public Suffix List snapshot: no network call; private suffixes (github.io) count too
    return tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None, include_psl_private_domains=True)


def registrable(host: str) -> str:
    """The domain an organization actually registers: bbc.co.uk, bank.com.tr, someone.github.io."""
    host = host.lower().strip(".").split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    try:
        r = _psl()(host)
        dom = getattr(r, "top_domain_under_public_suffix", None) or r.registered_domain
        if dom:
            return dom
    except ImportError:  # pragma: no cover - tldextract is a dependency; keep a crude fallback
        parts = host.split(".")
        if len(parts) >= 3 and ".".join(parts[-2:]) in SECOND_LEVEL:
            return ".".join(parts[-3:])
        return ".".join(parts[-2:])
    return host


BROWSER_UA = {"User-Agent": "Mozilla/5.0 (compatible; source-check/0.1; open-source journalism tool)"}


def _get(client: httpx.Client, url: str, headers: dict | None = None, **kw):
    return client.get(url, headers=headers or UA, timeout=TIMEOUT, follow_redirects=True, **kw)


# ------------------------------------------------------------------ individual checks
def check_email_domain(email: str, org_url: str | None) -> list[Signal]:
    out = []
    domain = email.rsplit("@", 1)[-1].lower()
    if domain in FREE_MAIL:
        out.append(Signal("email domain", "observed",
                          f"Uses a free webmail address ({domain}). Common for freelancers and retirees; "
                          "it does not tie the sender to an organization."))
    elif org_url:
        od = registrable(urlparse(org_url if "://" in org_url else "https://" + org_url).netloc)
        if registrable(domain) == od:
            out.append(Signal("email domain", "observed", f"Email domain {domain} matches the organization's website domain {od}."))
        else:
            out.append(Signal("email domain", "not_observed",
                              f"Email domain {domain} does not match the organization's website domain {od}. "
                              "Organizations sometimes use several domains: check the org's own site."))
    else:
        out.append(Signal("email domain", "observed", f"Email is on the domain {domain} (no organization website given to compare)."))
    return out


def check_mx(domain: str) -> Signal:
    try:
        import dns.resolver

        ans = dns.resolver.resolve(domain, "MX", lifetime=8)
        hosts = sorted(str(r.exchange).rstrip(".") for r in ans)
        return Signal("mail servers (MX)", "observed", f"{domain} has mail servers: {', '.join(hosts[:3])}.")
    except Exception as e:
        name = type(e).__name__
        if name in ("NXDOMAIN",):
            return Signal("mail servers (MX)", "not_observed", f"The domain {domain} does not exist in DNS.")
        if name in ("NoAnswer",):
            return Signal("mail servers (MX)", "not_observed", f"{domain} publishes no MX record (mail may not be deliverable).")
        return Signal("mail servers (MX)", "could_not_check", f"DNS lookup for {domain} failed ({name}).")


def check_domain_age(client: httpx.Client, domain: str, today: dt.date | None = None) -> Signal:
    url = f"https://rdap.org/domain/{domain}"
    try:
        r = _get(client, url)
        if r.status_code == 404:
            return Signal("domain registration", "could_not_check", f"No RDAP record found for {domain} (some country domains do not publish RDAP).", [url])
        r.raise_for_status()
        events = {e.get("eventAction"): e.get("eventDate") for e in r.json().get("events", [])}
        reg = events.get("registration")
        if not reg:
            return Signal("domain registration", "could_not_check", f"RDAP for {domain} has no registration date.", [url])
        d = dt.date.fromisoformat(reg[:10])
        days = ((today or dt.date.today()) - d).days
        return Signal("domain registration", "observed", f"{domain} was registered on {d.isoformat()} ({days} days ago).", [url])
    except Exception as e:
        return Signal("domain registration", "could_not_check", f"RDAP lookup failed ({type(e).__name__}).", [url])


STAFF_TIMEOUT = 8.0
STAFF_BUDGET = 40.0  # seconds for all staff-page requests together


def _page_text(client: httpx.Client, url: str, public_only: bool) -> str | None:
    """HTML of a page, or None. public_only (web page): refuse local/private addresses at every redirect."""
    if public_only:
        from secondread.sources import fetch

        try:
            ctype, body, enc, _ = fetch(url, STAFF_TIMEOUT, public_only=True, headers=BROWSER_UA, max_bytes=5 * 1024 * 1024)
        except Exception:
            return None
        return body.decode(enc, "replace") if "html" in (ctype or "html") else None
    try:
        r = client.get(url, headers=BROWSER_UA, timeout=STAFF_TIMEOUT, follow_redirects=True)
    except Exception:
        return None
    if r.status_code != 200 or "html" not in r.headers.get("content-type", "html"):
        return None
    return r.text


def check_staff_pages(client: httpx.Client, name: str, org_url: str, staff_url: str | None = None,
                      public_only: bool = False) -> Signal:
    base = org_url if "://" in org_url else "https://" + org_url
    urls = [staff_url] if staff_url else []
    urls += [urljoin(base.rstrip("/") + "/", p) for p in STAFF_PATHS]
    target = fold(name)
    surname = target.split()[-1]
    checked, surname_hits = [], []
    t0 = time.monotonic()
    for u in dict.fromkeys(urls):
        if time.monotonic() - t0 > STAFF_BUDGET:
            break
        html_text = _page_text(client, u, public_only)
        if html_text is None:
            continue
        checked.append(u)
        text = fold(re.sub(r"<[^>]+>", " ", html_text))
        if target in text:
            return Signal("organization website", "observed", f"The full name appears on {u}.", [u])
        if re.search(rf"\b{re.escape(surname)}\b", text):
            surname_hits.append(u)
    if surname_hits:
        return Signal("organization website", "observed", f"Only the surname appears on: {', '.join(surname_hits)}.", surname_hits)
    if not checked:
        return Signal("organization website", "could_not_check", "Could not load the organization's pages (blocked, offline or JavaScript-only).", urls[:3])
    return Signal("organization website", "not_observed",
                  f"Name not found on {len(checked)} page(s) checked. Staff lists are often incomplete or rendered by JavaScript.", checked)


def check_orcid(client: httpx.Client, name: str, org: str | None) -> Signal:
    parts = name.split()
    q = f'given-names:{parts[0]} AND family-name:{parts[-1]}' if len(parts) > 1 else name
    url = f"https://pub.orcid.org/v3.0/expanded-search/?q={quote_plus(q)}&rows=10"
    try:
        r = client.get(url, headers={**UA, "Accept": "application/json"}, timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json()
        n = data.get("num-found", 0)
        res = data.get("expanded-result") or []
        if not n:
            return Signal("ORCID", "not_observed", "No ORCID record with this name (common outside academia).", [f"https://orcid.org/orcid-search/search?searchQuery={quote_plus(name)}"])
        links, matched = [], []
        for x in res[:10]:
            oid = x.get("orcid-id")
            links.append(f"https://orcid.org/{oid}")
            insts = x.get("institution-name") or []
            if org and any(fold(org) in fold(i) or fold(i) in fold(org) for i in insts):
                matched.append(f"https://orcid.org/{oid}")
        fact = f"{n} ORCID record(s) with this name."
        if org:
            fact += (f" {len(matched)} list an institution matching '{org}'." if matched else f" None of the first {len(res)} list '{org}'.")
        return Signal("ORCID", "observed", fact, matched or links[:3])
    except Exception as e:
        return Signal("ORCID", "could_not_check", f"ORCID search failed ({type(e).__name__}).", [url])


def check_openalex(client: httpx.Client, name: str, org: str | None) -> Signal:
    url = f"https://api.openalex.org/authors?search={quote_plus(name)}&per-page=5"
    try:
        r = _get(client, url)
        r.raise_for_status()
        res = r.json().get("results", [])
        res = [a for a in res if fold(a.get("display_name", "")).split()[-1:] == fold(name).split()[-1:]]
        if not res:
            return Signal("publications (OpenAlex)", "not_observed", "No author profile with this name in OpenAlex (it covers scholarly work, not journalism or industry).", [url])
        lines, links = [], []
        for a in res[:3]:
            insts = [i.get("display_name", "") for i in (a.get("last_known_institutions") or [])]
            years = [c["year"] for c in a.get("counts_by_year", []) if c.get("works_count")]
            org_match = org and any(fold(org) in fold(i) or fold(i) in fold(org) for i in insts)
            lines.append(f"{a.get('display_name')}: {a.get('works_count', 0)} works"
                         + (f", last known institution {', '.join(insts)}" if insts else "")
                         + (f", active in {min(years)}–{max(years)}" if years else "")
                         + (" (matches claimed organization)" if org_match else ""))
            links.append(a.get("id", "").replace("https://openalex.org/", "https://openalex.org/authors/") or url)
        return Signal("publications (OpenAlex)", "observed",
                      f"{len(res)} author profile(s) with this surname match. " + "; ".join(lines) + ". Same name can mean a different person.", links)
    except Exception as e:
        return Signal("publications (OpenAlex)", "could_not_check", f"OpenAlex search failed ({type(e).__name__}).", [url])


def check_wikipedia(client: httpx.Client, name: str) -> Signal:
    url = f"https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch=%22{quote_plus(name)}%22&format=json&srlimit=5"
    try:
        r = _get(client, url)
        r.raise_for_status()
        hits = r.json().get("query", {}).get("search", [])
        exact = [h["title"] for h in hits if fold(h["title"]) == fold(name)]
        if exact:
            link = "https://en.wikipedia.org/wiki/" + exact[0].replace(" ", "_")
            return Signal("Wikipedia", "observed", f"English Wikipedia has an article titled '{exact[0]}' (check it is the same person).", [link])
        if hits:
            return Signal("Wikipedia", "observed", f"The exact name is mentioned in {len(hits)} English Wikipedia article(s), none titled with it.",
                          ["https://en.wikipedia.org/wiki/" + h["title"].replace(" ", "_") for h in hits[:3]])
        return Signal("Wikipedia", "not_observed", "No English Wikipedia article mentions this exact name.")
    except Exception as e:
        return Signal("Wikipedia", "could_not_check", f"Wikipedia search failed ({type(e).__name__}).")


def manual_links(name: str, org: str | None) -> list[tuple[str, str]]:
    q = f'"{name}"' + (f' "{org}"' if org else "")
    return [
        ("News bylines / mentions", f"https://news.google.com/search?q={quote_plus(q)}"),
        ("Muck Rack (journalists)", f"https://muckrack.com/search/results?q={quote_plus(name)}"),
        ("LinkedIn (sign-in needed)", f"https://www.linkedin.com/search/results/people/?keywords={quote_plus(name)}"),
        ("Google Scholar", f"https://scholar.google.com/scholar?q={quote_plus(q)}"),
        ("Reverse-image search their photo", "https://lens.google.com/"),
    ]


# ------------------------------------------------------------------ top level
def build_card(name: str, org: str | None = None, email: str | None = None, org_url: str | None = None,
               staff_url: str | None = None, client: httpx.Client | None = None, public_only: bool = False) -> Card:
    if not name.split():
        raise ValueError("a name is needed")
    card = Card(name=" ".join(name.split()), org=org, email=email, org_url=org_url)
    own = client is None
    client = client or httpx.Client()
    try:
        if email and "@" in email:
            domain = email.rsplit("@", 1)[-1].lower()
            card.signals += check_email_domain(email, org_url)
            card.signals.append(check_mx(domain))
            if domain not in FREE_MAIL:
                card.signals.append(check_domain_age(client, registrable(domain)))
        else:
            card.signals.append(Signal("email", "could_not_check", "No email given."))
        if org_url:
            od = registrable(urlparse(org_url if "://" in org_url else "https://" + org_url).netloc)
            if not email or registrable(email.rsplit("@", 1)[-1]) != od:
                card.signals.append(check_domain_age(client, od))
            card.signals.append(check_staff_pages(client, card.name, org_url, staff_url, public_only=public_only))
        else:
            card.signals.append(Signal("organization website", "could_not_check", "No organization website given, so no staff page was checked."))
        card.signals.append(check_orcid(client, card.name, org))
        card.signals.append(check_openalex(client, card.name, org))
        card.signals.append(check_wikipedia(client, card.name))
    finally:
        if own:
            client.close()
    card.manual = manual_links(card.name, org)
    return card


def to_text(card: Card) -> str:
    mark = {"observed": "+", "not_observed": "-", "could_not_check": "?"}
    lines = [f"Source Check: {card.name}" + (f" — claims: {card.org}" if card.org else "") + (f" <{card.email}>" if card.email else ""), ""]
    for s in card.signals:
        lines.append(f" [{mark[s.status]}] {s.check}: {s.fact}")
        for l in s.links[:3]:
            lines.append(f"       {l}")
    lines += ["", " Not checked automatically (do these by hand):"]
    lines += [f"   - {t}: {u}" for t, u in card.manual]
    lines += ["", " " + card.disclaimer]
    return "\n".join(lines)
