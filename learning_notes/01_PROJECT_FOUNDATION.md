# 01: Project Foundation

Is chapter mein woh sab hai jo code chalne se *pehle* hota hai: Python environment, project structure, settings, environment variables, dependencies, static files aur database connection.

---

## 1.1 Python virtual environment (`venv/`)

**Kya hai:** ek isolated folder jisme is project ka apna Python interpreter aur packages hote hain. System-wide Python ko touch nahi karta.

ReCircle mein: project root mein `venv/` folder hai, aur `.gitignore` mein `venv/` listed hai, isliye git mein nahi jaata.

```text
venv/
├── Scripts/python.exe      ← is project ka Python (Windows)
├── Scripts/activate        ← activate script
└── Lib/site-packages/      ← Django, mysqlclient, python-dotenv... yahan install hain
```

Commands (Windows):

```bash
python -m venv venv                 # banane ke liye (ek baar)
venv\Scripts\activate               # activate (PowerShell/CMD)
pip install -r requirements.txt     # dependencies install
python manage.py runserver          # activated venv ke andar
# Ya bina activate kiye:
venv/Scripts/python.exe manage.py runserver
```

**Kyun zaroori:** do projects alag Django versions use kar sakte hain. Composer ki tarah har project ki dependencies alag rehni chahiye.

**CI4 equivalent:** PHP mein interpreter global hota hai, lekin `vendor/` folder (Composer) per-project dependencies deta hai. `venv` = Python interpreter + `vendor/` dono ek saath.

---

## 1.2 Django project vs Django application

| | Project (`config/`) | App (`core/`) |
|---|---|---|
| Kya hai | Poori website ki configuration | Ek feature ka code (models, views, forms...) |
| Kitne | Ek | Kai ho sakte hain |
| Bana kaise | `django-admin startproject config .` | `python manage.py startapp core` |
| Files | `settings.py`, `urls.py`, `wsgi.py`, `asgi.py` | `models.py`, `views.py`, `urls.py`, `apps.py`, `migrations/`... |

ReCircle mein abhi **ek hi app** hai: `core`. Woh `INSTALLED_APPS` mein registered hai:

```python
# config/settings.py (line 43-51)
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'core.apps.CoreConfig',      # ← hamari app
]
```

`core.apps.CoreConfig` is class ki taraf point karta hai:

```python
# core/apps.py
class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'
```

**CI4 equivalent:** CI4 mein ek `app/` folder hota hai. Django "app" CI4 ke **Module** jaisa hai (`Modules/Blog/Controllers`, `Models`...), ek self-contained feature package.

---

## 1.3 Project folder structure (actual)

```text
recircle/
├── manage.py                    ← CLI entry point (CI4: spark)
├── requirements.txt             ← dependencies list (CI4: composer.json)
├── .env                         ← local secrets (git mein NAHI)
├── .env.example                 ← template, bina real values
├── .gitignore
├── db.sqlite3                   ← startproject ka leftover; settings MySQL use karti hai, ye file use nahi hoti
├── config/                      ← Django PROJECT
│   ├── settings.py              ← saari configuration
│   ├── urls.py                  ← root URL routing
│   ├── wsgi.py / asgi.py        ← server entry points
├── core/                        ← Django APP
│   ├── models.py                ← User model (users table)
│   ├── migrations/0001_initial.py
│   ├── forms.py                 ← RegistrationForm, LoginForm
│   ├── views.py                 ← request handlers
│   ├── urls.py                  ← app ke routes
│   ├── middleware.py            ← CurrentUserMiddleware
│   ├── decorators.py            ← login_required, admin_required, guest_only
│   ├── services/
│   │   ├── __init__.py          ← folder ko Python package banata hai
│   │   └── auth_service.py      ← authentication business logic
│   ├── admin.py                 ← empty (User model Django admin mein registered nahi)
│   ├── apps.py
│   └── tests.py                 ← 47 automated tests
├── templates/
│   ├── base.html                ← main layout
│   ├── home.html                ← landing page
│   ├── auth/                    ← base_auth.html, login.html, register.html, partials
│   ├── dashboard/               ← student.html, admin.html
│   └── components/              ← SVG illustrations
├── static/
│   ├── css/  (style.css, auth.css, dashboard.css)
│   ├── js/   (auth.js: password show/hide + confirm match)
│   └── images/ (recircle-logo.webp)
└── media/                       ← user uploads ke liye (abhi empty, unused)
```

