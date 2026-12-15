"""
Dashboard statistics. Har number database query se aata hai (koi hardcoded
value nahi). aggregate() + Count(filter=Q(...)) se kai counts EK hi SQL query
mein nikal jaate hain:

    SELECT COUNT(item_id),
           COUNT(item_id) FILTER/CASE WHEN status='available' ...
    FROM items WHERE owner_id = ...
"""

from django.db.models import Count, Q

from core.models import Item, SharingRequest, User
from core.services.sharing_service import active_loans, overdue_loans

Status = SharingRequest.Status


def student_stats(user):
    item_counts = Item.objects.filter(owner=user, is_archived=False).aggregate(
        total=Count("pk"),
        available=Count("pk", filter=Q(status=Item.Status.AVAILABLE)),
    )
    received = SharingRequest.objects.filter(item__owner=user).aggregate(
        shared=Count("pk", filter=Q(status=Status.COMPLETED)),
        pending=Count("pk", filter=Q(status=Status.PENDING)),
    )
    sent = SharingRequest.objects.filter(requester=user).aggregate(
        total=Count("pk"),
        received_items=Count("pk", filter=Q(status=Status.COMPLETED)),
    )
    my_loans = active_loans().filter(Q(item__owner=user) | Q(requester=user))
    return {
        "total_items": item_counts["total"],
        "available_items": item_counts["available"],
        "items_shared": received["shared"],
        "pending_received": received["pending"],
        "requests_sent": sent["total"],
        "items_received": sent["received_items"],
        "items_lent_out": my_loans.filter(item__owner=user).count(),
        "items_borrowed": my_loans.filter(requester=user).count(),
    }


def student_activity(user):
    """Dashboard lists: recent listings, recent requests, active agreements."""
    related = ("item", "item__owner", "item__category", "requester", "offered_item")
    involved = Q(item__owner=user) | Q(requester=user)
    return {
        "recent_items": Item.objects.filter(owner=user, is_archived=False)
                                    .select_related("category").order_by("-created_at")[:5],
        "recent_received": SharingRequest.objects.filter(item__owner=user)
                                                 .select_related(*related).order_by("-created_at")[:5],
        "recent_sent": SharingRequest.objects.filter(requester=user)
                                             .select_related(*related).order_by("-created_at")[:5],
        "active_agreements": SharingRequest.objects.filter(involved, status=Status.ACCEPTED)
                                                   .select_related(*related).order_by("return_date", "accepted_at"),
    }


def admin_stats():
    users = User.objects.filter(is_admin=False).aggregate(
        total=Count("pk"), active=Count("pk", filter=Q(is_active=True)),
    )
    items = Item.objects.filter(is_archived=False).aggregate(
        total=Count("pk"), available=Count("pk", filter=Q(status=Item.Status.AVAILABLE)),
    )
    requests = SharingRequest.objects.aggregate(
        pending=Count("pk", filter=Q(status=Status.PENDING)),
        completed=Count("pk", filter=Q(status=Status.COMPLETED)),
        donations=Count("pk", filter=Q(status=Status.COMPLETED, sharing_type=Item.SharingType.DONATE)),
        exchanges=Count("pk", filter=Q(status=Status.COMPLETED, sharing_type=Item.SharingType.EXCHANGE)),
        loans_returned=Count("pk", filter=Q(status=Status.COMPLETED, sharing_type=Item.SharingType.LEND)),
    )
    return {
        "total_students": users["total"],
        "active_students": users["active"],
        "total_items": items["total"],
        "available_items": items["available"],
        "pending_requests": requests["pending"],
        "completed_transactions": requests["completed"],
        "donations_completed": requests["donations"],
        "exchanges_completed": requests["exchanges"],
        "loans_returned": requests["loans_returned"],
        "active_loans": active_loans().count(),
        "overdue_loans": overdue_loans().count(),
    }
