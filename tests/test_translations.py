"""Every English source string of the app has an Arabic translation, with the same
placeholders, and translations/ar.csv is up to date."""

import csv
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))

from ar import AR  # noqa: E402
from extract_strings import all_strings  # noqa: E402


def test_every_string_is_translated():
	missing = [s for s in all_strings() if s not in AR]
	assert not missing, missing


def test_placeholders_match():
	pat = re.compile(r"\{\d+\}|\{\{\d+\}\}|\{name\}")
	bad = [s for s, t in AR.items() if sorted(pat.findall(s)) != sorted(pat.findall(t))]
	assert not bad, bad


def test_csv_is_current():
	# non-destructive: render the canonical CSV in memory, never write the file
	import build_translations

	path = os.path.join(ROOT, "butler_whatsapp", "translations", "ar.csv")
	before = open(path, encoding="utf-8").read()
	assert build_translations.render_csv() == before, "run tools/build_translations.py"
	assert open(path, encoding="utf-8").read() == before  # the check itself wrote nothing
	rows = list(csv.reader(open(path, encoding="utf-8")))
	assert all(len(r) in (2, 3) for r in rows)
	keys = {(r[0], r[2] if len(r) == 3 else "") for r in rows}
	assert ("Back", "WhatsApp") in keys and ("Back", "") not in keys  # generic word: context row only
