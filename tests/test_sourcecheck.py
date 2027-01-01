import datetime as dt
import json

import httpx

from sourcecheck import checks


def test_registrable():
    assert checks.registrable("www.news.bbc.co.uk") == "bbc.co.uk"
    assert checks.registrable("mail.example.edu") == "example.edu"


def test_email_domain_signals():
    s = checks.check_email_domain("jane@gmail.com", "https://example.edu")[0]
    assert "free webmail" in s.fact
    s = checks.check_email_domain("jane@cs.example.edu", "https://www.example.edu")[0]
    assert s.status == "observed" and "matches" in s.fact
    s = checks.check_email_domain("jane@example-research.com", "https://example.edu")[0]
    assert s.status == "not_observed"


def _client(routes):
    def handler(req: httpx.Request):
        for frag, (code, body) in routes.items():
            if frag in str(req.url):
                if isinstance(body, (dict, list)):
                    return httpx.Response(code, json=body)
                return httpx.Response(code, text=body, headers={"content-type": "text/html"})
        return httpx.Response(404, text="")
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_domain_age():
    c = _client({"rdap.org": (200, {"events": [{"eventAction": "registration", "eventDate": "2026-12-01T00:00:00Z"}]})})
    s = checks.check_domain_age(c, "new-think-tank.org", today=dt.date(2026, 12, 31))
    assert s.status == "observed" and "30 days ago" in s.fact


def test_staff_page_found_and_not_found():
    c = _client({"example.edu/team": (200, "<html><h2>Jane Doe</h2> Director</html>"), "example.edu/": (200, "<html>Welcome</html>")})
    assert checks.check_staff_pages(c, "Jane Doe", "https://example.edu").status == "observed"
    assert checks.check_staff_pages(c, "Bob Roe", "https://example.edu").status == "not_observed"


def test_card_never_contains_verdict_words():
    routes = {
        "rdap.org": (200, {"events": []}),
        "orcid.org": (200, {"num-found": 0, "expanded-result": []}),
        "openalex.org": (200, {"results": []}),
        "wikipedia.org": (200, {"query": {"search": []}}),
    }
    card = checks.build_card("Nobody Atall", org="Institute of Nothing", client=_client(routes))
    text = json.dumps(card.to_dict()).lower()
    for w in ("fake", "fraud", "scam", "verified", "legit"):
        assert w not in text.replace("not evidence that a person is fake", "")
    assert "not a verdict" in card.disclaimer
    assert any(s.status in ("not_observed", "could_not_check") for s in card.signals)


def test_shared_public_suffix_is_not_a_match():
    # review finding: x@evil.com.tr was reported as matching https://bank.com.tr
    assert checks.registrable("evil.com.tr") != checks.registrable("bank.com.tr")
    s = checks.check_email_domain("x@evil.com.tr", "https://bank.com.tr")[0]
    assert s.status == "not_observed"
    s = checks.check_email_domain("a@alice.github.io", "https://bob.github.io")[0]
    assert s.status == "not_observed"


def test_blank_name_is_refused():
    import pytest

    with pytest.raises(ValueError):
        checks.build_card("   ")
