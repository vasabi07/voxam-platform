"""Option letters are positions; printed labels left over from before the ingestion shuffle must not survive."""
from lib.mcq_options import clean_options, lettered_options, strip_option_label

# A stored question as ingestion left it: shuffled, labels stale, key by position (C = "A. V = IR").
STORED = ["C. $V = R/I$", "D. $V = I + R$", "A. $V = I R$", "B. $V = I/R$"]


def test_lettered_options_relabels_by_position():
    assert lettered_options(STORED) == ["A. $V = R/I$", "B. $V = I + R$", "C. $V = I R$", "D. $V = I/R$"]


def test_key_matches_the_text_after_relabelling():
    correct = "C"
    assert lettered_options(STORED)[ord(correct) - 65].endswith("$V = I R$")


def test_options_without_labels_are_unchanged():
    opts = ["3 A", "2 A", "4 A", "6 A"]
    assert clean_options(opts) == opts
    assert lettered_options(opts) == ["A. 3 A", "B. 2 A", "C. 4 A", "D. 6 A"]


def test_label_forms_match_the_exam_screen():
    assert strip_option_label("b) Voltage") == "Voltage"
    assert strip_option_label("  D.Capacitance") == "Capacitance"


def test_text_that_only_starts_with_a_capital_is_kept():
    # "A current that ..." and "Because ..." are not labels.
    assert strip_option_label("A current that varies with time") == "A current that varies with time"
    assert strip_option_label("Because the ions block electron flow") == "Because the ions block electron flow"


def test_empty_and_missing():
    assert clean_options(None) == []
    assert lettered_options([]) == []
