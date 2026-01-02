from app.paper_url import extract_arxiv_id


def test_extract_arxiv_id_from_abs_url() -> None:
    assert extract_arxiv_id("https://arxiv.org/abs/2101.00001") == "2101.00001"


def test_extract_arxiv_id_from_pdf_url() -> None:
    assert extract_arxiv_id("https://arxiv.org/pdf/2101.00001.pdf") == "2101.00001"


def test_extract_arxiv_id_from_arxiv_scheme() -> None:
    assert extract_arxiv_id("arXiv:2101.00001v2") == "2101.00001v2"


def test_extract_arxiv_id_rejects_non_arxiv_url() -> None:
    assert extract_arxiv_id("https://example.com/abs/2101.00001") is None

