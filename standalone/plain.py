"""Copy JSON data. copy.deepcopy keeps track of every object it has met, which the tables of a mod do not need."""
import copy

_SCALAR = frozenset((str, int, float, bool, type(None)))


def clone(value):
    kind = type(value)
    if kind is dict:
        return {k: v if type(v) in _SCALAR else clone(v) for k, v in value.items()}
    if kind is list:
        return [v if type(v) in _SCALAR else clone(v) for v in value]
    return value if kind in _SCALAR else copy.deepcopy(value)
