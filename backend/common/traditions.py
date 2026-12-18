"""The tradition the site gives a work, from PRDL's ("Anglican, Reformed", "" for none) and its author's life.

The owner's rules (16-12; CLAUDE.md "Kern en periferie"):
- Anglicans, Puritans and Remonstrants are Reformed, subsets of them ("Anglicanen en puriteinen zijn gereformeerd,
  zolang het maar latijn is"; "remonstranten zijn subgroep van gereformeerden"): their works get "Reformed" too, so
  the core (Reformed, Latin) has them. Anabaptists and Quakers do not ("doopsgezinden en quakers niet").
- Before 1517 there are no Roman Catholics, only Catholics; before the schism of 1054 only Christians ("Alle rooms
  katholieken voor 1517 zijn slechts katholiek. Voor het schisma van 1054 slechts christelijk"): a work of an author
  who died before then, without a tradition or only "Roman Catholic", is "Catholic" or "Christian".
- Someone who changed church keeps every tradition PRDL gives; no work is sorted by when it was written.
"""
import re

REFORMED_SUBSETS = ("Anglican", "Puritan", "Arminian-Remonstrant")
CHRISTIAN, CATHOLIC = "Christian", "Catholic"
SCHISM, REFORMATION = 1054, 1517


def death_year(life: str) -> int | None:
    """The last year in an author's life ("c.1225-1274": 1274, "354-430": 430, "-1587": 1587); of several authors
    ("a; b") the first's; None without one."""
    years = re.findall(r"\d{3,4}", str(life or "").split("; ")[0])
    return int(years[-1]) if years else None


def site_tradition(trad: str, life: str) -> str:
    """trad as the site shows it: PRDL's, joined by ", " in its own order, by the rules above."""
    ts = [t.strip() for t in str(trad or "").split(",") if t.strip()]
    died = death_year(life)
    if died and died < REFORMATION and ts in ([], ["Roman Catholic"]):
        return CHRISTIAN if died < SCHISM else CATHOLIC
    if "Reformed" not in ts and any(t in REFORMED_SUBSETS for t in ts):
        ts = sorted(ts + ["Reformed"])
    return ", ".join(ts)
