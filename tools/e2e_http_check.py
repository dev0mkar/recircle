"""
End-to-end check of ReCircle over real HTTP against a RUNNING development
server and the development MySQL database.

    python manage.py runserver 127.0.0.1:8765 --noreload      (terminal 1)
    python tools/e2e_http_check.py http://127.0.0.1:8765     (terminal 2)

Optional: --pages DIR  saves rendered pages (with <base href>) for screenshots.

Safety:
  * Every account this script creates has a username starting with a unique
    per-run prefix (e2e<random>_). Cleanup deletes ONLY rows linked to those
    accounts (their requests, items, image files, sessions, then the users).
  * Nothing else in the database is read for modification or deleted.
  * Never point this at a production server.
"""

import argparse
import http.cookiejar
import io
import os
import re
import secrets
import sys
import threading
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.contrib.sessions.models import Session  # noqa: E402
from django.core.files.storage import default_storage  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.db import connection, connections, transaction  # noqa: E402
from django.db.models import Q  # noqa: E402
from django.utils import timezone  # noqa: E402
from PIL import Image  # noqa: E402

from core.models import Category, Item, SharingRequest, User  # noqa: E402
from core.services import dashboard_service, sharing_service  # noqa: E402

RUN = "e2e" + secrets.token_hex(3)
PASSWORD = "Tmp-" + secrets.token_urlsafe(12)
RESULTS = []


def check(name, condition, detail=""):
    RESULTS.append((name, bool(condition), detail))
    mark = "PASS" if condition else "FAIL"
    print(f"[{mark}] {name}{(' - ' + detail) if detail and not condition else ''}")
    return condition


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Browser:
    """Tiny cookie-keeping HTTP client that behaves like a browser for forms."""

    def __init__(self, base):
        self.base = base.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.raw = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar), NoRedirect)

    def _open(self, request, follow=True):
        opener = self.opener if follow else self.raw
        try:
            with opener.open(request, timeout=30) as response:
                return response.status, response.geturl(), response.read(), response.headers
        except urllib.error.HTTPError as error:
            return error.code, error.geturl(), error.read(), error.headers

    def get(self, path, follow=True):
        status, url, body, headers = self._open(urllib.request.Request(self.base + path), follow)
        return status, url, body.decode("utf-8", "replace") if "text" in headers.get("Content-Type", "") else body, headers

    def csrf(self):
        return next((c.value for c in self.jar if c.name == "csrftoken"), "")

    def post(self, path, data=None, files=None, follow=True):
        data = dict(data or {})
        data["csrfmiddlewaretoken"] = self.csrf()
        if files:
            boundary = "----rc" + uuid.uuid4().hex
            body = io.BytesIO()
            for key, value in data.items():
                body.write(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
            for key, (filename, content, ctype) in files.items():
                body.write(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"; '
                           f'filename="{filename}"\r\nContent-Type: {ctype}\r\n\r\n'.encode())
                body.write(content + b"\r\n")
            body.write(f"--{boundary}--\r\n".encode())
            payload, ctype = body.getvalue(), f"multipart/form-data; boundary={boundary}"
        else:
            payload, ctype = urllib.parse.urlencode(data).encode(), "application/x-www-form-urlencoded"
        request = urllib.request.Request(self.base + path, data=payload, headers={"Content-Type": ctype})
        status, url, body, headers = self._open(request, follow)
        return status, url, body.decode("utf-8", "replace") if isinstance(body, bytes) else body, headers


def png_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (120, 90), (243, 183, 124)).save(buffer, format="PNG")
    return buffer.getvalue()


def register(base, key, name):
    browser = Browser(base)
    browser.get("/register/")
    username = f"{RUN}_{key}"
    status, url, html, _ = browser.post("/register/", {
        "name": name, "username": username, "email": f"{username}@example.test",
        "password": PASSWORD, "confirm_password": PASSWORD,
    })
    user = User.objects.filter(username=username).first()
    check(f"register {key}", status == 200 and url.endswith("/dashboard/") and user is not None, f"{status} {url}")
    return browser, user


