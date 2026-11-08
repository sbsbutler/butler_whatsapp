"""Writes butler_whatsapp/translations/ar.csv from tools/ar.py.

Every string gets a row in the "WhatsApp" context (the inbox UI calls
__w(...) = __(..., "WhatsApp")), so our wording never changes other screens.
Strings that are not generic core words also get a plain row, used by
DocType labels and server messages."""
import csv
import io
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from ar import AR, GENERIC  # noqa: E402

CONTEXT = "WhatsApp"
OUT = os.path.join(os.path.dirname(__file__), "..", "butler_whatsapp", "translations", "ar.csv")


def render_csv() -> str:
	"""The canonical ar.csv content (sorted, GENERIC words context-only). Pure: writes nothing."""
	buf = io.StringIO()
	w = csv.writer(buf, lineterminator="\n")
	rows = 0
	for source in sorted(AR):
		if AR[source] == source:
			continue
		if source not in GENERIC:
			w.writerow([source, AR[source]])
			rows += 1
		w.writerow([source, AR[source], CONTEXT])
		rows += 1
	return buf.getvalue()


def main():
	os.makedirs(os.path.dirname(OUT), exist_ok=True)
	body = render_csv()
	with open(OUT, "w", encoding="utf-8", newline="") as f:
		f.write(body)
	print(body.count("\n"), "rows")


if __name__ == "__main__":
	main()
