"""Number import classification, campaign rules and Meta cost parsing with a stubbed frappe."""

import sys
import types
from datetime import date, datetime, timedelta

import pytest


@pytest.fixture()
def mods(monkeypatch):
	fr = types.ModuleType("frappe")
	fr._ = lambda s, *a, **k: s
	fr._dict = dict
	fr.whitelist = lambda *a, **k: (lambda f: f)
	fr.session = types.SimpleNamespace(user="a@x")

	class VE(Exception):
		pass

	fr.ValidationError = VE

	def throw(msg, exc=VE, **k):
		raise exc(msg)

	fr.throw = throw
	utils = types.ModuleType("frappe.utils")
	utils.cint = lambda v: int(v or 0)
	utils.flt = lambda v: float(v or 0)
	utils.getdate = lambda v=None: v if isinstance(v, date) else date(2026, 10, 18)
	utils.get_datetime = lambda v: v
	utils.now_datetime = lambda: datetime(2026, 10, 18, 12, 0)
	utils.formatdate = lambda d: str(d)
	fr.utils = utils
	monkeypatch.setitem(sys.modules, "frappe", fr)
	monkeypatch.setitem(sys.modules, "frappe.utils", utils)
	access = types.ModuleType("butler_whatsapp.access")
	access.settings = lambda: {}
	monkeypatch.setitem(sys.modules, "butler_whatsapp.access", access)
	comp = types.ModuleType("butler_whatsapp.compliance")
	comp.OPTED_IN, comp.OPTED_OUT = "Opted In", "Opted Out"
	monkeypatch.setitem(sys.modules, "butler_whatsapp.compliance", comp)
	import butler_whatsapp

	monkeypatch.setattr(butler_whatsapp, "access", access, raising=False)
	monkeypatch.setattr(butler_whatsapp, "compliance", comp, raising=False)
	for m in ("butler_whatsapp.numbers", "butler_whatsapp.campaigns", "butler_whatsapp.billing"):
		sys.modules.pop(m, None)
		monkeypatch.delattr(butler_whatsapp, m.rsplit(".", 1)[1], raising=False)
	monkeypatch.setitem(sys.modules, "requests", types.ModuleType("requests"))
	from butler_whatsapp import billing, campaigns, numbers

	return numbers, campaigns, billing


# ------------------------------------------------------------------ numbers


def test_check_number(mods):
	n, _, _ = mods
	assert n.check_number("0501234567") == ("966501234567", None)
	assert n.check_number(966501234567.0) == ("966501234567", None)
	assert n.check_number("+966 50 123 4567") == ("966501234567", None)
	assert n.check_number("1234567") == (None, n.ISSUE_NO_CC)
	assert n.check_number("abc") == (None, n.ISSUE_INVALID)
	assert n.check_number("12") == (None, n.ISSUE_INVALID)


def test_excel_duplicates_go_to_review(mods):
	n, _, _ = mods
	rows = [
		{"raw": "0501234567", "name": "أحمد"},
		{"raw": "966501234567", "name": "محمد"},  # same number, other name -> decision
		{"raw": "0551111111", "name": "سارة"},
		{"raw": "+966551111111", "name": "سارة "},  # same number, same name -> one contact
		{"raw": "12345", "name": "x"},
	]
	r = n.classify(rows, {}, merge_records=False)
	assert [a["number"] for a in r["add"]] == ["966551111111"]
	issues = sorted(x["issue"] for x in r["review"])
	assert issues == [n.ISSUE_INVALID, n.ISSUE_REPEATED, n.ISSUE_REPEATED]


def test_existing_name_conflict_and_placeholder(mods):
	n, _, _ = mods
	existing = {
		"966501234567": {"name": "C1", "contact_name": "عميل قديم"},
		"966552222222": {"name": "C2", "contact_name": "966552222222"},
	}
	r = n.classify([{"raw": "0501234567", "name": "اسم جديد"}, {"raw": "0552222222", "name": "خالد"}],
		existing, merge_records=False)
	assert r["review"][0]["issue"] == n.ISSUE_OTHER_NAME
	assert r["update"][0]["values"] == {"contact_name": "خالد"}


