"""make the synthetic change orders and their labels. seeded: same command, same documents.

six layouts of our own, written to cover what goes wrong on real paperwork: deducts in
parentheses, sums that do not add up, blank signature lines, scans whose ocr layer lies,
fields that simply are not there. the `sub` layout is kept out of the confidence fit: it
only shows up in the test split.

    python eval/synth.py            # writes samples/synthetic/ and eval/labels/synthetic.json
"""

from __future__ import annotations

import datetime as dt
import io
import json
import random
from decimal import Decimal
from pathlib import Path

from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
FONTS = {"sans": ("Helvetica", "Helvetica-Bold"), "serif": ("Times-Roman", "Times-Bold"), "mono": ("Courier", "Courier-Bold")}

PROJECTS = [
    "Harborview Elementary Roof Replacement", "Route 9 Culvert Rehabilitation", "Mesa Verde Clinic Tenant Improvement",
    "Riverside Library Renovation", "Pine Hollow Water Treatment Plant Upgrade", "Alder Street Reconstruction, Phase 2",
    "Northgate Transit Center Parking Structure", "Fairmount Middle School Gymnasium Addition",
    "Cedar Ridge Fire Station No. 4", "Lakeshore Community Center Expansion", "Old Mill Pedestrian Bridge",
    "Westfield Courthouse HVAC Replacement", "Ashby Avenue Sewer Main Replacement", "Tri-County Regional Airport Hangar 6",
    "Summit Park Senior Housing", "Bayfront Promenade Seawall Repair",
]
OWNERS = [
    "City of Marlow Public Works", "Lakeshore School District No. 12", "Tri-County Transit Authority",
    "Pine Hollow Water District", "Ashby County Facilities Department", "Summit Park Housing Authority",
    "Westfield County", "Bayfront Port Commission",
]
BUILDERS = [
    "Ortega & Sons Construction", "Brightline Builders, Inc.", "Northgate General Contractors LLC",
    "Keystone Civil Constructors", "Hartwell Building Group", "Two Rivers Construction Co.",
]
SUBS = ["Delmar Mechanical, Inc.", "Ironwood Electric LLC", "Castillo Drywall & Paint", "Summit Fire Protection Co."]
DESIGNERS = ["Hale + Okafor Architects", "Stratton Engineering Group", "Meridian Design Studio"]
PEOPLE = [
    "Dana Whitfield", "Luis Ortega", "Priya Raman", "Marcus Bell", "Elena Sokolova", "Tom Gallagher",
    "Nadia Haddad", "Victor Lindqvist", "Grace Okafor", "Samuel Pruitt", "Renee Castillo", "Owen Hartwell",
]
ADDS = [
    "Replace corroded steel lintels at the north elevation and repoint adjacent brick.",
    "Furnish and install additional 4-inch underslab drain line at gridlines C-4 to C-7 per RFI 112.",
    "Relocate two rooftop exhaust fans to clear the new skylight curb.",
    "Remove and dispose of an unforeseen buried concrete footing found during trench excavation.",
    "Upgrade the main switchboard from 1200A to 1600A as directed by the utility.",
    "Add fire-rated access doors at twelve shaft locations shown on ASI-09.",
    "Extend temporary shoring at the east retaining wall for an additional four weeks.",
    "Repair damaged subgrade and place 6 inches of additional aggregate base at the parking lot.",
    "Install owner-requested card readers at six exterior doors, including conduit and wiring.",
    "Reroute the storm drain around the existing duct bank conflict at station 12+40.",
    "Provide weekend overtime to recover schedule lost to the owner's late equipment delivery.",
    "Replace 180 linear feet of deteriorated curb and gutter along Alder Street.",
]
DEDUCTS = [
    "Delete the specified vinyl wall covering in corridors 201 through 214; paint instead.",
    "Credit for owner-furnished kitchen equipment removed from the contractor's scope.",
    "Omit the landscape irrigation controller upgrade; the existing controller is to remain.",
    "Substitute sheet vinyl for the specified terrazzo in the main lobby.",
]
SCOPES = ADDS + DEDUCTS
ITEMS = [
    ("Labor - carpenter", "hr", 78), ("Labor - laborer", "hr", 54), ("Labor - electrician", "hr", 96),
    ("Structural steel", "lb", 3), ("Ready-mix concrete", "cy", 185), ("Equipment - excavator", "day", 1150),
    ("Conduit and wire", "lf", 14), ("Gypsum board assembly", "sf", 9), ("Disposal fees", "ls", 640),
]

