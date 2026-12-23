from pathlib import Path

import pandas as pd
import pytest

from keyword_finder.rules import LABEL_NEGATIVE, LABEL_REVIEW, analyze_terms, aplicar_regex, filtrar_stopwords

EXAMPLE = Path(__file__).parents[1] / "examples" / "search_terms.csv"


def csv(*rows: str) -> bytes:
    return "\n".join(("Campaign,search_term,cost,conversions", *rows)).encode()


def words(df: pd.DataFrame) -> set[str]:
    return set(df["word"])


def test_adds_cost_per_word_and_sorts_by_cost():
    df = analyze_terms(csv("A,Red Shoes,4,0", "A,red boots,3,0", "A,boots sale,9,0"))
    assert df[["word", "total_cost", "term_count"]].values.tolist() == [
        ["boots", 12.0, 2], ["sale", 9.0, 1], ["red", 7.0, 2],
    ]


def test_one_conversion_anywhere_excludes_the_word():
    df = analyze_terms(csv("A,crm free,50,0", "A,crm demo,10,1"))
    assert words(df) == {"free"}


def test_cost_must_be_above_the_minimum():
    assert words(analyze_terms(csv("A,exact,5,0", "A,above,5.01,0"))) == {"above"}


def test_extra_spaces_do_not_create_words():
    assert words(analyze_terms(csv("A,  crm   tool ,10,0"))) == {"crm", "tool"}


def test_missing_columns_are_reported():
    with pytest.raises(ValueError, match="conversions"):
        analyze_terms(b"Campaign,search_term,cost\nA,crm,10")


def test_drops_stopwords_in_both_languages_and_short_words():
    df = pd.DataFrame({"word": ["para", "the", "with", "tv", "crm"]})
    assert words(filtrar_stopwords(df)) == {"crm"}


@pytest.mark.parametrize("word", ["gratis", "empleo", "free", "FREE", "jobs", "log-in", "login", "salaries"])
def test_known_junk_is_negative(word):
    assert aplicar_regex(pd.DataFrame({"word": [word]}))["Clasificacion"].item() == LABEL_NEGATIVE


@pytest.mark.parametrize("word", ["freedom", "jobsite", "supportive", "crm"])
def test_junk_must_match_the_whole_word(word):
    assert aplicar_regex(pd.DataFrame({"word": [word]}))["Clasificacion"].item() == LABEL_REVIEW


def test_example_file_exercises_both_labels():
    df = aplicar_regex(filtrar_stopwords(analyze_terms(EXAMPLE.read_bytes())))
    labels = df.set_index("word")["Clasificacion"]
    assert labels["jobs"] == LABEL_NEGATIVE
    assert labels["telematics"] == LABEL_REVIEW
    assert "fleet" not in labels
