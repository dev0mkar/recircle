"""
Authentication business logic for ReCircle.

Ye module hamare custom `users` table ke saath kaam karta hai (Django ka
built-in User model use nahi hota). Passwords Django ke standard hashers se
hash hote hain (PBKDF2 by default) aur `password_hash` column mein save
hote hain. Login state session mein sirf user_id ke roop mein rehti hai.
"""

import hashlib

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.middleware.csrf import rotate_token
from django.utils.crypto import constant_time_compare, salted_hmac

from core.models import User

# Session ke andar logged-in user ki id isi key par save hoti hai.
SESSION_USER_KEY = "rc_user_id"

# Password hash se bana HMAC bhi session mein rakhte hain. Password badle to
# ye value badal jaati hai, aur purane (dusre device ke) sessions apne aap
# invalid ho jaate hain. Django ka built-in auth bhi yahi technique use karta hai.
SESSION_HASH_KEY = "rc_auth_hash"


def session_auth_hash(user):
    return salted_hmac(
        "recircle.session_auth_hash", user.password_hash, algorithm="sha256",
    ).hexdigest()


# ---------------------------------------------------------------------------
# Login rate limiting
#
# Galat login attempts Django cache mein gine jaate hain, do tarah se:
#   1. Account ke hisaab se (normalized username/email): 5 galtiyan / 15 min.
#   2. IP ke hisaab se: 50 galtiyan / 15 min. Ye limit badi rakhi hai kyunki
#      college Wi-Fi par bahut saare students ka ek hi public IP hota hai.
# Counter pehli galti se 15 minute baad apne aap expire ho jaata hai. Account
# kabhi permanently lock nahi hota. Sahi login par account counter saaf hota hai.
#
# LIMITATION: REDIS_URL set na ho to Django ka default LocMemCache use hota
# hai. Wo har process ki apni memory hai: production mein kai workers
# (gunicorn -w 3 etc.) chalein to har worker alag ginta hai, aur restart par
# counters mit jaate hain. Production mein REDIS_URL set karo (settings.py
# tab RedisCache configure karta hai), taaki sab workers ek hi counter dekhein.
# ---------------------------------------------------------------------------

LOGIN_WINDOW_SECONDS = 15 * 60
MAX_FAILURES_PER_ACCOUNT = 5
MAX_FAILURES_PER_IP = 50