# id, how it is rendered, and what makes it special. everything else is drawn from the seed.
# renders: digital, scan (image only), scan_ocr (image + good text layer), scan_bad_ocr (text layer with a wrong digit), text
CASES = [
    ("A01", "form", "digital", {}),
    ("A02", "form", "digital", {"deduct": "parens", "days": 0, "unsigned": ["owner"], "requested_by": None}),
    ("A03", "form", "scan", {}),
    ("A04", "form", "scan_bad_ocr", {}),
    ("A05", "form", "digital", {"amount": 0, "contract_no": None, "project_no": True, "days": 14}),
    ("A06", "form", "digital", {"sum_typo": True, "review": True}),
    ("A07", "form", "scan", {"deduct": "parens", "days": "tbd", "unsigned": ["owner", "contractor", "architect"]}),
    ("A08", "form", "text", {"unsigned": ["owner", "contractor", "architect"]}),
    ("A09", "form", "digital", {"contract_date": True, "days_words": True, "days": 8}),
    ("A10", "form", "digital", {"stamp": "VOID", "unsigned": ["owner", "contractor", "architect"]}),
    ("B01", "letter", "digital", {"days_kind": "working", "days": 5, "unsigned": ["owner"]}),
    ("B02", "letter", "digital", {"deduct": "words", "contract_no": None, "days": None}),
    ("B03", "letter", "scan", {}),
    ("B04", "letter", "digital", {"date_fmt": "dmy_long", "days": 0}),
    ("B05", "letter", "digital", {"amount_words": True, "amount": 12500, "days": None, "requested_by": None}),
    ("B06", "letter", "text", {}),
    ("B07", "letter", "digital", {"proposal": True, "unsigned": ["owner"], "review": True,
                                  "unclear": ["change_order_number", "approval_status"]}),
    ("B08", "letter", "scan_ocr", {"deduct": "words"}),
    ("C01", "table", "digital", {"sums": False, "days": 3}),
    ("C02", "table", "digital", {"deduct": "parens", "sums": False, "days": "tbd", "unsigned": ["owner", "contractor"]}),
    ("C03", "table", "scan", {"sums": False}),
    ("C04", "table", "digital", {"second": True, "sums": False, "review": True}),
    ("C05", "table", "digital", {"sums": False, "requested_by": None, "contract_no": None, "days": None, "sigs": False,
                                 "status_line": "Approved"}),
    ("C06", "table", "digital", {"date_fmt": "us", "completion": True}),
    ("C07", "table", "scan_bad_ocr", {"sums": False}),
    ("C08", "table", "digital", {"sums": False, "clash": True, "review": True, "unclear": ["amount"]}),
    ("D01", "agency", "digital", {"days_kind": "working", "days": 10, "stamp": "APPROVED"}),
    ("D02", "agency", "digital", {"deduct": "column", "days": 0, "unsigned": ["owner", "contractor"]}),
    ("D03", "agency", "scan", {"days_kind": "working"}),
    ("D04", "agency", "scan_ocr", {"deduct": "column"}),
    ("D05", "agency", "digital", {"date": None}),
    ("D06", "agency", "digital", {"amount": None, "days": 15}),
    ("D07", "agency", "digital", {"not_a_co": True, "review": True}),
    ("D08", "agency", "digital", {"directive": True, "amount": None, "days": "tbd", "unsigned": ["contractor"], "review": True,
                                  "unclear": ["change_order_number", "amount", "approval_status"]}),
    ("E01", "email", "text", {"status_line": "approved"}),
    ("E02", "email", "text", {"deduct": "words", "days": None, "status_line": "pending"}),
    ("E03", "email", "text", {"stacked": True, "unsigned": ["owner", "contractor"], "unclear": ["approval_status"]}),
    ("E04", "email", "text", {"amount": None, "days": "tbd", "status_line": "pending"}),
    ("E05", "email", "text", {"plain": True, "unsigned": ["owner", "contractor"]}),
    ("E06", "email", "text", {"status_line": "rejected"}),
    ("E07", "email", "text", {"second": True, "review": True}),
    ("E08", "email", "text", {"contract_no": None, "requested_by": None, "date": None, "status_line": None}),
    ("F01", "sub", "digital", {}),
    ("F02", "sub", "digital", {"deduct": "column", "unsigned": ["other"]}),
    ("F03", "sub", "scan", {}),
    ("F04", "sub", "digital", {"days": None, "requested_by": None}),
    ("F05", "sub", "scan_ocr", {"unsigned": ["other"]}),
    ("F06", "sub", "digital", {"amount": 0, "days": 0}),
]


def usd(d: Decimal, style: str = "plain") -> str:
    s = f"${abs(d):,.2f}"
    return f"({s})" if style == "parens" else s


def long_date(d: dt.date) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def show_date(d: dt.date, fmt: str) -> str:
    if fmt == "us":
        return f"{d.month:02d}/{d.day:02d}/{d.year}"
    if fmt == "dmy_long":
        return f"{d.day} {d:%B} {d.year}"
    if fmt == "short":
        return f"{d:%b} {d.day}, {d.year}"
    return long_date(d)


