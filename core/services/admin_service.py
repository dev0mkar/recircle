"""
Admin panel business logic: user activation and reports.

Admin bhi business rules bypass nahi kar sakta: wo request ka status force
nahi kar sakta, sirf users activate/deactivate aur listings archive kar sakta hai.
"""

from collections import OrderedDict
from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from core.models import Category, Item, SharingRequest, User
from core.services.sharing_service import active_loans, overdue_loans

Status = SharingRequest.Status


class AdminActionError(Exception):
    """Admin action allowed nahi hai; message dikhane layak hai."""


def set_user_active(*, actor, user_id, active):
    """
    User ko activate/deactivate karta hai.
    Rules:
      - admin apna khud ka account deactivate nahi kar sakta,
      - aakhri active admin deactivate nahi ho sakta,
      - deactivate par us user ki pending requests band ho jaati hain
        (sent -> cancelled, uske items par aayi -> rejected).
    Accepted agreements nahi chhede jaate: unmein physical handover hota hai,
    participants unhe cancel/complete kar sakte hain.
    """
    with transaction.atomic():
        target = User.objects.select_for_update().filter(pk=user_id).first()
        if target is None:
            raise User.DoesNotExist
        if target.is_active == active:
            return target

        if not active:
            if target.pk == actor.pk:
                raise AdminActionError("You cannot deactivate your own account.")
            if target.is_admin:
                # Saare active admins lock: do admins ek dusre ko ek saath deactivate na kar dein.
                active_admins = list(User.objects.select_for_update()
                                     .filter(is_admin=True, is_active=True).values_list("pk", flat=True))
                if len(active_admins) <= 1:
                    raise AdminActionError("You cannot deactivate the last active administrator.")
            pending = SharingRequest.objects.filter(status=Status.PENDING)
            pending.filter(requester=target).update(status=Status.CANCELLED)
            pending.filter(item__owner=target).update(status=Status.REJECTED)

        target.is_active = active
        target.save(update_fields=["is_active", "updated_at"])
        return target


def promote_to_admin(username):
    """Management command ke liye. Naya user kabhi nahi banata."""
    with transaction.atomic():
        user = User.objects.select_for_update().filter(username__iexact=username).first()
        if user is None:
            raise User.DoesNotExist(f'No user with username "{username}".')
        if not user.is_active:
            raise AdminActionError("This account is inactive. Activate it before promoting.")
        if user.is_admin:
            return user, False
        user.is_admin = True
        user.save(update_fields=["is_admin", "updated_at"])
        return user, True


def _monthly_activity(months=6):
    """
    Last N mahino ki requests: kitni bani, kitni complete hui.

    Note: MySQL mein time zone tables load nahi hain, isliye TruncMonth
    (jo CONVERT_TZ use karta hai) yahan NULL/error deta hai. Isliye sirf
    timestamps DB se laate hain aur month-wise grouping Python mein karte hain
    (local time zone ke hisaab se). Campus scale par ye bilkul theek hai.
    """
    today = timezone.localdate()
    buckets = OrderedDict()
    year, month = today.year, today.month
    for _ in range(months):
        buckets[(year, month)] = {"label": f"{year}-{month:02d}", "created": 0, "completed": 0}
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    buckets = OrderedDict(reversed(list(buckets.items())))
    start = timezone.now() - timedelta(days=31 * months + 1)

    created = SharingRequest.objects.filter(created_at__gte=start).values_list("created_at", flat=True)
    completed = SharingRequest.objects.filter(completed_at__gte=start, status=Status.COMPLETED) \
                                      .values_list("completed_at", flat=True)
    for key_name, stamps in (("created", created), ("completed", completed)):
        for stamp in stamps:
            local = timezone.localtime(stamp)
            bucket = buckets.get((local.year, local.month))
            if bucket is not None:
                bucket[key_name] += 1
    return list(buckets.values())


def _with_percent(rows, key="count"):
    """CSS bar chart ke liye har row mein width % (sabse bada = 100)."""
    top = max((row[key] for row in rows), default=0) or 1
    for row in rows:
        row["percent"] = round(row[key] * 100 / top)
    return rows


def build_reports():
    live_items = Item.objects.filter(is_archived=False)

    by_category = _with_percent([
        {"label": row["name"], "count": row["count"]}
        for row in Category.objects.annotate(
            count=Count("items", filter=Q(items__is_archived=False)),
        ).values("name", "count").order_by("-count", "name")
    ])

    type_counts = {row["sharing_type"]: row["count"]
                   for row in live_items.values("sharing_type").annotate(count=Count("pk"))}
    by_type = _with_percent([{"label": label, "count": type_counts.get(value, 0)}
                             for value, label in Item.SharingType.choices])

    status_counts = {row["status"]: row["count"]
                     for row in SharingRequest.objects.values("status").annotate(count=Count("pk"))}
    by_status = _with_percent([{"label": label, "count": status_counts.get(value, 0)}
                               for value, label in Status.choices])

    completed = SharingRequest.objects.filter(status=Status.COMPLETED)
    monthly = _monthly_activity()
    _with_percent(monthly, key="created")

    return {
        "by_category": by_category,
        "by_type": by_type,
        "by_status": by_status,
        "completed_donations": completed.filter(sharing_type=Item.SharingType.DONATE).count(),
        "completed_exchanges": completed.filter(sharing_type=Item.SharingType.EXCHANGE).count(),
        "completed_loans": completed.filter(sharing_type=Item.SharingType.LEND).count(),
        "active_loans": active_loans().count(),
        "overdue": overdue_loans().select_related("item", "item__owner", "requester").order_by("return_date"),
        "monthly": monthly,
    }
