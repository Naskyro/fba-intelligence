from scripts.import_ta import parse_ta_csv

HEADER = ("Buy: Pack QTY,Buy: From,Buy: Title,Buy: URL,Buy: Price,Buy: In Stock,Sell: Title,"
          "Sell: Brand,Sell: Product ID,Match Quality,Sell: Pack Quantity\n")


def test_parse_keeps_cheapest_in_stock_and_skips_bad_rows():
    rows = (
        "1,walmart.com,Toy A,https://w/1,$9.99,Yes,Toy A,BrandA,B000000001,100,1\n"
        "1,target.com,Toy A,https://t/1,$8.49,Yes,Toy A,BrandA,B000000001,100,1\n"
        "1,walgreens.com,Pads,https://g/1,$17.99,No,Pads,X,B000000002,100,1\n"
        "2,walmart.com,Two pack,https://w/2,$5.00,Yes,Single,Y,B000000003,100,1\n"
        "1,walmart.com,Fuzzy,https://w/3,$5.00,Yes,Other,Z,B000000004,60,1\n"
    )
    matched, skipped = parse_ta_csv("\ufeff" + HEADER + rows)
    assert list(matched) == ["B000000001"]
    assert matched["B000000001"]["deal"]["store"] == "target.com" and matched["B000000001"]["deal"]["price"] == 8.49
    assert skipped == {"no_asin_or_price": 0, "out_of_stock": 1, "pack_mismatch": 1, "low_match_quality": 1}
