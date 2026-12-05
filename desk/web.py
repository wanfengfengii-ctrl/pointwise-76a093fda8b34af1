import argparse
import json
import re
import tempfile
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from bench.cuts import CutScopeChanged, OrderSelectionConflict, cut_at_bench
from bench.geometry import BladeRun, CutLine
from bench.pickup import init_pickups, read_pickup, take_piece
from bench.pieces import init_pieces, list_on_bench, materialize_root, read_piece
from bench.receipts import init_receipts, read_receipt
from desk.orders import init_orders, issue_order, submit_order
from desk.preview import (bounds_text, field, post_form, render_confirm_page,
                          render_page, render_proof_page, tag_text)
from desk.results import read_order_result, render_cut_result, render_order_result
from desk.selection import CutSelection
from handoff.readback import read_handoff, render_handoff_page
from handoff.register import init_register
from handoff.seal import seal_handoff
from mount.assembly import init_trials, read_trial, save_trial
from mount.orientation import Orientation, as_orientation
from mount.release import fix_mount, init_mounts, read_fixed_mount
from mount.windows import MountWindow
from proof.artwork import RectMM
from proof.intake import (connect, init_intake, read_proof_draft, register_proof,
                          revise_proof_draft, unpack_stock)
from proof.margins import MarginsMM
from proof.paper import GrainAxis, PaperStock
from proof.revisions import freeze_proof, init_revisions, read_frozen_proof


PROJECT = Path(__file__).resolve().parents[1]


def initialize_workroom(db):
    for initialize in (init_intake, init_revisions, init_pieces, init_receipts, init_orders,
                       init_pickups, init_trials, init_mounts, init_register):
        initialize(db)


def load_demo(db):
    sample = json.loads((PROJECT / 'samples' / 'proof.json').read_text(encoding='utf-8'))
    return register_proof(db, sample['paper'], unpack_stock(sample['stock']),
                          RectMM(**sample['artwork']), MarginsMM(**sample['margins']), keep_existing=True)


def _value(fields, name):
    value = fields.get(name, '').strip()
    if not value:
        raise ValueError(f'缺少字段 {name}')
    return value


def _integer(value, name):
    if not re.fullmatch(r'[+-]?[0-9]+', value):
        raise ValueError(f'{name} 须为整数')
    return int(value)


def _number(fields, name):
    return _integer(_value(fields, name), name)


def _id_value(value, name):
    identifier = _integer(value, name)
    if not 0 < identifier <= 2**63 - 1:
        raise ValueError(f'{name} 须为有效正整数编号')
    return identifier


def _identifier(fields, name='id'):
    return _id_value(_value(fields, name), name)


def _bounds(fields):
    return RectMM(*(_number(fields, name) for name in ('left', 'top', 'right', 'bottom')))


def _margins(fields):
    return MarginsMM(*(_number(fields, f'margin_{name}') for name in ('left', 'top', 'right', 'bottom')))


def _cut_fields(fields):
    return _value(fields, 'paper'), _identifier(fields, 'piece_id'), CutLine(_value(fields, 'axis'), _number(fields, 'mm'))


def _rectangle_fields(bounds=None, margins=None):
    names = ['left', 'top', 'right', 'bottom']
    labels = ['左', '上', '右', '下']
    values = bounds.as_list() if bounds is not None else ['', '', '', '']
    edge_fields = ''.join(field(name, label + '边界 mm', value, numeric=True)
                          for name, label, value in zip(names, labels, values))
    margin_fields = ''.join(field('margin_' + name, label + '留量 mm',
                                  getattr(margins, name) if margins is not None else 0,
                                  numeric=True, minimum=0) for name, label in zip(names, labels))
    return '<fieldset><legend>矩形</legend>' + edge_fields + '</fieldset><fieldset><legend>留量</legend>' + margin_fields + '</fieldset>'


