"""Teams routing, staff chat channels and appointment formatting with a stubbed frappe."""

import sys
import types
from datetime import datetime

import pytest


@pytest.fixture()
def fr(monkeypatch):
	fr = types.ModuleType("frappe")
	fr._ = lambda s, *a, **k: s
	fr._dict = dict
	fr.whitelist = lambda *a, **k: (lambda f: f)
	fr.session = types.SimpleNamespace(user="a@x")
	fr.PermissionError = PermissionError

	def throw(msg, exc=Exception):
		raise exc(msg)

	fr.throw = throw
	store = {}
	fr.cache = types.SimpleNamespace(get_value=lambda k: store.get(k), set_value=lambda k, v, **kw: store.update({k: v}),
		delete_value=lambda k: store.pop(k, None))
	fr.db = types.SimpleNamespace(table_exists=lambda *a: True, get_value=lambda *a, **k: None,
		set_value=lambda *a, **k: None, escape=lambda v: "'" + v + "'")
	utils = types.ModuleType("frappe.utils")
	utils.cint = lambda v: int(v or 0)
	utils.get_datetime = lambda v: v
	utils.now_datetime = lambda: datetime(2026, 10, 12, 10, 0)
	utils.get_fullname = lambda u: u
	utils.strip_html = lambda s: s
	fr.utils = utils
	monkeypatch.setitem(sys.modules, "frappe", fr)
	monkeypatch.setitem(sys.modules, "frappe.utils", utils)
	access = types.ModuleType("butler_whatsapp.access")
	access.AGENT_ROLE = "WhatsApp Agent"
	access.supervisors = lambda: {"boss@x"}
	access.is_supervisor = lambda u=None: u == "boss@x"
	access.settings = lambda: {"showroom_location_url": "https://maps.app.goo.gl/x"}
	monkeypatch.setitem(sys.modules, "butler_whatsapp.access", access)
	import butler_whatsapp

	monkeypatch.setattr(butler_whatsapp, "access", access, raising=False)
	for m in ("butler_whatsapp.teams", "butler_whatsapp.staff_chat", "butler_whatsapp.appointments",
		"butler_whatsapp.notify"):
		sys.modules.pop(m, None)
		monkeypatch.delattr(butler_whatsapp, m.rsplit(".", 1)[1], raising=False)
	fr.store = store
	return fr


TEAMS = [
	{"name": "Sales", "label": "Sales", "priority": 10, "keywords": "عرض سعر\nسعر\nquotation",
	 "distribution": "Whole Team", "notify_members": 1, "members": [{"user": "s1@x", "is_lead": 1}]},
	{"name": "Maintenance", "label": "Maintenance", "priority": 20, "keywords": "صيانه\nعطل\nrepair",
	 "distribution": "Round Robin", "notify_members": 1,
	 "members": [{"user": "m1@x", "is_lead": 0}, {"user": "m2@x", "is_lead": 0}]},
]


def test_routing_by_keywords_and_priority(fr):
	fr.store["butler_wa_teams"] = TEAMS
	import butler_whatsapp.teams as teams

	assert teams.route("السلام عليكم ابغى عرض سعر للستائر") == ("Sales", "عرض سعر")
	assert teams.route("عندي عطل في الإضاءة") == ("Maintenance", "عطل")
	# both match -> the lower priority number wins
	assert teams.route("سعر الصيانة كم؟")[0] == "Sales"
	assert teams.route("Can you repair my curtains?") == ("Maintenance", "repair")
	assert teams.route("السلام عليكم") is None
	assert teams.user_teams("m2@x") == ["Maintenance"]
	assert teams.members("Maintenance") == ["m1@x", "m2@x"]
	assert teams.is_lead("s1@x", "Sales") and not teams.is_lead("m1@x", "Maintenance")


def test_round_robin(fr):
	fr.store["butler_wa_teams"] = TEAMS
	import butler_whatsapp.teams as teams

	last = {"v": None}
	fr.db.get_value = lambda dt, name, field: last["v"]

	def set_value(dt, name, field, value, **k):
		last["v"] = value

	fr.db.set_value = set_value
	picks = []
	for _ in range(3):
		fr.store["butler_wa_teams"] = TEAMS  # next_member clears the cache
		picks.append(teams.next_member("Maintenance"))
	assert picks == ["m1@x", "m2@x", "m1@x"]


def test_staff_channels(fr):
	fr.store["butler_wa_teams"] = TEAMS
	import butler_whatsapp.staff_chat as chat

	assert chat.dm_channel("z@x", "a@x") == "dm:a@x|z@x"
	assert chat.parse("dm:a@x|z@x") == ("dm", ["a@x", "z@x"])
	assert chat.parse("team:Sales") == ("team", "Sales")
	with pytest.raises(Exception):
		chat.parse("foo")
	assert chat.can_use("dm:a@x|z@x", "z@x") and not chat.can_use("dm:a@x|z@x", "q@x")
	assert chat.can_use("team:Sales", "s1@x") and chat.can_use("team:Sales", "boss@x")
	assert not chat.can_use("team:Sales", "m1@x")
	assert chat.channel_members("team:Maintenance") == {"m1@x", "m2@x", "boss@x"}


def test_appointment_formatting(fr):
	import butler_whatsapp.appointments as ap

	dt = datetime(2026, 10, 18, 16, 30)  # Sunday
	assert ap.format_day(dt, "ar") == "الأحد 18-10-2026"
	assert ap.format_day(dt, "en") == "Sunday 18-10-2026"
	assert ap.format_time(dt, "ar") == "4:30 مساءً"
	assert ap.format_time(datetime(2026, 10, 18, 0, 5), "en") == "12:05 AM"
	doc = types.SimpleNamespace(customer_name="Ahmed", scheduled_time=dt)
	assert ap.body_values(doc, "en") == ["Ahmed", "Sunday 18-10-2026", "4:30 PM", "https://maps.app.goo.gl/x"]
