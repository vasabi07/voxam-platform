"""Tests for lib/article_text.py: article body extraction and the body-level paywall check."""

from lib.article_text import extract_article_text, looks_paywalled

BODY = [
    "Chief Minister V.D. Satheesan has called upon Members of Parliament from Keralam to jointly strive to secure central funds due to the State.",
    "He said that the financial restrictions imposed by the Union government have pushed the State into a difficult position over the past year.",
    "The meeting also discussed the proposed notification of eco-sensitive zones around protected areas, covering 98 villages in the draft.",
    "The State has also proposed excluding 33 villages from the draft notification, citing the impact on settled farming communities there.",
    "Opposition members asked for a separate meeting on the railway projects pending clearance from the Union ministry for several years now.",
]

# The Hindu's page starts with a hidden account dialog that reads like a paywall notice.
THE_HINDU_LIKE = f"""
<html><body>
<header><nav><a href="/">Home</a></nav></header>
<div class="dialog"><p>You are logged in. Loading... LOGOUT You don't have any Active Subscription. Subscribe now. Subscribed with another email? Logout and Login with that one.</p></div>
<main>
  <article>
    <h1>CM urges MPs to secure central funds</h1>
    <div class="body">{''.join(f'<p>{p}</p>' for p in BODY)}</div>
  </article>
  <section class="comments"><p>If you are already a registered user of The Hindu and logged in, you may continue to engage with our articles.</p></section>
</main>
<footer><p>Copyright reserved by the publisher, all rights reserved for this website and its content.</p></footer>
</body></html>
"""

TEASER = """
<html><body><article>
<p>The Supreme Court on Wednesday set aside the High Court order in a case that has been pending for several years now.</p>
<p>Subscribe to continue reading this article and get unlimited access to premium stories across the site today.</p>
</article></body></html>
"""


def test_account_dialog_is_not_part_of_the_body():
    body = extract_article_text(THE_HINDU_LIKE)
    assert "Satheesan" in body and "excluding 33 villages" in body
    assert "Active Subscription" not in body and "registered user" not in body and "Copyright" not in body


def test_full_article_is_not_flagged_as_paywalled():
    assert not looks_paywalled(extract_article_text(THE_HINDU_LIKE))


def test_a_real_teaser_is_flagged():
    body = extract_article_text(TEASER)
    assert looks_paywalled(body)


def test_short_body_counts_as_paywalled_or_failed():
    assert looks_paywalled("Too short to be an article.")
    assert looks_paywalled("")


def test_paywall_wording_inside_a_long_body_is_flagged():
    assert looks_paywalled("word " * 200 + " You have reached your limit for free articles this month.")


def test_empty_or_paragraph_free_html():
    assert extract_article_text("") == ""
    assert extract_article_text("<html><body><div>no paragraphs here at all</div></body></html>") == ""


def test_body_split_across_many_wrappers_falls_back_to_every_paragraph():
    html = "<html><body>" + "".join(f"<div><p>{p}</p></div>" for p in BODY) + "</body></html>"
    body = extract_article_text(html)
    assert "Satheesan" in body and "excluding 33 villages" in body


def test_output_is_capped():
    html = "<html><body><article>" + "".join(f"<p>{'sentence of article text ' * 10}</p>" for _ in range(100)) + "</article></body></html>"
    assert len(extract_article_text(html, max_chars=1000)) <= 1000