def _lookup_form(action, form_id, name, label):
    return (f'<form id="{form_id}" method="get" action="{action}">'
            + field(name, label, numeric=name == 'id', minimum=1 if name == 'id' else None)
            + '<button type="submit">打开</button></form>')


def _home(db, fields):
    stock = (field('paper', '纸号') + field('width', '宽 mm', numeric=True, minimum=1)
             + field('height', '高 mm', numeric=True, minimum=1) + field('grain', '纸纹轴 x 或 y', 'y'))
    register = post_form('/proofs/register', 'register-proof', {}, '登记原幅和草稿', stock + _rectangle_fields())
    lookups = ''.join(_lookup_form(*spec) for spec in (
        ('/draft', 'find-draft', 'paper', '纸号'), ('/proof', 'find-proof', 'id', '固定样张号'),
        ('/orders/result', 'find-order', 'id', '裁单号'), ('/bench/receipt', 'find-receipt', 'id', '实裁首执'),
        ('/pickup', 'find-pickup', 'id', '取片号'), ('/trial', 'find-trial', 'id', '试装号'),
        ('/mount', 'find-mount', 'id', '成件号'), ('/handoff', 'find-handoff', 'id', '交班号')))
    seal = post_form('/handoff/seal', 'seal-handoff', {}, '签存清单', field('mount_ids', '成件号，以逗号分隔'))
    return 200, '工作台', f'<section><h2>登记校样</h2>{register}</section><section><h2>按号查阅</h2>{lookups}</section><section><h2>交班签存</h2>{seal}</section>'


def _draft_page(draft):
    params = {'paper': draft.paper}
    revise = post_form('/proofs/revise', 'revise-proof', params, '保存草稿',
                       _rectangle_fields(draft.artwork, draft.margins))
    freeze = post_form('/proofs/freeze', 'freeze-proof', params, '冻结当前草稿')
    query = urlencode(params)
    return (f'<p>原幅 {tag_text(draft.paper)} · {draft.stock.width} × {draft.stock.height} mm · '
            f'纸纹 {draft.stock.grain}</p>{revise}{freeze}<p><a href="/draft?{tag_text(query)}">重开草稿</a></p>')


def _draft(db, fields):
    return 200, '校样草稿', _draft_page(read_proof_draft(db, _value(fields, 'paper')))


def _register(db, fields):
    stock = PaperStock(_number(fields, 'width'), _number(fields, 'height'), GrainAxis(_value(fields, 'grain')))
    draft = register_proof(db, _value(fields, 'paper'), stock, _bounds(fields), _margins(fields))
    return 201, '已登记原幅', _draft_page(draft)


def _revise(db, fields):
    draft = revise_proof_draft(db, _value(fields, 'paper'), _bounds(fields), _margins(fields))
    return 200, '已保存草稿', _draft_page(draft)


def _freeze(db, fields):
    paper = _value(fields, 'paper')
    try:
        proof = freeze_proof(db, paper)
    except ValueError as error:
        draft = read_proof_draft(db, paper)
        return 400, '无法冻结样张', f'<p role="alert">{tag_text(error)}</p>' + _draft_page(draft)
    return (201, '已冻结样张', f'<p id="proof-record" data-id="{proof.id}">留边外框 {bounds_text(proof.outer)}</p>'
            f'<p><a href="/proof?id={proof.id}">打开样张 {proof.id} 并查看刀台</a></p>')


def _proof(db, fields):
    proof = read_frozen_proof(db, _identifier(fields))
    root = materialize_root(db, proof.id)
    return 200, '固定样张与刀台', render_proof_page(proof, root, list_on_bench(db, proof.paper))


def _issue(db, fields):
    order = issue_order(db, *_cut_fields(fields))
    return 201, '核对裁单', render_confirm_page(order, read_piece(db, order.selection.piece_id))


