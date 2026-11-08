"""access.py rules (assignment, teams, participants) with a stubbed frappe."""

import sys
import types

import pytest


@pytest.fixture()
def acc(monkeypatch):
	fr = types.ModuleType("frappe")
	fr._ = lambda s: s
	fr._dict = dict
	fr.session = types.SimpleNamespace(user="agent@x")
	fr.state = {"supervisors": ["boss@x"], "assignee": None, "team": None, "notify": 0, "participants": [],
		"teams": {"Sales": ["sales1@x", "sales2@x"]}}

	class S(dict):
		def get(self, k, d=None):
			return {"supervisors": [types.SimpleNamespace(user=u) for u in fr.state["supervisors"]],
				"notify_supervisors": fr.state["notify"]}.get(k, d)

	def sql(q, *a, **k):
		if not (fr.state["assignee"] or fr.state["team"]):
			return []
		return [{"name": "C1", "butler_assigned_to": fr.state["assignee"], "butler_team": fr.state["team"]}]

	fr.get_cached_doc = lambda dt: S()
	fr.get_all = lambda dt, filters=None, pluck=None, **k: list(fr.state["participants"])
	fr.db = types.SimpleNamespace(
		sql=sql,
		escape=lambda v: "'" + v + "'",
		has_column=lambda *a: True,
		table_exists=lambda *a: True,
	)
	fr.utils = types.SimpleNamespace(cint=lambda v: int(v or 0))
	fr.PermissionError = PermissionError

	def throw(msg, exc=Exception):
		raise exc(msg)

	fr.throw = throw
	monkeypatch.setitem(sys.modules, "frappe", fr)

	teams = types.ModuleType("butler_whatsapp.teams")
	teams.user_teams = lambda user=None: [t for t, m in fr.state["teams"].items() if user in m]
	teams.members = lambda team: list(fr.state["teams"].get(team or "", []))
	monkeypatch.setitem(sys.modules, "butler_whatsapp.teams", teams)
	import butler_whatsapp

	monkeypatch.setattr(butler_whatsapp, "teams", teams, raising=False)
	sys.modules.pop("butler_whatsapp.access", None)
	import butler_whatsapp.access as mod

	return mod, fr


def test_supervisor_sees_all(acc):
	mod, fr = acc
	assert mod.is_supervisor("boss@x") and mod.is_supervisor("Administrator")
	assert not mod.is_supervisor("agent@x")
	assert mod.message_query("boss@x") == ""
	# Frappe >= 16.51: None from a has_permission hook means "deny", so allowed must be True
	assert mod.message_has_permission({"type": "Incoming", "from": "966500"}, "read", "boss@x") is True
	assert mod.contact_has_permission({"mobile_no": "966500"}, "read", "boss@x") is True
	q = mod.message_query("agent@x")
	assert "butler_assigned_to = 'agent@x'" in q
	assert "`tabWhatsApp Team Member`" in q and "user = 'agent@x'" in q
	assert "`tabWhatsApp Conversation Participant`" in q
	assert mod.contact_query("agent@x").startswith("(`tabWhatsApp Contact`.butler_assigned_to = 'agent@x'")


def test_no_supervisors_means_no_restriction(acc):
	mod, fr = acc
	fr.state["supervisors"] = []
	assert mod.is_supervisor("anyone@x")
	assert mod.message_query("anyone@x") == ""
	assert mod.notify_targets("966") is None


def test_agent_access_by_assignment(acc):
	mod, fr = acc
	assert not mod.can_access("966500", "agent@x")
	with pytest.raises(PermissionError):
		mod.check_access("966500")
	fr.state["assignee"] = "agent@x"
	assert mod.can_access("+966500", "agent@x")
	assert mod.message_has_permission({"type": "Incoming", "from": "966500"}, "read", "agent@x") is True
	fr.state["assignee"] = "other@x"
	assert mod.message_has_permission({"type": "Incoming", "from": "966500"}, "read", "agent@x") is False
	assert mod.contact_has_permission({"mobile_no": "966500"}, "read", "other@x") is True
	assert mod.contact_has_permission({"mobile_no": "966500"}, "read", "agent@x") is False


def test_team_and_participant_access(acc):
	mod, fr = acc
	fr.state["team"] = "Sales"
	assert mod.can_access("966500", "sales2@x")  # team conversation, nobody assigned
	assert not mod.can_access("966500", "agent@x")
	fr.state["assignee"] = "sales1@x"
	assert mod.can_access("966500", "sales2@x")  # still the team's conversation
	fr.state["participants"] = ["agent@x"]
	assert mod.can_access("966500", "agent@x")  # added by an @mention
	assert mod.team_of("966500") == "Sales"


def test_notify_targets(acc):
	mod, fr = acc
	assert mod.notify_targets("966") == ["boss@x"]  # unassigned -> supervisors
	fr.state["assignee"] = "agent@x"
	assert mod.notify_targets("966") == ["agent@x"]
	fr.state["notify"] = 1
	assert mod.notify_targets("966") == ["agent@x", "boss@x"]
	fr.state["notify"] = 0
	fr.state["assignee"] = None
	fr.state["team"] = "Sales"
	assert mod.notify_targets("966") == ["sales1@x", "sales2@x"]  # team conversation -> its members
	# from the test-suite fixes patch (abb43ea): supervisors added on request, empty team falls back
	fr.state["notify"] = 1
	assert mod.notify_targets("966") == ["boss@x", "sales1@x", "sales2@x"]
	fr.state["notify"] = 0
	fr.state["teams"]["Sales"] = []
	assert mod.notify_targets("966") == ["boss@x"]  # empty team -> supervisors


def test_team_member_of_another_team_is_denied(acc):
	# from the test-suite fixes patch (abb43ea)
	mod, fr = acc
	fr.state["team"] = "Sales"
	fr.state["teams"]["Installations"] = ["agent@x"]
	assert not mod.can_access("966500", "agent@x")
	assert mod.message_has_permission({"type": "Incoming", "from": "966500"}, "read", "agent@x") is False
	assert mod.message_has_permission({"type": "Incoming", "from": "966500"}, "read", "sales1@x") is True
