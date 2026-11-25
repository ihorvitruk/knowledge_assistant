import pytest
from builders import make_tiny_reranker_model

from knowledge_assistant.rerank import Reranker, RerankerMissing

QUESTION = "how to boil water"
TEXTS = [
    "boil the water in a pot",
    "a bandage for the wound",
    "fire and snow",
    "you can tie a knot in the rope to the tree and the stone in the wind",
]


@pytest.fixture(scope="module")
def model_folder(tmp_path_factory):
    return make_tiny_reranker_model(tmp_path_factory.mktemp("reranker"))


@pytest.fixture(scope="module")
def reranker(model_folder):
    return Reranker.load(model_folder, device="cpu", batch_size=8, max_length=64)


def test_each_passage_gets_one_score_in_the_order_of_the_passages(reranker):
    scores = reranker.score(QUESTION, TEXTS)

    assert len(scores) == len(TEXTS)
    assert all(0.0 < s < 1.0 for s in scores)  # a probability-like number, not a raw logit
    assert len(set(scores)) == len(TEXTS)  # different passages are told apart


def test_the_same_pair_always_gets_the_same_score(reranker):
    assert reranker.score(QUESTION, TEXTS) == reranker.score(QUESTION, TEXTS)


def test_the_score_does_not_depend_on_what_else_is_in_the_batch(reranker):
    alone = reranker.score(QUESTION, [TEXTS[1]])[0]
    together = reranker.score(QUESTION, TEXTS)[1]

    assert alone == pytest.approx(together, abs=1e-4)


def test_the_score_does_not_depend_on_the_batch_size(model_folder):
    small = Reranker.load(model_folder, device="cpu", batch_size=1, max_length=64).score(QUESTION, TEXTS)
    large = Reranker.load(model_folder, device="cpu", batch_size=16, max_length=64).score(QUESTION, TEXTS)

    assert small == pytest.approx(large, abs=1e-4)


def test_the_question_and_the_passage_are_read_together_so_the_question_matters(reranker):
    first = reranker.score("boil water", [TEXTS[0]])[0]
    second = reranker.score("fire snow wind", [TEXTS[0]])[0]

    assert first != second


def test_the_question_and_the_passage_are_not_interchangeable(reranker):
    assert reranker.score("boil water", ["fire and snow"])[0] != reranker.score("fire and snow", ["boil water"])[0]


def test_a_long_passage_is_cut_but_never_the_question(model_folder):
    short = Reranker.load(model_folder, device="cpu", batch_size=4, max_length=16)
    long_text = " ".join(["water"] * 200)

    # the question (4 words) is kept whole, so a different question still changes the score
    assert short.score("boil the water now", [long_text])[0] != short.score("fire snow wind rope", [long_text])[0]
    assert len(short.score("boil the water now", [long_text])) == 1


def test_no_passages_give_no_scores(reranker):
    assert reranker.score(QUESTION, []) == []


def test_missing_model_files_are_named_and_the_way_to_get_them_is_given(tmp_path):
    with pytest.raises(RerankerMissing) as error:
        Reranker.load(tmp_path / "bge-reranker-v2-m3", device="cpu")

    message = str(error.value)
    assert "model.safetensors" in message and "tokenizer.json" in message and "curl" in message
