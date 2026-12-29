# Going live: checklist

Nothing has been deployed. This lists what to set when you are ready.

Set these values in your hosting company's "environment variables" page.
Never put real values in a file that is saved to Git.

## 1. Backend: values you must set

| Variable | Example | What you must set |
|---|---|---|
| `SECRET_KEY` | `fake-example-key` | A new long random value. Make it with `python -c "import secrets; print(secrets.token_urlsafe(64))"`. Do not reuse the one on your computer. |
| `DATABASE_URL` | `postgresql+psycopg://user:pass@db.example.com:5432/cybrez` | The address from your database host. It must start with `postgresql+psycopg://`. Use a new password and turn on SSL if offered (`?sslmode=require`). |
| `FRONTEND_URL` | `https://app.example.com` | Your real website address, with `https://` and **no** `/` at the end. This is the only website allowed to call the API (CORS), and it is used in invite links. |
| `REFRESH_COOKIE_SECURE` | `true` | `true` |
| `DEBUG` | `false` | `false`. When it is true, errors show private details and emails are only written to the log. |
| `TRUSTED_PROXY_COUNT` | `1` | How many proxies sit in front of the API. Most hosts use `1`. If it is `0` behind a proxy, all visitors share one login limit. If it is too high, people can avoid the limits. |
| `SCHOOL_UPLOAD_DIR` | `/data/school-uploads` | A folder on a **permanent, private, backed-up** disk. On many hosts the normal disk is wiped at every update, which would delete student work. Files on tasks and delivery photos are kept here too. |
| `PROJECT_NAME` | `CYBREZ API` | The name you want |
| `API_V1_PREFIX` | `/api/v1` | `/api/v1` |
| `ALGORITHM` | `HS256` | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | `15` to `30` |

## 2. Backend: email

Without these, notifications still appear in the app but no email is sent.

| Variable | Example | What you must set |
|---|---|---|
| `SMTP_HOST` | `smtp.example.com` | From your email company |
| `SMTP_PORT` | `587` | Usually `587` |
| `SMTP_USERNAME` | `apikey` | From your email company |
| `SMTP_PASSWORD` | `fake-password` | From your email company |
| `SMTP_FROM_EMAIL` | `no-reply@example.com` | An address on your own domain |
| `SMTP_USE_TLS` | `true` | `true` |
| `SMTP_TIMEOUT_SECONDS` | `10` | `10` |

## 3. Backend: optional (the defaults are fine)

| Variable | Default | Notes |
|---|---|---|
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | How long people stay signed in |
| `REFRESH_COOKIE_NAME` | `cybrez_refresh_token` | |
| `AI_WRITING_CHECK_PROVIDER` | `off` | Keep `off`. `http` sends student work to another company. Get legal advice and consent first. |
| `AI_WRITING_CHECK_URL` | empty | Must start with `https://` |
| `AI_WRITING_CHECK_API_KEY` | empty | Secret |
| `AI_WRITING_CHECK_TIMEOUT_SECONDS` | `20` | |
| `RATE_LIMIT_LOGIN_PER_MINUTE` | `10` | Per internet address. A whole school may share one address, so you may need to raise this one and the next. |
| `RATE_LIMIT_REGISTER_PER_MINUTE` | `5` | Per internet address |
| `RATE_LIMIT_REFRESH_PER_MINUTE` | `20` | Per internet address |
| `RATE_LIMIT_LOGOUT_PER_MINUTE` | `20` | Per internet address |
| `RATE_LIMIT_INVITE_CREATE_PER_MINUTE` | `10` | Per person |
| `RATE_LIMIT_INVITE_RESEND_PER_MINUTE` | `5` | Per person |
| `RATE_LIMIT_SEARCH_PER_MINUTE` | `60` | Per person |
| `RATE_LIMIT_GUEST_READ_PER_MINUTE` | `1200` | Guests with a QR code, per internet address. All guests on the Wi-Fi of a restaurant share one address, so keep it high. |
| `RATE_LIMIT_GUEST_WRITE_PER_MINUTE` | `60` | Orders and requests of guests, per internet address |
| `RATE_LIMIT_GUEST_BOOKING_PER_MINUTE` | `5` | Online room bookings, per internet address |

## 4. Website

| Variable | Example | What you must set |
|---|---|---|
| `VITE_API_URL` | `https://api.example.com/api/v1` | Your real API address. Set it **before** `npm run build`, because it is built into the files. Everyone can see it, so never put a secret in a `VITE_` variable. |

The website and API must share one main domain, such as `app.example.com` and
`api.example.com`. On unrelated domains, people will be signed out as soon as
their access token runs out.

## 5. Commands

- Install: `pip install -r requirements.txt` and `npm ci`.
- Back up the database, then run `python -m alembic upgrade head`.
- Start the API **without** `--reload`:
  `python -m uvicorn app.main:app --host 0.0.0.0 --port 8000`
- Use **one** API process. The rate limits are kept in its memory, so more
  processes would each count separately.
- Build the website with `npm run build` and publish the `dist` folder. Send
  unknown addresses to `index.html`.
- Tell the host not to cache `sw.js` and `index.html` for long. Otherwise phones
  keep the old version of the app.
- Once a day, run `python -m scripts.send_task_reminders` and
  `python -m scripts.send_school_assignment_reminders`.
- Never run `seed.py` on the live database. Its demo password is public.

## 6. Before real people use it

- [ ] HTTPS works on both addresses.
- [ ] Sign up, log in, log out and hand in a file on the live site.
- [ ] The website can be installed on an Android phone and an iPhone (this needs
      HTTPS).
- [ ] Calling the API from another website is blocked.
- [ ] Database and uploads are backed up, and you have tried restoring them.
- [ ] Uploaded files cannot be opened by a direct web address.
- [ ] The database cannot be reached from the public internet.
- [ ] The `pypdf` upgrade in `NOTES.md` is done.
- [ ] Privacy policy and terms are published.
