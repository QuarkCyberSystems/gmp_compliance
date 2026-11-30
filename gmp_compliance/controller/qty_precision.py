"""Single source of truth for stock-quantity precision in the dispensing flow.

The stock ledger binds Stock Entry Detail.transfer_qty -- every SLE moves in steps of
10^-ledger_precision() (the "ledger quantum"). All other quantities (assay-derived
required_qty at up to 9dp, raw scale readings, reservation values) eventually collide
with that quantum, so:

  * quantities are rounded to the ledger precision at exactly FOUR boundaries --
    scale/manual input, stage-move qty, reservation create, reservation reduce --
    and nowhere else;
  * every "is it covered / is there leftover" comparison uses ONE epsilon derived
    from the precision (qty_eps = half a quantum; cover_eps for 9dp-target coverage),
    never ad-hoc literals.

Everything reads the precision live, so changing System Settings float_precision (or a
transfer_qty property setter) re-tunes the whole flow with no code changes.
"""

import math

import frappe
from frappe.utils import flt


def ledger_precision():
    """Decimal places the stock ledger actually binds (Stock Entry Detail.transfer_qty)."""
    return frappe.get_precision("Stock Entry Detail", "transfer_qty") \
        or frappe.get_precision("Stock Entry Detail", "qty") or 3


def ledger_round(qty):
    """Round a quantity to the ledger precision (nearest)."""
    return flt(qty, ledger_precision())


def ledger_floor(qty):
    """Round a quantity DOWN to the ledger precision -- for values that must never
    exceed an availability (reservation caps, bindable clamps)."""
    factor = 10 ** ledger_precision()
    return math.floor(flt(qty) * factor + 1e-9) / factor


def qty_eps():
    """The one comparison epsilon: half a ledger quantum. Anything below it does not
    exist as far as stock movement is concerned."""
    return 0.5 * 10 ** -ledger_precision()


def cover_eps(need):
    """Coverage tolerance when comparing ledger-precision stock against a full-precision
    (up to 9dp) requirement: at least half a quantum, scaled for large quantities."""
    return max(qty_eps(), flt(need) * 1e-3)
