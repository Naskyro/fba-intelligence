"""National brands commonly stocked in US brick-and-mortar retail (Walmart, Target,
Kohl's, TJ Maxx/Marshalls/Ross, Home Depot/Lowe's, Walgreens/CVS, Dick's, Five Below).

Retail arbitrage only works on products you can physically buy in a store, so the
scanner discovers products by brand instead of by Amazon category. That removes the
Amazon-native private-label brands (sold only on Amazon) that dominate category
best-seller lists.

Being on this list does NOT mean your account is ungated for the brand — eligibility
is per-account and must be confirmed (Seller Amp / SP-API listing restrictions).
Brands known to gate new sellers live in GATED_BRANDS in scripts/live_scan.py and are
removed automatically. Edit freely.
"""

# Retailer-owned brands. Every third-party seller on these listings bought them in a store,
# so the listings are arbitrage by definition and their small sellers are new RA sellers whose
# storefronts reveal brands that newer accounts can list ("brand foundation" method).
STORE_BRANDS: list[str] = [
    "Great Value", "Equate", "Mainstays", "Pen+Gear", "Parent's Choice", "Hyper Tough", "Ozark Trail",
    "onn.", "Spring Valley", "Ol' Roy", "Special Kitty", "Holiday Time", "Better Homes & Gardens",
    "Way to Celebrate", "Athletic Works", "up & up", "Good & Gather", "Market Pantry", "Threshold",
    "Room Essentials", "Brightroom", "Made By Design", "Pillowfort", "Sun Squad", "Hearth & Hand",
    "Bullseye's Playground", "Mondo Llama", "Kirkland Signature", "Member's Mark", "CVS Health",
    "Walgreens", "Signature Select", "Simple Truth", "Kroger", ]

RETAIL_BRANDS: dict[str, list[str]] = {
    "Walmart / Target": [
        "Rubbermaid", "Sterilite", "OXO", "Hamilton Beach", "Mr. Coffee", "Crock-Pot",
        "Lodge", "Pyrex", "Anchor Hocking", "Corelle", "Farberware", "T-fal", "Ziploc",
        "Glad", "Libbey", "Chefman", "Dash", "Holstein Housewares", "Brita", "PUR",
        "Bissell", "Hoover", "Swiffer", "O-Cedar",
        "Libman", "Casabella", "Command", "Scotch", "Post-it", "Elmer's", "Crayola",
        "Melissa & Doug", "Play-Doh", "Little Tikes", "Step2", "VTech", "LeapFrog",
        "Spin Master", "Ravensburger", "Cardinal Games", "Goliath",
        "Intex", "Bestway", "Coleman", "Igloo", "Thermos",
        "Spalding", "Wilson", "Franklin Sports", "Rawlings", "Easton", "Bell",
        "Schwinn", "Huffy", "Razor", "Pyle", "Philips", "Panasonic", "Energizer",
        "Rayovac", "Sharpie", "BIC", "Pentel", "Five Star", "Mead", "Avery", "Expo",
        "Paper Mate", "Fiskars", "Westcott", "Hefty", "Reynolds", "Solo",
    ],
    "Home improvement / Auto": [
        "Gorilla", "Loctite", "WD-40", "3-IN-ONE", "Rust-Oleum", "Krylon", "Duck",
        "Black+Decker", "Craftsman", "Ryobi", "Armor All", "Meguiar's", "Turtle Wax", "Chemical Guys", "Mothers", "Rain-X",
        "STP", "Lucas Oil", "Prestone", "Slime", "Fix-a-Flat", "Bosch", "Rubbermaid Commercial",
        "Scotts", "Miracle-Gro", "Ortho", "Melnor", "Orbit", "Gilmour", "Suncast",
        "Sun Joe", "Greenworks", "Honeywell", "Lasko", "Holmes", "Vornado",
        "First Alert", "Kidde", "Master Lock", "Brinks", "Feit Electric", "GE",
    ],
    "Health / Beauty / Pet": [
        "Conair", "Remington", "Wahl", "Revlon", "Hot Tools", "Helen of Troy",
        "Vicks", "Braun", "Oral-B", "Waterpik", "Omron", "HoMedics", "Sharper Image",
        "Purina", "Blue Buffalo", "Nylabone", "KONG", "Petmate", "Hartz",
        "Arm & Hammer", "Fresh Step", "Tidy Cats", "Greenies", "Milk-Bone",
    ],
    "Sporting / Outdoor / Fitness": [
        "Gaiam", "CAP Barbell", "Everlast", "SKLZ", "GoSports", "Lifetime",
        "Stansport", "Camp Chef", "Blackstone", "Char-Broil", "Weber", "Kingsford",
        "Sea to Summit", "CamelBak",
        "Penn", "Shakespeare", "Zebco", "Plano", "Bushnell", "Streamlight",
    ],
    "Baby / Kids / Crafts": [
        "Munchkin", "Dr. Brown's", "Tommee Tippee", "Boppy", "Summer Infant",
        "Safety 1st", "Evenflo", "Graco", "Skip Hop", "Nuby", "The First Years",
        "Cricut", "Singer", "Brother", "Mod Podge", "Plaid", "Prismacolor",
        "Faber-Castell", "Strathmore", "Canson", "Bob Ross", "Liquitex",
    ],
}


def all_retail_brands() -> list[str]:
    seen: dict[str, None] = {}
    for brands in [STORE_BRANDS, *RETAIL_BRANDS.values()]:
        for b in brands:
            seen.setdefault(b, None)
    return list(seen)


def brand_group(brand: str) -> str:
    b = brand.lower()
    if any(b == x.lower() for x in STORE_BRANDS):
        return "Store brand"
    for group, brands in RETAIL_BRANDS.items():
        if any(b == x.lower() for x in brands):
            return group
    return "Retail"
