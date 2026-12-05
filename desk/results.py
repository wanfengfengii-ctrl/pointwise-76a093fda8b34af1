from dataclasses import dataclass

from bench.pieces import read_piece
from bench.receipts import CutReceipt, find_order_receipt
from desk.orders import CutOrder, read_order
from desk.preview import post_form, render_confirm_page, run_text, tag_text
from desk.selection import CutSelection, SelectionError, list_cut_candidates, resolve_selection
from proof.intake import transaction


@dataclass(frozen=True)
class OrderResult:
    order: CutOrder
    receipt: CutReceipt | None
    scope_changed: bool = False
    candidates: tuple[CutSelection, ...] = ()


def read_order_result(db, order_id: int) -> OrderResult:
    with transaction(db, write=False):
        order = read_order(db, order_id)
        receipt = find_order_receipt(db, order_id)
        if receipt is not None:
            return OrderResult(order, receipt)
        old = order.selection
        try:
            current = resolve_selection(db, old.paper, old.piece_id, old.line)
        except SelectionError:
            current = None
        if current == old:
            return OrderResult(order, None)
        return OrderResult(order, None, True, list_cut_candidates(db, old))


def render_scope_change_page(order: CutOrder, candidates: tuple[CutSelection, ...]) -> str:
    old = order.selection
    choices = []
    for candidate in candidates:
        fields = {'paper': candidate.paper, 'piece_id': candidate.piece_id,
                  'axis': candidate.line.axis, 'mm': candidate.line.mm}
        choices.append(f'<li id="candidate-{candidate.piece_id}">纸片 {candidate.piece_id} · '
                       f'{run_text(candidate.run)}'
                       + post_form('/orders/issue', f'reselect-{candidate.piece_id}', fields,
                                   '另行查看并确认此刀') + '</li>')
    current = '<ul>' + ''.join(choices) + '</ul>' if choices else '<p>没有仍在台的可裁后代片。</p>'
    return (f'<p id="old-scope">裁单 {order.id} 原选纸片 {old.piece_id} · '
            f'{old.line.axis}={old.line.mm} mm · {run_text(old.run)}</p>'
            f'<p>本裁单未落刀。</p><h2>当前可裁候选</h2>{current}'
            f'<p><a href="/orders/result?id={order.id}">重新查看原单</a></p>')


def render_cut_result(receipt: CutReceipt) -> str:
    order_link = ''
    if receipt.order_id is not None:
        order_link = f'<p><a href="/orders/result?id={receipt.order_id}">裁单 {receipt.order_id}</a></p>'
    children = []
    for piece_id in receipt.children:
        children.append(f'<li>纸片 {piece_id}'
                        + post_form('/bench/pickup', f'pickup-{piece_id}',
                                    {'cut_id': receipt.id, 'piece_id': piece_id}, '凭此首执取片')
                        + '</li>')
    return (f'<p id="cut-receipt" data-id="{receipt.id}">实裁首执 {receipt.id} · '
            f'原幅 {tag_text(receipt.paper)}</p>'
            f'<p id="actual-scope">实际纸片 {receipt.parent_id} · {run_text(receipt.run)}</p>'
            + order_link + '<h2>实裁子片</h2><ul>' + ''.join(children) + '</ul>')


def render_order_result(db, result: OrderResult) -> tuple[int, str, str]:
    if result.receipt is not None:
        return 200, '实裁成功', render_cut_result(result.receipt)
    if result.scope_changed:
        return 409, '原确认范围已变', render_scope_change_page(result.order, result.candidates)
    piece = read_piece(db, result.order.selection.piece_id)
    return 200, '核对裁单', render_confirm_page(result.order, piece)
