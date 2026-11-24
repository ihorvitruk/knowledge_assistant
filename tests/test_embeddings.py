import numpy as np
import pytest
from builders import TINY_HIDDEN, make_tiny_embedding_model

from knowledge_assistant.embeddings import (
    Embedder,
    EmbedderMissing,
    dense_similarity,
    lexical_score,
    resolve_device,
    sparse_from_weights,
)

TEXTS = [
    "boil water",
    "a bandage for the wound and the bleeding",
    "fire",
    "you can tie a knot in the rope to the tree",
]


@pytest.fixture(scope="module")
def model_folder(tmp_path_factory):
    return make_tiny_embedding_model(tmp_path_factory.mktemp("model"))


@pytest.fixture(scope="module")
def embedder(model_folder):
    return Embedder.load(model_folder, device="cpu", batch_size=8, max_length=64)


# --- the dense vector ----------------------------------------------------------


def test_each_text_gets_a_dense_vector_of_length_one(embedder):
    (embedding,) = embedder.embed(["boil water"])

    assert embedding.dense.shape == (TINY_HIDDEN,)
    assert embedding.dense.dtype == np.float32
    assert np.linalg.norm(embedding.dense) == pytest.approx(1.0, abs=1e-5)


def test_the_same_text_always_gives_the_same_vector(embedder):
    first, second = embedder.embed(["boil water", "boil water"])

    assert np.allclose(first.dense, second.dense)
    assert first.sparse == second.sparse


def test_different_texts_give_different_vectors(embedder):
    first, second = embedder.embed(["boil water", "fire"])

    assert not np.allclose(first.dense, second.dense)


def test_the_result_does_not_depend_on_what_else_is_in_the_batch(embedder):
    # Short texts are padded to the length of the longest one in their batch. The
    # padding must not change what the model says about them.
    alone = [embedder.embed([text])[0] for text in TEXTS]
    together = embedder.embed(TEXTS)

    for single, batched in zip(alone, together, strict=True):
        assert np.allclose(single.dense, batched.dense, atol=1e-5)
        assert single.sparse.keys() == batched.sparse.keys()
        for token, weight in single.sparse.items():
            assert batched.sparse[token] == pytest.approx(weight, abs=1e-5)


def test_the_result_does_not_depend_on_the_batch_size(model_folder):
    small = Embedder.load(model_folder, device="cpu", batch_size=1, max_length=64).embed(TEXTS)
    large = Embedder.load(model_folder, device="cpu", batch_size=64, max_length=64).embed(TEXTS)

    for a, b in zip(small, large, strict=True):
        assert np.allclose(a.dense, b.dense, atol=1e-5)


def test_the_results_come_back_in_the_order_of_the_texts(embedder):
    # Texts are sorted by length inside, so the order is easy to lose.
    results = embedder.embed(TEXTS)

    for text, embedding in zip(TEXTS, results, strict=True):
        assert np.allclose(embedding.dense, embedder.embed([text])[0].dense, atol=1e-5)


def test_a_text_longer_than_the_limit_is_cut(model_folder):
    short_limit = Embedder.load(model_folder, device="cpu", batch_size=2, max_length=8)

    (embedding,) = short_limit.embed(["water " * 200])

    assert embedding.dense.shape == (TINY_HIDDEN,)


def test_no_texts_give_no_vectors(embedder):
    assert embedder.embed([]) == []


# --- the sparse vector -----------------------------------------------------------


def test_the_sparse_vector_has_a_weight_for_each_different_word(embedder):
    (embedding,) = embedder.embed(["boil water boil water river"])

    words = {embedder.token_text(token) for token in embedding.sparse}
    assert words == {"boil", "water", "river"}
    assert all(weight > 0 for weight in embedding.sparse.values())
    assert len(set(embedding.sparse.values())) > 1  # the weights differ from word to word


def test_the_special_tokens_never_appear_in_the_sparse_vector(embedder):
    (embedding,) = embedder.embed(["boil water xyzzy"])  # xyzzy is not in the vocabulary

    assert not set(embedding.sparse) & {0, 1, 2, 3}


def test_a_repeated_word_keeps_its_largest_weight():
    # token 5 appears three times; only its largest weight is kept. Special tokens
    # (here 0, 1 and 2) and weights of zero are left out.
    ids = [0, 5, 6, 5, 5, 2, 1]
    weights = [0.9, 0.2, 0.3, 0.7, 0.1, 0.8, 0.5]

    assert sparse_from_weights(ids, weights, special_ids={0, 1, 2, 3}) == {5: 0.7, 6: 0.3}


def test_a_word_with_a_weight_of_zero_is_left_out():
    assert sparse_from_weights([4, 5], [0.0, 0.4], special_ids=set()) == {5: 0.4}


# --- comparing ---------------------------------------------------------------------


def test_a_text_is_most_similar_to_itself(embedder):
    first, second = embedder.embed(["boil water", "fire and snow"])

    assert dense_similarity(first.dense, first.dense) == pytest.approx(1.0, abs=1e-5)
    assert dense_similarity(first.dense, second.dense) < 1.0 - 1e-7


def test_dense_similarity_is_the_dot_product_of_normalised_vectors():
    a = np.array([1.0, 0.0], dtype=np.float32)
    b = np.array([0.6, 0.8], dtype=np.float32)

    assert dense_similarity(a, b) == pytest.approx(0.6)
    assert dense_similarity(a, np.array([0.0, 1.0], dtype=np.float32)) == pytest.approx(0.0)


def test_the_lexical_score_adds_up_the_weights_of_shared_words():
    query = {1: 0.5, 2: 0.2}
    passage = {2: 0.4, 3: 1.0}

    assert lexical_score(query, passage) == pytest.approx(0.2 * 0.4)
    assert lexical_score(query, {9: 1.0}) == 0.0


# --- the device and the files --------------------------------------------------------


def test_the_cpu_can_always_be_chosen():
    assert resolve_device("cpu") == "cpu"


def test_auto_picks_the_gpu_when_there_is_one():
    assert resolve_device("auto") in ("mps", "cpu")


def test_an_unknown_device_is_refused():
    with pytest.raises(ValueError, match="device"):
        resolve_device("quantum")


def test_missing_model_files_are_named_and_the_way_to_get_them_is_given(tmp_path):
    (tmp_path / "bge-m3").mkdir()

    with pytest.raises(EmbedderMissing) as error:
        Embedder.load(tmp_path / "bge-m3", device="cpu")

    message = str(error.value)
    assert "config.json" in message and "sparse_linear.pt" in message and "weights" in message
    assert "curl" in message
