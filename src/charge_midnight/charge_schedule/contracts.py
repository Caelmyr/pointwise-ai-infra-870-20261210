from dataclasses import dataclass
import re


VALID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,47}\Z')


def token(value):
    if not isinstance(value, str) or not VALID.fullmatch(value):
        raise ValueError('invalid charge schedule identifier')
    return value


def whole(value, lo=0, hi=10**12):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f'integer outside {lo}..{hi}')
    return value


@dataclass(frozen=True, order=True)
class Range:
    begin: int
    end: int

    @classmethod
    def read(cls, fields):
        if type(fields) is not list or len(fields) != 2:
            raise ValueError('range must be [begin,end]')
        begin = whole(fields[0])
        return cls(begin, whole(fields[1], begin+1))

    def has(self, second):
        return self.begin <= second < self.end

    def overlap(self, other):
        begin, end = max(self.begin, other.begin), min(self.end, other.end)
        return Range(begin, end) if begin < end else None

    def export(self):
        return [self.begin, self.end]


@dataclass(frozen=True)
class Unit:
    code: str
    origin: str
    pulse_wh: int
    availability: tuple[Range, ...]

    @classmethod
    def read(cls, item):
        periods = tuple(sorted(Range.read(period) for period in item['availability']))
        if not periods or any(left.overlap(right) for left, right in zip(periods, periods[1:])):
            raise ValueError('meter availability must be nonoverlapping')
        return cls(token(item['meter']), token(item['origin']), whole(item['pulse_wh'], 1, 10000), periods)

    def allowed(self, second):
        return any(period.has(second) for period in self.availability)

    def export(self):
        return {'meter': self.code, 'origin': self.origin, 'pulse_wh': self.pulse_wh,
                'availability': [period.export() for period in self.availability]}


@dataclass(frozen=True)
class Program:
    name: str
    period: Range
    stations: dict[str, Unit]
    allowance_wh: int

    def lookup(self, meter):
        if meter not in self.stations:
            raise ValueError('unknown charging meter')
        return self.stations[meter]

    def export(self):
        return {'program': self.name, 'period': self.period.export(), 'allowance_wh': self.allowance_wh,
                'meters': [meter.export() for meter in self.stations.values()]}
