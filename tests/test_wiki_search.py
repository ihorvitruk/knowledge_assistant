from types import SimpleNamespace

import numpy as np
import pytest
from builders import make_tokenizer
from conftest import kiwix_zim

from knowledge_assistant.config import Settings
from knowledge_assistant.passages import load_token_counter
from knowledge_assistant.wiki.kiwix import Kiwix
from knowledge_assistant.wiki.search import search_wiki


def page(title: str, text: str) -> str:
    return f"<html><body><h1>{title}</h1><p>{text}</p></body></html>"


def embed(texts):
    """A vector for each text: it points towards 'water' for texts that mention water, towards 'fire' for fire."""
    return [
        SimpleNamespace(
            dense=np.array([float("water" in t.lower()), float("fire" in t.lower()), 0.1], dtype=np.float32),
            sparse={},
        )
        for t in texts
    ]


@pytest.fixture
def setup(tmp_path, fake_kiwix):
    server = fake_kiwix()
    server.zims = [kiwix_zim("wiki_a_2025-01", "Wikipedia"), kiwix_zim("med_b_2025-01", "MedWiki")]
    server.results = {
        "wiki_a_2025-01": [("Water", "Water"), ("Fire", "Fire"), ("Rocks", "Rocks"), ("Skipped", "Skipped")],
        "med_b_2025-01": [("Hydration", "Hydration")],
    }
    server.pages = {
        "/content/wiki_a_2025-01/Water": page("Water", "Water is a liquid. You drink water to live."),
        "/content/wiki_a_2025-01/Fire": page("Fire", "Fire is hot. Fire burns wood."),
        "/content/wiki_a_2025-01/Rocks": page("Rocks", "Rocks are hard. Nothing else here."),
        "/content/wiki_a_2025-01/Skipped": page("Skipped", "Never fetched, water water."),
        "/content/med_b_2025-01/Hydration": page("Hydration", "Drink water when you are thirsty."),
    }
    settings = Settings(
        passages={"target_tokens": 60, "overlap_tokens": 5, "min_tokens": 5},
        wiki={"articles_per_zim": 3, "passages": 30},
    )
    counter = load_token_counter(make_tokenizer(tmp_path / "tokenizer.json"))

    def run(question="water to drink", keywords=None, **changes):
        used = settings if not changes else Settings(**{**settings.model_dump(), **changes})
        client = Kiwix(server.url)
        return search_wiki(client, client.zims(), question, keywords or question, embed, counter, used)

    return SimpleNamespace(server=server, run=run)


def test_passages_come_from_the_top_articles_of_each_zim_and_are_ranked_by_meaning(setup):
    found = setup.run()

    titles = [r.passage.title for r in found.results]
    assert titles[:2] == ["Water", "Hydration"] or titles[:2] == ["Hydration", "Water"]  # both about water
    assert "Rocks" in titles and "Skipped" not in titles  # three articles of the first ZIM, not four
    assert found.results[0].score >= found.results[-1].score


def test_each_result_says_which_zim_and_article_it_came_from_and_links_to_it(setup):
    found = setup.run()

    by_title = {r.passage.title: r.passage for r in found.results}
    assert by_title["Hydration"].zim == "MedWiki"
    assert by_title["Water"].url == f"{setup.server.url}/content/wiki_a_2025-01/Water"


def test_the_keywords_go_to_kiwix_and_the_question_to_the_ranking(setup):
    setup.run(question="water to drink", keywords="drinking water purification")

    searches = [r for r in setup.server.requests if r.startswith("/search")]
    assert searches and all("pattern=drinking+water+purification" in r for r in searches)


def test_at_most_the_configured_number_of_passages_is_kept(setup):
    found = setup.run(wiki={"articles_per_zim": 3, "passages": 2})

    assert len(found.results) == 2


def test_a_zim_that_is_turned_off_is_not_searched(setup):
    found = setup.run(wiki={"articles_per_zim": 3, "passages": 30, "disabled": ["med_b_2025-01"]})

    assert {r.passage.zim for r in found.results} == {"Wikipedia"}
    assert all("content=med_b_2025-01" not in r for r in setup.server.requests if r.startswith("/search"))
    assert ("MedWiki", "turned off in the settings") in found.skipped


def test_a_zim_can_be_turned_off_by_its_catalog_name_as_well(setup):
    found = setup.run(wiki={"articles_per_zim": 3, "passages": 30, "disabled": ["med_b"]})

    assert {r.passage.zim for r in found.results} == {"Wikipedia"}


def test_a_zim_without_a_full_text_index_is_skipped_and_the_search_says_so(setup):
    setup.server.zims.append(kiwix_zim("noindex_c_2025-01", "No Index", fulltext=False))

    found = setup.run()

    assert ("No Index", "has no full-text index") in found.skipped
    assert all("noindex_c" not in r for r in setup.server.requests if r.startswith("/search"))


def test_a_zim_whose_search_fails_is_skipped_and_the_others_still_answer(setup):
    setup.server.broken.add("wiki_a_2025-01")

    found = setup.run()

    assert {r.passage.zim for r in found.results} == {"MedWiki"}
    assert any(zim == "Wikipedia" and "wiki_a_2025-01" in why for zim, why in found.skipped)


def test_an_article_that_cannot_be_fetched_is_skipped_and_the_rest_is_used(setup):
    del setup.server.pages["/content/wiki_a_2025-01/Fire"]

    found = setup.run()

    assert "Fire" not in {r.passage.title for r in found.results}
    assert any("Fire" in why for _, why in found.skipped)


def test_nothing_found_gives_no_results_and_no_error(setup):
    setup.server.results = {}

    found = setup.run()

    assert found.results == [] and found.skipped == []


def test_the_counts_of_what_was_searched_are_reported(setup):
    found = setup.run()

    assert found.zims_searched == 2
    assert found.articles == 4  # 3 from the first ZIM and 1 from the second
    assert found.passages >= 4
