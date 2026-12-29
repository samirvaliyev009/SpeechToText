import random

import pytest

from app import fulltext
from app.textutil import az_lower, count_words, fold, sort_key


def test_azerbaijani_lower_case():
    assert az_lower("İSTİQLAL IŞIQ Əli ÖĞÜZ ÇAY") == "istiqlal ışıq əli öğüz çay"


def test_search_form_ignores_diacritics_and_keeps_length():
    assert fold("Bakı ŞƏHƏRİ") == "baki seheri"
    text = "Gəncə, İçərişəhər, ığdır"
    assert len(fold(text)) == len(text)


def test_alphabetical_order():
    names = ["Zaur", "Ənvər", "Çingiz", "Cavid", "Emin", "Fərid", "Xalid", "Həsən", "İlqar", "Iraq", "Şahin", "Sabir"]
    expected = ["Cavid", "Çingiz", "Emin", "Ənvər", "Fərid", "Həsən", "Xalid", "Iraq", "İlqar", "Sabir", "Şahin", "Zaur"]
    assert sorted(names, key=sort_key) == expected


def test_word_count():
    assert count_words("1966-cı ildə, Bakıda – 3 nəfər.") == 5


PIECES = [("Salam, necəsiniz?", " "), ("Bu gün hava yaxşıdır.", "\n\n"), ("Sabah görüşərik.", " ")]


def test_full_text_edit_inside_one_segment():
    new = fulltext.join(PIECES).replace("yaxşıdır", "çox gözəldir")
    assert fulltext.split(PIECES, new) == [PIECES[0], ("Bu gün hava çox gözəldir.", "\n\n"), PIECES[2]]


def test_full_text_deleting_a_whole_segment():
    new = "Salam, necəsiniz? Sabah görüşərik."
    result = fulltext.split(PIECES, new)
    assert [t for t, _ in result] == ["Salam, necəsiniz?", "", "Sabah görüşərik."]
    assert fulltext.join(result) == new


def test_full_text_appending():
    new = fulltext.join(PIECES).rstrip() + " Sağ olun!"
    assert [t for t, _ in fulltext.split(PIECES, new)][2] == "Sabah görüşərik. Sağ olun!"


@pytest.mark.parametrize("seed", range(200))
def test_full_text_never_loses_text(seed):
    rng = random.Random(seed)
    words = "bu bir sınaq mətnidir və burada söz çoxdur . , \n".split(" ")
    pieces = [(" ".join(rng.choices(words, k=rng.randint(1, 8))).strip() or "x", rng.choice([" ", "\n\n"])) for _ in range(rng.randint(1, 8))]
    text = fulltext.join(pieces)
    for _ in range(rng.randint(1, 4)):
        a, b = sorted((rng.randrange(len(text) + 1), rng.randrange(len(text) + 1)))
        text = text[:a] + " ".join(rng.choices(words, k=rng.randint(0, 5))) + text[b:]
    result = fulltext.split(pieces, text)
    assert len(result) == len(pieces)
    assert fulltext.join(result).strip() == text.strip()
