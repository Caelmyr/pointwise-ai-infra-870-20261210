import unittest
from itertools import permutations
from random import Random
from charge_midnight.charge_schedule.contracts import Range
from charge_midnight.charge_schedule.service import plan,shared_availability
from charge_midnight.night_register.service import roster,sample_pulses,sample_anchors
from charge_midnight.pulse_feed.contracts import Pulse
from charge_midnight.pulse_feed.service import select,trace,neighboring
from charge_midnight.time_witness.contracts import Anchor
from charge_midnight.time_witness.service import source_overlap,evidence
from charge_midnight.usage_ledger.service import report,compare_presets,range_meet


def pulses(data):
    return [Pulse.decode(row) for row in data]


class TestChecks(unittest.TestCase):
    def test_sequence_reset_and_invalid_earlier_revisions_do_not_mix(self):
        entries=sample_pulses()['pulses']
        fixed=[*entries,{**entries[0],'revision':2,'discarded':True},{**entries[0],'epoch':'boot2','local_second':57}]
        these=pulses(fixed)
        expected=select(these)
        for arrangement in permutations(these):
            self.assertEqual(select(arrangement),expected)
        self.assertIn(('A','boot2',1),expected.usable)
        self.assertEqual(expected.rejected,{('A','boot1',1):'discarded'})
        nearby=neighboring(these,'A','boot1',2,2)
        self.assertEqual([row['seq'] for row in nearby['pulses']],[2,3,4])
        self.assertEqual(nearby['rejections'],[{'seq':1,'reason':'discarded'}])

    def test_unambiguous_pulse_windows_against_second_level_oracle(self):
        rng=Random(415)
        station=roster()
        station['meters'][0]['availability']=[[20,38],[40,66],[69,85]]
        program=plan(station)
        for _ in range(25):
            begin=rng.randrange(10,69)
            end=rng.randrange(begin+1,96)
            window=Range(begin,end)
            times=sorted(rng.randrange(10,95) for _ in range(45))
            records=[{'meter':'A','epoch':'counter','seq':index,'local_second':time,'revision':1}
                     for index,time in enumerate(times,1)]
            expected=[row['seq'] for row in records if begin<=row['local_second']<end and
                      any(lo<=row['local_second']<hi for lo,hi in station['meters'][0]['availability'])]
            rng.shuffle(records)
            result=report(program,pulses(records),'A',window)
            self.assertEqual([row['seq'] for row in result['pulses']],expected)
            self.assertEqual(result['summary']['energy_wh'],len(expected)*5)
            self.assertEqual(result['excluded']['outside_window'],len(records)-len(expected))

    def test_paired_windows_recover_union_without_double_charging_edges(self):
        program=plan(roster())
        rows=pulses(sample_pulses()['pulses'])
        whole=Range(40,61)
        for cut in range(41,61):
            subwindows=[Range(40,cut),Range(cut,61)]
            pieces=range_meet(program,rows,'A',subwindows)
            self.assertEqual(pieces['total_wh'],report(program,rows,'A',whole)['summary']['energy_wh'])
            self.assertEqual(sum(range_row['pulses'] for range_row in pieces['ranges']),4)
        compared=compare_presets(program,rows,'A',whole,Range(40,60))
        self.assertEqual(compared['difference_wh'],5)
        with self.assertRaisesRegex(ValueError,'overlap'):
            range_meet(program,rows,'A',[Range(40,56),Range(55,61)])

    def test_meter_availability_intersection_retains_exact_boundaries(self):
        common=roster()
        common['meters'].append({'meter':'B','origin':'B-side','pulse_wh':4,'availability':[[15,40],[44,61],[90,99]]})
        target=plan(common)
        for start,end in [(20,50),(39,80),(41,60),(48,52),(90,91)]:
            times=shared_availability(target,['B','A','B'],Range(start,end))
            expected={time for time in range(start,end) if target.stations['A'].allowed(time) and target.stations['B'].allowed(time)}
            measured={time for left,right in times['available'] for time in range(left,right)}
            self.assertEqual(measured,expected)
            self.assertEqual(times['seconds'],len(expected))

    def test_same_local_seconds_from_old_and_new_epoch_do_not_overlap(self):
        seed=sample_anchors()['anchors'][0]
        points=[Anchor.read(seed),Anchor.read({**seed,'epoch':'boot2','source':'test-source','utc_second':43}),
                Anchor.read({**seed,'source':'test-source','utc_second':42})]
        result=source_overlap(points,'clock-west','test-source')
        self.assertEqual(result['common'],[['boot1',44]])
        self.assertEqual(result['common_count'],1)
        self.assertEqual(result['only_right'],[['boot2',44]])
        view=evidence(plan(roster()),'A',points)
        self.assertEqual([item['epoch'] for item in view['epochs']],['boot1','boot2'])
        self.assertEqual([item['offsets']['median'] for item in view['epochs']],['2','1'])

    def test_absent_pulse_and_offset_can_share_total_without_sharing_events(self):
        rows=sample_pulses()['pulses']
        shifted=pulses(rows)
        actual_hole=pulses([rows[0],rows[1],{**rows[3],'local_second':56}])
        program=plan(roster())
        window=Range(40,60)
        self.assertEqual(report(program,shifted,'A',window)['summary']['energy_wh'],15)
        self.assertEqual(report(program,actual_hole,'A',window)['summary']['energy_wh'],15)
        self.assertEqual(trace(shifted,'A')['epochs'][0]['missing'],[])
        self.assertEqual(trace(actual_hole,'A')['epochs'][0]['missing'],[[3,3]])
        self.assertEqual(report(program,shifted,'A',window)['excluded']['outside_window'],1)
        self.assertEqual(report(program,actual_hole,'A',window)['excluded']['outside_window'],0)
