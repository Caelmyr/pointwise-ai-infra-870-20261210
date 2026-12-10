from collections import Counter, defaultdict
from fractions import Fraction
from statistics import median


def filter_anchors(records, meter, epoch=None, history=None):
    return sorted({anchor for anchor in records if anchor.meter == meter and (epoch is None or anchor.epoch == epoch)
                   and (history is None or anchor.session == history)},
                  key=lambda anchor:(anchor.epoch,anchor.local,anchor.utc,anchor.source,anchor.session))


def evidence(program, meter, records, within=None):
    unit = program.lookup(meter)
    all_entries = filter_anchors(records,meter)
    eligible = [record for record in all_entries if record.source != unit.origin and
                (within is None or within.has(record.utc)) and unit.allowed(record.utc)]
    buckets = defaultdict(list)
    for anchor in eligible:
        buckets[anchor.epoch].append(anchor)
    return {'meter':meter,'ignored':len(all_entries)-len(eligible),'epochs':[
        {'epoch':epoch,'sources':sorted({row.source for row in group}),'locators':[row.export() for row in group],
         'offsets':offset_statistics(group)} for epoch,group in sorted(buckets.items())]}


def offset_statistics(anchors):
    values = sorted(Fraction(anchor.offset) for anchor in anchors)
    if not values:
        return {'count':0,'minimum':None,'maximum':None,'median':None,'spread':None}
    return {'count':len(values),'minimum':int(values[0]),'maximum':int(values[-1]),
            'median':str(median(values)),'spread':int(values[-1]-values[0])}


def by_source(anchors):
    groups = defaultdict(list)
    for anchor in anchors:
        groups[anchor.source].append(anchor)
    return {source:offset_statistics(entries) for source,entries in sorted(groups.items())}


def conflicts(anchors):
    rivals = defaultdict(set)
    for row in anchors:
        rivals[row.epoch,row.source,row.local].add(row.utc)
    return [{'epoch':epoch,'source':source,'local_second':local,'utc_values':sorted(answers)}
            for (epoch,source,local),answers in sorted(rivals.items()) if len(answers)>1]


def spread_buckets(anchors):
    grouped = Counter(anchor.offset for anchor in anchors)
    return [{'offset': offset,'anchors': count} for offset,count in sorted(grouped.items())]


def compare_offsets(a, b):
    first, second = offset_statistics(a), offset_statistics(b)
    both = first['median'] is not None and second['median'] is not None
    gap = str(Fraction(second['median'])-Fraction(first['median'])) if both else None
    return {'left':first,'right':second,'change_seconds':gap}


def anchor_reach(anchors):
    spans = {}
    for row in anchors:
        key = row.epoch
        first,last = spans.get(key,(row.local,row.local))
        spans[key] = min(first,row.local),max(last,row.local)
    return [{'epoch':epoch,'local_range':[start,end],'span_seconds':end-start}
            for epoch,(start,end) in sorted(spans.items())]


def session_correspondence(points,reference):
    matched=[]
    reasons=Counter()
    for point in filter_anchors(points,reference.meter):
        if point.session != reference.session:
            reasons['other_session'] += 1
        elif not reference.period.has(point.utc):
            reasons['outside_session'] += 1
        else:
            matched.append(point)
    return {'session':reference.session,'usable':len(matched),'ignored':dict(reasons),
            'sources':by_source(matched),'reach':anchor_reach(matched)}


def pairwise_drift(anchors):
    ranks=defaultdict(list)
    for row in anchors:
        ranks[row.epoch,row.source].append(row)
    report=[]
    for (epoch,source),group in sorted(ranks.items()):
        ordered=sorted(set(group),key=lambda row:(row.local,row.utc,row.session))
        for first,second in zip(ordered,ordered[1:]):
            interval=second.local-first.local
            if interval:
                drift=str(Fraction(second.offset-first.offset,interval))
            else:
                drift=None
            report.append({'epoch':epoch,'source':source,'local':[first.local,second.local],
                           'utc':[first.utc,second.utc],'drift':drift})
    return report


def conflicts_across_sources(anchors):
    by_point=defaultdict(dict)
    for anchor in anchors:
        by_point[anchor.epoch,anchor.local].setdefault(anchor.source,set()).add(anchor.utc)
    report=[]
    for (epoch,local),marks in sorted(by_point.items()):
        if len(marks)>1 and len(set().union(*marks.values()))>1:
            report.append({'epoch':epoch,'local_second':local,
                           'sources':{source:sorted(values) for source,values in sorted(marks.items())}})
    return report


def source_overlap(anchors,left,right):
    if left == right:
        raise ValueError('anchor overlap requires distinct sources')
    a={(row.epoch,row.local) for row in anchors if row.source==left}
    b={(row.epoch,row.local) for row in anchors if row.source==right}
    return {'left':left,'right':right,'common_count':len(a&b),'common':[list(point) for point in sorted(a&b)],
            'only_left':[list(point) for point in sorted(a-b)],'only_right':[list(point) for point in sorted(b-a)]}