def build(seed: int) -> list[dict]:
    """turn the case table into full documents: every value a layout needs, plus the truth."""
    out = []
    for n, (cid, layout, render, special) in enumerate(CASES):
        rng = random.Random(f"{seed}-{cid}")
        date = dt.date(2023, 1, 9) + dt.timedelta(days=rng.randrange(1350))
        amount = Decimal(rng.randrange(120_000, 48_000_000)) / 100
        sub = layout == "sub"
        c = {
            "id": cid, "layout": layout, "render": render, "font": rng.choice(list(FONTS)),
            "split": "test" if sub or int(cid[1:]) % 2 == 0 else "dev",
            "project": PROJECTS[n % len(PROJECTS)], "owner": rng.choice(OWNERS), "builder": rng.choice(BUILDERS),
            "sub": rng.choice(SUBS), "designer": rng.choice(DESIGNERS),
            "contract_no": rng.choice(["{y}-{a}", "C-{yy}-0{a}", "PW-{y}-0{b}", "{yy}-{a}-A"]).format(
                y=date.year - 1, yy=(date.year - 1) % 100, a=rng.randrange(101, 989), b=rng.randrange(11, 97)),
            "co_no": rng.choice(["{n}", "{n:03d}", "CO-{n:02d}"]).format(n=rng.randrange(1, 24)),
            "date": date, "date_fmt": "long", "contract_date": False,
            "requested_by": rng.choice(PEOPLE) + ", " + rng.choice(["Owner's Representative", "Facilities Manager", "Project Engineer"]),
            "description": None,
            "amount": amount, "deduct": None, "amount_words": False,
            "sums": True, "original": Decimal(rng.randrange(80, 4500)) * 10_000,
            "prior": Decimal(rng.randrange(-2_000_000, 6_000_000)) / 100, "sum_typo": False,
            "days": rng.choice([3, 5, 7, 10, 14, 21, 30, 45]), "days_kind": "calendar", "days_words": False, "completion": False,
            "sigs": True, "unsigned": [], "stamp": None, "status_line": None,
            "people": rng.sample(PEOPLE, 4), "rng": rng, "review": False, "unclear": [],
        }
        c.update(special)
        if c["deduct"] and c["amount"]:
            c["amount"] = -abs(c["amount"])
        if c["amount"] is not None:
            c["amount"] = Decimal(c["amount"])
        pool = DEDUCTS if c["deduct"] else ADDS
        c["description"] = pool[(n * 5 + 3) % len(pool)]
        if layout in ("sub", "email"):
            c["co_no"] = f"{rng.randrange(1, 24):02d}"  # "SCO # CO-07" would be silly
        c["before"] = c["original"] + c["prior"]
        c["after"] = c["before"] + (c["amount"] or 0) + (Decimal("1000") if c["sum_typo"] else 0)
        c["done_before"] = date + dt.timedelta(days=rng.randrange(60, 300))
        c["truth"] = truth(c)
        out.append(c)
    return out


def signers(c: dict) -> list[tuple[str, str, str]]:
    """(party, label on the page, printed name) for the signature blocks of this layout."""
    p = c["people"]
    if c["layout"] == "email":
        return [("owner", "Owner", p[1]), ("contractor", "Contractor", p[0])] if c.get("plain") or c.get("stacked") else []
    if not c["sigs"]:
        return []
    if c["layout"] == "letter":
        return [("contractor", c["builder"], p[0]), ("owner", "Accepted by Owner", p[1])]
    if c["layout"] == "agency":
        return [("engineer", "Recommended by: Resident Engineer", p[2]), ("contractor", "Accepted by: Contractor", p[0]),
                ("owner", "Approved by: Director of Public Works", p[1])]
    if c["layout"] == "sub":
        return [("contractor", "Contractor", p[0]), ("other", "Subcontractor", p[3])]
    if c["layout"] == "table":
        return [("owner", "Owner", p[1]), ("contractor", "Contractor", p[0])]
    return [("owner", "Owner", p[1]), ("contractor", "Contractor", p[0]), ("architect", "Architect", p[2])]


def truth(c: dict) -> dict:
    blocks = signers(c)
    signed = [party for party, _, _ in blocks if party not in c["unsigned"]]
    if c["stamp"] == "VOID" or c["status_line"] == "rejected":
        status = "rejected"
    elif blocks:
        # same definition the schema states: every block signed, and not just a lone contractor
        full = len(signed) == len(blocks) and (len(blocks) > 1 or blocks[0][0] == "owner")
        status = "approved" if full else "pending"
    else:
        status = c["status_line"].lower() if c["status_line"] else None
    days = c["days"]
    return {
        "project_name": c["project"],
        "contract_number": c["contract_no"],
        "change_order_number": c["co_no"],
        "date": c["date"].isoformat() if c["date"] else None,
        "requested_by": c["requested_by"],
        "description": c["description"],
        "amount": float(c["amount"]) if c["amount"] is not None else None,
        "schedule_impact_days": days if isinstance(days, int) else None,
        "approval_status": status,
    }


# ---- drawing --------------------------------------------------------------------


