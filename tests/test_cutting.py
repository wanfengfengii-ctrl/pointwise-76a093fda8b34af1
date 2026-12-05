from http.client import RemoteDisconnected

from bench.pieces import read_piece
from bench.receipts import find_order_receipt, read_receipt
from tests.support import BrowserCase, NativePage


class CuttingTests(BrowserCase):
    def test_whole_run_and_its_two_pieces(self):
        _, root, page = self.open_proof()
        order_id, confirmation = self.issue(page, root)
        self.assertIn('整刀 (4,0) → (4,10)', confirmation)
        self.assertIn('4 × 10 mm 与 6 × 10 mm', confirmation)
        status, done = self.submit(confirmation, 'confirm-cut')
        self.assertEqual(status, 200, done)
        self.assertIn(f'实际纸片 {root} · (4,0) → (4,10)', done)
        cut_id = NativePage(done).record_id('cut-receipt')
        with self.db() as db:
            cut = read_receipt(db, cut_id)
            self.assertEqual(cut.order_id, order_id)
            self.assertEqual((cut.run.start, cut.run.end), ((4, 0), (4, 10)))
            pieces = [read_piece(db, child) for child in cut.children]
            self.assertEqual([piece.bounds.as_list() for piece in pieces], [[0, 0, 4, 10], [4, 0, 10, 10]])
            self.assertTrue(all(piece.parent_id == root and piece.state == 'on_bench' for piece in pieces))
            self.assertEqual(read_piece(db, root).state, 'split')
        self.assertEqual(self.count('cut_receipts'), 1)

    def test_edge_outside_and_empty_lines_leave_no_cut(self):
        _, root, page = self.open_proof()
        for axis, mm in [('x', 0), ('x', 10), ('x', 11), ('y', -1), ('x', ''), ('x', '4.5'), ('z', 4)]:
            with self.subTest(axis=axis, mm=mm):
                for route in (f'issue-{root}', f'onsite-{root}'):
                    self.assertEqual(self.submit(page, route, axis=axis, mm=mm)[0], 400)
        self.assertEqual(self.count('cut_orders'), 0)
        self.assertEqual(self.count('cut_receipts'), 0)
        self.assertEqual(self.count('pieces'), 1)

    def test_pickup_is_bound_to_its_receipt(self):
        proof, root, page = self.open_proof()
        first, _ = self.onsite(page, root, 'x', 4)
        with self.db() as db:
            right = read_receipt(db, first).children[1]
        _, page = self.request(f'/proof?id={proof}')
        second, result = self.onsite(page, right, 'y', 5)
        with self.db() as db:
            piece = read_receipt(db, second).children[0]
        status, body = self.submit(result, f'pickup-{piece}', cut_id=first)
        self.assertEqual(status, 400, body)
        self.assertEqual(self.count('pickups'), 0)
        pickup_id, _ = self.pickup(result, piece)
        self.assertEqual(self.submit(result, f'pickup-{piece}')[0], 400)
        self.assertEqual(self.count('pickups'), 1)
        with self.db() as db:
            self.assertEqual(read_piece(db, piece).state, 'picked')
            row = db.execute('SELECT cut_id, piece_id FROM pickups WHERE id = ?', (pickup_id,)).fetchone()
            self.assertEqual(tuple(row), (second, piece))

    def test_stale_order_and_explicit_reconfirmation(self):
        proof, root, page = self.open_proof()
        order_id, old_tab = self.issue(page, root)
        _, bench_tab = self.request(f'/proof?id={proof}')
        horizontal, result = self.onsite(bench_tab, root, 'y', 5)
        with self.db() as db:
            upper, lower = read_receipt(db, horizontal).children
        self.pickup(result, upper)
        status, changed = self.submit(old_tab, 'confirm-cut')
        self.assertEqual(self.count('cut_receipts'), 1, 'STALE_ORDER_UNEXPECTED_CUT')
        self.assertEqual(status, 409, changed)
        self.assertIn(f'原选纸片 {root} · x=4 mm · (4,0) → (4,10)', changed)
        self.assertIn(f'纸片 {lower} · (4,5) → (4,10)', changed)
        self.assertNotIn(f'id="candidate-{upper}"', changed)
        self.assertEqual(self.request(f'/orders/result?id={order_id}'), (409, changed))
        status, fresh = self.submit(changed, f'reselect-{lower}')
        self.assertEqual(status, 201, fresh)
        new_order = NativePage(fresh).record_id('order-record')
        self.assertNotEqual(new_order, order_id)
        self.assertIn('整刀 (4,5) → (4,10)', fresh)
        self.assertEqual(self.count('cut_receipts'), 1)
        status, done = self.submit(fresh, 'confirm-cut')
        self.assertEqual(status, 200, done)
        with self.db() as db:
            self.assertIsNone(find_order_receipt(db, order_id))
            cut = find_order_receipt(db, new_order)
            self.assertEqual(cut.parent_id, lower)
            self.assertEqual((cut.run.start, cut.run.end), ((4, 5), (4, 10)))
        self.assertEqual(self.count('cut_receipts'), 2)
        status, old = self.request(f'/orders/result?id={order_id}')
        self.assertEqual(status, 409, old)
        self.assertIn('没有仍在台的可裁后代片', old)
        self.assertNotIn('reselect-', old)

    def test_lost_response_replay_after_descendant_cut_and_restart(self):
        proof, root, page = self.open_proof()
        order_id, confirmation = self.issue(page, root)
        self.server.drop_cut_reply.set()
        with self.assertRaises(RemoteDisconnected):
            self.submit(confirmation, 'confirm-cut')
        self.assertFalse(self.server.drop_cut_reply.is_set())
        with self.db() as db:
            first = find_order_receipt(db, order_id)
        self.assertIsNotNone(first)
        self.assertEqual((first.run.start, first.run.end), ((4, 0), (4, 10)))
        _, page = self.request(f'/proof?id={proof}')
        self.onsite(page, first.children[1], 'y', 5)
        self.restart()
        status, retried = self.submit(confirmation, 'confirm-cut')
        self.assertEqual(status, 200, 'ORDER_FIRST_RECEIPT_CHANGED: ' + retried)
        self.assertEqual(self.request(f'/orders/result?id={order_id}'), (200, retried))
        self.assertIn(f'实际纸片 {root} · (4,0) → (4,10)', retried)
        self.assertEqual(NativePage(retried).record_id('cut-receipt'), first.id)
        with self.db() as db:
            self.assertEqual(find_order_receipt(db, order_id), first)
        self.assertEqual(self.count('cut_receipts'), 2)

    def test_reused_order_number_rejects_changed_selection(self):
        _, root, page = self.open_proof()
        order_id, confirmation = self.issue(page, root)
        status, mismatch = self.submit(confirmation, 'confirm-cut', x1=5)
        self.assertEqual(status, 409, mismatch)
        self.assertEqual(self.count('cut_receipts'), 0)
        status, done = self.submit(confirmation, 'confirm-cut')
        self.assertEqual(status, 200, done)
        status, mismatch = self.submit(confirmation, 'confirm-cut', piece_id=root + 1)
        self.assertEqual(status, 409, mismatch)
        self.assertIn('同一裁单号不能改选', mismatch)
        self.assertEqual(self.request(f'/orders/result?id={order_id}'), (200, done))
        self.assertEqual(self.count('cut_receipts'), 1)

    def test_independent_neighbor_does_not_invalidate(self):
        proof, root, page = self.open_proof()
        horizontal, _ = self.onsite(page, root, 'y', 5)
        with self.db() as db:
            upper, lower = read_receipt(db, horizontal).children
        _, page = self.request(f'/proof?id={proof}')
        _, confirmation = self.issue(page, lower)
        self.onsite(page, upper, 'x', 4)
        status, done = self.submit(confirmation, 'confirm-cut')
        self.assertEqual(status, 200, done)
        self.assertIn(f'实际纸片 {lower} · (4,5) → (4,10)', done)
        self.assertEqual(self.count('cut_receipts'), 3)
