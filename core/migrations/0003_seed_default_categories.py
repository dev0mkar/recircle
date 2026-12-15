from django.db import migrations

# Copied here on purpose: a migration must not change if core.constants changes later.
DEFAULT_CATEGORIES = [
    ("Books", "Textbooks, reference books and study guides."),
    ("Stationery", "Notebooks, pens, files and other writing material."),
    ("Calculators", "Scientific and graphing calculators."),
    ("Bags", "College bags, laptop bags and backpacks."),
    ("Electronics", "Chargers, cables, headphones and other accessories."),
    ("Geometry Instruments", "Compass boxes, rulers, protractors and drawing tools."),
    ("Other", "Any other educational essentials."),
]


def seed_categories(apps, schema_editor):
    Category = apps.get_model("core", "Category")
    for name, description in DEFAULT_CATEGORIES:
        if not Category.objects.filter(name__iexact=name).exists():
            Category.objects.create(name=name, description=description)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0002_catalog_and_sharing_requests"),
    ]

    operations = [
        # Reverse is a no-op: categories may already be used by items.
        migrations.RunPython(seed_categories, migrations.RunPython.noop),
    ]
