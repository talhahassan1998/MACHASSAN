from extensions import db
from models import Category, Deal, DealItem, Product

SEED_CATEGORIES = [
    {"slug": "burgers", "name": "Burgers", "icon": "\U0001F354", "display_order": 1},
    {"slug": "meals", "name": "Meals", "icon": "\U0001F35F", "display_order": 2},
    {"slug": "drinks", "name": "Drinks", "icon": "\U0001F964", "display_order": 3},
    {"slug": "desserts", "name": "Desserts", "icon": "\U0001F370", "display_order": 4},
]

SEED_PRODUCTS = [
    {
        "slug": "p1", "name": "Smoky BBQ Bacon Burger", "category_slug": "burgers", "price": 650.00,
        "image": "https://images.unsplash.com/photo-1550547660-d9450f859349?w=800&h=800&fit=crop&q=80",
        "badge": "NEW", "rating": 4.8,
        "description": "Char-grilled beef, smoky BBQ glaze, crispy bacon.",
        "long_description": "A char-grilled beef patty layered with crispy bacon, melted cheddar, "
                             "crunchy onions, and a smoky house BBQ glaze, stacked on a toasted "
                             "brioche bun.",
        "options": {
            "sizes": [{"label": "Regular", "delta": 0.0}, {"label": "Large", "delta": 100.00}],
            "extras": [
                {"label": "Extra cheese", "price": 50.00},
                {"label": "Extra bacon", "price": 90.00},
                {"label": "Avocado", "price": 70.00},
            ],
        },
    },
    {
        "slug": "p2", "name": "Classic Machassan Burger", "category_slug": "burgers", "price": 420.00,
        "image": "https://images.unsplash.com/photo-1568901346375-23c9450c58cd?w=800&h=800&fit=crop&q=80",
        "badge": None, "rating": 4.6,
        "description": "Beef patty, cheddar, lettuce, house sauce.",
        "long_description": "Our signature beef patty topped with melted cheddar, crisp lettuce, "
                             "tomato, pickles, and a tangy house sauce on a soft sesame bun.",
        "options": {
            "sizes": [{"label": "Regular", "delta": 0.0}, {"label": "Large", "delta": 100.00}],
            "extras": [
                {"label": "Extra cheese", "price": 50.00},
                {"label": "Extra pickles", "price": 30.00},
            ],
        },
    },
    {
        "slug": "p3", "name": "Double Cheese Stack", "category_slug": "burgers", "price": 690.00,
        "image": "https://images.unsplash.com/photo-1553979459-d2229ba7433b?w=800&h=800&fit=crop&q=80",
        "badge": "BESTSELLER", "rating": 4.9,
        "description": "Two beef patties, double cheese, special sauce.",
        "long_description": "Two juicy beef patties stacked with double melted cheese and our "
                             "special sauce, for those who want more of everything.",
        "options": {
            "sizes": [{"label": "Regular", "delta": 0.0}, {"label": "Large", "delta": 120.00}],
            "extras": [
                {"label": "Extra cheese", "price": 50.00},
                {"label": "Jalapenos", "price": 40.00},
            ],
        },
    },
    {
        "slug": "p4", "name": "Spicy Chipotle Burger", "category_slug": "burgers", "price": 550.00,
        "image": "https://images.unsplash.com/photo-1607013251379-e6eecfffe234?w=800&h=800&fit=crop&q=80",
        "badge": None, "rating": 4.5,
        "description": "Spicy chipotle sauce, pepper jack, crispy onions.",
        "long_description": "A fiery kick of chipotle sauce, melted pepper jack cheese, and "
                             "crispy fried onions on a toasted bun.",
        "options": {
            "sizes": [{"label": "Regular", "delta": 0.0}, {"label": "Large", "delta": 100.00}],
            "extras": [{"label": "Extra jalapenos", "price": 40.00}],
        },
    },
    {
        "slug": "p5", "name": "Crispy Chicken Basket", "category_slug": "meals", "price": 750.00,
        "image": "https://images.unsplash.com/photo-1562967914-608f82629710?w=800&h=800&fit=crop&q=80",
        "badge": "NEW", "rating": 4.7,
        "description": "Golden crispy chicken tenders with fries.",
        "long_description": "Golden, crispy chicken tenders served in a basket with a side of "
                             "seasoned fries and your choice of dipping sauce.",
        "options": {
            "sizes": [{"label": "4 pcs", "delta": 0.0}, {"label": "6 pcs", "delta": 180.00}],
            "extras": [
                {"label": "BBQ dip", "price": 40.00},
                {"label": "Ranch dip", "price": 40.00},
            ],
        },
    },
    {
        "slug": "p6", "name": "Machassan Meal", "category_slug": "meals", "price": 890.00,
        "image": "https://images.unsplash.com/photo-1571091718767-18b5b1457add?w=800&h=800&fit=crop&q=80",
        "badge": None, "rating": 4.6,
        "description": "Burger, fries, and a drink combo.",
        "long_description": "The complete combo — a classic Machassan burger, seasoned fries, "
                             "and a drink of your choice.",
        "options": {
            "sizes": [{"label": "Regular", "delta": 0.0}, {"label": "Large", "delta": 140.00}],
            "extras": [{"label": "Extra cheese", "price": 50.00}],
        },
    },
    {
        "slug": "p7", "name": "Grilled Chicken Wrap Meal", "category_slug": "meals", "price": 780.00,
        "image": "https://images.unsplash.com/photo-1626700051175-6818013e1d4f?w=800&h=800&fit=crop&q=80",
        "badge": None, "rating": 4.5,
        "description": "Grilled chicken wrap with fries and a drink.",
        "long_description": "A smoky grilled chicken wrap with fresh veggies and creamy sauce, "
                             "served with fries and a drink.",
        "options": {
            "sizes": [{"label": "Regular", "delta": 0.0}, {"label": "Large", "delta": 140.00}],
            "extras": [{"label": "Extra sauce", "price": 30.00}],
        },
    },
    {
        "slug": "p8", "name": "Loaded Chicken Gyro", "category_slug": "meals", "price": 620.00,
        "image": "https://images.unsplash.com/photo-1633436375153-d7045cb93e38?w=800&h=800&fit=crop&q=80",
        "badge": None, "rating": 4.4,
        "description": "Seasoned chicken, garlic sauce, fresh veggies.",
        "long_description": "Tender seasoned chicken wrapped with garlic sauce, fresh veggies, "
                             "and warm flatbread.",
        "options": {
            "sizes": [{"label": "Regular", "delta": 0.0}, {"label": "Large", "delta": 100.00}],
            "extras": [{"label": "Extra garlic sauce", "price": 30.00}],
        },
    },
    {
        "slug": "p9", "name": "Iced Cola", "category_slug": "drinks", "price": 180.00,
        "image": "https://images.unsplash.com/photo-1554866585-cd94860890b7?w=800&h=800&fit=crop&q=80",
        "badge": None, "rating": 4.7,
        "description": "Ice-cold cola, refreshingly crisp.",
        "long_description": "Classic ice-cold cola served refreshingly crisp, the perfect "
                             "companion to any meal.",
        "options": {
            "sizes": [{"label": "Medium", "delta": 0.0}, {"label": "Large", "delta": 60.00}],
            "extras": [],
        },
    },
    {
        "slug": "p10", "name": "Fresh Lemonade", "category_slug": "drinks", "price": 220.00,
        "image": "https://images.unsplash.com/photo-1621263764928-df1444c5e859?w=800&h=800&fit=crop&q=80",
        "badge": "NEW", "rating": 4.6,
        "description": "Freshly squeezed, sweet and tangy.",
        "long_description": "Freshly squeezed lemonade, perfectly balanced between sweet and "
                             "tangy, served over ice.",
        "options": {
            "sizes": [{"label": "Medium", "delta": 0.0}, {"label": "Large", "delta": 60.00}],
            "extras": [],
        },
    },
    {
        "slug": "p11", "name": "Mango Iced Tea", "category_slug": "drinks", "price": 250.00,
        "image": "https://images.unsplash.com/photo-1556679343-c7306c1976bc?w=800&h=800&fit=crop&q=80",
        "badge": None, "rating": 4.5,
        "description": "Iced tea infused with real mango.",
        "long_description": "Chilled black tea infused with real mango flavor, lightly "
                             "sweetened and served over ice.",
        "options": {
            "sizes": [{"label": "Medium", "delta": 0.0}, {"label": "Large", "delta": 60.00}],
            "extras": [],
        },
    },
    {
        "slug": "p12", "name": "Chocolate Sundae", "category_slug": "desserts", "price": 260.00,
        "image": "https://images.unsplash.com/photo-1563805042-7684c019e1cb?w=800&h=800&fit=crop&q=80",
        "badge": "NEW", "rating": 4.9,
        "description": "Creamy vanilla soft-serve, rich chocolate drizzle.",
        "long_description": "Creamy vanilla soft-serve topped with a rich, warm chocolate "
                             "drizzle and crushed nuts.",
        "options": {
            "sizes": [{"label": "Regular", "delta": 0.0}, {"label": "Large", "delta": 70.00}],
            "extras": [{"label": "Extra drizzle", "price": 30.00}],
        },
    },
    {
        "slug": "p13", "name": "Double Choco Brownie", "category_slug": "desserts", "price": 300.00,
        "image": "https://images.unsplash.com/photo-1606313564200-e75d5e30476c?w=800&h=800&fit=crop&q=80",
        "badge": None, "rating": 4.8,
        "description": "Warm fudge brownie with chocolate chunks.",
        "long_description": "A warm, gooey fudge brownie loaded with chocolate chunks — rich, "
                             "indulgent, and best served warm.",
        "options": {
            "sizes": [{"label": "Regular", "delta": 0.0}],
            "extras": [{"label": "Vanilla scoop", "price": 70.00}],
        },
    },
    {
        "slug": "p14", "name": "Strawberry Milkshake", "category_slug": "desserts", "price": 350.00,
        "image": "https://images.unsplash.com/photo-1572490122747-3968b75cc699?w=800&h=800&fit=crop&q=80",
        "badge": None, "rating": 4.7,
        "description": "Thick and creamy real strawberry shake.",
        "long_description": "A thick, creamy milkshake blended with real strawberries and "
                             "topped with whipped cream.",
        "options": {
            "sizes": [{"label": "Medium", "delta": 0.0}, {"label": "Large", "delta": 80.00}],
            "extras": [{"label": "Whipped cream", "price": 40.00}],
        },
    },
]

