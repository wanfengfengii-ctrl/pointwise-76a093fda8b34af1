from dataclasses import dataclass
from html import escape

from handoff.leftovers import LeftoverEntry, list_leftovers
from handoff.register import SealedBook, read_book
from proof.intake import transaction


@dataclass(frozen=True)
class HandoffReadback:
    book: SealedBook
    leftovers: tuple[LeftoverEntry, ...]


def read_handoff(db, book_id: int) -> HandoffReadback:
    with transaction(db, write=False):
        return HandoffReadback(read_book(db, book_id), list_leftovers(db))


def render_handoff_page(result: HandoffReadback) -> str:
    entries = []
    for entry in result.book.entries:
        lineage = entry['lineage']
        cuts = []
        for cut in lineage['cuts']:
            (x0, y0), (x1, y1) = cut['run']['start'], cut['run']['end']
            cuts.append(f'<li>首执 {cut["id"]} · 纸片 {cut["parent_id"]} · ({x0},{y0}) → ({x1},{y1})</li>')
        opening = entry['window']['opening']
        window = f'[{opening["left"]},{opening["right"]}) × [{opening["top"]},{opening["bottom"]}) mm'
        entries.append(f'<article class="card"><h3>成件 {entry["mount_id"]}</h3>'
                       f'<p>原幅 {escape(lineage["paper"])} · 样张 {lineage["proof_id"]} · '
                       f'原片 {lineage["root_id"]} · 实取纸片 {lineage["piece_id"]} · '
                       f'取片号 {lineage["pickup_id"]}</p>'
                       f'<p>窗口 {window} · 顺时针 {entry["orientation"]}°</p>'
                       f'<ol class="cut-history">{"".join(cuts)}</ol></article>')
    labels = {'on_bench': '在台', 'picked': '已取未固定', 'mounted': '固定待交'}
    leftovers = ''.join(f'<li id="leftover-{item.piece.id}">原幅 {escape(item.piece.paper)} · '
                        f'纸片 {item.piece.id} · {labels[item.status]}</li>' for item in result.leftovers)
    return (f'<p id="handoff-record" data-id="{result.book.id}">交班号 {result.book.id}</p>'
            f'<h2>已签存成件及实际裁切</h2>{"".join(entries)}'
            f'<h2>当前余片</h2><ul>{leftovers or "<li>无余片</li>"}</ul>')