---

## 1.4 `config/settings.py` (file card)

1. **Kyun hai:** Django ki saari configuration ek Python module mein. `manage.py` aur `wsgi.py` dono `DJANGO_SETTINGS_MODULE='config.settings'` set karte hain.
2. **Responsibility:** apps, middleware, database, templates, static files, password validators, timezone.
3. **Important imports:**
   ```python
   import os
   from pathlib import Path
   from django.core.exceptions import ImproperlyConfigured
   from dotenv import load_dotenv
   ```
4. **Important settings (actual):**

   ```python
   BASE_DIR = Path(__file__).resolve().parent.parent      # project root
   load_dotenv(BASE_DIR / '.env')                          # .env → os.environ

   SECRET_KEY = os.environ.get('SECRET_KEY')
   if not SECRET_KEY:
       raise ImproperlyConfigured('SECRET_KEY is not set. Add it to your .env file.')

   DEBUG = os.environ.get('DEBUG', 'False').strip().lower() in ('true', '1', 'yes', 'on')
   ALLOWED_HOSTS = []
   ```

   - `Path(__file__)` = `config/settings.py`; `.parent.parent` = project root.
   - `SECRET_KEY` missing ho to app start hi nahi hoti (fail fast).
   - `DEBUG` env variable **string** hota hai (`"True"`), isliye manually boolean banaya. `bool("False")` Python mein `True` hota hai! Isliye ye conversion zaroori tha.
   - `ALLOWED_HOSTS = []`: jab `DEBUG=True` ho, Django automatically `localhost`, `127.0.0.1`, `[::1]` allow karta hai. Production mein yahan domain dalna **zaroori** hai.

   Middleware (order matter karta hai, chapter 07):

   ```python
   MIDDLEWARE = [
       'django.middleware.security.SecurityMiddleware',
       'django.contrib.sessions.middleware.SessionMiddleware',
       'django.middleware.common.CommonMiddleware',
       'django.middleware.csrf.CsrfViewMiddleware',
       'django.contrib.auth.middleware.AuthenticationMiddleware',
       'core.middleware.CurrentUserMiddleware',          # ← hamara
       'django.contrib.messages.middleware.MessageMiddleware',
       'django.middleware.clickjacking.XFrameOptionsMiddleware',
   ]
   ```

   Templates:

   ```python
   TEMPLATES = [{
       'BACKEND': 'django.template.backends.django.DjangoTemplates',
       'DIRS': [BASE_DIR / 'templates'],     # project-level templates folder
       'APP_DIRS': True,                     # har app ka templates/ bhi search hota hai
       'OPTIONS': {'context_processors': [
           'django.template.context_processors.request',   # ← template mein {{ request }} milta hai
           'django.contrib.auth.context_processors.auth',
           'django.contrib.messages.context_processors.messages',
       ]},
   }]
   ```

   `context_processors.request` ki wajah se hi templates mein `{% if request.current_user %}` chal pata hai.

   Database:

   ```python
   DATABASES = {
       'default': {
           'ENGINE': 'django.db.backends.mysql',
           'NAME': os.environ['DB_NAME'],
           'USER': os.environ['DB_USER'],
           'PASSWORD': os.environ['DB_PASSWORD'],
           'HOST': os.environ['DB_HOST'],
           'PORT': os.environ['DB_PORT'],
           'OPTIONS': {'charset': 'utf8mb4'},
       }
   }
   ```

   - `os.environ['X']` key na mile to `KeyError` deta hai (fail fast). `os.environ.get('X')` `None` deta hai.
   - `utf8mb4` = full Unicode (emoji, Devanagari sab).

   Baaki:

   ```python
   AUTH_PASSWORD_VALIDATORS = [ ...4 validators... ]   # chapter 04
   TIME_ZONE = 'Asia/Kolkata'
   USE_TZ = True                                       # DB mein UTC save hota hai, display IST
   STATIC_URL = '/static/'
   STATICFILES_DIRS = [BASE_DIR / 'static']
   STATIC_ROOT = BASE_DIR / 'staticfiles'
   MEDIA_URL = '/media/'
   MEDIA_ROOT = BASE_DIR / 'media'
   DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
   ```

