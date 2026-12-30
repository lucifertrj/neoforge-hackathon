import pytest

from rpa.tables import is_merged, split


@pytest.mark.parametrize(
    "cell",
    [
        "93.4% 94.4% 94.8%",
        "97.63% (1) 95.24% (2)",
        "70.34% ± 0.06 79.05% ± 0.05",
        "197K 421K",
        "0.5773 0.7113",
        "80.1 (GPT-4) 60.0 (GPT-4)",
        "9.06%↓ 3.2%↑",
    ],
)
def test_merged(cell):
    assert is_merged(cell)


@pytest.mark.parametrize(
    "cell",
    [
        "93.4%",
        "1, 000",
        "91, 729",
        "70.34% ± 0.06",
        "89.27% (1)",
        "40.2 / 54.9",
        "5 March 1979",
        "gpt-4o 98.0",
        "",
        "-",
        "1 : 100",
        "1.000 ⇒ 0.533",
        "0.452 [0.40, 0.50]",
    ],
)
def test_not_merged(cell):
    assert not is_merged(cell)


def test_rows_without_a_label_are_left_out_but_headers_and_empty_rows_stay():
    text = "|  | F1 |\n| --- | --- |\n| Zep | 63.8% |\n|  | 60.2% |\n|  | gpt-4o |"
    readable, damaged = split(text)
    assert damaged and readable == "|  | F1 |\n| --- | --- |\n| Zep | 63.8% |\n|  | gpt-4o |"
    whole = "|  | 2020 |\n| --- | --- |\n| Zep | 63.8% |"
    assert split(whole) == (whole, False)
