"""Compatibility entry point for the commemorative frame-strip printing flow.

The canonical implementation lives in ``print_domain``,
``print_eligibility``, ``paper_strip``, ``print_records`` and ``print_shop``;
``commemorative_route`` executes the end-to-end chosen route.  This module keeps
a short, task-oriented import path available.
"""

from __future__ import annotations

from .commemorative import *  # noqa: F401,F403
from .commemorative import __all__ as _COMMEMORATIVE_ALL
from .print_shop import PrintShop

# Task-oriented aliases for callers that name the bench/process differently.
PrintingDesk = PrintShop
PrintingStation = PrintShop
FrameStripPrintShop = PrintShop
SouvenirPrintShop = PrintShop
CommemorativePrintingDesk = PrintShop

__all__ = [
    *_COMMEMORATIVE_ALL,
    "PrintingDesk",
    "PrintingStation",
    "FrameStripPrintShop",
    "SouvenirPrintShop",
    "CommemorativePrintingDesk",
]
