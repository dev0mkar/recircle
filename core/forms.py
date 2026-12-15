from datetime import timedelta
from functools import lru_cache

from django import forms
from django.conf import settings
from django.contrib.auth.hashers import check_password
from django.contrib.auth.password_validation import (
    UserAttributeSimilarityValidator,
    get_password_validators,
    validate_password,
)
from django.core.files.uploadedfile import UploadedFile
from django.core.validators import RegexValidator
from django.db.models import Q
from django.utils import timezone

from core.models import Category, Item, User
from core.services import auth_service, sharing_service
from core.validators import validate_item_image

username_validator = RegexValidator(
    r"^[A-Za-z0-9_.]+$",
    "Use only letters, numbers, dots and underscores.",
)


@lru_cache(maxsize=1)  # CommonPasswordValidator ki list baar-baar disk se na padhe
def _password_validators():
    """
    settings.AUTH_PASSWORD_VALIDATORS ki fresh copy. Django ka similarity
    validator by default `first_name`/`last_name` dekhta hai, jo hamare model
    mein nahi hain; hamare paas `name` hai. Isliye yahan (sirf is form ke
    liye, global settings badle bina) usko username, email aur name dikhate hain.
    """
    validators = get_password_validators(settings.AUTH_PASSWORD_VALIDATORS)
    for validator in validators:
        if isinstance(validator, UserAttributeSimilarityValidator):
            validator.user_attributes = ("username", "email", "name")
    return validators


