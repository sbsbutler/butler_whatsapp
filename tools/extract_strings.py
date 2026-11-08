"""Collect every translatable English source string of the app.

Sources: _("...") in Python, __("...") in JS, DocType / Report / Sidebar JSON
labels, descriptions and Select options, plus strings translated at runtime
from variables (notification subjects, error hints, stored values)."""
import ast
import glob
import json
import os
import re

ROOT = os.path.join(os.path.dirname(__file__), "..", "butler_whatsapp")


def py_strings():
	out = set()
	for path in glob.glob(os.path.join(ROOT, "**", "*.py"), recursive=True):
		tree = ast.parse(open(path, encoding="utf-8").read())
		for node in ast.walk(tree):
			if isinstance(node, ast.Call):
				name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
				args = node.args
				if name in ("_", "tr") and args and isinstance(args[0], ast.Constant) and isinstance(args[0].value, str):
					out.add(args[0].value)
				# notify(users, "subject", ...) / notify_users(users, "subject", ...) / _alert_assignee(num, "subject")
				if name in ("notify", "notify_users", "_alert_assignee") and len(args) > 1 \
					and isinstance(args[1], ast.Constant) and isinstance(args[1].value, str):
					out.add(args[1].value)
			# custom field labels / descriptions (install.py)
			if path.endswith("install.py") and isinstance(node, ast.Dict):
				for k, v in zip(node.keys, node.values):
					if isinstance(k, ast.Constant) and k.value in ("label", "description") \
						and isinstance(v, ast.Constant) and isinstance(v.value, str):
						out.add(v.value)
			# alerts.append(("subject", (...)))
			if isinstance(node, ast.Tuple) and len(node.elts) == 2 and isinstance(node.elts[0], ast.Constant) \
				and isinstance(node.elts[0].value, str) and isinstance(node.elts[1], ast.Tuple) \
				and ("{0}" in node.elts[0].value):
				out.add(node.elts[0].value)
	return out


JS_CALL = re.compile(r'__w?\(\s*"((?:[^"\\]|\\.)*)"')


def js_strings():
	out = set()
	for path in glob.glob(os.path.join(ROOT, "**", "*.js"), recursive=True):
		if "/node_modules/" in path or path.endswith("sw.js"):
			continue
		for m in JS_CALL.finditer(open(path, encoding="utf-8").read()):
			out.add(json.loads('"' + m.group(1) + '"'))
	return out


def json_strings():
	out = set()
	for path in glob.glob(os.path.join(ROOT, "**", "*.json"), recursive=True):
		d = json.load(open(path, encoding="utf-8"))
		if not isinstance(d, dict):
			continue
		if d.get("doctype") == "DocType":
			out.add(d["name"])
			if d.get("description"):
				out.add(d["description"])
			for f in d.get("fields", []):
				for k in ("label", "description"):
					if f.get(k):
						out.add(f[k])
				if f.get("fieldtype") == "Select" and f.get("options"):
					out |= {o for o in f["options"].split("\n") if o and not o.isupper()}
		elif d.get("doctype") == "Sidebar":
			out.add(d.get("title"))
			out |= {i["label"] for i in d.get("items", []) if i.get("label")}
		elif d.get("doctype") == "Report":
			out.add(d["name"])
		elif d.get("doctype") == "Page":
			out.add(d.get("title"))
	return {s for s in out if s}


def runtime_strings():
	"""Strings translated from variables: error hints, stored values, team names."""
	import sys

	sys.path.insert(0, os.path.join(ROOT, ".."))
	from butler_whatsapp.meta import ERROR_HINTS

	out = set(ERROR_HINTS.values())
	out |= {"WhatsApp error", "Opted In", "Opted Out", "Valid", "Invalid", "App Secret is not set"}
	out |= {"Signed contract or quotation", "Website form", "Customer request via WhatsApp",
		"Verbal or phone request", "Appointment booking", "Other"}
	out |= {"Sales", "Maintenance", "Installations", "Accounts"}
	# phase 5: consent sources, campaign exclusion reasons, Meta pricing values (costs report)
	out |= {"Paper form", "Email confirmation", "Consent buttons in WhatsApp", "Showroom visit", "Customer or lead form"}
	out |= {"No consent recorded", "Asked to stop messages", "On the never-send list", "Got a campaign recently",
		"Same number twice", "Invalid number"}
	out |= {"MARKETING", "MARKETING_LITE", "UTILITY", "AUTHENTICATION", "AUTHENTICATION_INTERNATIONAL", "SERVICE",
		"REFERRAL_CONVERSION", "REGULAR", "FREE_CUSTOMER_SERVICE", "FREE_ENTRY_POINT"}
	out |= {"image", "video", "audio", "document"}
	return out


def all_strings():
	return sorted(py_strings() | js_strings() | json_strings() | runtime_strings())


if __name__ == "__main__":
	for s in all_strings():
		print(repr(s))
