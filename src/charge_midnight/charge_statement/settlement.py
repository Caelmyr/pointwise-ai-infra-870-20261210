from ..pulse_feed.service import select
from ..usage_ledger.summary import Portion, moments, monotonic, tally_disposition


def eligible_marks(anchors, unit, reference, epoch):
    """Independent anchors that may re-attribute one restart epoch.

    A mark qualifies only when it comes from a source other than the meter's
    own origin, names the authorization session, and was independently
    observed inside the authorized, available window.
    """
    return sorted({mark for mark in anchors
                   if mark.meter == reference.meter and mark.epoch == epoch
                   and mark.source != unit.origin and mark.session == reference.session
                   and reference.period.has(mark.utc) and unit.allowed(mark.utc)},
                  key=lambda mark: (mark.local, mark.utc, mark.source))


def confirmation(marks):
    offsets = {mark.offset for mark in marks}
    if not offsets:
        return 'unconfirmed', None
    if len(offsets) > 1:
        return 'conflict', None
    return 'confirmed', offsets.pop()


def sequence_gaps(grouped):
    gaps = []
    for epoch, rows in sorted(grouped.items()):
        ordered = sorted(row.seq for row in rows)
        for low, high in zip(ordered, ordered[1:]):
            if high > low + 1:
                gaps.append({'epoch': epoch, 'missing': [low + 1, high - 1]})
    return gaps


def witnessed_settlement(program, pulses, anchors, reference):
    """Assess one session against independently witnessed clock evidence.

    A pulse's second is re-attributed to UTC only when its own epoch is
    confirmed by eligible anchors that agree on a single offset. Epochs
    without such confirmation block the whole session: the bill waits for
    post-reset evidence instead of settling a partially verified amount.
    """
    unit = program.lookup(reference.meter)
    selection = select(pulses)
    marks = list(anchors)
    grouped = {}
    for record in selection.records(reference.meter):
        grouped.setdefault(record.epoch, []).append(record)
    ranges = []
    billable = []
    recorded_wh = 0
    outside = 0
    blocked = False
    for epoch, rows in sorted(grouped.items()):
        epoch_marks = eligible_marks(marks, unit, reference, epoch)
        status, offset = confirmation(epoch_marks)
        retained = sum(1 for row in rows if reference.period.has(row.second) and unit.allowed(row.second))
        recorded_wh += retained * unit.pulse_wh
        entry = {'epoch': epoch, 'status': status, 'anchors': len(epoch_marks),
                 'sources': sorted({mark.source for mark in epoch_marks}), 'offset': offset,
                 'pulses': len(rows), 'recorded_window_wh': retained * unit.pulse_wh,
                 'attributed_window_wh': None}
        if status == 'confirmed':
            seen = 0
            for row in rows:
                utc = row.second - offset
                if reference.period.has(utc) and unit.allowed(utc):
                    billable.append({'epoch': row.epoch, 'seq': row.seq, 'local_second': row.second,
                                     'utc_second': utc, 'wh': unit.pulse_wh})
                    seen += 1
                else:
                    outside += 1
            entry['attributed_window_wh'] = seen * unit.pulse_wh
        else:
            blocked = True
        ranges.append(entry)
    portions = [Portion(row['epoch'], row['seq'], row['utc_second'], row['wh']) for row in billable]
    faults = monotonic(portions)
    disposition = tally_disposition(selection, reference.meter)
    gaps = sequence_gaps(grouped)
    attributed_wh = None if blocked else sum(row['wh'] for row in billable)
    if faults or disposition.get('conflict'):
        state = 'review'
    elif blocked:
        state = 'insufficient_evidence'
    elif attributed_wh == reference.expected_wh:
        state = 'matched'
    else:
        state = 'mismatch'
    reasons = []
    if disposition.get('conflict'):
        reasons.append('pulse_conflict')
    if faults:
        reasons.append('sequence_regression')
    if blocked:
        reasons.append('insufficient_evidence')
    if not blocked:
        if recorded_wh != attributed_wh:
            reasons.append('boundary_shift')
        if state == 'mismatch':
            if gaps:
                reasons.append('sequence_gap')
            reasons.append('deficit' if attributed_wh < reference.expected_wh else 'surplus')
    result = {'period': reference.period.export(), 'basis': 'witnessed_clock',
              'summary': moments(portions), 'sequence_faults': faults,
              'excluded': {'outside_window': outside, **disposition}, 'pulses': billable}
    return {'session': reference.session, 'meter': reference.meter,
            'expected_wh': reference.expected_wh, 'recorded_wh': recorded_wh,
            'attributed_wh': attributed_wh, 'state': state, 'reasons': reasons,
            'ranges': ranges, 'sequence_gaps': gaps, 'result': result}