5. **Python concepts:** module-level constants (UPPERCASE), `pathlib.Path` aur `/` operator for paths, list of dicts, `in` operator with tuple.
6. **Django features:** settings module, `ImproperlyConfigured` exception.
7. **Custom logic:** `.env` loading, `SECRET_KEY` check, `DEBUG` string→bool, MySQL from env, `CurrentUserMiddleware` registration.
8. **Connections:** `manage.py`/`wsgi.py` isse load karte hain; `ROOT_URLCONF='config.urls'` routing shuru karta hai; `AUTH_PASSWORD_VALIDATORS` ko `core/forms.py` padhta hai.
9. **CI4 equivalent:** `app/Config/*.php` (App.php, Database.php, Filters.php) + `.env`. Django mein ye sab ek file mein hai.
10. **Yaad rakho:** settings mein secrets hardcode mat karo; `DEBUG=False` + `ALLOWED_HOSTS` production mein; middleware order soch-samajh kar.

**Not set (Django defaults use ho rahe hain):** `CACHES` (LocMemCache), `SESSION_*` (database sessions, 2 weeks), `PASSWORD_HASHERS` (PBKDF2). Ye chapter 06 aur 09 mein explain kiye gaye hain.

---

## 1.5 Environment variables aur `.env`

`.env` file (git mein nahi) mein keys:

```dotenv
SECRET_KEY=<your-secret-key>
DEBUG=True
DB_NAME=<database-name>
DB_USER=<database-user>
DB_PASSWORD=<database-password>
DB_HOST=<host>
DB_PORT=<port>
```

Flow:

```text
.env file ──load_dotenv()──► os.environ ──os.environ.get()/[]──► settings.py constants
```

- `load_dotenv()` **existing** environment variables ko override nahi karta (comment: "Existing system variables take priority"). Production server pe real env vars set karo, `.env` ki zaroorat nahi.
- `.gitignore` mein `.env` aur `.env.*` ignore hain, lekin `!.env.example` allowed hai.

**CI4 equivalent:** CI4 ka `.env` bilkul same idea hai (`database.default.hostname = ...`). CI4 khud `.env` padhta hai; Django mein `python-dotenv` package se padhte hain.

---

## 1.6 `requirements.txt`

```text
asgiref==3.13.0         ← Django ki dependency (sync/async helpers)
Django==5.2.18          ← framework
mysqlclient==2.3.2      ← MySQL driver (C extension, module name: MySQLdb)
python-dotenv==1.2.4    ← .env loader
sqlparse==0.6.1         ← Django ki dependency (SQL formatting)
tzdata==2026.6          ← timezone data (Windows par zaroori)
```

- `==` exact version pin karta hai, taaki har machine par same versions install hon.
- `mysqlclient` pehle file mein missing tha (venv mein installed tha). Final corrections mein add kiya gaya. Ab file `pip freeze` se exactly match karti hai.
- Update karna: `pip freeze > requirements.txt` (sirf venv activated ho tab).

**CI4 equivalent:** `composer.json` + `composer.lock`. `requirements.txt` with `==` pins lock file jaisa kaam karta hai.

---

## 1.7 Static files aur media files