class RegistrationForm(forms.Form):

    name = forms.CharField(max_length=150)

    username = forms.CharField(
        min_length=3,
        max_length=30,
        validators=[username_validator],
    )

    email = forms.EmailField(max_length=254)

    password = forms.CharField(
        widget=forms.PasswordInput,
        strip=False,
        max_length=128,
    )

    confirm_password = forms.CharField(
        widget=forms.PasswordInput,
        strip=False,
        max_length=128,
    )

    def clean_name(self):
        # "  Rahul    Sharma " -> "Rahul Sharma"
        name = " ".join(self.cleaned_data["name"].split())
        if len(name) < 2:
            raise forms.ValidationError("Please enter your full name.")
        return name

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("That username is already taken.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        confirm = cleaned.get("confirm_password")

        if password and confirm and password != confirm:
            self.add_error("confirm_password", "Passwords do not match.")

        if password:
            # settings.AUTH_PASSWORD_VALIDATORS wale rules: min 8 characters,
            # common password nahi, sirf numbers nahi, naam/email jaisa nahi.
            # Proposed user ki details. Agar koi field fail hua (jaise username
            # already taken), tab bhi submitted value se compare karte hain.
            def value(field):
                return cleaned.get(field) or self.data.get(field, "")

            # Sirf in-memory object hai, save nahi hota.
            candidate = User(name=value("name"), username=value("username"), email=value("email"))
            try:
                validate_password(password, user=candidate, password_validators=_password_validators())
            except forms.ValidationError as error:
                self.add_error("password", error)

        return cleaned


class LoginForm(forms.Form):

    identifier = forms.CharField(max_length=254)

    password = forms.CharField(
        widget=forms.PasswordInput,
        strip=False,
        max_length=128,
    )

    error_messages = {
        "invalid_login": "Incorrect username/email or password.",
        "inactive": "This account has been deactivated.",
        "throttled": "Too many login attempts. Please wait a few minutes and try again.",
    }

    def __init__(self, request, *args, **kwargs):
        # Rate limiting ke liye request (client IP) chahiye.
        self.request = request
        super().__init__(*args, **kwargs)
        self.user = None

    def clean(self):
        cleaned = super().clean()
        identifier = cleaned.get("identifier")
        password = cleaned.get("password")

        if identifier and password:
            # Limit cross ho chuki ho to password check hi nahi karte.
            if auth_service.is_login_throttled(self.request, identifier):
                raise forms.ValidationError(self.error_messages["throttled"])

            user = auth_service.authenticate_user(identifier, password)
            if user is None:
                auth_service.record_failed_login(self.request, identifier)
                # Ek hi generic message: ye nahi batate ki username galat tha
                # ya password.
                raise forms.ValidationError(self.error_messages["invalid_login"])
            if not user.is_active:
                raise forms.ValidationError(self.error_messages["inactive"])

            auth_service.clear_failed_logins(user)
            self.user = user

        return cleaned


# ---------------------------------------------------------------------------
# Admin: categories
# ---------------------------------------------------------------------------

class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "description", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control", "maxlength": 60}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3, "maxlength": 500}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }
        labels = {"is_active": "Active (students can choose this category)"}

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if len(name) < 2:
            raise forms.ValidationError("Category name must be at least 2 characters.")
        # Database UNIQUE case-sensitive ho sakta hai; "books" aur "Books" ko
        # duplicate maante hain. Edit ke time apni hi row ko ignore karo.
        duplicates = Category.objects.filter(name__iexact=name)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError("A category with this name already exists.")
        return name

    def clean_description(self):
        return self.cleaned_data["description"].strip()[:500]


# ---------------------------------------------------------------------------
# Items
# ---------------------------------------------------------------------------

class ItemForm(forms.ModelForm):
    """
    Sirf wahi fields jo student badal sakta hai. owner, status aur is_archived
    form mein hain hi nahi, isliye POST data mein bheje bhi jaayein to ignore
    hote hain (mass-assignment protection).
    """

    class Meta:
        model = Item
        fields = ["title", "category", "description", "condition", "sharing_type", "image"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control", "maxlength": 120,
                                            "placeholder": "e.g. Engineering Mathematics Vol. 1"}),
            "category": forms.Select(attrs={"class": "form-select"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 5, "maxlength": 2000,
                                                 "placeholder": "Edition, condition details, what is included..."}),
            "condition": forms.Select(attrs={"class": "form-select"}),
            "sharing_type": forms.Select(attrs={"class": "form-select"}),
            "image": forms.ClearableFileInput(attrs={"class": "form-control",
                                                     "accept": "image/jpeg,image/png,image/webp"}),
        }
        labels = {"title": "Item title", "sharing_type": "Sharing type", "image": "Item photo"}
        help_texts = {
            "sharing_type": "Donate: give it away. Exchange: swap for another student's item. Lend: borrow and return.",
            "image": "JPG, PNG or WEBP, up to 5 MB.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Sirf active categories. Edit par item ki current category (inactive
        # ho chuki ho tab bhi) list mein rehti hai, taaki form toote nahi.
        categories = Category.objects.filter(is_active=True)
        if self.instance.pk:
            categories = Category.objects.filter(Q(is_active=True) | Q(pk=self.instance.category_id))
        self.fields["category"].queryset = categories.order_by("name")
        self.fields["category"].empty_label = "Choose a category"
        self.fields["condition"].choices = Item.Condition.choices
        self.fields["sharing_type"].choices = Item.SharingType.choices

    def clean_title(self):
        title = " ".join(self.cleaned_data["title"].split())
        if len(title) < 3:
            raise forms.ValidationError("Title must be at least 3 characters.")
        return title

    def clean_description(self):
        description = self.cleaned_data["description"].strip()
        if len(description) < 10:
            raise forms.ValidationError("Please describe the item in at least 10 characters.")
        if len(description) > 2000:
            raise forms.ValidationError("Description can be at most 2000 characters.")
        return description

    def clean_image(self):
        image = self.cleaned_data.get("image")
        # Naya upload ho tabhi validate karo (purani saved file dobara nahi).
        if isinstance(image, UploadedFile):
            validate_item_image(image)
        return image


# ---------------------------------------------------------------------------
# Explore filters (GET form)
# ---------------------------------------------------------------------------

class ExploreFilterForm(forms.Form):
    """
    Search/filter values URL (GET) se aate hain. Galat value (jaise
    ?sharing_type=xyz) par form invalid hota hai aur woh filter ignore hota hai;
    page crash nahi hota.
    """

    SORT_CHOICES = [("newest", "Newest first"), ("oldest", "Oldest first")]

    q = forms.CharField(required=False, max_length=100, label="Search")
    category = forms.ModelChoiceField(queryset=Category.objects.none(), required=False,
                                      empty_label="All categories")
    sharing_type = forms.ChoiceField(required=False, label="Sharing type",
                                     choices=[("", "All types")] + Item.SharingType.choices)
    condition = forms.ChoiceField(required=False, choices=[("", "Any condition")] + Item.Condition.choices)
    sort = forms.ChoiceField(required=False, choices=SORT_CHOICES)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.filter(is_active=True).order_by("name")
        for name, field in self.fields.items():
            css = "form-select" if isinstance(field, (forms.ChoiceField, forms.ModelChoiceField)) else "form-control"
            field.widget.attrs["class"] = css
            if css == "form-select":
                field.widget.attrs["data-autosubmit"] = ""
        self.fields["q"].widget.attrs.update({"placeholder": "Title or description", "type": "search"})

    def value(self, name):
        """Valid cleaned value, ya invalid/missing ho to None."""
        if not hasattr(self, "cleaned_data"):
            self.is_valid()
        return self.cleaned_data.get(name) if name not in self.errors else None


# ---------------------------------------------------------------------------
# Sharing requests
# ---------------------------------------------------------------------------

class SharingRequestForm(forms.Form):
    """
    Item ke sharing_type ke hisaab se fields:
      donate   -> sirf message
      exchange -> offered_item (requester ke apne available exchange items)
      lend     -> return_date
    Requester, item aur type kabhi POST se nahi liye jaate.
    """

    message = forms.CharField(
        required=False, max_length=1000,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3, "maxlength": 1000,
                                     "placeholder": "Say hello and suggest when/where to meet on campus."}),
    )

    def __init__(self, *args, item, requester, **kwargs):
        super().__init__(*args, **kwargs)
        self.item = item
        if item.sharing_type == Item.SharingType.EXCHANGE:
            self.fields["offered_item"] = forms.ModelChoiceField(
                queryset=sharing_service.exchange_offer_choices(requester, item),
                label="Item you offer in exchange",
                empty_label="Choose one of your exchange listings",
                widget=forms.Select(attrs={"class": "form-select"}),
                help_text="Only your own available listings marked 'Exchange' can be offered.",
            )
        elif item.sharing_type == Item.SharingType.LEND:
            today = timezone.localdate()
            self.fields["return_date"] = forms.DateField(
                label="Return by",
                widget=forms.DateInput(attrs={
                    "class": "form-control", "type": "date",
                    "min": (today + timedelta(days=1)).isoformat(),
                    "max": (today + timedelta(days=sharing_service.MAX_LOAN_DAYS)).isoformat(),
                }),
                help_text=f"When you will give it back (up to {sharing_service.MAX_LOAN_DAYS} days).",
            )

    def clean_return_date(self):
        return_date = self.cleaned_data["return_date"]
        try:
            sharing_service.validate_return_date(return_date)
        except sharing_service.SharingError as error:
            raise forms.ValidationError(str(error))
        return return_date