def _submit(db, fields):
    order_id = _identifier(fields, 'order_id')
    paper, piece_id, line = _cut_fields(fields)
    run = BladeRun((_number(fields, 'x0'), _number(fields, 'y0')),
                   (_number(fields, 'x1'), _number(fields, 'y1')))
    try:
        receipt = submit_order(db, order_id, CutSelection(paper, piece_id, line, run))
    except CutScopeChanged:
        return render_order_result(db, read_order_result(db, order_id))
    return 200, '实裁成功', render_cut_result(receipt)


def _order_result(db, fields):
    return render_order_result(db, read_order_result(db, _identifier(fields)))


def _bench_cut(db, fields):
    receipt = cut_at_bench(db, *_cut_fields(fields))
    return 201, '现场实裁成功', render_cut_result(receipt)


def _receipt(db, fields):
    return 200, '实际裁切首执', render_cut_result(read_receipt(db, _identifier(fields)))


def _pickup_page(db, pickup):
    piece = read_piece(db, pickup.piece_id)
    options = field('orientation', '顺时针朝向 0、90、180 或 270 度', 0, numeric=True)
    options += field('grain', '窗口要求纸纹轴 x 或 y', 'y')
    form = post_form('/mount/trial', 'try-mount', {'pickup_id': pickup.id}, '试装', _rectangle_fields() + options)
    return (f'<p id="pickup-record" data-id="{pickup.id}">取片 {pickup.id} · 纸片 {piece.id} · '
            f'{piece.bounds.width} × {piece.bounds.height} mm · 首执 {pickup.cut_id}</p>'
            f'<p><a href="/pickup?id={pickup.id}">复查取片并试装</a></p>{form}')


def _take(db, fields):
    pickup = take_piece(db, _identifier(fields, 'cut_id'), _identifier(fields, 'piece_id'))
    return 201, '实取子片', _pickup_page(db, pickup)


def _pickup(db, fields):
    return 200, '实取子片', _pickup_page(db, read_pickup(db, _identifier(fields)))


def _trial_page(trial):
    fit = trial.fit
    artwork = '图框完整露出' if fit.artwork_visible else '图框残缺或未完整露出'
    margins = '四边留量有纸覆盖' if not fit.outside_edges else '留边越片边 ' + '、'.join(fit.outside_edges)
    grain = '纸纹相符' if fit.grain_matches else f'纸纹冲突，实物沿 {fit.paper_grain}，窗口要求沿 {trial.window.grain}'
    fix = post_form('/mount/fix', 'fix-mount', {'trial_id': trial.id}, '固定成件') if fit.ok else ''
    return (f'<p id="trial-record" data-id="{trial.id}">试装 {trial.id} · 取片 {trial.pickup_id} · '
            f'顺时针 {int(trial.orientation)}°</p>'
            f'<p>片内图框 {bounds_text(fit.artwork)} · 窗口外框 {bounds_text(fit.outer)}</p>'
            f'<ul><li>{artwork}</li><li>{margins}</li><li>{grain}</li></ul>{fix}'
            f'<p><a href="/pickup?id={trial.pickup_id}">返回取片，另作试装</a> · '
            f'<a href="/trial?id={trial.id}">复查此次试装</a></p>')


def _try_mount(db, fields):
    window = MountWindow(_bounds(fields), _margins(fields), GrainAxis(_value(fields, 'grain')))
    orientation = as_orientation(_number(fields, 'orientation'))
    trial = save_trial(db, _identifier(fields, 'pickup_id'), window, orientation)
    return 201, '试装结果', _trial_page(trial)


def _trial(db, fields):
    return 200, '试装结果', _trial_page(read_trial(db, _identifier(fields)))


def _mount_page(mount):
    trial = mount.trial
    form = post_form('/handoff/seal', 'seal-mount', {'mount_ids': mount.id}, '签存这件成品')
    return (f'<p id="mount-record" data-id="{mount.id}">成件 {mount.id} · 实取纸片 {mount.piece_id} · '
            f'窗口 {bounds_text(trial.window.opening)} · 顺时针 {int(trial.orientation)}°</p>'
            f'<p><a href="/trial?id={trial.id}">试装依据</a> · <a href="/mount?id={mount.id}">查阅成件</a></p>{form}')


