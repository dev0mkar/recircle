"""Project-wide constants that more than one module needs."""

# Default categories: (name, description). Seeded by migration 0003 and by
# `python manage.py seed_categories` (both are idempotent).
DEFAULT_CATEGORIES = [
    ("Books", "Textbooks, reference books and study guides."),
    ("Stationery", "Notebooks, pens, files and other writing material."),
    ("Calculators", "Scientific and graphing calculators."),
    ("Bags", "College bags, laptop bags and backpacks."),
    ("Electronics", "Chargers, cables, headphones and other accessories."),
    ("Geometry Instruments", "Compass boxes, rulers, protractors and drawing tools."),
    ("Other", "Any other educational essentials."),
]
