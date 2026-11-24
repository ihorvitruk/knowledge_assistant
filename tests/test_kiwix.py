import pytest
from conftest import kiwix_zim

from knowledge_assistant.wiki.kiwix import Kiwix, KiwixError


def test_the_catalog_lists_each_zim_with_what_the_command_shows(fake_kiwix):
    server = fake_kiwix()
    server.zims = [
        kiwix_zim("wikipedia_en_all_nopic_2026-06", "Wikipedia", articles=19191219, flavour="nopic"),
        kiwix_zim("libretexts.org_en_chem_2025-01", "Chemistry LibreTexts", fulltext=False, articles=89351),
        kiwix_zim("wiki_fr_all_2025-01", "Wikipédia", language="fra"),
    ]

    zims = Kiwix(server.url).zims()

    assert [z.id for z in zims] == ["wikipedia_en_all_nopic_2026-06", "libretexts.org_en_chem_2025-01", "wiki_fr_all_2025-01"]
    first, second, third = zims
    assert (first.title, first.language, first.articles, first.flavour) == ("Wikipedia", "eng", 19191219, "nopic")
    assert first.fulltext is True and second.fulltext is False
    assert third.language == "fra"


def test_a_zim_is_known_by_its_content_id_and_by_its_name(fake_kiwix):
    server = fake_kiwix()
    server.zims = [kiwix_zim("mdwiki_en_all_maxi_2025-11", "MDWiki")]

    zim = Kiwix(server.url).zims()[0]

    assert zim.id == "mdwiki_en_all_maxi_2025-11" and zim.name == "mdwiki_en_all_maxi"
    assert zim.matches("mdwiki_en_all_maxi_2025-11") and zim.matches("mdwiki_en_all_maxi")
    assert not zim.matches("mdwiki")


def test_search_gives_the_title_the_link_and_the_size_of_each_article(fake_kiwix):
    server = fake_kiwix()
    server.results["zim_a_2025-01"] = [("Water purification", "Water_purification"), ("Boiling", "Boiling")]

    found = Kiwix(server.url).search("zim_a_2025-01", "boil water", limit=3)

    assert [(f.title, f.link, f.words) for f in found.hits] == [
        ("Water purification", "/content/zim_a_2025-01/Water_purification", 1234),
        ("Boiling", "/content/zim_a_2025-01/Boiling", 1234),
    ]
    assert found.total == 2


def test_search_asks_one_zim_for_a_number_of_articles_in_the_xml_format(fake_kiwix):
    server = fake_kiwix()
    Kiwix(server.url).search("zim_a_2025-01", "boil water", limit=3)

    request = server.requests[-1]
    assert request.startswith("/search?")
    assert "content=zim_a_2025-01" in request and "pattern=boil+water" in request
    assert "pageLength=3" in request and "format=xml" in request


def test_search_that_finds_nothing_gives_an_empty_list(fake_kiwix):
    server = fake_kiwix()

    found = Kiwix(server.url).search("zim_a_2025-01", "xyzzy", limit=3)

    assert found.hits == [] and found.total == 0


def test_the_page_of_an_article_is_fetched_by_its_link(fake_kiwix):
    server = fake_kiwix()
    server.pages["/content/zim_a_2025-01/Boiling"] = "<html><body><h1>Boiling</h1></body></html>"

    html = Kiwix(server.url).fetch("/content/zim_a_2025-01/Boiling")

    assert "<h1>Boiling</h1>" in html


def test_a_link_with_unusual_characters_is_fetched_as_it_is_written(fake_kiwix):
    server = fake_kiwix()
    server.pages["/content/z/Stop_the_Bleeding_(Tourniquet_album)"] = "<p>x</p>"

    assert Kiwix(server.url).fetch("/content/z/Stop_the_Bleeding_%28Tourniquet_album%29") == "<p>x</p>"


def test_a_page_that_is_not_there_is_an_error_that_names_it(fake_kiwix):
    server = fake_kiwix()

    with pytest.raises(KiwixError, match="Missing"):
        Kiwix(server.url).fetch("/content/zim_a_2025-01/Missing")


def test_kiwix_that_is_down_is_named_with_its_address_and_the_way_to_start_it(free_port):
    with pytest.raises(KiwixError, match=str(free_port)) as error:
        Kiwix(f"http://127.0.0.1:{free_port}").zims()

    assert "docker compose up -d" in str(error.value)


def test_a_search_that_fails_is_an_error_that_names_the_zim(fake_kiwix):
    server = fake_kiwix()
    server.broken.add("zim_a_2025-01")

    with pytest.raises(KiwixError, match="zim_a_2025-01"):
        Kiwix(server.url).search("zim_a_2025-01", "water", limit=3)
