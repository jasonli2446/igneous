"""Which messages extraction reads (opted-in conversations long enough to be worth a call, whether or not their source
labels mail; never marketing or notifications), what the model sees of each, and a second reading of a message
replacing the first."""
import pytest
from pipeline_data import day, local_models, mail  # noqa: F401
from sqlalchemy import text

from igneous import llm
from igneous.graph import extract, spine

pytestmark = pytest.mark.usefixtures("local_models")
BODY = "Kai, the quarterly budget review moved to Thursday at noon in the large conference room. " * 4
NOTHING = {"people": [], "organizations": [], "topics": [], "commitments": [], "decisions": []}


def reading(monkeypatch, answers: list[dict] | None = None) -> list[str]:
    """The model, in place: it answers each call with the next of `answers` (else nothing found), and keeps what each
    call was sent."""
    sent: list[str] = []

    def model(system, user, schema, **_options):
        sent.append(user)
        return (answers.pop(0) if answers else NOTHING), {"input_tokens": 0, "output_tokens": 0}

    monkeypatch.setattr(llm, "structured", model)
    monkeypatch.setattr(llm.settings, "llm_sources", "gmail")
    return sent


def test_a_message_without_labels_is_read_and_automated_gmail_is_not(db, monkeypatch):
    mail(db, "plain", "me@x.test", ["kai@y.test"], "Budget", day(0), sent=True, body=BODY)
    mail(db, "promo", "deals@shop.test", ["me@x.test"], "Sale", day(1), body="A big sale, this week only. " * 12)
    # An Enron email, a text or an AI chat carries no labels at all; Gmail files promotions under a category.
    db.execute(text("UPDATE source_items SET raw_meta = raw_meta - 'labels' WHERE external_id = 'plain'"))
    db.execute(text("""UPDATE source_items SET raw_meta = jsonb_set(raw_meta, '{labels}',
                                                                  '["INBOX", "CATEGORY_PROMOTIONS"]')
                       WHERE external_id = 'promo'"""))
    db.commit()
    spine.run(db)
    read = reading(monkeypatch)
    assert extract.run(db, log=lambda *_: None) == 1
    assert len(read) == 1 and "quarterly budget review" in read[0]


def test_marketing_and_notifications_are_never_read_labels_or_not(db, monkeypatch):
    """Mail with no labels (an Enron mailbox) is told apart by its class (graph/item_class.py): an ad with an
    unsubscribe line, and an automated sender's notice, cost no call. The model sees who sent the rest, and its
    subject, above its body."""
    mail(db, "plain", "kai@y.test", ["me@x.test"], "Budget review", day(0), body=BODY, names={"kai@y.test": "Kai Moss"})
    mail(db, "ad", "offers@shop.test", ["me@x.test"], "Get a free CD player", day(1),
         body="Stay a customer for 90 days and we will send you a FREE CD player. To unsubscribe, reply STOP. " * 3)
    mail(db, "notice", "alerts@bank.test", ["me@x.test"], "Statement ready", day(2),
         body="Your monthly statement is ready to view online. Log in to see your balance and activity. " * 3)
    db.execute(text("UPDATE source_items SET raw_meta = raw_meta - 'labels'"))
    db.commit()
    spine.run(db)
    assert dict(db.execute(text("SELECT external_id, item_class FROM source_items")).all()) == {
        "plain": "conversation", "ad": "marketing", "notice": "notification"}
    read = reading(monkeypatch)
    assert extract.run(db, log=lambda *_: None) == 1
    assert len(read) == 1 and read[0].startswith("From: Kai Moss\nSubject: Budget review\n\nEmail body:")


def test_reading_a_message_again_replaces_what_the_last_reading_found(db, monkeypatch):
    """A new version reads the newest messages again. What it finds in one replaces what the last reading found
    there: a promise found again keeps its node (and so its status and cached checks), one no longer found goes, and
    so does a topic only that reading held."""
    mail(db, "plain", "kai@y.test", ["me@x.test"], "Budget review", day(0), body=BODY + " I will send the slides.")
    db.execute(text("UPDATE source_items SET raw_meta = raw_meta - 'labels'"))
    db.commit()
    spine.run(db)
    promise = {"who": "Kai", "what": "send the slides", "by_when": None, "quote": "I will send the slides."}
    first = {**NOTHING, "topics": ["Budget review", "Conference rooms"], "commitments": [promise],
             "decisions": [{"what": "moved to Thursday", "quote": "moved to Thursday at noon"}]}
    again = {**NOTHING, "topics": ["Budget review"], "commitments": [{**promise, "what": "send the slides to Kai"}]}
    reading(monkeypatch, [first, again])

    def found() -> dict:
        return {
            "claims": dict(db.execute(text("""SELECT props->>'what', id FROM nodes
                                              WHERE type IN ('Commitment', 'Decision')""")).all()),
            "topics": set(db.execute(text("SELECT name FROM nodes WHERE type = 'Topic'")).scalars()),
            "links": set(db.execute(text("SELECT type || ' ' || extractor_version FROM edges WHERE extractor = :x"),
                                    {"x": extract.EXTRACTOR}).scalars())}

    assert extract.run(db, log=lambda *_: None) == 1
    before = found()
    assert set(before["claims"]) == {"send the slides", "moved to Thursday"}
    assert before["topics"] == {"Budget review", "Conference rooms"} and before["links"] == {f"ABOUT {extract.VERSION}"}
    monkeypatch.setattr(extract, "VERSION", "next")
    assert extract.run(db, log=lambda *_: None) == 1
    after = found()
    assert after["claims"] == {"send the slides to Kai": before["claims"]["send the slides"]}  # its node, as read now
    assert db.execute(text("SELECT name FROM nodes WHERE type = 'Commitment'")).scalar() == "send the slides to Kai"
    assert after["topics"] == {"Budget review"} and after["links"] == {"ABOUT next"}
    assert extract.run(db, log=lambda *_: None) == 0  # read at this version: never again


def test_what_an_earlier_reading_found_in_marketing_goes(db, monkeypatch):
    """An earlier version read an ad as if it were a conversation, and found the ad's offer a promise. Extraction no
    longer reads it, so the next run takes out what that reading found there, and the topic only it held."""
    mail(db, "ad", "offers@shop.test", ["me@x.test"], "Get a free CD player", day(1),
         body="Stay a customer for 90 days and we will send you a FREE CD player. To unsubscribe, reply STOP. " * 3)
    db.execute(text("UPDATE source_items SET raw_meta = raw_meta - 'labels'"))
    db.commit()
    spine.run(db)
    item = db.execute(text("""SELECT si.id, si.occurred_at, n.id AS node_id FROM source_items si
                              JOIN nodes n ON n.source_item_id = si.id AND n.type = 'Message'""")).one()
    extract.store(db, item, "we will send you a FREE CD player", {
        **NOTHING, "topics": ["Free CD players"],
        "commitments": [{"who": "sender", "what": "send a CD player", "by_when": None,
                         "quote": "we will send you a FREE CD player"}]})
    db.commit()
    assert db.execute(text("SELECT count(*) FROM nodes WHERE type IN ('Commitment', 'Topic')")).scalar() == 2
    read = reading(monkeypatch)
    assert extract.run(db, log=lambda *_: None) == 0 and read == []
    assert db.execute(text("SELECT count(*) FROM nodes WHERE type IN ('Commitment', 'Topic')")).scalar() == 0
    assert db.execute(text("SELECT count(*) FROM edges WHERE extractor = :x"), {"x": extract.EXTRACTOR}).scalar() == 0