def _fix(db, fields):
    mount = fix_mount(db, _identifier(fields, 'trial_id'))
    return 201, '已固定成件', _mount_page(mount)


def _mount(db, fields):
    return 200, '固定成件', _mount_page(read_fixed_mount(db, _identifier(fields)))


def _seal(db, fields):
    mount_ids = [_id_value(part.strip(), '成件号') for part in _value(fields, 'mount_ids').split(',')]
    book = seal_handoff(db, mount_ids)
    return 201, '交班册已签存', (f'<p><a href="/handoff?id={book.id}">复查交班册 {book.id}</a></p>'
                                 + render_handoff_page(read_handoff(db, book.id)))


def _handoff(db, fields):
    result = read_handoff(db, _identifier(fields))
    return 200, '交班册', render_handoff_page(result)


GET_ROUTES = {'/': _home, '/draft': _draft, '/proof': _proof, '/orders/result': _order_result,
              '/bench/receipt': _receipt, '/pickup': _pickup, '/trial': _trial,
              '/mount': _mount, '/handoff': _handoff}
POST_ROUTES = {'/proofs/register': _register, '/proofs/revise': _revise, '/proofs/freeze': _freeze,
               '/orders/issue': _issue, '/orders/submit': _submit, '/bench/cut': _bench_cut,
               '/bench/pickup': _take, '/mount/trial': _try_mount, '/mount/fix': _fix, '/handoff/seal': _seal}


class WorkroomHandler(BaseHTTPRequestHandler):
    def _send(self, status, content, content_type='text/html; charset=utf-8'):
        body = content.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def _post_body(self):
        if self.headers.get_content_type() != 'application/x-www-form-urlencoded':
            raise ValueError('请使用原生表单提交')
        length = int(self.headers.get('Content-Length', '0'))
        if not 0 <= length <= 65_536:
            raise ValueError('表单大小无效')
        return self.rfile.read(length).decode('utf-8')

    def _dispatch(self, routes, *, post=False):
        try:
            address = urlsplit(self.path)
            if not post and address.path == '/style.css':
                self._send(200, (PROJECT / 'desk' / 'style.css').read_text(encoding='utf-8'), 'text/css; charset=utf-8')
                return
            route = routes.get(address.path)
            if route is None:
                raise KeyError('入口不存在')
            raw = self._post_body() if post else address.query
            values = parse_qs(raw, keep_blank_values=True, strict_parsing=True, errors='strict', max_num_fields=40)
            if any(len(value) != 1 for value in values.values()):
                raise ValueError('表单含重复字段')
            with closing(connect(self.server.database)) as db:
                status, title, body = route(db, {key: value[0] for key, value in values.items()})
        except KeyError as error:
            status, title, body = 404, '未找到记录', f'<p role="alert">{tag_text(error.args[0])}</p>'
        except OrderSelectionConflict as error:
            status, title, body = 409, '裁单改选被拒', f'<p role="alert">{tag_text(error)}</p>'
        except ValueError as error:
            status, title, body = 400, '无法办理', f'<p role="alert">{tag_text(error)}</p>'
        self._send(status, render_page(title, body))

    def do_GET(self):
        self._dispatch(GET_ROUTES)

    def do_POST(self):
        self._dispatch(POST_ROUTES, post=True)


def create_server(database, port=0, handler=WorkroomHandler):
    server = ThreadingHTTPServer(('127.0.0.1', port), handler)
    server.database = database
    return server


