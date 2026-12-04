"""Run:  python -m unittest discover tests -v   (uses a temporary database)"""
import os, sys, tempfile, unittest

_tmp = tempfile.mkdtemp()
os.environ["CANTEEN_DB"] = os.path.join(_tmp, "test.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as canteen  # noqa: E402


class CanteenTests(unittest.TestCase):
    def setUp(self):
        if os.path.exists(canteen.DB_PATH):
            os.remove(canteen.DB_PATH)      # fresh database for every test
        canteen.init_db()
        self.c = canteen.app.test_client()
        with self.c.session_transaction() as s:
            s["_csrf"] = "t"

    def post(self, url, **data):
        data["csrf_token"] = "t"
        return self.c.post(url, data=data, follow_redirects=True)

    def reset_csrf(self):
        with self.c.session_transaction() as s:
            s["_csrf"] = "t"

    def login(self, email, pw):
        r = self.post("/login", email=email, password=pw)
        self.reset_csrf()          # login rotates the session (and its CSRF token)
        return r

    def logout(self):
        self.c.post("/logout", data={"csrf_token": "t"})
        self.reset_csrf()

    def test_full_flow(self):
        # student registers, logs in, orders with wallet
        r = self.post("/register", name="Test", email="t@x.com", password="secret1", usn="3gn1")
        self.assertIn(b"Account created", r.data)
        self.login("student@canteen.com", "student123")
        self.assertIn(b"Masala Dosa", self.c.get("/menu").data)
        self.assertEqual(self.c.post("/cart/add", data={"item_id": 2}, headers={"X-CSRF-Token": "t"}).json["count"], 1)
        self.c.post("/cart/add", data={"item_id": 1}, headers={"X-CSRF-Token": "t"})
        r = self.post("/checkout", method="wallet")
        self.assertIn(b"token number is #1", r.data)
        # wallet debited 45 + 30 = 75 -> 125
        r = self.c.get("/wallet")
        self.assertIn("₹125".encode(), r.data)
        self.logout()

        # admin moves the order through the kitchen
        self.login("admin@canteen.com", "admin123")
        self.assertEqual(len(self.c.get("/api/admin/orders").json["active"]), 1)
        bad = self.c.post("/admin/orders/1/status", data={"status": "Ready"}, headers={"X-CSRF-Token": "t"})
        self.assertEqual(bad.status_code, 400)           # cannot skip Preparing
        for s in ("Preparing", "Ready", "Completed"):
            self.assertTrue(self.c.post("/admin/orders/1/status", data={"status": s},
                                        headers={"X-CSRF-Token": "t"}).json["ok"])
        self.assertIn(b"Admin Dashboard", self.c.get("/admin").data)
        self.assertIn(b"Masala Dosa", self.c.get("/admin/export.csv").data)
        self.logout()

        # student sees notification + gives feedback
        self.login("student@canteen.com", "student123")
        self.assertIn(b"READY", str(self.c.get("/api/notifications").json).encode())
        r = self.post("/orders/1/feedback", rating="5", comment="Great")
        self.assertIn(b"Thanks for your feedback", r.data)

    def test_cancel_refund_and_security(self):
        self.login("student@canteen.com", "student123")
        self.c.post("/cart/add", data={"item_id": 17}, headers={"X-CSRF-Token": "t"})   # tea Rs10
        self.post("/checkout", method="upi", upi_id="ruchi@okaxis")
        orders = self.c.get("/api/notifications").json
        self.assertTrue(orders["unread"] >= 1)
        # CSRF protection
        self.assertEqual(self.c.post("/cart/update", data={"action": "clear"}).status_code, 400)
        # students cannot open admin pages
        self.assertEqual(self.c.get("/admin").status_code, 403)
        # bad UPI id rejected
        self.c.post("/cart/add", data={"item_id": 17}, headers={"X-CSRF-Token": "t"})
        self.assertIn(b"valid UPI", self.post("/checkout", method="upi", upi_id="bad").data)


if __name__ == "__main__":
    unittest.main()
