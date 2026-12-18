"""Ported CICS online programs, one module per program, methods named after paragraphs."""

from __future__ import annotations

from ..cics import ProgramFn
from . import accounts, cards, coadm01c, comen01c, cosgn00c, lists, reports, transactions, users

PROGRAMS: dict[str, ProgramFn] = {
    "COSGN00C": cosgn00c.run,
    "COMEN01C": comen01c.run,
    "COADM01C": coadm01c.run,
    "COUSR01C": users.run_cousr01c,
    "COUSR02C": users.run_cousr02c,
    "COUSR03C": users.run_cousr03c,
    "COUSR00C": lists.run_cousr00c,
    "COTRN00C": lists.run_cotrn00c,
    "COTRN01C": transactions.run_cotrn01c,
    "COTRN02C": transactions.run_cotrn02c,
    "COBIL00C": transactions.run_cobil00c,
    "CORPT00C": reports.run_corpt00c,
    "COACTVWC": accounts.run_coactvwc,
    "COACTUPC": accounts.run_coactupc,
    "COCRDLIC": cards.run_cocrdlic,
    "COCRDSLC": cards.run_cocrdslc,
    "COCRDUPC": cards.run_cocrdupc,
}

MAP_OF = {
    "COSGN00C": "COSGN0A",
    "COMEN01C": "COMEN1A",
    "COADM01C": "COADM1A",
    "COUSR00C": "COUSR0A",
    "COUSR01C": "COUSR1A",
    "COUSR02C": "COUSR2A",
    "COUSR03C": "COUSR3A",
    "COTRN00C": "COTRN0A",
    "COTRN01C": "COTRN1A",
    "COTRN02C": "COTRN2A",
    "COBIL00C": "COBIL0A",
    "CORPT00C": "CORPT0A",
    "COACTVWC": "CACTVWA",
    "COACTUPC": "CACTUPA",
    "COCRDLIC": "CCRDLIA",
    "COCRDSLC": "CCRDSLA",
    "COCRDUPC": "CCRDUPA",
}