def run_workroom(database, port=8000):
    with closing(connect(database)) as db:
        initialize_workroom(db)
    with create_server(database, port) as server:
        print(f'http://127.0.0.1:{server.server_port}/', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def _demo():
    with tempfile.TemporaryDirectory(prefix='print-workroom-') as directory:
        with closing(connect(Path(directory) / 'workroom.sqlite3')) as db:
            initialize_workroom(db)
            draft = load_demo(db)
            proof = freeze_proof(db, draft.paper)
            root = materialize_root(db, proof.id)
            old = issue_order(db, draft.paper, root.id, CutLine('x', 4))
            horizontal = cut_at_bench(db, draft.paper, root.id, CutLine('y', 5))
            upper, lower = horizontal.children
            take_piece(db, horizontal.id, upper)
            try:
                submit_order(db, old.id, old.selection)
            except CutScopeChanged:
                changed = read_order_result(db, old.id)
            else:
                raise RuntimeError('整张旧单意外落刀')
            if (changed.receipt is not None or not changed.scope_changed
                    or [item.piece_id for item in changed.candidates] != [lower]):
                raise RuntimeError('旧单差异没有给出实际可裁下片')
            order = issue_order(db, draft.paper, lower, CutLine('x', 4))
            vertical = submit_order(db, order.id, order.selection)
            pickup = take_piece(db, vertical.id, vertical.children[0])
            window = MountWindow(RectMM(1, 1, 3, 3), MarginsMM(1, 1, 1, 1), GrainAxis.Y)
            trial = save_trial(db, pickup.id, window, Orientation.ORIGINAL)
            mount = fix_mount(db, trial.id)
            book = seal_handoff(db, [mount.id])
            result = read_handoff(db, book.id)
            entry = result.book.entries[0]['lineage']
            actual = [[ck['run']['start'], ck['run']['end']] for ck in entry['cuts']]
            expected = [[[0, 5], [10, 5]], [[4, 5], [4, 10]]]
            downstream = {'same_source': entry['paper'] == draft.paper,
                          'mounted_piece': entry['piece_id'], 'old_receipt': changed.receipt,
                          'cut_count': db.execute('SELECT COUNT(*) FROM cut_receipts').fetchone()[0]}
            downstream_expected = {'same_source': True, 'mounted_piece': pickup.piece_id,
                                   'old_receipt': None, 'cut_count': 2}
            if proof.outer.as_list() != [0, 5, 4, 9] or actual != expected or downstream != downstream_expected:
                raise RuntimeError('样例的留边、实裁出处或成件不符')
            print(f'校样 {proof.id} · 纸片 {pickup.piece_id} · 成件 {mount.id} · 交班 {result.book.id}')
            print('POINTWISE_SCENARIO ' + json.dumps({
                'case_id': 'V8.two_cuts', 'input': {'sheet_mm': [10, 10], 'cuts': ['y=5', 'x=4'],
                    'window_mm': [1, 1, 3, 3], 'margins_mm': [1, 1, 1, 1]},
                'expected': expected, 'actual': actual, 'downstream_expected': downstream_expected,
                'downstream_actual': downstream,
                'code_paths': ['bench/cuts.py', 'mount/fit.py', 'handoff/lineage.py', 'handoff/readback.py'],
                'oracle': '横刀贯穿原幅宽 10 mm，后续竖刀只贯穿 y=5 至 10 的下片。原单无首执。'
            }, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description='社区版画装裱室')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('init', 'load-demo', 'serve'):
        command = commands.add_parser(name)
        command.add_argument('--db', type=Path, default=Path('workroom.sqlite3'))
        if name == 'serve':
            command.add_argument('--port', type=int, default=8000)
    commands.add_parser('demo')
    args = parser.parse_args()
    if args.command == 'serve':
        run_workroom(args.db, args.port)
    elif args.command == 'demo':
        _demo()
    else:
        with closing(connect(args.db)) as db:
            initialize_workroom(db)
            if args.command == 'load-demo':
                draft = load_demo(db)
                print(f'样例草稿 {draft.paper} 可从工作台按纸号打开。')


if __name__ == '__main__':
    main()
