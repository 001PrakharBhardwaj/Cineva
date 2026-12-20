"""Run every video in a folder through the editor and record the numbers.

Run evaluate.bat, or pass this script a folder or one or more files.

Writes the edits and scores.csv to evaluation/<time> in the storage folder. Add your 1-5 scores to the empty columns.
"""
import csv
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import config
from app.ai import choose_provider
from app.main import VIDEO_TYPES
from app.media import probe
from app.pipeline import analyse
from app.render import render
from app.schema import Options
from app.validate import validate_plan

given = [Path(a) for a in sys.argv[1:]]
sources = [f for g in given for f in (g.iterdir() if g.is_dir() else [g])]
out = config.STORE / "evaluation" / datetime.now().strftime("%Y-%m-%d_%H%M%S_%f")
out.mkdir(parents=True)
rows = []
for src in sorted(p for p in sources if p.suffix.lower() in VIDEO_TYPES):
    row = {"video": src.name, "failed": ""}
    folder = out / src.stem
    folder.mkdir()
    try:
        shutil.copyfile(src, folder / src.name)
        t = time.perf_counter()
        a = analyse(folder / src.name, Options())
        t1 = time.perf_counter()
        plan = choose_provider().create_edit_plan(a, Options())
        validate_plan(plan, {src.name: a.media})
        t2 = time.perf_counter()
        render(plan, folder, {src.name: a.media}, folder / "result.mp4")
        t3 = time.perf_counter()
        (folder / "plan.json").write_text(plan.model_dump_json(indent=1), encoding="utf-8")
        row |= {"seconds_in": a.media.duration, "seconds_out": probe(folder / "result.mp4").duration,
                "words": len(a.words), "cuts": sum(not c.enabled for c in plan.clips), "planned_by": plan.planned_by,
                "analyse_s": round(t1 - t, 1), "plan_s": round(t2 - t1, 1), "render_s": round(t3 - t2, 1)}
    except Exception as e:
        row["failed"] = f"{type(e).__name__}: {e}"
    (folder / src.name).unlink(missing_ok=True)
    rows.append(row)
    print(row, flush=True)
fields = ["video", "failed", "seconds_in", "seconds_out", "words", "cuts", "planned_by", "analyse_s", "plan_s",
          "render_s", "relevance", "pacing", "captions", "audio", "overall"]
with open(out / "scores.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fields)
    w.writeheader()
    w.writerows(rows)
print("Saved", out / "scores.csv")
sys.exit(any(r["failed"] for r in rows))