# ---------------------------------------------------------------------------
# Student profile
# ---------------------------------------------------------------------------

class ProfileForm(forms.ModelForm):
    """
    Sirf name, username, email. is_admin / is_active / password_hash form
    mein nahi hain, isliye user apne privileges khud nahi badal sakta.
    """

    username = forms.CharField(min_length=3, max_length=30, validators=[username_validator])

    class Meta:
        model = User
        fields = ["name", "username", "email"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control", "maxlength": 150, "autocomplete": "name"}),
            "email": forms.EmailInput(attrs={"class": "form-control", "autocomplete": "email"}),
        }
        labels = {"name": "Full name"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update({
            "class": "form-control", "autocomplete": "username", "autocapitalize": "none", "spellcheck": "false",
        })

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if len(name) < 2:
            raise forms.ValidationError("Please enter your full name.")
        return name

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("That username is already taken.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class PasswordChangeForm(forms.Form):
    current_password = forms.CharField(
        strip=False, max_length=128,
        widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "current-password"}),
    )
    new_password = forms.CharField(
        strip=False, max_length=128,
        widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}),
        help_text="At least 8 characters. Not too common, not only numbers, not similar to your name or email.",
    )
    confirm_new_password = forms.CharField(
        strip=False, max_length=128, label="Confirm new password",
        widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}),
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_current_password(self):
        current = self.cleaned_data["current_password"]
        if not check_password(current, self.user.password_hash):
            raise forms.ValidationError("Your current password is incorrect.")
        return current

    def clean(self):
        cleaned = super().clean()
        new = cleaned.get("new_password")
        confirm = cleaned.get("confirm_new_password")
        if new and confirm and new != confirm:
            self.add_error("confirm_new_password", "Passwords do not match.")
        if new and cleaned.get("current_password") and new == cleaned["current_password"]:
            self.add_error("new_password", "Choose a password different from your current one.")
        if new:
            try:
                validate_password(new, user=self.user, password_validators=_password_validators())
            except forms.ValidationError as error:
                self.add_error("new_password", error)
        return cleaned
