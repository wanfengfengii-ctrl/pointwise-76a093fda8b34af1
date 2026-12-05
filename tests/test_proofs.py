from bench.pieces import list_on_bench, read_piece
from bench.receipts import read_receipt
from proof.artwork import RectMM
from proof.intake import read_proof_draft
from proof.revisions import read_frozen_proof
from tests.support import BrowserCase, NativePage


class ProofTests(BrowserCase):
    def test_freeze_and_revisions(self):
        status, home = self.request('/')
        self.assertEqual(status, 200)
        status, draft = self.submit(home, 'register-proof', paper='WEB-01', width=10, height=10, grain='y',
                                    left=1, top=6, right=3, bottom=8,
                                    margin_left=1, margin_top=1, margin_right=1, margin_bottom=1)
        self.assertEqual(status, 201, draft)
        status, first = self.submit(draft, 'freeze-proof')
        self.assertEqual(status, 201, first)
        first_id = NativePage(first).record_id('proof-record')
        status, draft = self.submit(draft, 'revise-proof', top=5, bottom=7)
        self.assertEqual(status, 200, draft)
        status, second = self.submit(draft, 'freeze-proof')
        self.assertEqual(status, 201, second)
        second_id = NativePage(second).record_id('proof-record')
        self.assertNotEqual(first_id, second_id)
        status, old_page = self.request(f'/proof?id={first_id}')
        self.assertEqual(status, 200, old_page)
        status, new_page = self.request(f'/proof?id={second_id}')
        self.assertEqual(status, 200, new_page)
        self.assertIn('图框 [1,3) × [6,8) mm', old_page)
        self.assertIn('留边外框 [0,4) × [5,9) mm', old_page)
        self.assertIn('图框 [1,3) × [5,7) mm', new_page)
        self.assertIn('留边外框 [0,4) × [4,8) mm', new_page)
        self.assertIn('原幅 WEB-01', new_page)
        root = NativePage(old_page).record_id('bench-root')
        self.assertEqual(NativePage(new_page).record_id('bench-root'), root)
        self.assertEqual(self.request(f'/proof?id={first_id}')[1], old_page)
        with self.db() as db:
            self.assertEqual(read_frozen_proof(db, first_id).outer, RectMM(0, 5, 4, 9))
            self.assertEqual(read_frozen_proof(db, second_id).outer, RectMM(0, 4, 4, 8))
            self.assertEqual(read_piece(db, root).proof_id, first_id)

    def test_outer_bound_one_millimeter_over(self):
        self.seed()
        _, draft = self.request('/draft?paper=' + self.paper)
        status, draft = self.submit(draft, 'revise-proof', right=9, margin_right=2)
        self.assertEqual(status, 200, draft)
        status, rejected = self.submit(draft, 'freeze-proof')
        self.assertEqual(status, 400, rejected)
        self.assertIn('图框连同四边留量超出原幅', rejected)
        self.assertEqual(self.count('frozen_proofs'), 0)
        self.assertEqual(self.count('proof_drafts'), 1)
        status, corrected = self.submit(rejected, 'revise-proof', margin_right=1)
        self.assertEqual(status, 200, corrected)
        status, accepted = self.submit(corrected, 'freeze-proof')
        self.assertEqual(status, 201, accepted)
        self.assertIn('[0,10) × [5,9) mm', accepted)

    def test_invalid_stock_does_not_register(self):
        _, home = self.request('/')
        parameters = dict(paper='BAD', width=0, height=10, grain='y', left=1, top=6, right=3, bottom=8)
        response, _ = self.submit(home, 'register-proof', **parameters)
        self.assertEqual(response, 400)
        response, _ = self.submit(home, 'register-proof', **(parameters | {'width': 10, 'grain': 'z'}))
        self.assertEqual(response, 400)
        self.assertEqual(self.count('proof_drafts'), 0)

    def test_repeated_initialization_and_demo_import(self):
        first = self.seed()
        _, draft_page = self.request('/draft?paper=' + first.paper)
        status, _ = self.submit(draft_page, 'revise-proof', top=5, bottom=7)
        self.assertEqual(status, 200)
        proof_id, root, page = self.open_proof()
        cut_id, _ = self.onsite(page, root, 'x', 4)
        self.restart()
        self.seed()
        self.seed()
        self.assertEqual(self.count('frozen_proofs'), 1)
        self.assertEqual(self.count('cut_receipts'), 1)
        with self.db() as db:
            self.assertEqual(read_proof_draft(db, first.paper).artwork, RectMM(1, 5, 3, 7))
            self.assertEqual(read_frozen_proof(db, proof_id).artwork, RectMM(1, 5, 3, 7))
            self.assertEqual(read_piece(db, root).state, 'split')
            live = {piece.id for piece in list_on_bench(db, first.paper)}
            self.assertEqual(live, set(read_receipt(db, cut_id).children))
