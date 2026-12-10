import unittest
from charge_midnight.charge_schedule.contracts import Range
from charge_midnight.charge_schedule.service import plan
from charge_midnight.night_register.service import roster,sample_pulses,sample_session
from charge_midnight.pulse_feed.contracts import Pulse
from charge_midnight.time_witness.contracts import Reference
from charge_midnight.usage_ledger.service import report,compare,bins,night_slices,range_meet,masked_effect,missing_reference,profile
from charge_midnight.diagnostics import replay


class TestChecks(unittest.TestCase):
    def setUp(self):
        self.plan=plan(roster())
        self.rows=[Pulse.decode(item) for item in sample_pulses()['pulses']]
        self.window=Range(40,60)

    def test_boundary_excludes_exact_end(self):
        out=report(self.plan,self.rows,'A',self.window)
        self.assertEqual(out['summary']['energy_wh'],15)
        self.assertEqual(out['excluded']['outside_window'],1)
        self.assertEqual(out['summary']['median_spacing_seconds'],'4')
        self.assertEqual([row['seq'] for row in out['pulses']],[1,2,3])

    def test_mismatched_independent_reference_has_exact_gap(self):
        comparison=compare(self.plan,self.rows,Reference.read(sample_session(20)))
        self.assertEqual(comparison['state'],'mismatch')
        self.assertEqual(comparison['delta_wh'],-5)
        self.assertEqual(comparison['ratio'],'3/4')
        self.assertEqual(missing_reference(self.plan,self.rows,'A',self.window,21)['remainder_wh'],1)

    def test_reject_conflict_even_when_energy_coincides(self):
        conflict=Pulse.decode({**self.rows[0].export(),'local_second':49})
        result=compare(self.plan,self.rows+[conflict],Reference.read(sample_session(10)))
        self.assertEqual(result['metered_wh'],10)
        self.assertEqual(result['state'],'review')

    def test_preserved_ordinals_allow_exact_mask_effect(self):
        masked=Pulse.decode({**self.rows[1].export(),'discarded':True,'revision':2})
        result=masked_effect(self.plan,self.rows,self.rows+[masked],'A',self.window)
        self.assertEqual(result['previous']['energy_wh'],15)
        self.assertEqual(result['current']['energy_wh'],10)
        self.assertEqual(result['disappeared'][0]['seq'],2)
        self.assertEqual(result['current_excluded'],{'discarded':1,'outside_window':1})

    def test_independent_buckets_agree_with_full_report(self):
        rows=bins(self.plan,self.rows,'A',self.window,10)
        self.assertEqual(rows['highest'],{'period':[50,60],'energy_wh':10,'pulses':2})
        self.assertEqual(sum(item['energy_wh'] for item in rows['buckets']),15)
        segmented=night_slices(self.plan,self.rows,'A',self.window,52)
        self.assertEqual([segmented[key]['energy_wh'] for key in ['before','after']],[5,10])
        self.assertEqual(range_meet(self.plan,self.rows,'A',[Range(40,52),Range(52,60)])['total_wh'],15)

    def test_sorting_does_not_change_diagnostic(self):
        self.assertEqual(report(self.plan,self.rows,'A',self.window),report(self.plan,reversed(self.rows),'A',self.window))
        self.assertEqual(replay(301,20)['checks'],20)
        self.assertEqual(profile(self.plan,self.rows,'A',self.window)['energy_wh'],15)
