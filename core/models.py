from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from core.validators import item_image_upload_to


class User(models.Model):

    user_id = models.BigAutoField(primary_key=True)

    name = models.CharField(max_length=150)

    username = models.CharField(max_length=100, unique=True)

    email = models.EmailField(max_length=254, unique=True)

    password_hash = models.CharField(max_length=255)

    is_admin = models.BooleanField(default=False)

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'users'

    def __str__(self):
        return self.username


class Category(models.Model):
    """Item ki category (Books, Stationery, ...). Admin manage karta hai."""

    category_id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=60, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'categories'
        ordering = ['name']
        verbose_name_plural = 'categories'

    def __str__(self):
        return self.name


class Item(models.Model):
    """Ek student ki listing jo donate, exchange ya lend ho sakti hai."""

    class SharingType(models.TextChoices):
        DONATE = 'donate', 'Donate'
        EXCHANGE = 'exchange', 'Exchange'
        LEND = 'lend', 'Lend'

    class Condition(models.TextChoices):
        NEW = 'new', 'New'
        GOOD = 'good', 'Good'
        USED = 'used', 'Used'

    class Status(models.TextChoices):
        AVAILABLE = 'available', 'Available'
        RESERVED = 'reserved', 'Reserved'
        GIVEN = 'given', 'Given'
        LENT = 'lent', 'Lent'

    item_id = models.BigAutoField(primary_key=True)
    # PROTECT: jis user/category ke items hain, unhe delete karne par
    # history (items + requests) toot na jaaye. Users deactivate hote hain.
    owner = models.ForeignKey(User, on_delete=models.PROTECT, related_name='items')
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='items')
    title = models.CharField(max_length=120)
    description = models.TextField()
    image = models.ImageField(upload_to=item_image_upload_to, blank=True)
    sharing_type = models.CharField(max_length=10, choices=SharingType.choices)
    condition = models.CharField(max_length=10, choices=Condition.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.AVAILABLE)
    # Soft delete: jis item ki request history hai use delete nahi karte,
    # archive karte hain. Archived items Explore/My Items mein nahi dikhte.
    is_archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'items'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'is_archived', 'created_at'], name='items_explore_idx'),
            models.Index(fields=['owner', 'is_archived'], name='items_owner_idx'),
            models.Index(fields=['sharing_type'], name='items_sharing_type_idx'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(sharing_type__in=['donate', 'exchange', 'lend']),
                name='items_valid_sharing_type',
            ),
            models.CheckConstraint(
                condition=Q(condition__in=['new', 'good', 'used']),
                name='items_valid_condition',
            ),
            models.CheckConstraint(
                condition=Q(status__in=['available', 'reserved', 'given', 'lent']),
                name='items_valid_status',
            ),
        ]

    def __str__(self):
        return self.title

    @property
    def is_requestable(self):
        return self.status == self.Status.AVAILABLE and not self.is_archived


class SharingRequest(models.Model):
    """
    Ek student ki kisi item ke liye request. Type item ke sharing_type se
    copy hota hai (snapshot), taaki history hamesha sahi rahe.
    """

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        ACCEPTED = 'accepted', 'Accepted'
        REJECTED = 'rejected', 'Rejected'
        COMPLETED = 'completed', 'Completed'
        CANCELLED = 'cancelled', 'Cancelled'

    ACTIVE_STATUSES = (Status.PENDING, Status.ACCEPTED)

    request_id = models.BigAutoField(primary_key=True)
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='requests')
    requester = models.ForeignKey(User, on_delete=models.PROTECT, related_name='sent_requests')
    sharing_type = models.CharField(max_length=10, choices=Item.SharingType.choices)
    # Exchange: requester ka apna item jo wo badle mein de raha hai.
    offered_item = models.ForeignKey(
        Item, on_delete=models.PROTECT, null=True, blank=True, related_name='offered_in_requests',
    )
    message = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    # Lending: borrower ki proposed return date.
    return_date = models.DateField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    # Owner ne item haath mein diya (lending mein loan yahin se shuru hota hai).
    handed_over_at = models.DateTimeField(null=True, blank=True)
    returned_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'sharing_requests'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['item', 'status'], name='requests_item_status_idx'),
            models.Index(fields=['requester', 'status'], name='requests_requester_idx'),
            models.Index(fields=['status', 'sharing_type'], name='requests_status_type_idx'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=['pending', 'accepted', 'rejected', 'completed', 'cancelled']),
                name='requests_valid_status',
            ),
            # Exchange mein offered item zaroori hai; baaki types mein nahi hona chahiye.
            models.CheckConstraint(
                condition=(
                    Q(sharing_type='exchange', offered_item__isnull=False)
                    | (~Q(sharing_type='exchange') & Q(offered_item__isnull=True))
                ),
                name='requests_offered_item_only_for_exchange',
            ),
            # Lending mein return date zaroori hai; baaki types mein nahi.
            models.CheckConstraint(
                condition=(
                    Q(sharing_type='lend', return_date__isnull=False)
                    | (~Q(sharing_type='lend') & Q(return_date__isnull=True))
                ),
                name='requests_return_date_only_for_lend',
            ),
            models.CheckConstraint(
                condition=~Q(offered_item=F('item')),
                name='requests_offered_item_differs',
            ),
        ]

    def __str__(self):
        return f'Request #{self.pk} for {self.item_id}'

    @property
    def is_active(self):
        return self.status in self.ACTIVE_STATUSES

    @property
    def is_active_loan(self):
        return (
            self.sharing_type == Item.SharingType.LEND
            and self.status == self.Status.ACCEPTED
            and self.handed_over_at is not None
        )

    @property
    def is_overdue(self):
        return self.is_active_loan and self.return_date < timezone.localdate()
