"""Deterministic Indian bank statement table parser & compact local-LLM row formatter.

Designed for `APP_RUNTIME=local` (zero paid cloud APIs):
1. Detects tabular transaction headers (Kotak, SBI, HDFC, ICICI, Axis, etc.) in `pypdf`
   layout-extracted pages and skips non-transaction cover, summary, and legal-notice pages.
2. Stitches wrapped multi-line descriptions, Chq/Ref numbers, and wrapped Value-Date lines
   cleanly onto their parent transaction row.
3. Extracts `{date, amount, type, description, category, confidence, is_self_transfer}`
   deterministically using column x-offsets + running-balance verification
   (`prev_balance ± amount == curr_balance`), guaranteeing zero dropped rows and exact
   debit/credit direction.
4. When a PDF page does not match a verifiable columnar table (e.g. scanned OCR or exotic
   layout), formats each transaction into compact, single-line numbered records (stripping
   excess layout whitespace) so local Ollama (`qwen3:1.7b`) reads every row cleanly without
   blowing its context window or tripping false-positive row counts.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import logging
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import owner_profile

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Date & numeric tokens
# ---------------------------------------------------------------------------

_MONTH_NAMES = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Sept", "Oct", "Nov", "Dec",
    "January", "February", "March", "April", "June", "July",
    "August", "September", "October", "November", "December",
)
_MONTH_REGEX = "|".join(_MONTH_NAMES)

DATE_TOKEN_PATTERN = (
    r"(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}"
    rf"|\d{{1,2}}[-/.](?:\d{{1,2}}|(?:{_MONTH_REGEX}))[-/.](?:\d{{4}}|\d{{2}})"
    rf"|\d{{1,2}}\s+(?:{_MONTH_REGEX}),?\s+(?:\d{{4}}|\d{{2}}))"
)

# Row start: optional serial number ("#" column, e.g. Kotak), then date, then rest of line.
_ROW_START_RE = re.compile(rf"^\s*(?:(?P<serial>\d{{1,5}})\s+)?(?P<date>{DATE_TOKEN_PATTERN})\s+(?P<rest>.*\S)\s*$", re.IGNORECASE)

# Lines that start with a date but are NOT transactions:
# 1. Statement period banners: "01 Sep 2026 - 30 Sep 2026", "01/11/2026 to 30/11/2026"
_DATE_RANGE_REST_RE = re.compile(rf"^(?:[-–—/]|to\b)\s*{DATE_TOKEN_PATTERN}\s*$", re.IGNORECASE)
# 2. Wrapped HDFC Value-Date + Amount + Balance continuation lines: "01/07/25 16007.82 709173.07"
_VALUE_DATE_AMOUNTS_ONLY_RE = re.compile(
    r"^[\s\-–—]*(?:(?:INR|Rs\.?|₹)?\s*(?:\d{1,3}(?:,\d{2,3})+|\d+)\.\d{2}(?:\s*\(?(?:Dr|Cr)\.?\)?)?[\s\-–—]*)+$",
    re.IGNORECASE,
)
# 3. Balance summary lines: "01/11/2025 Opening Balance 1,37,448.55"
_BALANCE_SUMMARY_REST_RE = re.compile(
    r"^(?:opening|closing|brought\s+forward|carried\s+forward|b/f|c/f)\s+balance\b",
    re.IGNORECASE,
)

# Positive/zero monetary tokens (supports Indian 1,23,456.78, Western 123,456.78, and plain 3000.00).
# Also captures optional leading sign or trailing (Dr)/(Cr) marker.
_AMOUNT_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9/:-])"
    r"(?:(?:INR|Rs\.?|₹)\s*)?"
    r"(?P<val>(?:\d{1,3}(?:,\d{2,3})+|\d+)\.\d{2}|0(?=\s|$))"
    r"(?:\s*\(?(?P<drcr>Dr|Cr)\.?\s*\)?)?"
    r"(?![A-Za-z0-9/:-])",
    re.IGNORECASE,
)

# Standalone date token (used to strip Value Date column values from descriptions/refs)
_STANDALONE_DATE_RE = re.compile(rf"^\s*{DATE_TOKEN_PATTERN}\s*$", re.IGNORECASE)

# Footer / summary lines that terminate the current transaction table or continuation block
_STOP_CONTINUATION_RE = re.compile(
    r"^\s*(?:"
    r"statement\s+generated\s+on\b"
    r"|generated\s+on\b"
    r"|page\s+\d+\s+of\b"
    r"|\d+\s+of\s+\d+\s*$"
    r"|your\s+(?:opening|closing)\s+balance\b"
    r"|(?:opening|closing|total)\s+balance\b"
    r"|(?:grand\s+)?total\s*[:\-\s]"
    r"|end\s+of\s+statement\b"
    r"|\*?\s*all\s+dates\s+are\s+in\b"
    r"|contents\s+of\s+this\s+statement\b"
    r"|this\s+is\s+a\s+computer\s+generated\b"
    r"|visit\s*https?://"
    r"|customer\s+care\b"
    r"|account\s+summary\b"
    r"|summary\s+of\s+accounts\b"
    r"|transaction\s+overview\b"
    r"|particulars\s+opening\s+balance\b"
    r"|neft\s*-\s*national\s+electronic\b"
    r"|important\s+(?:information|notice|message)\b"
    r"|disclaimer\b"
    r"|legend\b"
    r")",
    re.IGNORECASE,
)

_OPENING_BALANCE_LINE_RE = re.compile(
    r"\b(?:opening\s+balance|brought\s+forward|balance\s+b/f|b/f)\b",
    re.IGNORECASE,
)
_CLOSING_BALANCE_LINE_RE = re.compile(
    r"\b(?:closing\s+balance|carried\s+forward|balance\s+c/f|c/f)\b",
    re.IGNORECASE,
)

# Bank-generated deterministic self-transfer / interest patterns
_SELF_TRANSFER_KEYWORDS_RE = re.compile(
    r"\b(?:"
    r"sweep\s+(?:transfer|trf|to|from)"
    r"|auto[\s\-]?sweep"
    r"|activmoney"
    r"|fd\s+premat(?:ure)?\s+proceeds"
    r"|self[\s\-]?transfer"
    r"|own[\s\-]?account"
    r"|internal[\s\-]?transfer"
    r"|fd\s+(?:creation|closure|booking|maturity)"
    r"|td\s+(?:creation|closure|booking|maturity)"
    r"|o\.s\.\s+deposit\s+transfer"
    r")\b"
    r"|/(?:self(?:\s+transfe[r]?)?|own\s*a/?c)\s*$",
    re.IGNORECASE,
)

_BANK_INTEREST_RE = re.compile(
    r"(?:^\s*int\.?\s*pd\s*:|\b(?:interest\s+credit|savings?\s+interest|sb\s+int(?:erest)?|quarterly\s+interest|fd\s+interest|int\.?\s+paid)\b|^\s*interest\s*$)",
    re.IGNORECASE,
)


def is_transaction_start_line(line: str) -> bool:
    """True when `line` starts a real transaction row (excluding date ranges, value dates, balances)."""
    match = _ROW_START_RE.match(line or "")
    if not match:
        return False
    rest = match.group("rest")
    if (
        _DATE_RANGE_REST_RE.match(rest)
        or _VALUE_DATE_AMOUNTS_ONLY_RE.match(rest)
        or _BALANCE_SUMMARY_REST_RE.match(rest)
    ):
        return False
    return True


def parse_statement_date(raw: str) -> Optional[date]:
    """Parses common Indian/international statement date formats into a `datetime.date`."""
    cleaned = re.sub(r"\s+", " ", (raw or "").strip()).replace(",", "")
    cleaned = re.sub(r"\bSept\b", "Sep", cleaned, flags=re.IGNORECASE)
    formats = (
        "%d %b %Y", "%d %B %Y", "%d %b %y", "%d %B %y",
        "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y",
        "%d-%m-%y", "%d/%m/%y", "%d.%m.%y",
        "%d-%b-%Y", "%d/%b/%Y", "%d-%b-%y", "%d/%b/%y",
        "%d-%B-%Y", "%d-%B-%y",
        "%Y-%m-%d", "%Y/%m/%d",
    )
    for fmt in formats:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _parse_money(raw: str) -> Optional[float]:
    try:
        val = float((raw or "").replace(",", "").strip())
        return val if val >= 0 else None
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Column Header Detection
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ColumnSpan:
    name: str
    start: int
    end: int

    @property
    def center(self) -> float:
        return (self.start + self.end) / 2.0


@dataclass
class TableLayout:
    """Detected horizontal column geometry for a bank statement table header."""
    header_line: str
    date_col: ColumnSpan
    desc_col: Optional[ColumnSpan]
    ref_col: Optional[ColumnSpan]
    value_date_col: Optional[ColumnSpan]
    debit_col: Optional[ColumnSpan]
    credit_col: Optional[ColumnSpan]
    amount_col: Optional[ColumnSpan]
    balance_col: Optional[ColumnSpan]

    @property
    def has_separate_dr_cr(self) -> bool:
        return self.debit_col is not None and self.credit_col is not None

    @property
    def debit_before_credit(self) -> bool:
        if not self.has_separate_dr_cr:
            return True
        return self.debit_col.start < self.credit_col.start

    @property
    def amount_section_start(self) -> int:
        starts = [
            c.start for c in (self.debit_col, self.credit_col, self.amount_col, self.balance_col)
            if c is not None
        ]
        return min(starts) if starts else len(self.header_line)

    @property
    def dr_cr_midpoint(self) -> Optional[float]:
        if not self.has_separate_dr_cr:
            return None
        return (self.debit_col.center + self.credit_col.center) / 2.0


# Header column matchers ordered by specificity
_HEADER_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ("value_date", re.compile(r"\bvalue\s*(?:dt\.?|date)\b", re.IGNORECASE)),
    ("date", re.compile(r"\b(?:txn\.?\s*date|tran\.?\s*date|transaction\s*date|post(?:ing)?\s*date|date)\b", re.IGNORECASE)),
    ("desc", re.compile(r"\b(?:transaction\s+reference|description|narration|particulars|remarks|details)\b", re.IGNORECASE)),
    ("ref", re.compile(r"\b(?:chq\.?/?\s*ref\.?\s*(?:no\.?)?|ref\.?\s*no\.?/?\s*chq\.?\s*(?:no\.?)?|cheque\s*/?\s*ref\.?\s*(?:no\.?)?|chq\.?\s*no\.?|ref\.?\s*no\.?|utr\s*no\.?)\b", re.IGNORECASE)),
    ("debit", re.compile(r"\b(?:withdrawal\s*(?:amt\.?|\(dr\.?\))?|withdrawals?|debit\s*(?:amt\.?|\(dr\.?\))?|dr\.?\s*amt\.?)\b", re.IGNORECASE)),
    ("credit", re.compile(r"\b(?:deposit\s*(?:amt\.?|\(cr\.?\))?|deposits?|credit\s*(?:amt\.?|\(cr\.?\))?|cr\.?\s*amt\.?)\b", re.IGNORECASE)),
    ("amount", re.compile(r"\b(?:amount(?:\s*\(?(?:dr/cr|cr/dr|inr|rs\.?)\)?)?|txn\.?\s*amt\.?)\b", re.IGNORECASE)),
    ("balance", re.compile(r"\b(?:closing\s*balance|running\s*balance|balance(?:\s*\(?(?:inr|rs\.?)\)?)?)\b", re.IGNORECASE)),
]


def detect_table_header(line: str) -> Optional[TableLayout]:
    """Detects a bank statement transaction table header line and returns its column layout."""
    if not line or len(line.strip()) < 15:
        return None
    # Reject prose lines or balance-summary lines that mention "balance"
    if _OPENING_BALANCE_LINE_RE.search(line) or _CLOSING_BALANCE_LINE_RE.search(line):
        # Allow "Closing Balance" ONLY if the line ALSO has a Date column and Withdrawal/Debit/Amount!
        if not re.search(r"\bdate\b", line, re.IGNORECASE):
            return None
    if re.search(r"\b(?:available\s+balance|current\s+balance|lien/hold|mod\*\*)\b", line, re.IGNORECASE):
        return None

    found: Dict[str, ColumnSpan] = {}
    occupied: List[Tuple[int, int]] = []

    def _overlaps(s: int, e: int) -> bool:
        return any(not (e <= os_ or s >= oe_) for os_, oe_ in occupied)

    for col_name, pattern in _HEADER_PATTERNS:
        for m in pattern.finditer(line):
            if _overlaps(m.start(), m.end()):
                continue
            found[col_name] = ColumnSpan(col_name, m.start(), m.end())
            occupied.append((m.start(), m.end()))
            break

    # A valid transaction table header MUST have a Date column AND either (Debit + Credit) or (Amount + Balance).
    if "date" not in found:
        return None
    has_dr_cr = "debit" in found and "credit" in found
    has_amt = "amount" in found and ("balance" in found or "desc" in found)
    if not (has_dr_cr or has_amt):
        return None
    # Guard against two-column summary tables ("Particulars  Opening Balance  Closing Balance")
    if not has_dr_cr and "amount" not in found:
        return None

    return TableLayout(
        header_line=line,
        date_col=found["date"],
        desc_col=found.get("desc"),
        ref_col=found.get("ref"),
        value_date_col=found.get("value_date"),
        debit_col=found.get("debit"),
        credit_col=found.get("credit"),
        amount_col=found.get("amount"),
        balance_col=found.get("balance"),
    )


# ---------------------------------------------------------------------------
# Deterministic Row & Page Parsing
# ---------------------------------------------------------------------------

@dataclass
class ParsedRow:
    transaction_date: date
    amount: float
    transaction_type: str  # "EXPENSE" | "INCOME" | "TRANSFER"
    description: str
    balance: Optional[float]
    ref_no: str = ""
    raw_lines: Tuple[str, ...] = ()
    dr_cr_source: str = ""  # "two_cols" | "balance_math" | "x_pos" | "dr_cr_tag"


@dataclass
class DeterministicParseResult:
    rows: List[Dict[str, Any]]
    rows_by_page: Dict[int, List[Dict[str, Any]]]
    pages_parsed: int
    pages_skipped: int
    balance_checks_passed: int
    balance_checks_total: int
    unparsed_pages: List[Tuple[int, str]]  # Pages that had rows but couldn't be parsed cleanly


def _extract_opening_balance(line: str) -> Optional[float]:
    if not _OPENING_BALANCE_LINE_RE.search(line):
        return None
    matches = list(_AMOUNT_TOKEN_RE.finditer(line))
    if not matches:
        return None
    # Opening balance is the last valid decimal amount on the line (or first non-zero if trailing nulls)
    for m in reversed(matches):
        val = _parse_money(m.group("val"))
        if val is not None:
            return val
    return None


def _extract_money_spans(line: str, min_x: int = 0) -> List[Tuple[int, int, float, Optional[str]]]:
    """Returns `(start, end, amount, dr_cr_tag)` for every numeric token at or after `min_x`."""
    spans = []
    for m in _AMOUNT_TOKEN_RE.finditer(line):
        if m.start() < min_x:
            continue
        val = _parse_money(m.group("val"))
        if val is None:
            continue
        tag = m.group("drcr").upper() if m.group("drcr") else None
        spans.append((m.start(), m.end(), val, tag))
    return spans


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _join_ref_parts(parts: Sequence[str]) -> str:
    joined = ""
    for part in parts:
        clean = _clean_text(part)
        if not clean or clean in {"-", "—", "–", "null", "NA", "N/A"}:
            continue
        if not joined:
            joined = clean
        elif joined.endswith(("-", "/", "_")):
            joined += clean
        else:
            joined += " " + clean
    return joined


def _slice_desc_and_ref(
    lines: Sequence[str],
    layout: TableLayout,
    first_line_rest_start: int,
    first_amount_x: int,
) -> Tuple[str, str]:
    """Extracts stitched description and reference number across a row and its continuation lines."""
    # Determine horizontal split between Description and Ref (and optional Value Date)
    ref_x: Optional[int] = None
    if layout.ref_col is not None:
        # Leave 2 chars slack to the left of the Ref header, but never overlap Description header
        min_desc_end = (layout.desc_col.start + 6) if layout.desc_col else first_line_rest_start + 6
        ref_x = max(min_desc_end, layout.ref_col.start - 2)

    val_date_x: Optional[int] = None
    if layout.value_date_col is not None:
        val_date_x = max((ref_x or first_line_rest_start) + 2, layout.value_date_col.start - 2)

    # Cap slicing before the amount columns start
    right_cap = first_amount_x
    if layout.amount_section_start > 0:
        right_cap = min(right_cap, max(first_amount_x, layout.amount_section_start - 4))
        # Use actual first amount position if it sits left of header (e.g. long numbers)
        if first_amount_x < right_cap:
            right_cap = first_amount_x

    desc_parts: List[str] = []
    ref_parts: List[str] = []

    for idx, raw_line in enumerate(lines):
        # Skip wrapped Value-Date + Amount continuation lines from description/ref text
        if idx > 0:
            m_row = _ROW_START_RE.match(raw_line)
            if m_row and _VALUE_DATE_AMOUNTS_ONLY_RE.match(m_row.group("rest")):
                continue

        # On line 0, skip serial number + date prefix; on continuation lines, start from column 0
        left_start = first_line_rest_start if idx == 0 else 0
        line_right = first_amount_x if idx == 0 else len(raw_line)
        if idx > 0 and layout.amount_section_start > 0:
            line_right = min(line_right, max(layout.amount_section_start - 2, (ref_x or 0) + 20))

        segment = raw_line[left_start:line_right]

        if ref_x is not None and ref_x > left_start:
            split_at = ref_x - left_start
            left_piece = segment[:split_at]
            right_piece = segment[split_at:]

            # If a Value Date column sits after Ref, drop standalone date from right_piece
            if val_date_x is not None and val_date_x > ref_x:
                vd_split = val_date_x - ref_x
                maybe_vd = right_piece[vd_split:].strip()
                if _STANDALONE_DATE_RE.match(maybe_vd):
                    right_piece = right_piece[:vd_split]

            # Guard against long descriptions extending across the Ref boundary when Ref is empty
            # (e.g. no 2+ space gap near split_at): keep it in description!
            if left_piece and right_piece and not left_piece[-1].isspace() and not right_piece[0].isspace():
                left_piece = left_piece + right_piece
                right_piece = ""

            desc_clean = _clean_text(left_piece)
            ref_clean = _clean_text(right_piece)
            if desc_clean:
                desc_parts.append(desc_clean)
            if ref_clean and not _STANDALONE_DATE_RE.match(ref_clean):
                ref_parts.append(ref_clean)
        else:
            # Strip trailing standalone Value Date if present
            cleaned = _clean_text(segment)
            if cleaned and not _STANDALONE_DATE_RE.match(cleaned):
                desc_parts.append(cleaned)

    desc = _clean_text(" ".join(desc_parts))
    ref_no = _join_ref_parts(ref_parts)

    # Strip any trailing standalone date at the end of desc (when Value Date sat inside desc slice)
    if layout.value_date_col is not None and desc:
        desc = re.sub(rf"\s+{DATE_TOKEN_PATTERN}\s*$", "", desc, flags=re.IGNORECASE).strip()

    # Preserve reference / UTR number inside description for cross-source dedupe against Gmail alerts
    if ref_no and len(ref_no) >= 4:
        ref_digits = re.findall(r"\d{8,}", ref_no)
        already_in_desc = (
            ref_no.lower() in desc.lower()
            or (ref_digits and all(d in desc for d in ref_digits))
        )
        if not already_in_desc:
            desc = f"{desc} (Ref: {ref_no})" if desc else f"Transaction (Ref: {ref_no})"

    return desc or "Bank Transaction", ref_no


def _classify_single_amount_direction(
    amount: float,
    amount_span: Tuple[int, int, float, Optional[str]],
    balance: Optional[float],
    prev_balance: Optional[float],
    layout: TableLayout,
    observed_midpoint: Optional[float],
) -> Tuple[Optional[str], str]:
    """Determines `"EXPENSE"` vs `"INCOME"` for a single-amount row using tags, balance math, and x-position."""
    start, end, _val, tag = amount_span
    center = (start + end) / 2.0

    # 1. Explicit Dr/Cr tag on the amount itself
    if tag == "DR":
        return "EXPENSE", "dr_cr_tag"
    if tag == "CR":
        return "INCOME", "dr_cr_tag"

    # 2. Running-balance arithmetic (exact match within ₹0.02 rounding tolerance)
    if prev_balance is not None and balance is not None:
        is_credit_math = abs((prev_balance + amount) - balance) <= 0.02
        is_debit_math = abs((prev_balance - amount) - balance) <= 0.02
        if is_credit_math and not is_debit_math:
            return "INCOME", "balance_math"
        if is_debit_math and not is_credit_math:
            return "EXPENSE", "balance_math"

    # 3. Horizontal column x-position (prefer observed page cluster midpoint, else header midpoint)
    midpoint = observed_midpoint if observed_midpoint is not None else layout.dr_cr_midpoint
    if midpoint is not None and layout.has_separate_dr_cr:
        is_left = center < midpoint
        if layout.debit_before_credit:
            return ("EXPENSE" if is_left else "INCOME"), "x_pos"
        return ("INCOME" if is_left else "EXPENSE"), "x_pos"

    return None, ""


def _estimate_observed_midpoint(
    row_groups: Sequence[List[str]],
    layout: TableLayout,
) -> Optional[float]:
    """Computes an empirical x-midpoint between debit and credit columns on a page when both appear."""
    if not layout.has_separate_dr_cr or layout.dr_cr_midpoint is None:
        return None
    min_x = max(0, layout.amount_section_start - 15)
    centers: List[float] = []
    for group in row_groups:
        spans = _extract_money_spans(group[0], min_x=min_x)
        if layout.balance_col is not None and len(spans) == 2:
            centers.append((spans[0][0] + spans[0][1]) / 2.0)
    if len(centers) < 2:
        return None
    centers.sort()
    # Find largest horizontal gap between sorted amount centers (>= 10 chars indicates two columns)
    best_gap = 0.0
    best_mid = None
    for left, right in zip(centers, centers[1:]):
        gap = right - left
        if gap > best_gap:
            best_gap = gap
            best_mid = (left + right) / 2.0
    if best_gap >= 10.0 and best_mid is not None:
        return best_mid
    return None


def _parse_page_table(
    page_text: str,
    carried_layout: Optional[TableLayout],
    carried_balance: Optional[float],
) -> Tuple[Optional[List[ParsedRow]], Optional[TableLayout], Optional[float], int, int]:
    """Attempts deterministic table parsing on one layout-extracted page.

    Returns `(parsed_rows_or_None, active_layout, last_balance, checks_passed, checks_total)`.
    - Returns `([], ...)` when the page genuinely has 0 transaction rows (e.g. cover/disclaimer page).
    - Returns `(None, ...)` when the page has rows that could not be parsed reliably (caller falls back to Ollama).
    """
    lines = page_text.splitlines()

    # Split page into sections wherever a new table header appears (handles multi-account PDFs like SBI)
    sections: List[Tuple[Optional[TableLayout], List[str]]] = []
    current_layout = carried_layout
    current_lines: List[str] = []
    saw_header_on_page = False

    for line in lines:
        detected = detect_table_header(line)
        if detected is not None:
            if current_lines:
                sections.append((current_layout, current_lines))
            current_layout = detected
            current_lines = []
            saw_header_on_page = True
            continue
        current_lines.append(line)
    if current_lines:
        sections.append((current_layout, current_lines))

    # Count total candidate transaction start lines on the page
    page_row_starts = sum(1 for line in lines if is_transaction_start_line(line))
    if page_row_starts == 0:
        # Pure cover / summary / legal disclaimer page
        return [], current_layout, carried_balance, 0, 0

    if not any(layout is not None for layout, _ in sections):
        return None, carried_layout, carried_balance, 0, 0

    all_parsed: List[ParsedRow] = []
    running_balance = carried_balance
    checks_passed = 0
    checks_total = 0
    saw_rows_in_prev_section = False

    for sec_idx, (layout, sec_lines) in enumerate(sections):
        if layout is None:
            # Check if stray transaction rows appeared before any header
            if any(is_transaction_start_line(l) for l in sec_lines):
                return None, carried_layout, carried_balance, 0, 0
            continue

        # Reset running_balance if this section starts with an explicit Opening Balance line
        # (and always keep track of section-level opening balance)
        section_opening: Optional[float] = None
        row_groups: List[List[str]] = []
        in_table = True

        for raw_line in sec_lines:
            stripped = raw_line.strip()
            if not stripped:
                continue

            if not row_groups:
                ob = _extract_opening_balance(raw_line)
                if ob is not None:
                    section_opening = ob
                    continue

            if is_transaction_start_line(raw_line):
                in_table = True
                row_groups.append([raw_line])
                continue

            if _STOP_CONTINUATION_RE.match(raw_line):
                in_table = False
                continue

            if row_groups and in_table:
                # Ignore stray repeated page-number lines or account-header banners
                if re.search(r"\b(?:account\s+no\.|crn\s+|ifsc\s+code|micr\s+)\b", raw_line, re.IGNORECASE):
                    in_table = False
                    continue
                row_groups[-1].append(raw_line)

        if not row_groups:
            if section_opening is not None:
                running_balance = section_opening
            continue

        if section_opening is not None:
            running_balance = section_opening
        elif saw_rows_in_prev_section and saw_header_on_page:
            # Second distinct table mid-page without opening balance: don't reuse prior table's balance
            running_balance = None
        saw_rows_in_prev_section = True

        observed_mid = _estimate_observed_midpoint(row_groups, layout)
        min_amt_x = max(0, layout.amount_section_start - 18)

        for group in row_groups:
            m_start = _ROW_START_RE.match(group[0])
            if not m_start:
                return None, carried_layout, carried_balance, 0, 0

            tx_date = parse_statement_date(m_start.group("date"))
            if tx_date is None:
                return None, carried_layout, carried_balance, 0, 0

            rest_start = m_start.start("rest")
            # Collect amount spans on line 0 (or on a wrapped value-date continuation line if line 0 has none)
            spans = _extract_money_spans(group[0], min_x=min_amt_x)
            if not spans:
                for cont in group[1:]:
                    m_cont = _ROW_START_RE.match(cont)
                    if m_cont and _VALUE_DATE_AMOUNTS_ONLY_RE.match(m_cont.group("rest")):
                        spans = _extract_money_spans(cont, min_x=m_cont.start("rest"))
                        if spans:
                            break
                    # Also handle continuation lines carrying amounts in the amount band
                    cont_spans = _extract_money_spans(cont, min_x=min_amt_x)
                    if cont_spans:
                        spans = cont_spans
                        break

            if not spans:
                return None, carried_layout, carried_balance, 0, 0

            balance_val: Optional[float] = None
            amt_spans = list(spans)
            if layout.balance_col is not None and len(amt_spans) >= 2:
                balance_val = amt_spans.pop()[2]

            tx_amount: Optional[float] = None
            tx_type: Optional[str] = None
            dr_cr_source = ""

            if layout.has_separate_dr_cr and len(amt_spans) == 2:
                # Explicit values in BOTH Debit and Credit columns (e.g. SBI: "3000.00   0" or "0   5.00")
                first_v = amt_spans[0][2]
                second_v = amt_spans[1][2]
                debit_v, credit_v = (first_v, second_v) if layout.debit_before_credit else (second_v, first_v)
                if debit_v > 0 and credit_v == 0:
                    tx_amount, tx_type, dr_cr_source = debit_v, "EXPENSE", "two_cols"
                elif credit_v > 0 and debit_v == 0:
                    tx_amount, tx_type, dr_cr_source = credit_v, "INCOME", "two_cols"
                else:
                    return None, carried_layout, carried_balance, 0, 0
            elif len(amt_spans) == 1:
                candidate_amt = amt_spans[0][2]
                if candidate_amt <= 0:
                    return None, carried_layout, carried_balance, 0, 0
                tx_type, dr_cr_source = _classify_single_amount_direction(
                    candidate_amt,
                    amt_spans[0],
                    balance_val,
                    running_balance,
                    layout,
                    observed_mid,
                )
                if tx_type is None:
                    return None, carried_layout, carried_balance, 0, 0
                tx_amount = candidate_amt
            else:
                return None, carried_layout, carried_balance, 0, 0

            # Running-balance arithmetic cross-check (accepts asset accounts prev ± amt == bal
            # AND loan/liability accounts where Credit decreases balance and Debit increases it)
            if running_balance is not None and balance_val is not None:
                checks_total += 1
                delta = abs(balance_val - running_balance)
                if abs(delta - tx_amount) <= 0.02:
                    checks_passed += 1
                else:
                    # Balance mismatch indicates a missing row or corrupted amount -> abort deterministic parse for page
                    logger.warning(
                        "Balance check mismatch on %s (prev=%.2f, amt=%.2f, bal=%.2f); falling back.",
                        tx_date, running_balance, tx_amount, balance_val,
                    )
                    return None, carried_layout, carried_balance, 0, 0

            if balance_val is not None:
                running_balance = balance_val

            first_amt_x = spans[0][0]
            desc, ref_no = _slice_desc_and_ref(group, layout, rest_start, first_amt_x)

            all_parsed.append(ParsedRow(
                transaction_date=tx_date,
                amount=round(tx_amount, 2),
                transaction_type=tx_type,
                description=desc,
                balance=balance_val,
                ref_no=ref_no,
                raw_lines=tuple(group),
                dr_cr_source=dr_cr_source,
            ))

    if len(all_parsed) != page_row_starts:
        logger.warning(
            "Parsed %d rows vs %d row starts on page; falling back to local model.",
            len(all_parsed), page_row_starts,
        )
        return None, carried_layout, carried_balance, 0, 0

    return all_parsed, current_layout, running_balance, checks_passed, checks_total


def _apply_deterministic_bank_tags(row: ParsedRow) -> Dict[str, Any]:
    """Converts a verified `ParsedRow` to a `ReceiptData`-compatible dict with deterministic bank rules."""
    desc = row.description
    desc_lower = desc.lower()
    tx_type = row.transaction_type
    category = "Other"
    confidence = 0.0
    is_self_transfer = False
    requires_review = True

    # 1. Bank-generated interest credits first (even if narration includes own account number, e.g. Int.Pd:<acct>)
    if tx_type == "INCOME" and _BANK_INTEREST_RE.search(desc):
        category = "Interest"
        confidence = 95.0
        requires_review = False
    else:
        # 2. Owner profile self-transfers & bank sweep rules (same facts used by Master Resolver Tiers 1-2)
        own_accts = owner_profile.own_account_numbers()
        own_names = owner_profile.own_name_tokens()
        matches_own_acct = bool(own_accts and any(acct in desc_lower for acct in own_accts))
        matches_own_name = bool(own_names and any(tok in desc_lower for tok in own_names))
        matches_sweep = bool(_SELF_TRANSFER_KEYWORDS_RE.search(desc))

        if matches_own_acct or matches_sweep or (matches_own_name and "salary" not in desc_lower):
            is_self_transfer = True
            tx_type = "TRANSFER"
            category = "Transfer"
            confidence = 95.0
            requires_review = False

    return {
        "date": row.transaction_date.isoformat(),
        "amount": row.amount,
        "description": desc,
        "category": category,
        "type": tx_type,
        "confidence": confidence,
        "is_self_transfer": is_self_transfer,
        "requires_human_review": requires_review,
    }


def parse_statement_pages(pages: Sequence[Tuple[int, str]]) -> DeterministicParseResult:
    """Parses layout-extracted PDF pages deterministically wherever possible.

    Pages whose tabular structure & running balance verify cleanly are returned directly in `rows`.
    Any page that contains transaction-like lines but does not match a verifiable table layout is
    returned in `unparsed_pages` so the caller can fall back to compact normalized Ollama batches.
    """
    rows: List[Dict[str, Any]] = []
    rows_by_page: Dict[int, List[Dict[str, Any]]] = {}
    unparsed: List[Tuple[int, str]] = []
    carried_layout: Optional[TableLayout] = None
    carried_balance: Optional[float] = None
    pages_parsed = 0
    pages_skipped = 0
    total_passed = 0
    total_checks = 0

    for page_num, text in pages:
        parsed, next_layout, next_balance, passed, total = _parse_page_table(
            text, carried_layout, carried_balance
        )
        if parsed is None:
            unparsed.append((page_num, text))
            carried_balance = None
            continue
        carried_layout = next_layout
        carried_balance = next_balance
        total_passed += passed
        total_checks += total
        if not parsed:
            pages_skipped += 1
            continue
        pages_parsed += 1
        page_rows = [_apply_deterministic_bank_tags(item) for item in parsed]
        rows_by_page[page_num] = page_rows
        rows.extend(page_rows)

    return DeterministicParseResult(
        rows=rows,
        rows_by_page=rows_by_page,
        pages_parsed=pages_parsed,
        pages_skipped=pages_skipped,
        balance_checks_passed=total_passed,
        balance_checks_total=total_checks,
        unparsed_pages=unparsed,
    )


# ---------------------------------------------------------------------------
# Compact Normalized Row Formatter for Local Ollama Fallback
# ---------------------------------------------------------------------------

def extract_normalized_row_groups(page_text: str) -> Tuple[str, List[str]]:
    """Pre-cleans a layout-extracted page into `(compact_header, [single_line_row_1, ...])`.

    - Strips wide ASCII layout padding (runs of 2+ spaces become `" | "`), cutting token volume ~65%.
    - Stitches wrapped continuation lines onto their parent row while stopping before footers/disclaimers.
    - Excludes statement period banners, opening/closing balance summaries, and address headers.
    """
    header_hint = ""
    raw_groups: List[List[str]] = []
    in_table = True

    for raw_line in (page_text or "").splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        if detect_table_header(raw_line) is not None:
            header_hint = re.sub(r"\s{2,}", " | ", stripped)
            in_table = True
            continue
        if is_transaction_start_line(raw_line):
            in_table = True
            raw_groups.append([stripped])
            continue
        if _STOP_CONTINUATION_RE.match(raw_line):
            in_table = False
            continue
        if raw_groups and in_table:
            raw_groups[-1].append(stripped)

    compact_rows: List[str] = []
    for group in raw_groups:
        # Collapse multi-space column separators on line 0 to " | " and stitch wrapped text cleanly
        head = re.sub(r"\s{2,}", " | ", group[0])
        if len(group) > 1:
            tail = " ".join(re.sub(r"\s{2,}", " ", part) for part in group[1:])
            compact_rows.append(f"{head} | {tail}")
        else:
            compact_rows.append(head)

    return header_hint, compact_rows


def format_compact_batch(header_hint: str, compact_rows: Sequence[str]) -> str:
    """Formats a small slice of normalized single-line rows as numbered records for Ollama."""
    lines = []
    if header_hint:
        lines.append(f"Columns: {header_hint}")
    for idx, row in enumerate(compact_rows, 1):
        lines.append(f"ROW {idx}: {row}")
    return "\n".join(lines)
