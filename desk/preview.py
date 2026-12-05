from html import escape

from bench.geometry import BladeRun, split_bounds
from bench.pieces import BenchPiece
from desk.orders import CutOrder
from desk.selection import CutSelection
from proof.artwork import RectMM
from proof.revisions import FrozenProof


def tag_text(value) -> str:
    return escape(str(value), quote=True)


def bounds_text(bounds: RectMM) -> str:
    return f'[{bounds.left},{bounds.right}) × [{bounds.top},{bounds.bottom}) mm'


def run_text(run: BladeRun) -> str:
    x0, y0 = run.start
    x1, y1 = run.end
    return f'({x0},{y0}) → ({x1},{y1})'


def render_page(title: str, body: str) -> str:
    safe_title = tag_text(title)
    return ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{safe_title} · 社区版画装裱室</title><link rel="stylesheet" href="/style.css">'
            '</head><body><header><a href="/">社区版画装裱室</a></header>'
            f'<main><h1>{safe_title}</h1>{body}</main></body></html>')


def post_form(action: str, form_id: str, fields: dict, button: str, extra: str = '') -> str:
    hidden = ''.join(f'<input type="hidden" name="{tag_text(key)}" value="{tag_text(value)}">'
                     for key, value in fields.items())
    return (f'<form id="{tag_text(form_id)}" method="post" action="{tag_text(action)}">'
            f'{hidden}{extra}<button type="submit">{tag_text(button)}</button></form>')


def field(name: str, label: str, value='', *, numeric=False, minimum=None) -> str:
    kind = 'number' if numeric else 'text'
    limit = f' min="{minimum}"' if minimum is not None else ''
    return (f'<label>{tag_text(label)} <input required type="{kind}" name="{tag_text(name)}"'
            f' value="{tag_text(value)}"{limit}></label>')


def render_proof_page(proof: FrozenProof, root: BenchPiece, pieces: list[BenchPiece]) -> str:
    cards = []
    for piece in pieces:
        hidden = {'paper': piece.paper, 'piece_id': piece.id}
        line = field('axis', '刀线轴 x 或 y', 'x') + field('mm', '位置 mm', numeric=True)
        cards.append(f'<section class="card" id="piece-{piece.id}"><h3>纸片 {piece.id}</h3>'
                     f'<p>{bounds_text(piece.bounds)} · {piece.bounds.width} × {piece.bounds.height} mm</p>'
                     + post_form('/orders/issue', f'issue-{piece.id}', hidden, '查看整刀并领单', line)
                     + post_form('/bench/cut', f'onsite-{piece.id}', hidden, '现场落刀', line)
                     + '</section>')
    items = ''.join(cards) or '<p>此原幅没有在台纸片。</p>'
    return (f'<p id="proof-record" data-id="{proof.id}">原幅 {tag_text(proof.paper)} · 固定样张 {proof.id} · '
            f'{proof.stock.width} × {proof.stock.height} mm · 纸纹 {proof.stock.grain}</p>'
            f'<p id="artwork">图框 {bounds_text(proof.artwork)}</p>'
            f'<p id="outer">留边外框 {bounds_text(proof.outer)}</p>'
            f'<p id="bench-root" data-id="{root.id}">原片 {root.id} 入台使用样张 {root.proof_id}</p>'
            f'<h2>在台纸片</h2><div class="cards">{items}</div>')


def render_cut_preview(selection: CutSelection, piece: BenchPiece) -> str:
    first, second = split_bounds(piece.bounds, selection.line)
    line = selection.line
    return (f'<p>原幅 {tag_text(selection.paper)} · 纸片 {selection.piece_id} · {line.axis}={line.mm} mm</p>'
            f'<p id="confirmed-run">整刀 {run_text(selection.run)}</p>'
            f'<p>分片 {first.width} × {first.height} mm 与 {second.width} × {second.height} mm</p>')


def render_confirm_page(order: CutOrder, piece: BenchPiece) -> str:
    selection = order.selection
    (x0, y0), (x1, y1) = selection.run.start, selection.run.end
    hidden = {'order_id': order.id, 'paper': selection.paper, 'piece_id': selection.piece_id,
              'axis': selection.line.axis, 'mm': selection.line.mm,
              'x0': x0, 'y0': y0, 'x1': x1, 'y1': y1}
    return (f'<p id="order-record" data-id="{order.id}">裁单 {order.id} 待确认</p>'
            + render_cut_preview(selection, piece)
            + post_form('/orders/submit', 'confirm-cut', hidden, '确认并落刀')
            + f'<p><a href="/orders/result?id={order.id}">按号查看原单</a></p>')
