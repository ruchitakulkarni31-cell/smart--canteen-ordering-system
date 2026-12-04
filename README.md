# Smart Canteen Ordering System

A web application that lets students order canteen food from their phone or laptop,
pay cashless, and track the order live — so there is no standing in long queues.
Built with **Python Flask + SQLite + HTML/CSS/JavaScript**.

## Modules (as per the project presentation)
| Module | What it does |
|---|---|
| **User** | Register / login, browse menu (search, category tabs, veg filter), cart, place order, token number, live tracking, cancel, order history, feedback & rating |
| **Admin** | Add / edit / delete menu items, change prices, mark items sold out, sales dashboard, popular items, ratings, CSV export |
| **Order Management** | Live Kitchen Display (New → Preparing → Ready → Completed), new-order sound, in-app notifications to students, estimated waiting time |
| **Payment** | UPI, Canteen Wallet, or cash at counter. Automatic refund to wallet on cancellation |

## How to run (Windows / Linux / macOS)
1. Install Python 3.9+ from python.org.
2. Open a terminal inside this folder (`smart_canteen`).
3. (Recommended) create a virtual environment:
   - Windows: `python -m venv venv` then `venv\Scripts\activate`
   - Linux/macOS: `python3 -m venv venv` then `source venv/bin/activate`
4. Install Flask: `pip install -r requirements.txt`
5. Start the app: `python app.py`
6. Open **http://127.0.0.1:5000** in your browser.

The database (`canteen.db`) and sample menu are created automatically on first run.

## Demo logins
| Role | Email | Password |
|---|---|---|
| Admin | admin@canteen.com | admin123 |
| Student | student@canteen.com | student123 (wallet ₹200) |

To set a different admin password before first run: `set ADMIN_PASSWORD=MyPass123` (Windows) or
`export ADMIN_PASSWORD=MyPass123` (Linux/macOS), then delete `canteen.db` and start again.

## Demo walkthrough (for viva / presentation)
1. Open the site in **two browser windows** — log in as Student in one and Admin in the other.
2. Student: Menu → add items → Cart → Proceed to payment → pay by UPI/Wallet → note the token number.
3. Admin: open **Kitchen Display** — the order appears within 4 seconds (with a beep).
4. Admin clicks *Start preparing* → *Mark ready* → *Handed over*.
5. Student's tracking page updates by itself and the 🔔 bell shows notifications.
6. Student gives a star rating. Admin Dashboard shows sales, popular items and feedback.

## Project structure
```
app.py            all routes, database, business logic
templates/        HTML pages (Jinja2)
static/           style.css, app.js (live updates, notifications)
tests/test_app.py automated tests  ->  python -m unittest discover tests -v
canteen.db        SQLite database (created automatically)
```

## Database tables
`users`, `menu_items`, `orders`, `order_items`, `notifications`, `feedback`

## Important notes
- **Payments are simulated.** No real money moves. To accept real UPI/card payments, integrate a
  gateway such as Razorpay or PayU inside the `checkout()` function in `app.py`.
- The presentation mentions MySQL; this build uses **SQLite** so it runs with zero setup. The SQL is
  standard, so moving to MySQL later only needs the connection code and the `AUTOINCREMENT` /
  date functions in `app.py` to be adapted.
- Live updates use short polling (every 4–6 seconds) — simple and reliable on a college network.
- Passwords are hashed, forms are CSRF-protected, and admin pages are role-restricted.
- This is a development server for local use. Do not expose it to the internet as is.

## Possible future enhancements
Real payment gateway, email/SMS/WhatsApp alerts, QR-code pickup, pre-ordering for a later time slot,
inventory tracking, multiple canteens, mobile app.