| | Static | Media |
|---|---|---|
| Kya | Developer ki files: CSS, JS, logo | Users ki uploaded files |
| ReCircle mein | `static/css/*.css`, `static/js/auth.js`, `static/images/recircle-logo.webp` | `media/` (abhi empty, koi upload feature nahi) |
| Settings | `STATIC_URL`, `STATICFILES_DIRS`, `STATIC_ROOT` | `MEDIA_URL`, `MEDIA_ROOT` |

Template mein:

```django
{% load static %}
<link rel="stylesheet" href="{% static 'css/style.css' %}">
<img class="rc-logo" src="{% static 'images/recircle-logo.webp' %}" alt="ReCircle home" width="140" height="40">
```

- `{% static %}` path banata hai: `/static/css/style.css`. URL hardcode nahi karna padta.
- Development (`DEBUG=True`) mein `django.contrib.staticfiles` app khud static files serve karta hai.
- Production mein `python manage.py collectstatic` sab files `STATIC_ROOT` (`staticfiles/`) mein copy karta hai, aur web server (Nginx) wahan se serve karta hai.
- **Media abhi serve nahi hota:** `config/urls.py` mein media URL pattern nahi hai. Upload feature aane par add karna hoga (future).

**CI4 equivalent:** CI4 mein CSS/JS `public/` folder mein jaati hain aur `base_url('css/style.css')` use hota hai. Uploads `writable/uploads/`.

---

## 1.8 MySQL configuration summary

- Driver: `mysqlclient` (Python module `MySQLdb`).
- Engine: `django.db.backends.mysql`.
- Charset: `utf8mb4`; table collation `utf8mb4_unicode_ci` (case-insensitive comparisons, chapter 03).
- Connection: Django pehli query par connection kholta hai. Default `CONN_MAX_AGE=0` hai, yaani har request ke end par connection band.
- Tables abhi DB mein: `users` (hamara), `auth_user` + `auth_*` (Django auth), `django_session`, `django_migrations`, `django_admin_log`, `django_content_type`.

---

## Notebook: Chapter 01

**Short definition:** Django project = configuration container (`config/`); app = feature module (`core/`); `settings.py` = central config jo `.env` se secrets padhta hai.

**Important points**
- `venv` per-project isolation deta hai; `requirements.txt` exact versions pin karta hai.
- `.env` git mein kabhi nahi; `.env.example` mein sirf keys.
- `DEBUG` string hota hai; boolean conversion zaroori.
- `INSTALLED_APPS` mein app add kiye bina uske models/migrations kaam nahi karte.
- Static = developer files; media = user uploads.

**Essential syntax**
```python
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')
os.environ['DB_NAME']            # KeyError if missing
os.environ.get('SECRET_KEY')     # None if missing
```
```django
{% load static %}{% static 'css/style.css' %}
```

**ReCircle example:** `SECRET_KEY` na ho to `ImproperlyConfigured` raise hota hai (`config/settings.py` line 30-32).

**Common mistakes**
- `DEBUG = os.environ.get('DEBUG')` likhna. `"False"` string truthy hai, isliye DEBUG on reh jaata hai.
- venv activate kiye bina `pip install` (package global install ho jaata hai).
- `.env` commit kar dena.
- `requirements.txt` update bhoolna (jaise `mysqlclient` missing tha).

**Interview Q&A**
- *Q: Django project aur app mein fark?* A: Project = settings + root URLs (ek); app = reusable feature package (kai), `INSTALLED_APPS` mein register hota hai.
- *Q: `STATICFILES_DIRS` vs `STATIC_ROOT`?* A: `STATICFILES_DIRS` = source folders jahan se static files dhundhi jaati hain; `STATIC_ROOT` = `collectstatic` ka output folder (production serve).
- *Q: Secrets ko settings mein kaise rakhte ho?* A: Environment variables se; local par `.env` + `python-dotenv`, jo git-ignored hai.

**Practical exercise:** `python manage.py diffsettings` chalao. Ye sirf woh settings dikhata hai jo Django defaults se alag hain. Dekho `CACHES` aur `SESSION_ENGINE` list mein kyun nahi hain (hint: defaults use ho rahe hain).
