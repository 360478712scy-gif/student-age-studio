"""Copy and compare JSON data. copy.deepcopy keeps track of every object it has met, which the tables of a mod do not need."""
import copy

_SCALAR = frozenset((str, int, float, bool, type(None)))


def clone(value):
    kind = type(value)
    if kind is dict:
        return {k: v if type(v) in _SCALAR else clone(v) for k, v in value.items()}
    if kind is list:
        return [v if type(v) in _SCALAR else clone(v) for v in value]
    return value if kind in _SCALAR else copy.deepcopy(value)


def same(a, b):
    """Equal and written alike. For Python 1.0 is 1; the game drops the whole record when a whole number has a fraction, so
    turning one into the other is a change that has to reach the file."""
    if a != b:
        return False
    if isinstance(a, dict):
        return all(same(v, b[k]) for k, v in a.items())
    if isinstance(a, list):
        return all(map(same, a, b))
    return (type(a) is float) == (type(b) is float)
