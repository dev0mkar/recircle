# ReCircle User Workflows

This document describes what each type of user can do and how each workflow moves through the system. Every rule described here is enforced in `core/services/`, not only in the templates.

## Roles

| Role | How you get it | Can do |
|---|---|---|
| Guest | Not signed in | Home page, Explore, item details, register, log in |
| Student | Register | List items, request items, manage requests, dashboard, profile, change password |
| Administrator | `python manage.py promote_admin <username>` (or promoted by another admin) | Admin dashboard, categories, users, items, requests, reports. Admins cannot request items. |

## Registration

```mermaid
sequenceDiagram
    actor G as Guest
    participant V as register view
    participant F as RegistrationForm
    participant S as auth_service
    participant DB as MySQL
    G->>V: GET /register/
    V-->>G: form with CSRF token
    G->>V: POST name, username, email, password, confirm
    V->>F: is_valid()
    F->>DB: username / email exists? (case-insensitive)
    alt invalid
        F-->>V: errors
        V-->>G: form again with messages
    else valid
        V->>S: register_user(...)
        S->>DB: INSERT users (hashed password, is_admin = false)
        alt race: same username/email inserted meanwhile
            S-->>V: DuplicateUserError
            V-->>G: form again with "just taken" message
        else
            V->>S: login_user (new session key)
            V-->>G: redirect to dashboard with welcome message
        end
    end
```

New accounts are always students and are signed in straight away. The form never accepts an admin flag.

## Authentication

```mermaid
sequenceDiagram
    actor U as User
    participant V as login view
    participant F as LoginForm
    participant S as auth_service
    participant C as Cache
    U->>V: POST identifier + password
    V->>F: is_valid()
    F->>C: too many failures for account or IP?
    alt throttled
        F-->>U: "Too many attempts" (no password check)
    else
        F->>S: authenticate(username or email, password)
        alt wrong password or unknown user
            S->>C: increment failure counters
            F-->>U: generic "invalid credentials"
        else inactive account
            F-->>U: "account is inactive"
        else success
            S->>S: cycle session key, rotate CSRF token
            S->>S: store rc_user_id and rc_auth_hash
            V-->>U: redirect to safe "next" or dashboard
        end
    end
```

On every later request `CurrentUserMiddleware` reloads the user and checks `rc_auth_hash`. Logout is POST only and flushes the session.

## Item listing

```mermaid
flowchart TD
    A["Student opens /items/add/"] --> B["ItemForm: title, description, category, sharing type, condition, image"]
    B --> C{"Valid?"}
    C -- no --> B
    C -- yes --> D["Image check: real JPEG/PNG/WEBP via Pillow, max 5 MB"]
    D --> E["item_service.create_item: owner = current user, status = available"]
    E --> F["File saved as items/YYYY/MM/uuid.ext"]
    F --> G["Item appears in Explore and My Items"]
```

Editing:

- Allowed only for the owner, and only while the item is `available`.
- The sharing type cannot change while there are pending requests.
- A replaced image file is deleted after the transaction commits.

Removing:

- Reserved or lent items cannot be removed.
- An item with request history is archived.
- An item without history is deleted, together with its image.
- Pending requests on a removed item are rejected. Pending exchange offers that used it are cancelled.

## Explore

- Shows items that are not archived, whose owner is active, and whose status is `available`.
- Search splits the query into up to 5 words; each word must appear in the title or description.
- Filters: category, sharing type, condition. Sort: newest first or oldest first.
- Results are paginated at 12 per page, and filters are kept in the page links.

## Request button rules

On the item detail page the button depends on who is looking:

| Viewer | Shown |
|---|---|
| Guest | "Log in to request" |
| Owner | "Your listing" panel: pending request count, Edit (only while available), Delete, My items |
| Student with an active request | "View your request" link |
| Administrator, item not available, or exchange with nothing to offer | The reason, with a disabled button ("List an item for exchange" link when relevant) |
| Student, item available | Request form: "Request donation", "Request exchange" (with offered item) or "Request to borrow" (with return date) |

## Donation

```mermaid
sequenceDiagram
    actor R as Requester
    actor O as Owner
    participant S as sharing_service
    R->>S: create_request(item)
    S-->>R: request pending
    O->>S: accept_request
    S->>S: lock item, re-check available
    S->>S: item = reserved, request = accepted
    S->>S: reject other pending requests for the item
    O->>S: confirm_handover
    S->>S: item = given, request = completed
```

## Exchange

```mermaid
sequenceDiagram
    actor R as Requester
    actor O as Owner
    participant S as sharing_service
    R->>S: create_request(item A, offered item B)
    Note over S: B must be the requester's own,<br/>available, exchange-type item
    O->>S: accept_request
    S->>S: lock A and B in id order
    S->>S: both must still be available, B still owned by requester
    S->>S: A and B = reserved, request = accepted
    S->>S: close competing requests on A and B
    O->>S: confirm_handover
    S->>S: A and B = given, request = completed
```

Offering someone else's item returns 403.

## Lending

```mermaid
sequenceDiagram
    actor R as Borrower
    actor O as Owner
    participant S as sharing_service
    R->>S: create_request(item, return_date)
    Note over S: return_date must be 1 to 90 days ahead
    O->>S: accept_request
    S->>S: item = reserved, request = accepted
    O->>S: confirm_handover
    S->>S: item = lent, handed_over_at set (request stays accepted)
    Note over R,O: Shown as overdue after return_date
    O->>S: confirm_return
    S->>S: item = available, request = completed, returned_at set
```

## Cancel and reject

| Situation | Who can act | Result |
|---|---|---|
| Pending | Owner rejects | request rejected |
| Pending | Requester cancels | request cancelled |
| Accepted, not handed over | Either side cancels | request cancelled, items available again |
| Handed over or closed | Nobody | error message |

## Contact details

The owner's and requester's email addresses are shown to each other on the request page only once the request is accepted or completed, so they can arrange the handover. There is no in-app messaging.

## Administrator workflows

- **Categories:** add, edit, activate or deactivate. Categories are never deleted.
- **Users:**
  - Search, view details, activate or deactivate.
  - An admin cannot deactivate their own account or the last active admin.
  - Deactivating a user cancels their pending sent requests and rejects pending requests on their items.
- **Items:** search and filter all listings; archive an item. Archiving uses the same rules as the owner's remove, but always archives.
- **Requests:** filter by status and type, view details, and see active and overdue loans.
- **Reports:**
  - Totals by sharing type and by status, each with a percentage.
  - Live listings per category.
  - Monthly activity for the last 6 months.
  - Overdue loans.
  - All figures are real counts from the database.
