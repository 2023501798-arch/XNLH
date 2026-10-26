"""Shared runtime trading modules and the historical trading.* import contract.

Frozen execution implementations live in quant/reference/trading. Local audits
and regression tests retain their original module names and singleton identities;
a production payload excludes that reference tree and uses only this directory.
"""
import os as _os

_reference_trading = _os.path.normpath(
    _os.path.join(_os.path.dirname(__file__), '..', 'reference', 'trading')
)
if _os.path.isdir(_reference_trading) and _reference_trading not in __path__:
    __path__.append(_reference_trading)
