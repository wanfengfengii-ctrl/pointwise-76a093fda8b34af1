from bench.receipts import read_receipt
from handoff.leftovers import list_leftovers
from handoff.readback import read_handoff
from handoff.register import find_mount_handoff
from mount.assembly import read_trial
from tests.support import BrowserCase, NativePage


class HandoffTests(BrowserCase):
    def left_piece(self):
        proof, root, page = self.open_proof()
        cut_id, result = self.onsite(page, root, 'x', 4)
        with self.db() as db:
            left, right = read_receipt(db, cut_id).children
        return proof, left, right, result

    def trial(self, pickup_page, **changes):
        fields = dict(left=1, top=6, right=3, bottom=8, margin_left=1, margin_top=1,
                      margin_right=1, margin_bottom=1, orientation=0, grain='y')
        fields.update(changes)
        status, body = self.submit(pickup_page, 'try-mount', **fields)
        self.assertEqual(status, 201, body)
        return NativePage(body).record_id('trial-record'), body

    def fixed(self, pickup_page, **changes):
        _, trial = self.trial(pickup_page, **changes)
        status, result = self.submit(trial, 'fix-mount')
        self.assertEqual(status, 201, result)
        return NativePage(result).record_id('mount-record'), result

    def test_quarter_turn_grain_conflict(self):
        _, left, _, result = self.left_piece()
        _, page = self.pickup(result, left)
        trial, body = self.trial(page, left=2, top=1, right=4, bottom=3, orientation=90)
        self.assertIn('图框完整露出', body)
        self.assertIn('四边留量有纸覆盖', body)
        self.assertIn('纸纹冲突，实物沿 x', body)
        self.assertNotIn('id="fix-mount"', body)
        self.assertEqual(self.request('/mount/fix', {'trial_id': trial})[0], 400)
        self.assertEqual(self.request(f'/trial?id={trial}'), (200, body))
        self.assertEqual(self.count('mounts'), 0)
        with self.db() as db:
            fit = read_trial(db, trial).fit
            self.assertEqual(fit.artwork.as_list(), [2, 1, 4, 3])
            self.assertEqual(fit.sheet.as_list(), [0, 0, 10, 4])
            self.assertEqual(fit.outer.as_list(), [1, 0, 5, 4])
            self.assertTrue(fit.artwork_visible)
            self.assertEqual(fit.outside_edges, ())
            self.assertFalse(fit.grain_matches)
        self.fixed(page, left=2, top=1, right=4, bottom=3, orientation=90, grain='x')

    def test_window_position_and_pickup_occupancy(self):
        _, left, _, result = self.left_piece()
        self.assertEqual(self.request('/mount/trial', {'pickup_id': 1, 'left': 1, 'top': 6,
                         'right': 3, 'bottom': 8, 'margin_left': 1, 'margin_top': 1,
                         'margin_right': 1, 'margin_bottom': 1, 'orientation': 0, 'grain': 'y'})[0], 404)
        self.assertEqual(self.request('/mount/fix', {'trial_id': 1})[0], 400)
        self.assertEqual(self.count('trials'), 0)
        self.assertEqual(self.count('mounts'), 0)
        _, page = self.pickup(result, left)
        trial, body = self.trial(page, margin_left=0, margin_right=2)
        self.assertIn('留边越片边 右', body)
        with self.db() as db:
            fit = read_trial(db, trial).fit
            self.assertEqual(fit.outer.as_list(), [1, 5, 5, 9])
            self.assertEqual(fit.outer.width, fit.sheet.width)
            self.assertEqual(fit.outside_edges, ('右',))
        self.assertEqual(self.request('/mount/fix', {'trial_id': trial})[0], 400)
        self.assertEqual(self.count('mounts'), 0)
        self.fixed(page)
        later, later_page = self.trial(page, margin_left=0)
        self.assertIn('四边留量有纸覆盖', later_page)
        self.assertEqual(self.request('/mount/fix', {'trial_id': later})[0], 400)
        self.assertEqual(self.count('mounts'), 1)

    def test_whole_handoff_is_atomic(self):
        _, left, _, result = self.left_piece()
        _, page = self.pickup(result, left)
        mount, mount_page = self.fixed(page)
        status, rejected = self.submit(mount_page, 'seal-mount', mount_ids=f'{mount},999')
        self.assertEqual(status, 400, rejected)
        self.assertEqual(self.count('handoff_books'), 0)
        self.assertEqual(self.count('handed_mounts'), 0)
        with self.db() as db:
            self.assertIsNone(find_mount_handoff(db, mount))
            self.assertIn((left, 'mounted'), {(entry.piece.id, entry.status) for entry in list_leftovers(db)})
        status, sealed = self.submit(mount_page, 'seal-mount')
        self.assertEqual(status, 201, sealed)
        book = NativePage(sealed).record_id('handoff-record')
        self.assertEqual(self.count('handoff_books'), 1)
        with self.db() as db:
            self.assertEqual(find_mount_handoff(db, mount), book)
        self.assertEqual(self.submit(mount_page, 'seal-mount')[0], 400)
        self.assertEqual(self.count('handoff_books'), 1)

    def test_two_actual_cuts_and_current_leftovers(self):
        proof, root, original = self.open_proof()
        old_id, old_page = self.issue(original, root)
        horizontal, first = self.onsite(original, root, 'y', 5)
        with self.db() as db:
            upper, lower = read_receipt(db, horizontal).children
        self.pickup(first, upper)
        status, difference = self.submit(old_page, 'confirm-cut')
        self.assertEqual(status, 409, difference)
        status, confirm = self.submit(difference, f'reselect-{lower}')
        self.assertEqual(status, 201, confirm)
        status, second = self.submit(confirm, 'confirm-cut')
        self.assertEqual(status, 200, second)
        vertical = NativePage(second).record_id('cut-receipt')
        with self.db() as db:
            left, right = read_receipt(db, vertical).children
        pickup_id, pickup_page = self.pickup(second, left)
        mount_id, mount_page = self.fixed(pickup_page, top=1, bottom=3)
        status, sealed = self.submit(mount_page, 'seal-mount')
        self.assertEqual(status, 201, sealed)
        book_id = NativePage(sealed).record_id('handoff-record')
        with self.db() as db:
            first_read = read_handoff(db, book_id)
        record = first_read.book.entries[0]
        lineage = record['lineage']
        self.assertEqual(record['mount_id'], mount_id)
        self.assertEqual((lineage['paper'], lineage['proof_id'], lineage['root_id'],
                          lineage['piece_id'], lineage['pickup_id']), (self.paper, proof, root, left, pickup_id))
        self.assertEqual([cut['id'] for cut in lineage['cuts']], [horizontal, vertical])
        self.assertEqual([cut['run'] for cut in lineage['cuts']],
                         [{'start': [0, 5], 'end': [10, 5]}, {'start': [4, 5], 'end': [4, 10]}])
        self.assertEqual({(entry.piece.id, entry.status) for entry in first_read.leftovers},
                         {(upper, 'picked'), (right, 'on_bench')})
        self.assertEqual(self.request(f'/orders/result?id={old_id}')[0], 409)
        _, current = self.request(f'/proof?id={proof}')
        later, _ = self.onsite(current, right, 'y', 7)
        self.restart()
        with self.db() as db:
            final = read_handoff(db, book_id)
            new_ids = read_receipt(db, later).children
        self.assertEqual(final.book, first_read.book)
        self.assertEqual({(entry.piece.id, entry.status) for entry in final.leftovers},
                         {(upper, 'picked'), (new_ids[0], 'on_bench'), (new_ids[1], 'on_bench')})
        status, reopened = self.request(f'/handoff?id={book_id}')
        self.assertEqual(status, 200, reopened)
        self.assertIn(f'首执 {horizontal} · 纸片 {root} · (0,5) → (10,5)', reopened)
        self.assertIn(f'首执 {vertical} · 纸片 {lower} · (4,5) → (4,10)', reopened)
        self.assertNotIn(f'id="leftover-{left}"', reopened)
        self.assertNotIn(f'id="leftover-{right}"', reopened)
