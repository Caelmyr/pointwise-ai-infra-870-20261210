import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from charge_midnight.charge_schedule.service import plan
from charge_midnight.night_storage import service as store
from charge_midnight.night_register.service import roster,sample_pulses,sample_session
from charge_midnight.pulse_feed.contracts import Capture
from charge_midnight.time_witness.contracts import Reference


class TestChecks(unittest.TestCase):
    def setUp(self):
        self.path=Path(self.enterContext(TemporaryDirectory()))/'night.sqlite3'
        self.store=store.Storage(self.path)
        self.plan=plan(roster())
        with self.store.session('write') as db:
            store.register(db,self.plan)

    def test_captured_digest_remains_stable_for_replay(self):
        capture=Capture.decode(sample_pulses())
        with self.store.session('write') as db:
            first=store.push(db,'B12','pulse',capture.name,capture.text())
            second=store.push(db,'B12','pulse',capture.name,capture.text())
            self.assertTrue(first['inserted'])
            self.assertFalse(second['inserted'])
            self.assertEqual(first['digest'],second['digest'])
            self.assertEqual(store.load(db,'B12')[1],1)
            self.assertEqual(len(list(store.pulses(db,'B12',1))),4)

    def test_transactions_restore_evidence_cursor_on_failure(self):
        with self.assertRaises(RuntimeError),self.store.session('write') as db:
            store.push(db,'B12','pulse','test','[]')
            self.assertEqual(store.load(db,'B12')[1],1)
            raise RuntimeError('interrupted')
        with store.Storage(self.path).session('read') as db:
            self.assertEqual(store.load(db,'B12')[1],0)
            self.assertEqual(store.catalogue(db,'B12'),[])

    def test_label_collision_does_not_replace_or_increment(self):
        with self.store.session('write') as db:
            store.push(db,'B12','pulse','id','[]')
            with self.assertRaisesRegex(ValueError,'different contents'):
                store.push(db,'B12','pulse','id','[0]')
            self.assertEqual(store.evidence_detail(db,'B12',1)['records'],[])
            self.assertEqual(store.load(db,'B12')[1],1)

    def test_reference_identity_survives_evidence_change(self):
        reference=Reference.read(sample_session())
        with self.store.session('write') as db:
            created=store.add_reference(db,'B12',reference)
            store.push(db,'B12','anchor','two','[]')
            self.assertFalse(store.add_reference(db,'B12',reference)['created'])
        with store.Storage(self.path).session('read') as db:
            self.assertEqual(store.authorization(db,'B12','charge-12'),(reference,created['evidence']))
            self.assertFalse(store.reference_index(db,'B12','B'))
            self.assertEqual(store.reference_index(db,'B12','A')[0]['saved_at_evidence'],0)

    def test_registered_terms_are_immutable(self):
        with self.store.session('write') as db:
            self.assertFalse(store.register(db,self.plan)['created'])
            replacement=plan({**roster(),'allowance_wh':2})
            with self.assertRaisesRegex(ValueError,'configuration differs'):
                store.register(db,replacement)
            self.assertEqual(store.load(db,'B12')[0].allowance_wh,100)