def add_item(browser, title, sharing_type, category, image=True):
    browser.get("/items/add/")
    files = {"image": ("phone photo.png", png_bytes(), "image/png")} if image else None
    status, url, html, _ = browser.post("/items/add/", {
        "title": title, "category": category.pk, "condition": "good", "sharing_type": sharing_type,
        "description": f"End-to-end test listing ({sharing_type}).",
    }, files=files)
    item = Item.objects.filter(title=title).first()
    check(f"add {sharing_type} item", item is not None and item.status == "available"
          and re.search(r"/items/\d+/$", url), f"{status} {url}")
    return item


def act(browser, action, req):
    status, url, html, _ = browser.post(f"/requests/{req.pk}/{action}/")
    req.refresh_from_db()
    return status


def save_page(browser, base, path, out_dir, name):
    status, url, html, _ = browser.get(path)
    if out_dir and isinstance(html, str):
        html = html.replace("<head>", f'<head><base href="{base}/">', 1)
        (Path(out_dir) / f"{name}.html").write_text(html, encoding="utf-8")
    return status


def run_concurrently(*funcs):
    barrier = threading.Barrier(len(funcs))
    results = [None] * len(funcs)

    def worker(i, func):
        try:
            barrier.wait(timeout=10)
            results[i] = ("ok", func())
        except Exception as error:  # noqa: BLE001
            results[i] = ("error", error)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker, args=(i, f)) for i, f in enumerate(funcs)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    return results


def mysql_concurrency_checks(owner, asha, ravi, category):
    def item(title, sharing_type="donate", who=owner):
        return Item.objects.create(owner=who, category=category, title=f"{RUN} {title}",
                                   description="concurrency", sharing_type=sharing_type, condition="good")

    # 1. Two acceptances for one item
    target = item("race-accept")
    first = SharingRequest.objects.create(item=target, requester=asha, sharing_type="donate")
    second = SharingRequest.objects.create(item=target, requester=ravi, sharing_type="donate")
    results = run_concurrently(
        lambda: sharing_service.accept_request(owner=owner, request_id=first.pk),
        lambda: sharing_service.accept_request(owner=owner, request_id=second.pk),
    )
    statuses = sorted(SharingRequest.objects.filter(item=target).values_list("status", flat=True))
    check("MySQL: concurrent accepts -> exactly one accepted",
          sorted(k for k, _ in results) == ["error", "ok"] and statuses == ["accepted", "rejected"],
          f"{results} {statuses}")

    # 2. Duplicate request race
    target = item("race-duplicate")
    results = run_concurrently(
        lambda: sharing_service.create_request(requester=asha, item_id=target.pk),
        lambda: sharing_service.create_request(requester=asha, item_id=target.pk),
    )
    count = SharingRequest.objects.filter(item=target, requester=asha).count()
    check("MySQL: concurrent duplicate requests -> one created", count == 1, f"{results} count={count}")

    # 3. Crossing exchanges (deadlock check)
    item_a = item("cross-A", "exchange", owner)
    item_b = item("cross-B", "exchange", asha)
    r1 = SharingRequest.objects.create(item=item_a, requester=asha, sharing_type="exchange", offered_item=item_b)
    r2 = SharingRequest.objects.create(item=item_b, requester=owner, sharing_type="exchange", offered_item=item_a)
    results = run_concurrently(
        lambda: sharing_service.accept_request(owner=owner, request_id=r1.pk),
        lambda: sharing_service.accept_request(owner=asha, request_id=r2.pk),
    )
    accepted = SharingRequest.objects.filter(pk__in=[r1.pk, r2.pk], status="accepted").count()
    deadlocks = [v for k, v in results if k == "error" and "Deadlock" in str(v)]
    check("MySQL: crossing exchanges -> one accepted, no deadlock",
          accepted == 1 and not deadlocks, f"{results}")


