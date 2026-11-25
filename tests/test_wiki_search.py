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


# --- step 10: what is embedded is capped, and the same text is read once ----------------------------------------


def long_page(title: str, sentences: list[str]) -> str:
    """An article with one section for each sentence, so each sentence becomes a passage of its own."""
    body = "".join(f"<h2>Part {n}</h2><p>{s}</p>" for n, s in enumerate(sentences))
    return f"<html><body><h1>{title}</h1>{body}</body></html>"


def test_one_article_gives_at_most_the_configured_number_of_passages_to_the_embedding(setup):
    setup.server.zims = [kiwix_zim("wiki_a_2025-01", "Wikipedia")]
    setup.server.results = {"wiki_a_2025-01": [("Big", "Big")]}
    setup.server.pages = {"/content/wiki_a_2025-01/Big": long_page("Big", [f"Filler sentence number {n}." for n in range(20)])}

    found = setup.run(wiki={"articles_per_zim": 3, "passages": 30, "passages_per_article": 5})

    assert found.passages == 5  # what was embedded
    assert found.capped == 15  # what was left out


def test_the_passages_that_are_kept_are_the_ones_that_share_words_with_the_keywords(setup):
    setup.server.zims = [kiwix_zim("wiki_a_2025-01", "Wikipedia")]
    setup.server.results = {"wiki_a_2025-01": [("Big", "Big")]}
    sentences = [f"Filler sentence number {n}." for n in range(20)]
    sentences[17] = "A tourniquet stops bleeding."
    setup.server.pages = {"/content/wiki_a_2025-01/Big": long_page("Big", sentences)}

    found = setup.run(
        question="how do I stop bleeding", keywords="tourniquet bleeding",
        wiki={"articles_per_zim": 3, "passages": 30, "passages_per_article": 3},
    )  # fmt: skip

    assert any("tourniquet" in r.passage.text for r in found.results)  # kept although it is far from the start


def test_with_no_keyword_match_the_first_passages_of_the_article_are_kept(setup):
    setup.server.zims = [kiwix_zim("wiki_a_2025-01", "Wikipedia")]
    setup.server.results = {"wiki_a_2025-01": [("Big", "Big")]}
    setup.server.pages = {"/content/wiki_a_2025-01/Big": long_page("Big", [f"Filler sentence number {n}." for n in range(20)])}

    found = setup.run(keywords="unrelated", wiki={"articles_per_zim": 3, "passages": 30, "passages_per_article": 2})

    assert sorted(r.passage.index for r in found.results) == [0, 1]


def test_the_same_text_in_two_zim_files_is_embedded_and_returned_once(setup):
    same = "Boiling is the most certain way to make water safe. Bring it to a rolling boil."
    setup.server.results = {
        "wiki_a_2025-01": [("Portable water", "Portable_water")],
        "med_b_2025-01": [("Portable water", "Portable_water")],
    }
    setup.server.pages = {
        "/content/wiki_a_2025-01/Portable_water": page("Portable water", same),
        "/content/med_b_2025-01/Portable_water": page("Portable water", same.upper().replace("  ", " ")),
    }

    found = setup.run()

    assert len(found.results) == 1
    assert found.duplicates == 1
    assert found.results[0].passage.zim == "Wikipedia"  # the first ZIM keeps it


def test_the_same_title_with_different_text_in_two_zim_files_is_kept_twice(setup):
    setup.server.results = {
        "wiki_a_2025-01": [("Water", "Water")],
        "med_b_2025-01": [("Water", "Water")],
    }
    setup.server.pages = {
        "/content/wiki_a_2025-01/Water": page("Water", "Water is a liquid that you drink."),
        "/content/med_b_2025-01/Water": page("Water", "Water in the body: drink water when you are thirsty."),
    }

    found = setup.run()

    assert len(found.results) == 2 and found.duplicates == 0


def test_all_the_articles_together_give_at_most_the_budget_and_take_turns(setup):
    setup.server.zims = [kiwix_zim("wiki_a_2025-01", "Wikipedia")]
    setup.server.results = {"wiki_a_2025-01": [("Big", "Big"), ("Large", "Large")]}
    setup.server.pages = {
        "/content/wiki_a_2025-01/Big": long_page("Big", [f"Big filler {n}." for n in range(20)]),
        "/content/wiki_a_2025-01/Large": long_page("Large", [f"Large filler {n}." for n in range(20)]),
    }

    found = setup.run(wiki={"articles_per_zim": 3, "passages": 30, "passages_per_article": 10, "max_embedded": 6})

    assert found.passages == 6 and found.capped == 40 - 6
    assert sorted({r.passage.title for r in found.results}) == ["Big", "Large"]  # neither article takes all
    assert {r.passage.title for r in found.results if r.passage.index < 3} == {"Big", "Large"}


def test_a_copy_of_an_article_that_is_cut_differently_is_still_a_copy(setup):
    shared = " ".join(f"Boil word{n} to make water safe." for n in range(12))
    setup.server.results = {
        "wiki_a_2025-01": [("Portable_water", "Portable_water")],
        "med_b_2025-01": [("Portable_water", "Portable_water")],
    }
    setup.server.pages = {
        "/content/wiki_a_2025-01/Portable_water": page("Portable water", shared),
        "/content/med_b_2025-01/Portable_water": page("Portable water", "A new first sentence about the topic. " + shared),
    }

    found = setup.run()

    assert {r.passage.zim for r in found.results} == {"Wikipedia"} and found.duplicates >= 1


def test_two_passages_that_only_share_a_few_words_are_not_copies(setup):
    setup.server.results = {
        "wiki_a_2025-01": [("Water", "Water")],
        "med_b_2025-01": [("Hydration", "Hydration")],
    }
    setup.server.pages = {
        "/content/wiki_a_2025-01/Water": page("Water", "Water is a liquid. You drink water to live and boil it when it is unsafe."),
        "/content/med_b_2025-01/Hydration": page("Hydration", "You drink water to live. Drink water when you are thirsty, and rest."),
    }

    found = setup.run()

    assert {r.passage.zim for r in found.results} == {"Wikipedia", "MedWiki"} and found.duplicates == 0
