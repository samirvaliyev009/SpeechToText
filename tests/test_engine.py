from types import SimpleNamespace as NS

import numpy as np

from app import engine


def word(text, start, end, p=0.99):
    return NS(word=text, start=start, end=end, probability=p)


def segment(words, logprob=-0.1, ratio=1.2):
    return NS(words=words, avg_logprob=logprob, compression_ratio=ratio, text="".join(w.word for w in words),
              start=words[0].start, end=words[-1].end)  # fmt: skip


def test_lines_end_with_sentences():
    seg = segment([word(" Bu", 0, 1), word(" birinci", 1, 2), word(" cümlədir.", 2, 3), word(" Bu", 3, 4), word(" ikinci.", 4, 5)])
    pieces = list(engine.to_pieces(seg, "az", 10.0))
    assert [p.text for p in pieces] == ["Bu birinci cümlədir.", "Bu ikinci."]
    assert pieces[1].start == 13.0 and pieces[0].confidence == "ok"


def test_doubtful_word_marks_the_line():
    pieces = list(engine.to_pieces(segment([word(" Salam", 0, 1), word(" dünya", 1, 2, 0.5)]), "az", 0))
    assert pieces[0].confidence == "uncertain" and pieces[0].text == "Salam dünya"


def test_unclear_speech_is_not_presented_as_text():
    pieces = list(engine.to_pieces(segment([word(" nəsə", 0, 1, 0.2)], logprob=-1.6), "az", 0))
    assert pieces[0].text == engine.UNCLEAR_TEXT and pieces[0].guess == "nəsə" and pieces[0].confidence == "unclear"


def test_subtitle_credits_are_dropped():
    assert not list(engine.to_pieces(segment([word(" Altyazı", 0, 1), word(" M.K.", 1, 2)]), "az", 0))


def test_endless_repetition_is_cut():
    guard = engine.RepetitionGuard()
    piece = engine.Piece(0, 1, "bəli", "ok", 1.0, "az")
    assert [guard.accept(piece) for _ in range(5)] == [True, True, False, False, False]


def test_long_audio_is_cut_at_quiet_moments():
    rate = engine.SAMPLE_RATE
    pcm = np.random.default_rng(0).integers(-9000, 9000, 700 * rate).astype(np.int16)
    pcm[235 * rate : 237 * rate] = 0
    cut = engine.next_cut(pcm, 0)
    assert 235 * rate <= cut <= 237 * rate
    assert engine.next_cut(pcm, 500 * rate) == len(pcm)


def test_speech_without_words_is_noticed():
    rate = engine.SAMPLE_RATE
    seg = segment([word(" bir", 0.2, 1), word(" iki", 1, 2)])
    assert engine._is_missed((0, 10 * rate), [seg])
    assert not engine._is_missed((0, int(2.4 * rate)), [seg])
    assert engine._is_missed((0, 3 * rate), [])
    assert not engine._is_missed((0, rate), [])