def test_erpnext_records_share_number(mods):
	n, _, _ = mods
	rows = [
		{"raw": "0501234567", "name": "شركة أ", "doctype": "Customer", "docname": "CUST-1",
		 "links": {"butler_customer": "CUST-1"}},
		{"raw": "0501234567", "name": "أحمد", "doctype": "Lead", "docname": "LEAD-1", "links": {"butler_lead": "LEAD-1"}},
	]
	r = n.classify(rows, {}, merge_records=True)
	add = r["add"][0]
	assert add["name"] == "شركة أ" and add["links"] == {"butler_customer": "CUST-1", "butler_lead": "LEAD-1"}
	# two different customers with one number -> a person decides
	rows.append({"raw": "966501234567", "name": "شركة ب", "doctype": "Customer", "docname": "CUST-2",
		"links": {"butler_customer": "CUST-2"}})
	r = n.classify(rows, {}, merge_records=True)
	assert not r["add"] and len(r["review"]) == 3


def test_yes_values(mods):
	n, _, _ = mods
	assert all(n.is_yes(v) for v in ("نعم", "Yes", 1, "1", "✓", " موافق "))
	assert not any(n.is_yes(v) for v in ("لا", "", None, 0, "no"))


# ---------------------------------------------------------------- campaigns


def test_stop_instructions(mods):
	_, c, _ = mods
	words = ["إيقاف", "STOP"]
	assert c.has_stop_instructions("مرحباً\nلإيقاف الرسائل أرسل: إيقاف", words)
	assert c.has_stop_instructions("Reply STOP to unsubscribe", words)
	assert not c.has_stop_instructions("كل عام وأنتم بخير", words)


def test_body_values(mods):
	_, c, _ = mods
	assert c.body_for("{name}\nخصم 10%", "أحمد", "عميلنا", 2) == ["أحمد", "خصم 10%"]
	assert c.body_for("{name}", "966500000000", "عميلنا", 1) == ["عميلنا"]
	with pytest.raises(Exception):
		c.body_for("{name}", "أحمد", "عميلنا", 2)


def test_exclusion_reasons(mods):
	_, c, _ = mods
	now = datetime(2026, 10, 18, 12, 0)
	ok = {"butler_consent": "Opted In"}
	assert c.exclusion_reason(ok, now, 7) is None
	assert c.exclusion_reason({"butler_consent": ""}, now, 7) == c.R_NO_CONSENT
	assert c.exclusion_reason({"butler_consent": "Opted Out", "butler_dnc": 1}, now, 7) == c.R_OPTED_OUT
	assert c.exclusion_reason({**ok, "butler_dnc": 1}, now, 7) == c.R_DNC
	assert c.exclusion_reason({**ok, "butler_last_campaign": now - timedelta(days=2)}, now, 7) == c.R_RECENT
	assert c.exclusion_reason({**ok, "butler_last_campaign": now - timedelta(days=9)}, now, 7) is None


def test_daily_room(mods):
	_, c, _ = mods
	assert c.daily_room("TIER_250", 240) == 10
	assert c.daily_room("TIER_1K", 1200) == 0
	assert c.daily_room("TIER_UNLIMITED", 10**6) is None
	assert c.daily_room("", 5) is None


# -------------------------------------------------------------------- costs


def test_parse_pricing_analytics(mods):
	_, _, b = mods
	day1 = 1760745600  # 2025-10-18 00:00 UTC
	data = {"pricing_analytics": {"data": [{"data_points": [
		{"start": day1, "end": day1 + 86400, "pricing_category": "MARKETING", "pricing_type": "REGULAR",
		 "volume": 3, "cost": 0.6},
		{"start": day1, "end": day1 + 86400, "pricing_category": "MARKETING", "pricing_type": "REGULAR",
		 "volume": 2, "cost": 0.4, "country": "SA"},
		{"start": day1, "end": day1 + 86400, "pricing_category": "SERVICE", "pricing_type": "FREE_CUSTOMER_SERVICE",
		 "volume": 7},
	]}]}}
	rows = b.parse_points(data)
	assert rows[0]["volume"] == 5 and abs(rows[0]["cost"] - 1.0) < 1e-9
	assert rows[1]["pricing_type"] == "FREE_CUSTOMER_SERVICE" and rows[1]["cost"] == 0
	assert "granularity(DAILY)" in b.analytics_field(datetime(2026, 10, 1), datetime(2026, 10, 18))
