from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from statistics import median


@dataclass(frozen=True)
class Portion:
    epoch: str
    seq: int
    second: int
    watt_hours: int

    def export(self):
        return {'epoch': self.epoch, 'seq': self.seq, 'local_second': self.second, 'wh': self.watt_hours}


def moments(records):
    counts = Counter(portion.epoch for portion in records)
    total = sum(portion.watt_hours for portion in records)
    ordered = sorted(portion.second for portion in records)
    distance = [right-left for left,right in zip(ordered,ordered[1:])]
    return {'pulses': len(records), 'energy_wh': total, 'epochs': dict(sorted(counts.items())),
            'local_span': [ordered[0],ordered[-1]] if ordered else None,
            'median_spacing_seconds': str(median(map(Fraction,distance))) if distance else None}


def split(records, period, width):
    if type(width) is not int or width <= 0:
        raise ValueError('bucket width must be positive')
    peak = {}
    for record in records:
        start = ((record.second-period.begin)//width)*width+period.begin
        bucket = peak.setdefault(start, {'period':[start,min(period.end,start+width)], 'energy_wh':0, 'pulses':0})
        bucket['pulses'] += 1
        bucket['energy_wh'] += record.watt_hours
    return [bucket for _,bucket in sorted(peak.items())]


def monotonic(records):
    groups = {}
    for row in records:
        groups.setdefault(row.epoch,[]).append(row)
    errors = []
    for epoch, chunks in sorted(groups.items()):
        ordered = sorted(chunks,key=lambda item:item.seq)
        for first,last in zip(ordered,ordered[1:]):
            if last.second < first.second:
                errors.append({'epoch':epoch,'earlier_seq':first.seq,'later_seq':last.seq})
    return errors


def tally_disposition(selected, meter):
    return dict(Counter(reason for (name,_,_),reason in selected.rejected.items() if name == meter))


def ratio(current, expected):
    if not expected:
        return None
    return str(Fraction(current, expected))


def peak(records, period, width):
    visits = split(records,period,width)
    return max(visits,key=lambda item:(item['energy_wh'],-item['period'][0]),default=None)
