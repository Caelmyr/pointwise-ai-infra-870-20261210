from .contracts import Program, Range, Unit, token, whole


def plan(item):
    period = Range.read(item['period'])
    meters = {}
    for raw in item['meters']:
        meter = Unit.read(raw)
        if meter.code in meters:
            raise ValueError('meter appears twice')
        if any(window.overlap(period) != window for window in meter.availability):
            raise ValueError('meter availability is outside program')
        meters[meter.code] = meter
    if not meters:
        raise ValueError('program needs at least one meter')
    return Program(token(item['program']), period, dict(sorted(meters.items())), whole(item['allowance_wh'], 1))


def scope(program, request):
    period = Range.read(request['period']) if 'period' in request else program.period
    if period.overlap(program.period) != period:
        raise ValueError('requested period outside registered program')
    return period


def schedule(program, meter, period):
    unit = program.lookup(meter)
    windows = [intersect for candidate in unit.availability if (intersect := period.overlap(candidate))]
    running = sum(part.end - part.begin for part in windows)
    return {'meter': meter, 'pulse_wh': unit.pulse_wh, 'origin': unit.origin, 'active_seconds': running,
            'availability': [part.export() for part in windows], 'period': period.export()}


def at_time(program, second):
    whole(second)
    return [unit.code for unit in program.stations.values() if unit.allowed(second)]


def changes(program, period):
    borders = set()
    for unit in program.stations.values():
        for window in unit.availability:
            borders.update(second for second in (window.begin, window.end) if period.has(second))
    return [{'second': second, 'active': at_time(program, second)} for second in sorted(borders)]


def load_surface(program, period):
    return sum(schedule(program, unit.code, period)['active_seconds'] for unit in program.stations.values())


def source_channels(program):
    sources = {}
    for unit in program.stations.values():
        sources.setdefault(unit.origin, []).append(unit.code)
    return sources


def compare_periods(program, meter, a, b):
    left = schedule(program, meter, a)
    right = schedule(program, meter, b)
    return {'meter': meter, 'before': left, 'after': right,
            'difference_seconds': right['active_seconds']-left['active_seconds']}


def exposure_by_origin(program, period):
    groups = {}
    for unit in program.stations.values():
        row = schedule(program,unit.code,period)
        summary = groups.setdefault(unit.origin,{'meters':0,'active_seconds':0,'active_meter_seconds':0})
        if row['active_seconds']:
            summary['meters'] += 1
            summary['active_seconds'] = max(summary['active_seconds'],row['active_seconds'])
            summary['active_meter_seconds'] += row['active_seconds']
    return groups


def shared_availability(program, meters, period):
    codes = sorted(set(meters))
    if not codes:
        raise ValueError('expected one or more meters')
    active_windows = [period]
    for code in codes:
        options = program.lookup(code).availability
        active_windows = [overlap for window in active_windows for allowed in options
                          if (overlap := window.overlap(allowed))]
    return {'meters':codes,'period':period.export(),'available':[window.export() for window in active_windows],
            'seconds':sum(window.end-window.begin for window in active_windows)}


def downtime(program,meter,period):
    active = schedule(program,meter,period)['availability']
    current = period.begin
    uncovered=[]
    for start,stop in active:
        if current < start:
            uncovered.append([current,start])
        current=stop
    if current < period.end:
        uncovered.append([current,period.end])
    return {'meter':meter,'period':period.export(),'downtime':uncovered,
            'seconds':sum(stop-start for start,stop in uncovered)}


def availability_status(program,meter,second):
    unit=program.lookup(meter)
    if not program.period.has(second):
        return 'outside_program'
    return 'operating' if unit.allowed(second) else 'offline'