class Pen:
    """a canvas with a cursor. remembers every string it draws, for the ocr layer and the pasted version."""

    def __init__(self, path: Path, font: str):
        self.c = canvas.Canvas(str(path), pagesize=letter, invariant=1)
        self.regular, self.bold = FONTS[font]
        self.y = 742.0
        self.drawn: list[list[tuple[float, float, float, str]]] = [[]]

    def put(self, x: float, s: str, size: float = 10, bold: bool = False, right: bool = False) -> None:
        self.c.setFont(self.bold if bold else self.regular, size)
        (self.c.drawRightString if right else self.c.drawString)(x, self.y, s)
        self.drawn[-1].append((x - (self.c.stringWidth(s) if right else 0), self.y, size, s))

    def line(self, s: str = "", x: float = 72, size: float = 10, bold: bool = False, gap: float = 15) -> None:
        if s:
            self.put(x, s, size, bold)
        self.y -= gap

    def pair(self, label: str, value: str, x: float = 72, at: float = 110) -> None:
        self.put(x, label, bold=True)
        self.put(x + max(at, self.c.stringWidth(label, self.bold, 10) + 6), value)

    def para(self, s: str, x: float = 72, gap: float = 13) -> None:
        for row in simpleSplit(s, self.regular, 10, 540 - x):
            self.line(row, x, gap=gap)

    def rule(self, gap: float = 14) -> None:
        self.c.setLineWidth(0.6)
        self.c.line(72, self.y + 6, 540, self.y + 6)
        self.y -= gap

    def new_page(self) -> None:
        self.c.showPage()
        self.drawn.append([])
        self.y = 742.0

    def signature(self, x: float, label: str, name: str, signed: bool, date: str, rng: random.Random, width: float = 130) -> None:
        y = self.y
        self.c.setLineWidth(0.6)
        self.c.line(x, y, x + width, y)
        if signed:
            self.c.saveState()
            self.c.setStrokeColorRGB(0.08, 0.12, 0.5)
            self.c.setLineWidth(1.1)
            p = self.c.beginPath()
            p.moveTo(x + 4, y + 5)
            px, step = x + 4, (width - 20) / 7
            for _ in range(7):  # a scribble: ink, not text, so the text layer never sees it
                p.curveTo(px + step * 0.3, y + rng.uniform(9, 24), px + step * 0.6, y + rng.uniform(-5, 5),
                          px + step, y + rng.uniform(3, 13))
                px += step
            self.c.drawPath(p, stroke=1, fill=0)
            self.c.restoreState()
        self.y = y - 11
        self.put(x, label, size=8, bold=True)
        self.y = y - 21
        self.put(x, name, size=8)
        self.y = y - 31
        self.put(x, f"Date: {date if signed else '__________'}", size=8)
        self.y = y

    def stamp(self, word: str, x: float, y: float, sub: str = "") -> None:
        self.c.saveState()
        self.c.translate(x, y)
        self.c.rotate(12)
        self.c.setStrokeColorRGB(0.7, 0.05, 0.05)
        self.c.setFillColorRGB(0.7, 0.05, 0.05)
        self.c.setLineWidth(2)
        self.c.rect(-8, -8, 150, 44 if sub else 34, stroke=1, fill=0)
        self.c.setFont("Helvetica-Bold", 22)
        self.c.drawString(0, 12 if sub else 2, word)
        if sub:
            self.c.setFont("Helvetica", 8)
            self.c.drawString(0, 0, sub)
        self.c.restoreState()
        self.drawn[-1].append((x, y, 22, f"{word} {sub}".strip()))


def sign_row(pen: Pen, c: dict, xs: tuple[float, ...]) -> None:
    pen.y -= 28
    for x, (party, label, name), k in zip(xs, signers(c), range(9)):
        when = show_date(c["date"] + dt.timedelta(days=2 + 3 * k), "us") if c["date"] else show_date(dt.date(2025, 6, 2 + 3 * k), "us")
        pen.signature(x, label, name, party not in c["unsigned"], when, c["rng"])
    pen.y -= 46


def amount_phrase(c: dict) -> tuple[str, str]:
    """(wording, figure) for the line that states the change."""
    a = c["amount"]
    if a is None:
        return "Price for this change order: to be determined", ""
    if a == 0:
        return "This change order does not change the contract sum", "$0.00"
    if c.get("clash"):
        return "This change order increases the contract sum by", usd(a, "parens")
    verb = "decreases" if a < 0 else "increases"
    return f"This change order {verb} the contract sum by", usd(a, "parens" if c["deduct"] == "parens" else "plain")


def time_phrase(c: dict) -> str:
    d, kind = c["days"], c["days_kind"]
    if d is None:
        return ""
    if d == "tbd":
        return "Time impact of this change order: TBD"
    if d == 0:
        return "No change in contract time."
    count = f"{_words(d)} ({d})" if c["days_words"] else str(d)
    return f"This change order extends the contract time by {count} {kind} days."