def cleanup():
    users = list(User.objects.filter(username__startswith=RUN + "_").values_list("pk", flat=True))
    if not users:
        return
    with transaction.atomic():
        requests = SharingRequest.objects.filter(
            Q(requester_id__in=users) | Q(item__owner_id__in=users) | Q(offered_item__owner_id__in=users))
        request_count = requests.count()
        requests.delete()
        items = Item.objects.filter(owner_id__in=users)
        images = [name for name in items.values_list("image", flat=True) if name]
        item_count = items.count()
        items.delete()
        session_ids = [s.pk for s in Session.objects.all() if s.get_decoded().get("rc_user_id") in users]
        Session.objects.filter(pk__in=session_ids).delete()
        User.objects.filter(pk__in=users).delete()
    for name in images:
        default_storage.delete(name)
    print(f"Cleanup: removed {len(users)} temporary users, {item_count} items, {request_count} requests, "
          f"{len(images)} image files, {len(session_ids)} sessions (prefix {RUN}_).")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("base_url")
    parser.add_argument("--pages", help="folder to save rendered pages for screenshots")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    if args.pages:
        Path(args.pages).mkdir(parents=True, exist_ok=True)

    print(f"Database vendor: {connection.vendor}; run prefix: {RUN}")
    users_before = User.objects.exclude(username__startswith=RUN + "_").count()
    items_before = Item.objects.count()
    requests_before = SharingRequest.objects.count()
    try:
        books = Category.objects.get(name="Books")
        guest = Browser(base)
        status, url, _, _ = guest.get("/dashboard/")
        check("guest /dashboard/ redirects to login", "/login/?next=" in url, url)
        check("explore is public", guest.get("/explore/")[0] == 200)

        a_browser, a = register(base, "a", "E2E Asha")
        b_browser, b = register(base, "b", "E2E Bharat")
        c_browser, c = register(base, "c", "E2E Chitra")

        donate = add_item(a_browser, f"{RUN} donate textbook", "donate", books)
        exchange = add_item(a_browser, f"{RUN} exchange drafter", "exchange", books)
        lend = add_item(a_browser, f"{RUN} lend calculator", "lend", books, image=False)
        b_offer = add_item(b_browser, f"{RUN} B exchange compass", "exchange", books)

        check("uploaded image stored under items/ with .png", donate.image.name.startswith("items/")
              and donate.image.name.endswith(".png") and "phone" not in donate.image.name, donate.image.name)
        status, _, body, headers = guest.get(donate.image.url)
        check("uploaded image served in development", status == 200 and headers.get("Content-Type") == "image/png")

        status, _, html, _ = b_browser.get(f"/explore/?q={RUN}")
        check("B finds A's items via search", all(t.title in html for t in (donate, exchange, lend)))

        # Donation
        b_browser.get(f"/items/{donate.pk}/")
        b_browser.post(f"/items/{donate.pk}/request/", {"message": "Hi, can I have this?"})
        req = SharingRequest.objects.get(item=donate, requester=b)
        act(a_browser, "accept", req)
        donate.refresh_from_db()
        check("donation accepted -> item reserved", req.status == "accepted" and donate.status == "reserved")
        act(a_browser, "handover", req)
        donate.refresh_from_db()
        check("donation completed -> item given", req.status == "completed" and donate.status == "given")

        # Exchange
        b_browser.get(f"/items/{exchange.pk}/")
        b_browser.post(f"/items/{exchange.pk}/request/", {"offered_item": b_offer.pk})
        req = SharingRequest.objects.get(item=exchange, requester=b)
        act(a_browser, "accept", req)
        exchange.refresh_from_db()
        b_offer.refresh_from_db()
        check("exchange accepted -> both reserved", (exchange.status, b_offer.status) == ("reserved", "reserved"))
        act(a_browser, "handover", req)
        exchange.refresh_from_db()
        b_offer.refresh_from_db()
        check("exchange completed -> both given, owners preserved",
              req.status == "completed" and (exchange.status, b_offer.status) == ("given", "given")
              and exchange.owner_id == a.pk and b_offer.owner_id == b.pk)

        # Lending
        due = (timezone.localdate() + timedelta(days=7)).isoformat()
        c_browser.get(f"/items/{lend.pk}/")
        status, _, html, _ = c_browser.post(f"/items/{lend.pk}/request/",
                                            {"return_date": timezone.localdate().isoformat()})
        check("lending rejects today's date as return date", status == 400 and "must be after today" in html)
        c_browser.post(f"/items/{lend.pk}/request/", {"return_date": due})
        req = SharingRequest.objects.get(item=lend, requester=c)
        act(a_browser, "accept", req)
        act(a_browser, "handover", req)
        lend.refresh_from_db()
        check("loan handed over -> item lent", lend.status == "lent" and req.is_active_loan)
        if args.pages:
            save_page(a_browser, base, f"/requests/{req.pk}/", args.pages, "request_detail_owner")
        status, _, html, _ = b_browser.get(f"/requests/{req.pk}/")
        check("non-participant cannot open loan request (404)", status == 404)
        act(a_browser, "return", req)
        lend.refresh_from_db()
        check("returned -> item available, request completed", lend.status == "available" and req.status == "completed")

        # Dashboard statistics
        stats = dashboard_service.student_stats(a)
        expected = {"total_items": 3, "available_items": 1, "items_shared": 3, "pending_received": 0,
                    "requests_sent": 0, "items_received": 0, "items_lent_out": 0, "items_borrowed": 0}
        check("A dashboard statistics match database", stats == expected, str(stats))
        status, _, html, _ = a_browser.get("/dashboard/")
        check("A dashboard renders real numbers", status == 200 and '<p class="rc-dash-stat-value">3</p>' in html)
        check("B dashboard: 2 requests sent", dashboard_service.student_stats(b)["requests_sent"] == 2)

        # Authorization
        check("student gets 403 on admin pages", b_browser.get("/manage/users/")[0] == 403)
        check("student cannot edit another's item (404)", b_browser.get(f"/items/{lend.pk}/edit/")[0] == 404)
        status, _, _, _ = b_browser.post(f"/items/{lend.pk}/delete/")
        check("student cannot delete another's item (404)", status == 404 and Item.objects.filter(pk=lend.pk).exists())

        # Admin
        d_browser, d = register(base, "d", "E2E Admin")
        call_command("promote_admin", d.username, stdout=io.StringIO())
        admin_pages = ["/dashboard/admin/", "/manage/users/", "/manage/categories/", "/manage/items/",
                       "/manage/requests/", "/manage/reports/", f"/manage/users/{a.pk}/"]
        statuses = {page: d_browser.get(page)[0] for page in admin_pages}
        check("admin can open every admin page", all(s == 200 for s in statuses.values()), str(statuses))
        status, _, html, _ = d_browser.get(f"/manage/users/{a.pk}/")
        check("admin user page hides password hash", a.password_hash not in html and "pbkdf2" not in html)

        if args.pages:
            for browser, path, name in [
                (guest, "/", "home"), (guest, "/explore/", "explore"),
                (guest, f"/items/{lend.pk}/", "item_detail_guest"), (guest, "/login/", "login"),
                (a_browser, "/dashboard/", "dashboard_student"), (a_browser, "/my-items/", "my_items"),
                (c_browser, f"/items/{lend.pk}/", "item_detail_request_form"),
                (a_browser, "/profile/", "profile"), (d_browser, "/dashboard/admin/", "dashboard_admin"),
                (d_browser, "/manage/reports/", "reports"), (d_browser, "/manage/users/", "admin_users"),
            ]:
                save_page(browser, base, path, args.pages, name)

        # Logout
        a_browser.post("/logout/")
        status, url, _, _ = a_browser.get("/dashboard/")
        check("logout ends the session", "/login/" in url)

        # MySQL row-locking behaviour
        if connection.vendor == "mysql":
            mysql_concurrency_checks(a, b, c, books)
        else:
            print("Skipping MySQL concurrency checks: database is not MySQL.")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        check("script finished without unexpected exception", False)
    finally:
        cleanup()
        check("cleanup: other users untouched",
              User.objects.count() == users_before, f"{User.objects.count()} vs {users_before}")
        check("cleanup: item and request counts restored",
              Item.objects.count() == items_before and SharingRequest.objects.count() == requests_before)

    failed = [name for name, ok, _ in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
