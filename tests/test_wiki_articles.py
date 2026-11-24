from builders import make_tokenizer

from knowledge_assistant.config import PassageSettings
from knowledge_assistant.passages import load_token_counter
from knowledge_assistant.wiki.articles import article_passages

SETTINGS = PassageSettings(target_tokens=40, overlap_tokens=5, min_tokens=5)

PAGE = """<html><head><title>Boiling</title><style>.x{}</style></head><body>
<h1>Boiling</h1>
<p>Boiling is the rapid vaporization of a liquid. It occurs when the liquid is heated to its boiling point.</p>
<h2>Water</h2>
<p>Water boils at 100 degrees at sea level. At altitude it boils at a lower temperature.</p>
<h3>Safety</h3>
<p>Boiling for one minute makes most water safe to drink.</p>
<h2>See also</h2><ul><li>Evaporation</li><li>Steam</li></ul>
<h2>References</h2><ol><li>Some book, 1999.</li></ol>
<h2>External links</h2><p>Official site</p>
<p>This article is issued from Wikipedia. The text is available under Creative Commons Attribution-ShareAlike.</p>
</body></html>"""


def counter(tmp_path):
    return load_token_counter(make_tokenizer(tmp_path / "tokenizer.json"))


def make(tmp_path, page=PAGE, settings=SETTINGS):
    return article_passages(
        zim="Wikipedia", title="Boiling", url="http://kiwix/content/w/Boiling", html=page,
        count_tokens=counter(tmp_path), settings=settings,
    )  # fmt: skip


def test_an_article_becomes_passages_with_its_sections(tmp_path):
    passages = make(tmp_path)

    assert [p.section for p in passages] == ["", "Water", "Water > Safety"]
    assert "rapid vaporization" in passages[0].text
    assert "100 degrees" in passages[1].text
    assert "one minute" in passages[2].text.replace("\n", " ")


def test_the_section_is_the_trail_of_headings_without_the_title_of_the_article(tmp_path):
    assert all(not p.section.startswith("Boiling") for p in make(tmp_path))


def test_the_parts_that_are_no_text_for_a_reader_are_left_out(tmp_path):
    text = " ".join(p.text for p in make(tmp_path))

    for left_out in ("Evaporation", "Some book", "Official site", "Creative Commons", "{}"):
        assert left_out not in text


def test_every_passage_carries_the_names_and_the_link_a_citation_needs(tmp_path):
    for passage in make(tmp_path):
        assert passage.zim == "Wikipedia" and passage.title == "Boiling"
        assert passage.url == "http://kiwix/content/w/Boiling"


def test_a_long_section_is_cut_into_passages_of_the_target_size(tmp_path):
    long_page = "<h1>Long</h1><h2>Body</h2><p>" + " ".join(f"Sentence number {i} is here." for i in range(40)) + "</p>"

    passages = make(tmp_path, long_page)

    assert len(passages) > 3
    assert all(p.tokens <= SETTINGS.target_tokens + 10 for p in passages)
    assert {p.section for p in passages} == {"Body"}


def test_passages_are_numbered_from_zero_in_reading_order(tmp_path):
    assert [p.index for p in make(tmp_path)] == [0, 1, 2]


def test_a_page_with_no_text_gives_no_passages(tmp_path):
    assert make(tmp_path, "<html><body></body></html>") == []
