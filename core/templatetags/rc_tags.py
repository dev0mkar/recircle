"""Small template helpers shared by many pages."""

from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def query_with(context, **changes):
    """
    Current GET query string ki copy, kuch keys badal kar.
    Pagination links filters ko na khoyein, isliye:
        <a href="?{% query_with page=3 %}">
    Value None/"" ho to wo key hata di jaati hai.
    """
    query = context["request"].GET.copy()
    for key, value in changes.items():
        if value in (None, ""):
            query.pop(key, None)
        else:
            query[key] = value
    return query.urlencode()


@register.filter
def initials(name):
    """'Asha Rao' -> 'AR' (avatar circle ke liye)."""
    parts = (name or "").split()
    return "".join(part[0] for part in parts[:2]).upper() or "?"
