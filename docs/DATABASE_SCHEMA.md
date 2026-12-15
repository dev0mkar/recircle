# ReCircle Database Schema

Database: MySQL 8 (InnoDB, utf8mb4). The tables are defined in `core/models.py` and created by migrations `0001` to `0003`. Django's own tables (`django_session`, `django_migrations`, `auth_*`, `django_content_type`, `django_admin_log`) also exist; ReCircle uses only `django_session` from them at runtime.

## ER diagram

```mermaid
erDiagram
    users ||--o{ items : "owns (owner_id)"
    categories ||--o{ items : "classifies (category_id)"
    users ||--o{ sharing_requests : "sends (requester_id)"
    items ||--o{ sharing_requests : "is requested (item_id)"
    items |o--o{ sharing_requests : "is offered (offered_item_id)"

    users {
        bigint user_id PK
        varchar name
        varchar username UK
        varchar email UK
        varchar password_hash
        bool is_admin
        bool is_active
        datetime created_at
        datetime updated_at
    }
    categories {
        bigint category_id PK
        varchar name UK
        text description
        bool is_active
        datetime created_at
        datetime updated_at
    }
    items {
        bigint item_id PK
        bigint owner_id FK
        bigint category_id FK
        varchar title
        text description
        varchar image
        varchar sharing_type
        varchar condition
        varchar status
        bool is_archived
        datetime created_at
        datetime updated_at
    }
    sharing_requests {
        bigint request_id PK
        bigint item_id FK
        bigint requester_id FK
        varchar sharing_type
        bigint offered_item_id FK
        text message
        varchar status
        date return_date
        datetime accepted_at
        datetime handed_over_at
        datetime returned_at
        datetime completed_at
        datetime created_at
        datetime updated_at
    }
```

## Tables

### `users`

| Column | Type | Notes |
|---|---|---|
| `user_id` | BIGINT PK | auto increment |
| `name` | VARCHAR(150) | |
| `username` | VARCHAR(100) | unique |
| `email` | VARCHAR(254) | unique |
| `password_hash` | VARCHAR(255) | Django password hash; never shown in any page |
| `is_admin` | BOOL | default false; set only by `promote_admin` or an existing admin |
| `is_active` | BOOL | default true; inactive users cannot log in |
| `created_at`, `updated_at` | DATETIME | |

### `categories`

| Column | Type | Notes |
|---|---|---|
| `category_id` | BIGINT PK | |
| `name` | VARCHAR(60) | unique (also checked case-insensitively in the form) |
| `description` | TEXT | optional |
| `is_active` | BOOL | inactive categories are hidden from new listings and filters |

Migration `0003` seeds Books, Stationery, Calculators, Bags, Electronics, Geometry Instruments and Other. It skips names that already exist, and its reverse does nothing, so no data is lost on rollback.

### `items`

| Column | Type | Notes |
|---|---|---|
| `item_id` | BIGINT PK | |
| `owner_id` | FK → `users` | `ON DELETE PROTECT` |
| `category_id` | FK → `categories` | `ON DELETE PROTECT` |
| `title` | VARCHAR(120) | |
| `description` | TEXT | |
| `image` | VARCHAR(100) | relative path `items/YYYY/MM/<uuid>.<ext>`; optional |
| `sharing_type` | VARCHAR(10) | `donate`, `exchange`, `lend` |
| `condition` | VARCHAR(10) | `new`, `good`, `used` |
| `status` | VARCHAR(10) | `available` (default), `reserved`, `given`, `lent` |
| `is_archived` | BOOL | soft delete |

Indexes: `items_explore_idx (status, is_archived, created_at)`, `items_owner_idx (owner_id, is_archived)`, `items_sharing_type_idx (sharing_type)`.

CHECK constraints: `items_valid_sharing_type`, `items_valid_condition`, `items_valid_status`.

### `sharing_requests`

| Column | Type | Notes |
|---|---|---|
| `request_id` | BIGINT PK | |
| `item_id` | FK → `items` | the requested item, `PROTECT` |
| `requester_id` | FK → `users` | `PROTECT` |
| `sharing_type` | VARCHAR(10) | copied from the item when the request is made |
| `offered_item_id` | FK → `items`, nullable | exchange only |
| `message` | TEXT | optional note to the owner |
| `status` | VARCHAR(10) | `pending`, `accepted`, `rejected`, `completed`, `cancelled` |
| `return_date` | DATE, nullable | lend only; 1 to 90 days ahead |
| `accepted_at`, `handed_over_at`, `returned_at`, `completed_at` | DATETIME, nullable | workflow timestamps |

Indexes: `requests_item_status_idx (item_id, status)`, `requests_requester_idx (requester_id, status)`, `requests_status_type_idx (status, sharing_type)`.

CHECK constraints:

- `requests_valid_status`
- `requests_offered_item_only_for_exchange`: an exchange must have an offered item; other types must not.
- `requests_return_date_only_for_lend`: a loan must have a return date; other types must not.
- `requests_offered_item_differs`: the offered item cannot be the requested item.

## Status meanings

| Item status | Meaning |
|---|---|
| `available` | Can be requested |
| `reserved` | A request was accepted; waiting for handover |
| `given` | Donated or exchanged; permanently gone from listings |
| `lent` | Out on loan; becomes `available` again on return |

| Request status | Meaning |
|---|---|
| `pending` | Waiting for the owner |
| `accepted` | Owner agreed. For a loan this stays `accepted` while the item is out (`handed_over_at` set). |
| `rejected` | Owner declined, or the system closed it because another request was accepted |
| `cancelled` | Requester withdrew, either side cancelled before handover, or the offered item went elsewhere |
| `completed` | Donation or exchange handed over, or loan returned |

A loan is **overdue** when it is active (`accepted`, `handed_over_at` set) and `return_date` is before today.

## Delete behaviour

- Users are never deleted by the app; admins deactivate them.
- Categories in use cannot be deleted (`PROTECT`); admins deactivate them instead.
- An item with any request history is archived instead of deleted. An item without history is deleted along with its image file. Reserved or lent items cannot be removed.