def _words(n: int) -> str:
    ones = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen "
            "nineteen").split()
    tens = {2: "twenty", 3: "thirty", 4: "forty"}
    word = ones[n] if n < 20 else tens[n // 10] + ("-" + ones[n % 10] if n % 10 else "")
    return word.capitalize()


def sums_block(pen: Pen, c: dict, labels: tuple[str, str, str, str], x: float = 84, right: float = 520) -> None:
    for label, value in zip(labels, (usd(c["original"]), usd(c["prior"], "parens" if c["prior"] < 0 else "plain"), usd(c["before"]))):
        pen.put(x, label)
        pen.put(right, value, right=True)
        pen.y -= 15
    wording, figure = amount_phrase(c)
    pen.put(x, wording, bold=True)
    pen.put(right, figure, bold=True, right=True)
    pen.y -= 15
    pen.put(x, labels[3])
    pen.put(right, usd(c["after"]), right=True)
    pen.y -= 15


def draw_form(pen: Pen, c: dict) -> None:
    pen.put(306 - 62, "CHANGE ORDER", size=16, bold=True)
    pen.y -= 30
    for label, value in (("Project:", c["project"]), ("Owner:", c["owner"]), ("Contractor:", c["builder"])):
        pen.pair(label, value, at=82)
        pen.y -= 15
    pen.pair("Change Order No.:", c["co_no"])
    pen.pair("Date:", show_date(c["date"], c["date_fmt"]) if c["date"] else "", x=330, at=40)
    pen.y -= 15
    if c["contract_no"]:
        pen.pair("Contract No.:", c["contract_no"])
    if c.get("project_no"):
        pen.pair("Project No.:", f"{c['date'].year % 100}-{c['rng'].randrange(100, 999)}")
    if c["contract_date"]:
        pen.pair("Contract date:", long_date(c["date"] - dt.timedelta(days=c["rng"].randrange(200, 500))), x=330, at=40)
    pen.y -= 15
    if c["requested_by"]:
        pen.pair("Requested by:", c["requested_by"], at=82)
        pen.y -= 15
    pen.rule()
    pen.line("Description of change", bold=True)
    pen.para(c["description"])
    pen.y -= 6
    pen.rule()
    pen.line("Contract sum", bold=True)
    if c["sums"]:
        sums_block(pen, c, ("Original contract sum", "Net change by previous change orders",
                            "Contract sum before this change order", "New contract sum"))
    else:
        wording, figure = amount_phrase(c)
        pen.line(f"{wording} {figure}".strip(), x=84)
    pen.y -= 4
    pen.line("Contract time", bold=True)
    if time_phrase(c):
        pen.line(time_phrase(c), x=84)
    if c["completion"] and isinstance(c["days"], int):
        pen.line(f"Completion date before this change order: {long_date(c['done_before'])}", x=84)
        pen.line(f"Completion date after this change order: {long_date(c['done_before'] + dt.timedelta(days=c['days']))}", x=84)
    pen.rule()
    if c["sigs"]:
        pen.line("Signatures", bold=True)
        sign_row(pen, c, (72, 232, 392))
    if c["stamp"]:
        pen.stamp(c["stamp"], 330, 610)


def draw_letter(pen: Pen, c: dict) -> None:
    people = c["people"]
    pen.line(c["builder"], size=14, bold=True, gap=14)
    pen.line(f"{c['rng'].randrange(100, 9900)} Industrial Parkway  |  General Contractors", size=8, gap=30)
    pen.line(show_date(c["date"], c["date_fmt"]), gap=26)
    pen.line(c["owner"])
    pen.line(f"Attn: {people[1]}", gap=24)
    kind = "Change Order Request" if c.get("proposal") else "Change Order"
    pen.line(f"Re: {c['project']} - {kind} No. {c['co_no']}", bold=True)
    if c["contract_no"]:
        pen.line(f"Contract No. {c['contract_no']}", x=92, bold=True)
    pen.y -= 10
    pen.line(f"Dear {people[1].split()[0]},", gap=20)
    opener = ("we have priced the following change to the work:" if not c.get("proposal")
              else "we propose the following change to the work for your review:")
    pen.para(f"As requested by {c['requested_by']}, {opener}" if c["requested_by"] else opener.capitalize())
    pen.y -= 8
    pen.para(c["description"], x=92)
    pen.y -= 8
    a = c["amount"]
    if c["amount_words"]:
        money = f"The price for this change is {_dollars(a)} ({usd(a)}), to be added to the contract sum."
    elif a < 0:
        money = f"This change is a credit of {usd(a)} to the contract sum."
    else:
        money = f"This change adds {usd(a)} to the contract sum."
    d = c["days"]
    if d == 0:
        money += " It does not change the contract time."
    elif isinstance(d, int):
        money += f" It extends the contract time by {d} {c['days_kind']} days."
    pen.para(money)
    pen.y -= 8
    pen.para("Please sign below to confirm acceptance of this change order." if not c.get("proposal")
             else "If this proposal is acceptable, please sign below and we will issue the change order.")
    pen.y -= 10
    pen.line("Sincerely,", gap=34)
    (p1, label1, name1), (p2, label2, name2) = signers(c)
    pen.signature(72, f"{name1}, Project Manager", label1, p1 not in c["unsigned"], show_date(c["date"], "us"), c["rng"], width=170)
    pen.y -= 78
    pen.signature(72, label2, name2, p2 not in c["unsigned"], show_date(c["date"] + dt.timedelta(days=6), "us"), c["rng"], width=170)


def _dollars(a: Decimal) -> str:
    n = int(abs(a))
    thousands, rest = divmod(n, 1000)
    parts = []
    if thousands:
        parts.append(f"{_hundreds(thousands)} Thousand")
    if rest:
        parts.append(_hundreds(rest))
    return " ".join(parts) + " Dollars"


def _hundreds(n: int) -> str:
    h, r = divmod(n, 100)
    tens = {2: "Twenty", 3: "Thirty", 4: "Forty", 5: "Fifty", 6: "Sixty", 7: "Seventy", 8: "Eighty", 9: "Ninety"}
    words = [f"{_words(h)} Hundred"] if h else []
    if r:
        words.append(_words(r) if r < 20 else tens[r // 10] + ("-" + _words(r % 10).lower() if r % 10 else ""))
    return " ".join(words)


def table_rows(c: dict) -> list[tuple[str, int, str, Decimal, Decimal]]:
    """line items that add up, with markup, to exactly the change order amount."""
    rng, total = c["rng"], abs(c["amount"])
    subtotal = (total / Decimal("1.15")).quantize(Decimal("0.01"))
    c["markup"] = total - subtotal
    rows, left = [], subtotal
    for name, unit, price in rng.sample(ITEMS, 3):
        if price * 2 > left:
            continue
        qty = max(1, int(left / 4 / price))
        amount = Decimal(qty * price)
        rows.append((name, qty, unit, Decimal(price), amount))
        left -= amount
    rows.append(("Miscellaneous materials", 1, "ls", left, left))
    c["subtotal"] = subtotal
    return rows


def draw_table(pen: Pen, c: dict, second: bool = False) -> None:
    neg = c["amount"] < 0
    style = "parens" if neg else "plain"
    pen.put(72, c["builder"], size=13, bold=True)
    pen.put(540, "CHANGE ORDER", size=13, bold=True, right=True)
    pen.y -= 16
    pen.put(540, f"No. {c['co_no'] if not second else c['co_no'] + '-B'}", bold=True, right=True)
    pen.y -= 22
    pen.pair("Job:", c["project"], at=40)
    pen.pair("Date:", show_date(c["date"], c["date_fmt"]), x=400, at=40)
    pen.y -= 15
    if c["contract_no"]:
        pen.pair("Contract No.:", c["contract_no"], at=82)
        pen.y -= 15
    if c["requested_by"]:
        pen.pair("Requested by:", c["requested_by"], at=82)
        pen.y -= 15
    if c["status_line"]:
        pen.pair("Status:", c["status_line"], at=44)
        pen.y -= 15
    pen.y -= 4
    pen.line("Scope of change:", bold=True)
    pen.para(c["description"] if not second else SCOPES[(SCOPES.index(c["description"]) + 7) % len(SCOPES)])
    pen.y -= 8
    cols = (72, 104, 300, 340, 440, 540)
    for x, head in zip(cols, ("Item", "Description", "Qty", "Unit", "Unit price", "Amount")):
        pen.put(x, head, size=9, bold=True, right=x > 400)
    pen.y -= 12
    pen.rule(gap=10)
    for i, (name, qty, unit, price, amount) in enumerate(table_rows(c), 1):
        for x, cell in zip(cols, (str(i), name, str(qty), unit, usd(price), usd(amount, style))):
            pen.put(x, cell, size=9, right=x > 400)
        pen.y -= 14
    pen.rule(gap=12)
    for label, value in (("Subtotal", c["subtotal"]), ("Overhead and profit (15%)", c["markup"])):
        pen.put(440, label, size=9, right=True)
        pen.put(540, usd(value, style), size=9, right=True)
        pen.y -= 14
    total = "TOTAL THIS CHANGE ORDER (ADD)" if c.get("clash") else f"TOTAL THIS CHANGE ORDER ({'DEDUCT' if neg else 'ADD'})"
    pen.put(440, total, bold=True, right=True)
    pen.put(540, usd(c["amount"], "parens" if neg or c.get("clash") else "plain"), bold=True, right=True)
    pen.y -= 24
    if c["sums"]:
        sums_block(pen, c, ("Original contract amount", "Previous change orders", "Contract amount to date", "Revised contract amount"),
                   x=72, right=540)
        pen.y -= 6
    d = c["days"]
    if d == "tbd":
        pen.line("Schedule: time extension TBD pending material lead times.")
    elif isinstance(d, int):
        pen.line(f"Schedule: add {d} {c['days_kind']} days." if d else "Schedule: no change.")
    if c["completion"] and isinstance(d, int):
        pen.line(f"Completion date changes from {show_date(c['done_before'], 'us')} to "
                 f"{show_date(c['done_before'] + dt.timedelta(days=d), 'us')}.")
    if c["sigs"]:
        pen.y -= 6
        pen.line("Approved:", bold=True)
        sign_row(pen, c, (72, 300))


def draw_agency(pen: Pen, c: dict) -> None:
    agency = c["owner"].upper()
    for s, size in ((agency, 12), ("DEPARTMENT OF PUBLIC WORKS", 10)):
        pen.put(306 - pen.c.stringWidth(s, pen.bold, size) / 2, s, size=size, bold=True)
        pen.y -= 15
    title = {"not_a_co": "REQUEST FOR INFORMATION", "directive": "CONSTRUCTION CHANGE DIRECTIVE"}
    head = next((t for k, t in title.items() if c.get(k)), "CONTRACT CHANGE ORDER")
    pen.put(306 - pen.c.stringWidth(head, pen.bold, 14) / 2, head, size=14, bold=True)
    pen.y -= 28
    number = "RFI No.:" if c.get("not_a_co") else "Directive No.:" if c.get("directive") else "Change Order No.:"
    pen.pair("Contract No.:", c["contract_no"], at=84)
    pen.pair(number, c["co_no"], x=340, at=104)
    pen.y -= 15
    pen.pair("Federal Aid Project No.:", f"STP-{c['rng'].randrange(1000, 9999)}({c['rng'].randrange(10, 99):03d})", at=138)
    pen.pair("Sheet:", "1 of 1", x=340, at=104)
    pen.y -= 15
    pen.pair("Project:", c["project"], at=84)
    pen.y -= 15
    pen.pair("To:", f"{c['builder']}, Contractor", at=84)
    if c["date"]:
        pen.pair("Date issued:", show_date(c["date"], "us"), x=340, at=104)
    pen.y -= 15
    if c["requested_by"]:
        pen.pair("Initiated by:", c["requested_by"], at=84)
        pen.y -= 15
    pen.rule()
    if c.get("not_a_co"):
        pen.para("The contractor requests clarification of the following before proceeding with the work:")
        pen.para(c["description"].rstrip(".") + ": please confirm the detail to be used and whether it affects cost.", x=92)
        pen.y -= 8
        pen.line("Response required by: " + show_date(c["date"] + dt.timedelta(days=7), "us"))
        pen.line("This request does not authorize any change in contract price or time.")
        return
    pen.para("You are directed to make the following change in the work under this contract:" if not c.get("directive")
             else "You are directed to proceed immediately with the following change. "
                  "Price and time will be settled by a later change order:")
    pen.y -= 4
    pen.para(c["description"], x=92)
    pen.y -= 8
    a = c["amount"]
    pen.line("Estimated cost of this change order:", bold=True)
    if a is None:
        pen.put(92, "To be determined (force account)" if not c.get("directive") else "Not to exceed $25,000.00 pending final pricing")
    else:
        pen.put(92, f"Increase $ {abs(a):,.2f}" if a >= 0 else "Increase $ ________")
        pen.put(300, f"Decrease $ {abs(a):,.2f}" if a < 0 else "Decrease $ ________")
    pen.y -= 18
    d = c["days"]
    time = "To be determined" if d == "tbd" else "None" if d == 0 else f"{d} {c['days_kind']} days added" if isinstance(d, int) else ""
    if time:
        pen.pair("Time adjustment:", time, at=208)
        pen.y -= 15
    if c["sums"] and a is not None:
        for label, value in (("Original contract amount:", c["original"]), ("Amount of previous change orders:", c["prior"]),
                             ("Revised contract amount:", c["after"])):
            pen.pair(label, usd(value, "parens" if value < 0 else "plain"), at=208)
            pen.y -= 15
    pen.rule()
    sign_row(pen, c, (72, 232, 392))
    if c["stamp"]:
        pen.stamp(c["stamp"], 380, 230, sub=show_date(c["date"] + dt.timedelta(days=9), "us"))


def draw_sub(pen: Pen, c: dict) -> None:
    pen.put(72, "SUBCONTRACT CHANGE ORDER", size=14, bold=True)
    pen.put(540, f"SCO # {c['co_no']}", size=12, bold=True, right=True)
    pen.y -= 22
    pen.line(f"{c['builder']} (Contractor)")
    pen.pair("Subcontractor:", c["sub"], at=86)
    pen.pair("Issued:", show_date(c["date"], "short"), x=400, at=46)
    pen.y -= 15
    pen.pair("Job:", c["project"], at=86)
    pen.y -= 15
    pen.pair("Job No.:", str(c["rng"].randrange(1800, 2900)), at=86)
    pen.y -= 15
    pen.pair("Subcontract No.:", c["contract_no"], at=86)
    pen.y -= 15
    if c["requested_by"]:
        pen.pair("Change requested by:", c["requested_by"], at=112)
        pen.y -= 15
    pen.rule()
    pen.line("Change in scope:", bold=True)
    pen.para(c["description"])
    pen.y -= 10
    a = c["amount"]
    pen.put(400, "Add", bold=True, right=True)
    pen.put(520, "Deduct", bold=True, right=True)
    pen.y -= 15
    pen.put(72, "Change to subcontract price")
    if a == 0:
        pen.put(400, "$0.00", right=True)
        pen.put(520, "$0.00", right=True)
    else:
        pen.put(400 if a > 0 else 520, usd(a), right=True)
    pen.y -= 15
    for label, value in (("Previous subcontract price", c["before"]), ("Revised subcontract price", c["after"])):
        pen.put(72, label)
        pen.put(400, usd(value), right=True)
        pen.y -= 15
    d = c["days"]
    if isinstance(d, int):
        pen.y -= 4
        pen.line(f"Change to subcontract time: {d} {c['days_kind']} days" if d else "Change to subcontract time: none")
    pen.rule()
    sign_row(pen, c, (72, 300))


def email_text(c: dict) -> str:
    people, a, d = c["people"], c["amount"], c["days"]
    when = show_date(c["date"], "us") if c["date"] else None
    if c.get("plain"):
        return "\n".join([
            "CHANGE ORDER SUMMARY", "", f"Project: {c['project']}", f"Contract No.: {c['contract_no']}",
            f"Change Order No.: {c['co_no']}", f"Date: {when}", f"Requested by: {c['requested_by']}", "",
            f"Description: {c['description']}", "", f"Change order amount: {usd(a)} (add)",
            f"Time extension: {d} calendar days", "", "Owner: ____________________", "Contractor: ____________________", "",
        ])
    if c.get("stacked"):
        # what a form looks like after copy and paste: labels in one block, values in another
        labels = ["Project", "Contract No.", "Change Order No.", "Date", "Requested by", "Description of change",
                  "Amount of this change order (add)", "Time extension"]
        values = [c["project"], c["contract_no"], c["co_no"], when, c["requested_by"], c["description"], usd(a), f"{d} calendar days"]
        return "CHANGE ORDER\n\n" + "\n".join(labels) + "\n\n" + "\n".join(values) + "\n\nOwner signature\n\nContractor signature\n"
    money = ("Pricing to follow once the supplier confirms." if a is None
             else f"That's a credit back to the owner of {usd(a)}." if a < 0 else f"Total add is {usd(a)}.")
    time = ("Schedule impact still TBD." if d == "tbd" else "" if d is None else "No time extension." if d == 0
            else f"We'll need {d} more calendar days.")
    status = {"approved": f"{people[1].split()[0]} approved it on the phone this morning, so consider it approved.",
              "pending": "Still pending owner sign-off.",
              "rejected": f"Heads up: the owner rejected this change order{' on ' + when if when else ''} - "
                          "we need to resubmit with backup.",
              None: ""}[c["status_line"]]
    lines = [
        f"From: {people[0]} <{people[0].split()[0].lower()}@{c['builder'].split()[0].lower()}-build.example>",
        f"To: {people[1]}", f"Subject: FW: {c['project']} - CO #{c['co_no']}", "", f"{people[1].split()[0]},", "",
        f"Forwarding the details on change order #{c['co_no']}" + (f", dated {when}" if when else "") + f", for {c['project']}"
        + (f" (contract {c['contract_no']})" if c["contract_no"] else "") + ".",
    ]
    if c["requested_by"]:
        lines.append(f"Requested by: {c['requested_by']}")
    lines += ["", f"Scope: {c['description']}", "", " ".join(x for x in (money, time) if x), status, ""]
    if c.get("second"):
        lines += [f"Also attaching change order #{int(''.join(ch for ch in c['co_no'] if ch.isdigit())) + 1}: "
                  f"{SCOPES[(SCOPES.index(c['description']) + 5) % len(SCOPES)]} Total add is {usd(abs(a) / 2)}.", ""]
    lines += ["Thanks,", people[0], c["builder"], "", "> -----Original Message-----",
              f"> Can you send me the numbers for the {c['project']} change? Need it for the board packet."]
    return "\n".join(lines) + "\n"


DRAW = {"form": draw_form, "letter": draw_letter, "table": draw_table, "agency": draw_agency, "sub": draw_sub}


# ---- output ---------------------------------------------------------------------


def wrong_digit(s: str, rng: random.Random) -> str:
    """swap one digit for a lookalike, the way ocr does."""
    swaps = {"3": "8", "8": "3", "1": "7", "7": "1", "5": "6", "6": "5", "0": "9", "9": "0", "4": "9", "2": "7"}
    spots = [i for i, ch in enumerate(s) if ch.isdigit()]
    i = rng.choice(spots[: max(1, len(spots) - 2)])  # not the cents
    return s[:i] + swaps[s[i]] + s[i + 1 :]


def as_scan(pdf: Path, out: Path, drawn: list, c: dict) -> None:
    """print it, scan it: a slightly crooked, noisy picture of every page, with or without a text layer."""
    import pypdfium2 as pdfium

    rng = c["rng"]
    src = pdfium.PdfDocument(str(pdf))
    target = usd(c["amount"]) if c["amount"] else None
    cv = canvas.Canvas(str(out), pagesize=letter, invariant=1)
    for i, strings in enumerate(drawn):
        img = src[i].render(scale=150 / 72).to_pil().convert("L")
        img = img.rotate(rng.uniform(-0.9, 0.9), resample=Image.Resampling.BICUBIC, fillcolor=255)
        img = img.filter(ImageFilter.GaussianBlur(0.6))
        grain = Image.frombytes("L", img.size, rng.randbytes(img.width * img.height))
        img = Image.blend(img, grain, 0.07)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=60)
        buf.seek(0)
        cv.drawImage(ImageReader(buf), 0, 0, width=612, height=792)
        if c["render"] != "scan":
            hit = False
            for x, y, size, s in strings:
                if c["render"] == "scan_bad_ocr" and target and target[1:] in s and not hit:
                    c["ocr_amount"] = wrong_digit(target[1:], rng)
                    s, hit = s.replace(target[1:], c["ocr_amount"]), True
                t = cv.beginText(x, y)
                t.setTextRenderMode(3)  # invisible, like the layer an ocr tool leaves behind
                t.setFont("Helvetica", size)
                t.textLine(s)
                cv.drawText(t)
        cv.showPage()
    cv.save()
    src.close()


def write(c: dict, out: Path) -> Path:
    name = f"{c['id']}_{c['layout']}"
    if c["layout"] == "email":
        path = out / f"{name}.txt"
        path.write_text(email_text(c))
        return path
    path = out / f"{name}.pdf"
    tmp = out / f".{name}.tmp.pdf"
    pen = Pen(path if c["render"] == "digital" else tmp, c["font"])
    DRAW[c["layout"]](pen, c)
    if c.get("second"):
        pen.new_page()
        draw_table(pen, c, second=True)
    pen.c.showPage()
    pen.c.save()
    c["drawn"] = pen.drawn
    if c["render"] == "text":
        # copy and paste: every string on its own line, in the order it was drawn
        tmp.unlink()
        path = out / f"{name}.txt"
        rows = [s for page in pen.drawn for _, _, _, s in page]
        sig = [f"{label}: {'/s/ ' + who if party not in c['unsigned'] else '____________________'}" for party, label, who in signers(c)]
        path.write_text("\n".join(rows[: len(rows) - 3 * len(sig)] + sig) + "\n")
    elif c["render"] != "digital":
        as_scan(tmp, path, pen.drawn, c)
        tmp.unlink()
    return path


def label(c: dict, path: Path) -> dict:
    traits = sorted(k for k in ("deduct", "sum_typo", "clash", "second", "not_a_co", "directive", "proposal", "stamp",
                                "status_line", "amount_words", "days_words", "stacked", "project_no") if c.get(k))
    return {
        "file": path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path), "source": "synthetic",
        "split": c["split"], "layout": c["layout"],
        "render": c["render"], "traits": traits, "checked": True, "review": c["review"],
        "unclear": list(c["unclear"]) + (list(c["truth"]) if c.get("not_a_co") else []),
        "expect": c["truth"],
    }


def main() -> None:
    out, truth = ROOT / "samples" / "synthetic", ROOT / "eval" / "labels" / "synthetic.json"
    out.mkdir(parents=True, exist_ok=True)
    labels = {c["id"]: label(c, write(c, out)) for c in build(7)}
    truth.write_text(json.dumps(labels, indent=2) + "\n")
    print(f"{len(labels)} documents in {out.relative_to(ROOT)}, labels in {truth.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
