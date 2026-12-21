"""Structural comparison of metrology responses with decimal-valued reference results."""
from decimal import Decimal, InvalidOperation


def matches(actual, target):
    if type(actual) is not type(target):
        return False
    if isinstance(target, dict):
        return actual.keys() == target.keys() and all(matches(actual[k], v) for k, v in target.items())
    if isinstance(target, list):
        return len(actual) == len(target) and all(matches(x, y) for x, y in zip(actual, target))
    if not isinstance(target, str) or actual == target:
        return actual == target
    try:
        x, y = Decimal(actual), Decimal(target)
    except InvalidOperation:
        return False
    if not x.is_finite() or not y.is_finite():
        return False
    # Short terminating decimals (including zero) must be exact. Allow rounding
    # of non-terminating results at the .NET decimal precision and scale limits.
    if len(y.as_tuple().digits) <= 28 and y.as_tuple().exponent >= -28:
        return x == y
    return abs(x - y) <= max(Decimal("5e-29"), abs(y) * Decimal("1e-25"))
