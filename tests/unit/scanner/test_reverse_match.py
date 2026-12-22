from scripts import reverse_source as rs


def test_brand_fuzzy_and_size_one_way():
    assert rs._same_product({"query_brand": "Mainstays", "title": "Mainstays Coffee Maker, Black"},
                            {"brand": "Mainstay", "title": "Mainstay Coffee Maker Black"})
    assert rs._same_product({"query_brand": "BIC", "title": "BIC Round Stic Ballpoint Pens 60 count"},
                            {"brand": "BIC", "title": "BIC Round Stic Xtra Life Ballpoint Pen, 60 Count"})
    assert not rs._same_product({"query_brand": "BIC", "title": "BIC Ballpoint Pens 10 count"},
                                {"brand": "BIC", "title": "BIC Ballpoint Pens 60 Count"})


def test_keyword_queries_need_more_overlap():
    deal = {"query_brand": "", "title": "Ticket to Ride Board Game"}
    assert rs._same_product(deal, {"brand": "Days of Wonder", "title": "Ticket to Ride Board Game | Family Strategy Game"})
    assert not rs._same_product(deal, {"brand": "Hasbro", "title": "Monopoly Classic Board Game"})