def get_client_ip(request):
    """
    Default: sirf REMOTE_ADDR. X-Forwarded-For header client khud bhi bhej
    sakta hai, isliye by default us par bharosa nahi karte.

    Production mein Nginx ke peeche har request ka REMOTE_ADDR 127.0.0.1
    hota hai (saare students ek hi "IP" ban jaate). Isliye
    TRUSTED_PROXY_COUNT (settings/.env) set karte hain: Nginx apna dekha hua
    client IP X-Forwarded-For ke END mein jodta hai, to hum end se
    N-th value lete hain. Client ki khud bheji (fake) values list ke shuru
    mein reh jaati hain aur ignore hoti hain.
    """
    proxy_count = getattr(settings, "TRUSTED_PROXY_COUNT", 0)
    if proxy_count:
        forwarded = [part.strip() for part in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")]
        forwarded = [part for part in forwarded if part]
        if len(forwarded) >= proxy_count:
            return forwarded[-proxy_count]
    return request.META.get("REMOTE_ADDR") or "unknown"


def _hashed(value):
    # Cache key mein raw email/IP nahi rakhte; hash fixed-length aur safe hai.
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _account_key(identifier):
    """
    Ek account ka ek hi counter: username aur email dono se aane wali
    galtiyan account ke username par gini jaati hain (warna attacker
    username se 5 aur email se 5 alag-alag try kar leta). Jo account exist
    nahi karta, uske liye typed value (lowercase) hi key hai.
    """
    normalized = (identifier or "").strip().lower()
    username = (
        User.objects.filter(Q(username__iexact=normalized) | Q(email__iexact=normalized))
        .values_list("username", flat=True)
        .first()
    )
    return "rc:login-fail:acct:" + _hashed(username.lower() if username else normalized)


def _ip_key(ip):
    return "rc:login-fail:ip:" + _hashed(ip)


def _increment(key):
    # add() sirf tab set karta hai jab key na ho, aur expiry pehli galti se
    # shuru hoti hai. incr() expiry nahi badalta.
    cache.add(key, 0, LOGIN_WINDOW_SECONDS)
    try:
        cache.incr(key)
    except ValueError:
        # Beech mein key expire ho gayi: naya window shuru.
        cache.set(key, 1, LOGIN_WINDOW_SECONDS)


def is_login_throttled(request, identifier):
    return (
        cache.get(_account_key(identifier), 0) >= MAX_FAILURES_PER_ACCOUNT
        or cache.get(_ip_key(get_client_ip(request)), 0) >= MAX_FAILURES_PER_IP
    )


def record_failed_login(request, identifier):
    _increment(_account_key(identifier))
    _increment(_ip_key(get_client_ip(request)))


def clear_failed_logins(user):
    """Sahi login ke baad us account ki galtiyan bhool jao (IP counter rehta hai)."""
    cache.delete("rc:login-fail:acct:" + _hashed(user.username.lower()))


class DuplicateUserError(Exception):
    """Username ya email pehle se kisi aur account ka hai."""


def register_user(*, name, username, email, password):
    """Naya user banata hai. Password plain text mein kabhi save nahi hota."""
    user = User(
        name=name,
        username=username,
        email=email,
        password_hash=make_password(password),
    )
    try:
        # Form already duplicates check karta hai, lekin do requests ek saath
        # aa jaayein to database ka UNIQUE constraint aakhri suraksha hai.
        with transaction.atomic():
            user.save()
    except IntegrityError as exc:
        raise DuplicateUserError from exc
    return user


def authenticate_user(identifier, password):
    """
    Username ya email + password check karta hai.
    Sahi hone par User lautata hai (is_active check caller karta hai),
    galat hone par None.
    """
    identifier = (identifier or "").strip()
    if not identifier or not password:
        return None

    user = User.objects.filter(
        Q(username__iexact=identifier) | Q(email__iexact=identifier)
    ).first()

    if user is None:
        # User na mile tab bhi ek baar hashing chalate hain, taaki response
        # time se ye pata na chale ki account exist karta hai ya nahi.
        make_password(password)
        return None

    def upgrade_hash(raw_password):
        # Agar Django ka default hasher badle, to purana hash login par
        # apne aap naye format mein update ho jaata hai.
        user.password_hash = make_password(raw_password)
        user.save(update_fields=["password_hash", "updated_at"])

    if not check_password(password, user.password_hash, setter=upgrade_hash):
        return None
    return user


def login_user(request, user):
    """User ko session mein login karta hai."""
    # Purana session id badal do (session fixation se bachne ke liye)
    # aur CSRF token bhi naya kar do.
    request.session.cycle_key()
    rotate_token(request)
    request.session[SESSION_USER_KEY] = user.pk
    request.session[SESSION_HASH_KEY] = session_auth_hash(user)
    request.current_user = user


def change_password(request, user, new_password):
    """
    Naya password hash karke save karta hai. Current session ki key badalti
    hai (fixation se bachav) aur naya auth hash save hota hai, isliye ye
    session chalta rehta hai lekin baaki saare sessions logout ho jaate hain.
    """
    user.password_hash = make_password(new_password)
    user.save(update_fields=["password_hash", "updated_at"])
    request.session.cycle_key()
    rotate_token(request)
    request.session[SESSION_HASH_KEY] = session_auth_hash(user)
    clear_failed_logins(user)


def logout_user(request):
    """Session ka saara data mita kar naya khaali session deta hai."""
    request.session.flush()
    request.current_user = None


def get_session_user(request):
    """Session se active user nikalta hai; na mile to None."""
    user_id = request.session.get(SESSION_USER_KEY)
    if user_id is None:
        return None

    user = User.objects.filter(pk=user_id, is_active=True).first()
    if user is None:
        # Account delete ya deactivate ho gaya: purana login khatam.
        request.session.flush()
        return None

    # Password badal gaya (ya session purane version ka hai jismein hash
    # nahi tha): dobara login karwao.
    stored_hash = request.session.get(SESSION_HASH_KEY, "")
    if not constant_time_compare(stored_hash, session_auth_hash(user)):
        request.session.flush()
        return None
    return user
