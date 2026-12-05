import json
from contextlib import closing
from pathlib import Path

from bench.cuts import cut_at_bench
from bench.geometry import CutLine
from bench.pickup import take_piece
from bench.pieces import list_on_bench, materialize_root, read_piece
from desk.orders import issue_order, submit_order
from desk.web import initialize_workroom, load_demo
from handoff.readback import read_handoff
from handoff.seal import seal_handoff
from mount.assembly import save_trial
from mount.orientation import Orientation
from mount.release import fix_mount
from mount.windows import MountWindow
from proof.artwork import RectMM
from proof.intake import connect
from proof.margins import MarginsMM
from proof.paper import GrainAxis
from proof.revisions import freeze_proof


def replay(fixture, axes, sides):
    # Reenact a known history using only the existing whole-cut workflow.
    notice = fixture["notice"]
    lines = {"x": CutLine("x", notice["vertical_mm"]), "y": CutLine("y", notice["horizontal_mm"])}
    with closing(connect(":memory:")) as db:
        initialize_workroom(db)
        paper = load_demo(db).paper
        if fixture["paper"] != paper:
            raise AssertionError("现场夹具与普通样张的纸号不同")
        proof = freeze_proof(db, paper)
        piece = materialize_root(db, proof.id)
        for axis, side in zip(axes, sides):
            receipt = cut_at_bench(db, paper, piece.id, lines[axis])
            piece = read_piece(db, receipt.children[side])
        bounds = [item.bounds.as_list() for item in list_on_bench(db, paper)]
        order = issue_order(db, paper, piece.id, CutLine(**fixture["trim"]))
        trim = submit_order(db, order.id, order.selection)
        if submit_order(db, order.id, order.selection) != trim:
            raise AssertionError("普通裁单重投未复领首执")
        pickup = take_piece(db, trim.id, trim.children[0])
        spec = fixture["window"]
        window = MountWindow(RectMM(*spec["opening"]), MarginsMM(*spec["margins"]), GrainAxis(spec["grain"]))
        trial = save_trial(db, pickup.id, window, Orientation(spec["orientation"]))
        mount = fix_mount(db, trial.id)
        book = seal_handoff(db, [mount.id])
        lineage = read_handoff(db, book.id).book.entries[0]["lineage"]
        if (lineage["pickup_id"], lineage["piece_id"], lineage["proof_id"]) != (pickup.id, pickup.piece_id, proof.id):
            raise AssertionError("普通交班未保留实取和固定样张出处")
        runs = [[cut["run"]["start"], cut["run"]["end"]] for cut in lineage["cuts"]]
        return bounds, runs


def main():
    fixture_path = Path(__file__).with_name("samples") / "crosscut.json"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    histories = (
        ("full_x", ("x", "y"), (0, 1), [[0, 0, 4, 5], [4, 0, 10, 10], [0, 5, 4, 10]],
         [[[4, 0], [4, 10]], [[0, 5], [4, 5]], [[0, 9], [4, 9]]]),
        ("lower_x", ("y", "x"), (1, 0), [[0, 0, 10, 5], [0, 5, 4, 10], [4, 5, 10, 10]],
         [[[0, 5], [10, 5]], [[4, 5], [4, 10]], [[0, 9], [4, 9]]]),
    )
    for key, axes, sides, expected_bounds, expected_runs in histories:
        report = fixture["reports"][key]
        reported_run = [[report["x0"], report["y0"]], [report["x1"], report["y1"]]]
        if report["cut_mark"] != fixture["notice"]["vertical_mark"] or reported_run != expected_runs[axes.index("x")]:
            raise AssertionError(f"{key} 的现场补报与该已知历史不符")
        bounds, runs = replay(fixture, axes, sides)
        if bounds != expected_bounds or runs != expected_runs:
            raise AssertionError(f"{key} 普通流程实测与夹具不符 {(bounds, runs)!r}")
        print(json.dumps({"known_history": key, "bench_before_trim": bounds, "sealed_runs": runs}, ensure_ascii=False))


if __name__ == "__main__":
    main()
