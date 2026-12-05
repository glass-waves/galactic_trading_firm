"""second-book gate (scripts/pipeline gates.second_book, Šidák n = this desk's ledger count) on the nearest cells."""
import os, pickle, sys
import common as c
N = sum(1 for l in open(c.LEDGER) if '"desk": "idx-intraday"' in l)
rows = {}
d = os.environ.get("ROWS_DIR", "/tmp")
for f in os.listdir(d):
    if f.startswith("rows_") and f.endswith(".pkl"):
        rows.update(pickle.load(open(os.path.join(d, f), "rb")))
for name in sys.argv[1:]:
    g, txt = c.gate(rows[name], N)
    print(f"### {name}  (cells scanned {N})\n{txt}\n")
