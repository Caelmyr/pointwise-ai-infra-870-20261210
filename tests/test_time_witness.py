import unittest
from charge_midnight.charge_schedule.contracts import Range
from charge_midnight.charge_schedule.service import plan
from charge_midnight.night_register.service import roster,sample_anchors,sample_session
from charge_midnight.time_witness.contracts import Anchor,Reference
from charge_midnight.time_witness.service import evidence,offset_statistics,session_correspondence,pairwise_drift,conflicts,conflicts_across_sources,source_overlap


class TestChecks(unittest.TestCase):
    def setUp(self):
        self.points=[Anchor.read(item) for item in sample_anchors()['anchors']]
        self.plan=plan(roster())

    def test_independent_evidence_reports_same_positive_offset(self):
        report=evidence(self.plan,'A',self.points,Range(40,61))
        summary=report['epochs'][0]['offsets']
        self.assertEqual(summary,{'count':2,'minimum':2,'maximum':2,'median':'2','spread':0})
        self.assertEqual(report['epochs'][0]['sources'],['clock-east','clock-west'])

    def test_primary_origin_and_window_exclusions_are_counted(self):
        bad=Anchor.read({**self.points[0].export(),'source':'meter-firmware'})
        over=Anchor.read({**self.points[1].export(),'utc_second':60})
        report=evidence(self.plan,'A',self.points+[bad,over],Range(40,60))
        self.assertEqual(report['ignored'],2)
        self.assertEqual(report['epochs'][0]['offsets']['count'],2)

    def test_contradictory_witnesses_keep_original_lineage(self):
        other=Anchor.read({**self.points[0].export(),'utc_second':43})
        cross=Anchor.read({**other.export(),'source':'external'})
        marks=self.points+[other,cross]
        self.assertEqual(conflicts(marks)[0]['utc_values'],[42,43])
        self.assertEqual(conflicts_across_sources(marks)[0]['sources'],{'clock-west':[42,43],'external':[43]})
        self.assertEqual(source_overlap(marks,'clock-west','external')['common'],[['boot1',44]])

    def test_drifting_clock_keeps_fractional_rate(self):
        additional=Anchor.read({**self.points[0].export(),'local_second':60,'utc_second':57})
        values=pairwise_drift(self.points+[additional])
        self.assertEqual(values,[{'epoch':'boot1','source':'clock-west','local':[44,60],'utc':[42,57],'drift':'1/16'}])
        self.assertIsNone(offset_statistics([])['median'])

    def test_wrong_session_and_expired_anchor_not_used(self):
        other=Anchor.read({**self.points[0].export(),'session':'elsewhere'})
        late=Anchor.read({**self.points[0].export(),'utc_second':60})
        result=session_correspondence(self.points+[other,late],Reference.read(sample_session()))
        self.assertEqual(result['ignored'],{'other_session':1,'outside_session':1})
        self.assertEqual(result['usable'],2)

    def test_reference_cannot_be_the_primary_clock(self):
        ref=Reference.read({**sample_session(),'source':'meter-firmware'})
        with self.assertRaisesRegex(ValueError,'primary meter'):
            ref.validate(self.plan)
        with self.assertRaises(ValueError):
            Reference.read({**sample_session(),'expires':59})