SEED_DEALS = [
    {
        "slug": "d1", "eyebrow": "Limited time", "title": "2 Classic Burgers", "price": 990.00,
        "color": "red", "image": "https://images.unsplash.com/photo-1550547660-d9450f859349?w=600&h=480&fit=crop&q=80",
        "product_slug": "p2",
    },
    {
        "slug": "d2", "eyebrow": "Weekend only", "title": "Family Bucket", "price": 1990.00,
        "color": "black", "image": "https://images.unsplash.com/photo-1562967914-608f82629710?w=600&h=480&fit=crop&q=80",
        "product_slug": "p5",
    },
    {
        "slug": "d3", "eyebrow": "Sweet deal", "title": "Sweet Combo", "price": 490.00,
        "color": "yellow", "image": "https://images.unsplash.com/photo-1563805042-7684c019e1cb?w=600&h=480&fit=crop&q=80",
        "product_slug": "p12",
    },
]

SEED_DEAL_ITEMS = {
    "d1": [("p2", 2), ("p9", 2)],  # 2x Classic Machassan Burger + 2x Iced Cola
}


def _upsert(model, slug_field, data):
    existing = model.query.filter_by(**{slug_field: data[slug_field]}).first()
    if existing is None:
        db.session.add(model(**data))
        return
    for key, value in data.items():
        setattr(existing, key, value)


def seed_db():
    for data in SEED_CATEGORIES:
        _upsert(Category, "slug", data)
    db.session.commit()

    for data in SEED_PRODUCTS:
        _upsert(Product, "slug", data)
    db.session.commit()

    for data in SEED_DEALS:
        _upsert(Deal, "slug", data)
    db.session.commit()

    for deal_slug, items in SEED_DEAL_ITEMS.items():
        deal = Deal.query.filter_by(slug=deal_slug).first()
        DealItem.query.filter_by(deal_id=deal.id).delete()
        for product_slug, qty in items:
            product = Product.query.filter_by(slug=product_slug).first()
            db.session.add(DealItem(deal_id=deal.id, product_id=product.id, qty=qty))
    db.session.commit()
