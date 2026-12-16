"""Excel Intelligence Layer v2 — Robust, Deterministic, Explainable Extraction.

CRITICAL FIXES APPLIED:
1. Preferred cell is a CANDIDATE, never automatic truth (never 1.0 confidence)
2. find_near_label uses MULTI-FACTOR SCORING, not first-match
3. Single canonical mapping registry (from canonical_schema.py)
4. _guess_canonical() removed — uses lookup_alias()
5. Canonical namespace preserved (survey.md, not md)
6. Engineering validation uses field-specific bounds from schema
7. Every result has complete provenance
8. Confidence represents actual evidence

Architecture:
    Excel → MergeCellAnalyzer → LabelDetector → CandidateCollector
    → CandidateScorer → ConflictDetector → BestCandidateSelector
    → Validator → Canonical JSON → ImportReport
"""

from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional, Tuple
from difflib import SequenceMatcher
import re
import logging
import time
from datetime import date, time as dt_time, timedelta

from core.canonical_schema import (
    FIELD_SPECS, get_engineering_bounds,
    mapping_certainty,
)
from core.import_ir import raw_document_from_workbook
from core.canonical_mapper import resolve_canonical_field, normalize_canonical_value
from core.combo_identity import ComboCatalog, DEFAULT_ACTIVITY_CATALOG

logger = logging.getLogger(__name__)


# ==================== Data Classes ====================

@dataclass
class Candidate:
    """A candidate value for a field, with scoring metadata."""
    value: Any
    source: str  # preferred_cell, merge_cell, label_match, alias_match, fuzzy_match, spatial
    row: int = 0
    col: int = 0
    sheet: str = ""
    label_text: str = ""
    label_row: int = 0
    label_col: int = 0
    distance: int = 0  # Manhattan distance from label to value
    direction: str = ""  # right, below, diagonal
    raw_score: float = 0.0  # base score before normalization
    final_score: float = 0.0  # normalized 0-1
    reason: str = ""
    original_value: Any = None

    def __post_init__(self):
        if self.original_value is None:
            self.original_value = self.value


@dataclass
class ExtractionResult:
    """Result of extracting a single field."""
    canonical_field: str
    value: Any = None
    status: str = "OK"  # OK, UNRESOLVED, CONFLICT, REVIEW_REQUIRED, INVALID
    confidence: float = 0.0
    certainty: str = ""  # HIGH / MEDIUM / LOW — mapping_certainty policy
    source: str = ""
    cell: str = ""
    row: int = 0
    col: int = 0
    sheet: str = ""
    original_label: str = ""
    reason: str = ""
    candidates: List[Dict] = field(default_factory=list)  # all candidates considered
    validation: str = ""  # valid, invalid_type, out_of_range, engineering_violation
    data_type: str = ""
    canonical_unit: str = ""
    engineering_bounds: tuple = (None, None)
    original_value: Any = None
    normalized_value: Any = None

    def to_dict(self) -> dict:
        return {
            "field": self.canonical_field,
            "value": self.value,
            "original_value": self.original_value,
            "normalized_value": self.normalized_value if self.normalized_value is not None else self.value,
            "status": self.status,
            "confidence": round(self.confidence, 2),
            "certainty": self.certainty,
            "source": self.source,
            "cell": self.cell,
            "row": self.row,
            "col": self.col,
            "sheet": self.sheet,
            "original_label": self.original_label,
            "reason": self.reason,
            "validation": self.validation,
            "candidates_count": len(self.candidates),
        }


@dataclass
class TableExtraction:
    """Result of extracting a dynamic table."""
    name: str
    sheet: str
    header_row: int = 0
    start_row: int = 0
    end_row: int = 0
    columns: List[Dict] = field(default_factory=list)
    records: List[Dict] = field(default_factory=list)
    row_count: int = 0
    status: str = "OK"
    confidence: float = 0.0
    rejected_rows: int = 0
    rejection_reasons: List[str] = field(default_factory=list)


@dataclass
class ImportReport:
    """Complete import report with diagnostics."""
    file_name: str = ""
    template_version: str = ""
    extraction_time_ms: float = 0.0
    fields_detected: int = 0
    fields_accepted: int = 0
    fields_review: int = 0
    fields_rejected: int = 0
    fields_unresolved: int = 0
    fields_conflict: int = 0
    tables_detected: int = 0
    total_rows_extracted: int = 0
    rejected_rows: int = 0
    duplicates: int = 0
    validation_errors: int = 0
    unit_conversions: int = 0
    confidence_distribution: Dict[str, int] = field(default_factory=lambda: {
        ">=0.95": 0, "0.70-0.94": 0, "<0.70": 0
    })
    field_results: List[ExtractionResult] = field(default_factory=list)
    table_results: List[TableExtraction] = field(default_factory=list)
    canonical_json: Dict = field(default_factory=dict)
    # Provenance for values that could not be stored as-is (e.g. "N.C").
    # {canonical_path: {"original_value": ..., "cell": ..., "sheet": ..., "status": "NON_NUMERIC"}}
    source_tokens: Dict[str, Dict] = field(default_factory=dict)
    # Provenance for canonical scalar values, including values assembled from
    # multiple source cells such as DDR report dates.
    field_provenance: Dict[str, Dict] = field(default_factory=dict)
    # Same-value source locations are retained as an explicit duplicate audit;
    # they are not silently dropped and are not treated as conflicts.
    duplicate_mappings: List[Dict] = field(default_factory=list)
    # Shared lossless IR snapshot.  Canonical JSON remains deliberately small;
    # this object is consumed by diagnostics/lineage, not persisted as a DB row.
    raw_document: Any = None

    def summary(self) -> str:
        return (
            f"Fields: {self.fields_detected} detected, {self.fields_accepted} accepted, "
            f"{self.fields_review} review, {self.fields_rejected} rejected, "
            f"{self.fields_unresolved} unresolved, {self.fields_conflict} conflicts | "
            f"Tables: {self.tables_detected} ({self.total_rows_extracted} rows, "
            f"{self.rejected_rows} rejected) | "
            f"Confidence: >={self.confidence_distribution['>=0.95']} high, "
            f"{self.confidence_distribution['0.70-0.94']} medium, "
            f"{self.confidence_distribution['<0.70']} low | "
            f"Time: {self.extraction_time_ms:.0f}ms"
        )


# ==================== Confidence Policy ====================

#: M214: candidate sources that can only ever be proposed for review.
NEVER_ACCEPTED_SOURCES = frozenset({"fuzzy_match", "spatial"})


def confidence_decision(confidence: float, critical: bool = False) -> str:
    """Enforce confidence policy from canonical schema.
    
    Critical fields:
        >= 0.99 ACCEPT, 0.85-0.989 REVIEW, < 0.85 REJECT
    Non-critical:
        >= 0.95 ACCEPT, 0.70-0.949 REVIEW, < 0.70 REJECT
    """
    if critical:
        if confidence >= 0.99:
            return "ACCEPT"
        elif confidence >= 0.85:
            return "REVIEW"
        else:
            return "REJECT"
    else:
        if confidence >= 0.95:
            return "ACCEPT"
        elif confidence >= 0.70:
            return "REVIEW"
        else:
            return "REJECT"


# ==================== Merge Cell Analyzer ====================

class MergeCellAnalyzer:
    """Analyzes merged cells and provides value lookup."""

    def __init__(self, worksheet):
        self._merge_map = {}
        self._build_map(worksheet)

    def _build_map(self, ws):
        try:
            for merge_range in ws.merged_cells.ranges:
                top_left = ws.cell(merge_range.min_row, merge_range.min_col)
                value = top_left.value
                for row in range(merge_range.min_row, merge_range.max_row + 1):
                    for col in range(merge_range.min_col, merge_range.max_col + 1):
                        self._merge_map[(row, col)] = (
                            merge_range.min_row, merge_range.min_col, value,
                        )
        except Exception as e:
            logger.debug(f"Merge cell analysis error: {e}")

    @classmethod
    def from_raw_cells(cls, raw_cells, sheet: str = ""):
        """Build merge lookup from the common IR, not from openpyxl."""
        analyzer = cls.__new__(cls)
        analyzer._merge_map = {}
        cells = {
            (cell.location.row, cell.location.column): cell
            for cell in raw_cells
            if cell.location.sheet == sheet
            and cell.location.row is not None
            and isinstance(cell.location.column, int)
        }
        for key, cell in cells.items():
            if not cell.merged or not cell.merge_anchor:
                continue
            anchor = next(
                (
                    candidate for candidate in cells.values()
                    if candidate.location.cell == cell.merge_anchor
                ),
                None,
            )
            if anchor is None:
                continue
            analyzer._merge_map[key] = (
                anchor.location.row,
                anchor.location.column,
                anchor.value,
            )
        return analyzer

    def get_value(self, row: int, col: int) -> Tuple[Any, bool]:
        key = (row, col)
        if key in self._merge_map:
            return self._merge_map[key][2], True
        return None, False

    def is_merged(self, row: int, col: int) -> bool:
        return (row, col) in self._merge_map

    def bounds(self, row: int, col: int) -> Tuple[int, int, int, int]:
        """Return the full merged range, or the cell's own bounds.

        The anchor tuple is shared by every member of a merged range, so the
        extents can be reconstructed for both openpyxl workbooks and IR-backed
        merge maps without retaining a second copy of the merge metadata.
        """
        entry = self._merge_map.get((row, col))
        if entry is None:
            return row, col, row, col
        anchor = entry[:2]
        members = [
            (member_row, member_col)
            for (member_row, member_col), member_entry in self._merge_map.items()
            if member_entry[:2] == anchor
        ]
        if not members:
            return row, col, row, col
        rows, cols = zip(*members)
        return min(rows), min(cols), max(rows), max(cols)


# ==================== Label Detector ====================

class LabelDetector:
    """Finds labels by text matching with aliases and fuzzy matching."""

    def __init__(self, cells: Dict[Tuple[int, int], Any]):
        self.cells = cells
        self._label_index = {}
        self._build_index()

    def _build_index(self):
        for (row, col), value in self.cells.items():
            if value is None:
                continue
            text = str(value).strip()
            if not text:
                continue
            normalized = self._normalize(text)
            self._label_index.setdefault(normalized, []).append((row, col, value))

    @staticmethod
    def _normalize(text: str) -> str:
        t = text.lower().strip()
        t = re.sub(r'[:\?\!]', '', t)
        t = re.sub(r'\s+', ' ', t)
        return t

    def find_exact(self, label: str) -> List[Tuple[int, int, Any]]:
        normalized = self._normalize(label)
        return self._label_index.get(normalized, [])

    def find_aliases(self, aliases: List[str]) -> List[Tuple[int, int, Any, str]]:
        for alias in aliases:
            matches = self.find_exact(alias)
            if matches:
                return [(r, c, v, alias) for r, c, v in matches]
        return []

    def find_fuzzy(self, label: str, threshold: float = 0.70) -> List[Tuple[int, int, Any, float]]:
        normalized = self._normalize(label)
        results = []
        for key, entries in self._label_index.items():
            ratio = SequenceMatcher(None, normalized, key).ratio()
            if ratio >= threshold:
                for row, col, value in entries:
                    results.append((row, col, value, ratio))
        results.sort(key=lambda x: -x[3])
        return results[:5]

    def find_near_label(self, label_row: int, label_col: int,
                        search_radius: int = 10) -> List[Tuple[int, int, Any, str, int]]:
        """Find value cells near a label with scored spatial matching.
        
        Returns: (row, col, value, direction, distance)
        Direction: 'right', 'below', 'diagonal'
        """
        candidates = []
        for dr in range(-2, search_radius + 1):
            for dc in range(0, search_radius + 1):
                if dr == 0 and dc == 0:
                    continue
                r, c = label_row + dr, label_col + dc
                val = self.cells.get((r, c))
                if val is None:
                    continue
                text = str(val).strip()
                if not text:
                    continue
                # Skip cells that look like labels
                if self._looks_like_label(text):
                    continue
                # Determine direction
                if dr == 0:
                    direction = "right"
                elif dc == 0:
                    direction = "below"
                else:
                    direction = "diagonal"
                distance = abs(dr) + abs(dc)
                candidates.append((r, c, val, direction, distance))
        return candidates

    def _looks_like_label(self, text: str) -> bool:
        """Detect if text is a LABEL (not a value).

        Only classify as label with STRONG evidence:
        - Ends with colon (:)
        - Exact match with known header keyword
        - Contains label-indicating patterns

        CRITICAL: Do NOT reject short text, text without digits, or
        company names. "PPL", "MSA", "OEOC", "71", "MT Bit" are all
        valid VALUES, not labels.
        """
        text = text.strip()
        if not text:
            return False
        if text.endswith(':'):
            return True
        # "Label : value" style cells are labels only when the cell is short;
        # long cells like 'P#1 : (180mm x 12") + P#2 : ...' are VALUES.
        if ' : ' in text and len(text) < 40:
            return True
        _KNOWN_HEADERS = {
            'from', 'to', 'hrs', 'duration', 'item', 'name', 'type',
            'no', 'size', 'length', 'weight', 'unit', 'status',
            'md', 'inc', 'azi', 'tvd', 'north', 'east', 'dls',
            'equipment', 'company', 'service', 'category',
            'product type', 'material type', 'mat. type',
        }
        if text.lower().strip() in _KNOWN_HEADERS:
            return True
        return False


# ==================== Candidate Scorer ====================

class CandidateScorer:
    """Scores candidates using multi-factor analysis."""

    @staticmethod
    def score_candidate(candidate: Candidate, canonical_field: str,
                        assigned_cells: set = None) -> float:
        """Score a candidate using weighted multi-factor analysis (0.0 to 1.0).
        
        Weights:
        - Semantic match quality: 30%
        - Spatial relationship: 20%
        - Data type compatibility: 15%
        - Unit compatibility: 15%
        - Table context: 10%
        - Uniqueness: 5%
        - Provenance/preference: 5%
        """
        spec = FIELD_SPECS.get(canonical_field)
        
        # 1. Semantic match quality (30%)
        semantic_score = 0.0
        if candidate.source == "preferred_cell":
            # Preferred cell is the template's EXPLICIT coordinate for this
            # field — the strongest evidence available. It must beat
            # cross-row numeric guesses (e.g. a template cell holding "N.C"
            # must not lose to another field's value picked diagonally).
            # Near-ties still surface as CONFLICT for human review.
            semantic_score = 1.0
        elif candidate.source == "merge_cell":
            semantic_score = 0.80
        elif candidate.source == "label_match":
            semantic_score = 0.60  # Label match needs good spatial context
        elif candidate.source == "alias_match":
            semantic_score = 0.55
        elif candidate.source == "fuzzy_match":
            semantic_score = 0.30
        elif candidate.source == "spatial":
            semantic_score = 0.25
        
        # Boost if label quality is high
        if candidate.raw_score > 0:
            semantic_score = max(semantic_score, candidate.raw_score)
        
        # 2. Spatial relationship (20%)
        spatial_score = 0.5  # default
        if candidate.direction == "right":
            spatial_score = 0.9  # Right of label is most common
        elif candidate.direction == "below":
            spatial_score = 0.6
        elif candidate.direction == "diagonal":
            spatial_score = 0.3
        # Distance penalty within spatial
        if candidate.distance > 0:
            spatial_score *= max(0.2, 1.0 - candidate.distance * 0.1)
        
        # 3. Data type compatibility (15%)
        type_score = 0.5  # default unknown
        if spec:
            if spec.quantity in ("length", "density", "pressure", "number", "integer",
                                 "force", "rpm", "angle", "rate", "dls", "area",
                                 "viscosity", "stress", "torque", "flow_rate", "volume",
                                 "temperature", "currency"):
                try:
                    float(str(candidate.value).replace(',', ''))
                    type_score = 1.0
                except (ValueError, TypeError):
                    type_score = 0.1  # Numeric expected but got text
            elif spec.quantity in ("text", "code", "date", "time"):
                if isinstance(candidate.value, str):
                    type_score = 0.8
                else:
                    type_score = 0.5
        
        # 4. Unit compatibility (15%) - simplified: check if value has expected magnitude
        unit_score = 0.5
        if spec and spec.unit:
            try:
                val = float(str(candidate.value).replace(',', ''))
                if spec.unit == "ppg" and 5 < val < 25:
                    unit_score = 1.0
                elif spec.unit == "pcf" and 30 < val <= (spec.max_val if spec.max_val is not None else 200):
                    unit_score = 1.0
                elif spec.unit == "m" and 0 < val < 10000:
                    unit_score = 1.0
                elif spec.unit == "in" and 0 < val < 50:
                    unit_score = 1.0
                elif spec.unit == "psi" and 0 < val < 20000:
                    unit_score = 1.0
                elif spec.unit == "deg" and 0 <= val <= 360:
                    unit_score = 1.0
                elif spec.unit == "klbf" and 0 < val < 100:
                    unit_score = 1.0
                elif spec.unit == "rpm" and 0 < val < 500:
                    unit_score = 1.0
                elif spec.unit == "m/hr" and 0 < val < 200:
                    unit_score = 1.0
                elif spec.unit == "hr" and 0 <= val <= 24:
                    unit_score = 1.0
                else:
                    unit_score = 0.6
            except (ValueError, TypeError):
                unit_score = 0.3
        
        # 5. Table context (10%) - simplified
        context_score = 0.5
        
        # 6. Uniqueness (5%) - penalize if already assigned
        uniqueness_score = 1.0
        if assigned_cells and (candidate.row, candidate.col) in assigned_cells:
            uniqueness_score = 0.1
        
        # 7. Provenance/preference (5%)
        provenance_score = 0.5
        if candidate.source == "preferred_cell":
            provenance_score = 0.8
        elif candidate.source in ("label_match", "alias_match"):
            provenance_score = 0.7
        
        # Weighted sum
        score = (
            semantic_score * 0.30 +
            spatial_score * 0.20 +
            type_score * 0.15 +
            unit_score * 0.15 +
            context_score * 0.10 +
            uniqueness_score * 0.05 +
            provenance_score * 0.05
        )
        
        # Confidence remains evidence-based; a preferred coordinate is not
        # inflated to an acceptance-looking score.  Field extraction applies
        # the deterministic-anchor policy separately, while malformed source
        # tokens still fail typed validation.
        return max(0.0, min(1.0, score))

    @staticmethod
    def score_label_match_quality(label_text: str, canonical_field: str) -> float:
        """Score how well a label matches the expected field name (0.0 to 1.0)."""
        spec = FIELD_SPECS.get(canonical_field)
        if not spec:
            return 0.3

        label_lower = label_text.lower().strip().rstrip(':')

        # Exact match with canonical key
        key = canonical_field.split(".")[-1].replace("_", " ")
        if label_lower == key:
            return 1.0

        # Exact match with any alias
        for alias in spec.aliases:
            if label_lower == alias.lower():
                return 0.95

        # Partial match
        for alias in spec.aliases:
            if alias.lower() in label_lower or label_lower in alias.lower():
                return 0.80

        # Fuzzy match
        best = 0.0
        for alias in spec.aliases:
            ratio = SequenceMatcher(None, label_lower, alias.lower()).ratio()
            best = max(best, ratio)
        return best * 0.70


# ==================== Field Extractor ====================

class FieldExtractor:
    """Extracts a field using multi-candidate scoring.

    NEVER automatically assigns confidence=1.0.
    Always collects all candidates, scores them, compares, detects conflicts.
    """

    def __init__(self, cells: Dict[Tuple[int, int], Any],
                 merge_analyzer: MergeCellAnalyzer,
                 label_detector: LabelDetector):
        self.cells = cells
        self.merge = merge_analyzer
        self.labels = label_detector
        self._assigned_cells = set()  # track cells already assigned

    def extract(self, field_def: Dict, canonical: str, sheet: str = "") -> ExtractionResult:
        """Extract a field using multi-candidate scoring."""
        row = field_def.get("row", 0)
        col = field_def.get("col", 0)
        field_name = field_def.get("field", canonical)
        spec = FIELD_SPECS.get(canonical)
        critical = spec.critical if spec else False

        def looks_like_label(value):
            text = str(value).strip()
            # Match this field's semantic aliases even when the publisher
            # appends units. No workbook coordinates or names are involved.
            key = re.sub(r"\([^)]*\)", "", text).strip().casefold()
            aliases = {re.sub(r"\([^)]*\)", "", alias).strip().casefold() for alias in (spec.aliases if spec else [])}
            return self.labels._looks_like_label(text) or key in aliases

        candidates = []
        preferred_authoritative = False
        preferred_anchor_missing = False
        right_columns = (col + 1,)
        if self.merge.is_merged(row, col):
            # A merged label owns its full visual width. Only inspect the first
            # cell after that label; scanning farther can cross into an
            # adjacent table and turn an unrelated value into a plausible
            # text field (for example, a cement additive as wind direction).
            right_columns = (self.merge.bounds(row, col)[3] + 1,)

        # Strategy 1: Preferred cell — the template anchor is authoritative
        # when it contains a value (including an explicit placeholder such as
        # '-').  Never replace an anchored placeholder with a diagonal value
        # from a neighbouring table.  This is especially important for
        # engineering fields where a plausible number can still be the wrong
        # field.
        value = self.cells.get((row, col))
        if value is not None and str(value).strip():
            if not looks_like_label(value):
                preferred_authoritative = True
                # Preferred cell has a real value — this is the STRONGEST signal.
                # Template v3 positions were verified against the real Excel.
                candidates.append(Candidate(
                    value=value, source="preferred_cell",
                    row=row, col=col, sheet=sheet,
                    raw_score=0.90,
                    reason=f"Template preferred cell {self._col_letter(col)}{row}",
                ))
            else:
                # Preferred cell has a label — look for its value to the right.
                for right_col in right_columns:
                    right_val = self.cells.get((row, right_col))
                    if right_val is not None and str(right_val).strip():
                        if looks_like_label(right_val):
                            break  # next header is a structural boundary
                        if spec and spec.quantity not in {"text", "string"} and not normalize_canonical_value(right_val, canonical).ok:
                            break  # do not wander into an adjacent table
                        if not looks_like_label(right_val):
                            preferred_authoritative = True
                            candidates.append(Candidate(
                                value=right_val, source="preferred_cell",
                                row=row, col=right_col, sheet=sheet,
                                raw_score=0.85,
                                reason=f"Value right of label at {self._col_letter(col)}{row}",
                            ))
                            break
                if not preferred_authoritative:
                    # The configured cell is the label itself and no value is
                    # present on its anchored row.  Keep this as an explicit
                    # unresolved source rather than fuzzy-matching another
                    # note/table row.
                    preferred_anchor_missing = True

        # Strategy 2: Merge cell — reject labels, look right
        merge_val, is_merged = self.merge.get_value(row, col)
        if merge_val is not None and str(merge_val).strip():
            if not looks_like_label(merge_val):
                candidates.append(Candidate(
                    value=merge_val, source="merge_cell",
                    row=row, col=col, sheet=sheet,
                    raw_score=0.65,
                    reason=f"Merged cell at {self._col_letter(col)}{row}",
                ))
            else:
                for right_col in right_columns:
                    right_val = self.cells.get((row, right_col))
                    if right_val is not None and str(right_val).strip():
                        if looks_like_label(right_val):
                            break  # next header is a structural boundary
                        if spec and spec.quantity not in {"text", "string"} and not normalize_canonical_value(right_val, canonical).ok:
                            break  # do not wander into an adjacent table
                        if not looks_like_label(right_val):
                            candidates.append(Candidate(
                                value=right_val, source="merge_cell",
                                row=row, col=right_col, sheet=sheet,
                                raw_score=0.63,
                                reason=f"Value right of merge-label at {self._col_letter(col)}{row}",
                            ))
                            break

        # Strategy 3: Exact label match
        # The template's preferred column is the authoritative value column
        # (anchors verified against the real workbook). When the preferred
        # cell is empty, label fallback must not wander into neighbouring
        # tables (e.g. picking a cement-additive name as a drill date) —
        # values are only accepted in the preferred column.
        label_matches = self.labels.find_exact(field_name)
        # When the template anchor sits near the found label, the anchor is
        # authoritative: the value must be exactly at the anchored cell
        # (empty -> the value is genuinely missing; neighbouring rows/cols
        # belong to other fields/tables). When the anchor is far away, fall
        # back to a general scan around the label.
        for lr, lc, lv in label_matches:
            anchor_near_label = abs(row - lr) <= 3 and abs(col - lc) <= 3
            nearby = self.labels.find_near_label(lr, lc)
            for nr, nc, nv, direction, distance in nearby:
                if anchor_near_label and (nr != row or nc != col):
                    continue
                label_quality = CandidateScorer.score_label_match_quality(str(lv), canonical)
                candidates.append(Candidate(
                    value=nv, source="label_match",
                    row=nr, col=nc, sheet=sheet,
                    label_text=str(lv), label_row=lr, label_col=lc,
                    distance=distance, direction=direction,
                    raw_score=0.50 * label_quality,
                    reason=f"Label '{lv}' at {self._col_letter(lc)}{lr}, value at {self._col_letter(nc)}{nr} ({direction}, d={distance})",
                ))

        # Strategy 4: Alias match
        aliases = self._get_aliases(canonical)
        alias_matches = self.labels.find_aliases(aliases)
        # A matching label adjacent to an empty value anchor is evidence of
        # missing data, not permission to borrow a value from another table.
        if value in (None, "") and row and col and not (is_merged and merge_val is not None):
            if any(lr == row and 0 < col - lc <= 4 for lr, lc, *_ in (label_matches + alias_matches)):
                preferred_anchor_missing = True
        for lr, lc, lv, matched_alias in alias_matches:
            anchor_near_label = abs(row - lr) <= 3 and abs(col - lc) <= 3
            nearby = self.labels.find_near_label(lr, lc)
            for nr, nc, nv, direction, distance in nearby:
                if anchor_near_label and (nr != row or nc != col):
                    continue
                label_quality = CandidateScorer.score_label_match_quality(str(lv), canonical)
                candidates.append(Candidate(
                    value=nv, source="alias_match",
                    row=nr, col=nc, sheet=sheet,
                    label_text=str(lv), label_row=lr, label_col=lc,
                    distance=distance, direction=direction,
                    raw_score=0.45 * label_quality,
                    reason=f"Alias '{matched_alias}' → '{lv}' at {self._col_letter(lc)}{lr}",
                ))

        # Strategy 5: Fuzzy match
        fuzzy_matches = self.labels.find_fuzzy(field_name, threshold=0.65)
        for lr, lc, lv, ratio in fuzzy_matches[:3]:
            anchor_near_label = abs(row - lr) <= 3 and abs(col - lc) <= 3
            nearby = self.labels.find_near_label(lr, lc)
            for nr, nc, nv, direction, distance in nearby[:2]:
                if anchor_near_label and (nr != row or nc != col):
                    continue
                candidates.append(Candidate(
                    value=nv, source="fuzzy_match",
                    row=nr, col=nc, sheet=sheet,
                    label_text=str(lv), label_row=lr, label_col=lc,
                    distance=distance, direction=direction,
                    raw_score=0.30 * ratio,
                    reason=f"Fuzzy ({ratio:.0%}) '{lv}' at {self._col_letter(lc)}{lr}",
                ))

        # An explicit template anchor outranks broad label/alias/fuzzy
        # searches.  This prevents a valid value in a neighbouring table from
        # being misclassified as the anchored field.  If the anchor is a
        # label with no value, the field remains unresolved at that location.
        if preferred_authoritative:
            candidates = [candidate for candidate in candidates if candidate.source == "preferred_cell"]
        elif preferred_anchor_missing:
            candidates = []

        # Normalize textual numeric formats BEFORE scoring so that
        # '17-1/2"' -> 17.5 and '3K' -> 3000 are scored as the numbers they are.
        if spec and spec.quantity in self.NUMERIC_QUANTITIES:
            for c in candidates:
                c.value = self._normalize_numeric_value(c.value)

        # Score all candidates
        for c in candidates:
            c.final_score = CandidateScorer.score_candidate(c, canonical, self._assigned_cells)

        # Sort by final score
        candidates.sort(key=lambda c: -c.final_score)

        # Select best candidate
        if not candidates:
            anchor = f"{self._col_letter(col)}{row}" if row and col else ""
            reason = (
                f"Template anchor {anchor} has no value"
                if preferred_anchor_missing and anchor
                else f"Field '{field_name}' not found by any strategy"
            )
            return ExtractionResult(
                canonical_field=canonical, value=None, original_value=None, normalized_value=None,
                status="UNRESOLVED", confidence=0.0, certainty="LOW", source="template_anchor" if anchor else "not_found",
                cell=anchor, row=row, col=col, sheet=sheet,
                reason=reason,
                data_type=spec.quantity if spec else "text",
                canonical_unit=spec.unit if spec else "",
            )

        best = candidates[0]
        self._assigned_cells.add((best.row, best.col))

        # Normalize textual numeric formats for numeric fields:
        # '17-1/2"' -> 17.5, '3K' -> 3000, '18/32"' -> 0.5625
        if spec and spec.quantity in self.NUMERIC_QUANTITIES:
            best.value = self._normalize_numeric_value(best.value)

        # Conflict detection: check if second-best is very close
        status = "OK"
        if len(candidates) >= 2:
            second = candidates[1]
            if abs(best.final_score - second.final_score) < 0.10:
                if best.value != second.value:
                    status = "CONFLICT"

        # A single value under a compound oil/water label has no unambiguous
        # component identity. It is not two percentages and not necessarily oil.
        compound_composition = False
        if canonical in {"mud_report.oil_percent", "mud_report.water_percent"}:
            labels_left = [str(v).lower() for (r, c), v in self.cells.items()
                           if r == best.row and 0 < best.col - c <= 4 and isinstance(v, str)]
            compound_composition = any("oil" in v and "water" in v for v in labels_left)
            if compound_composition:
                status = "REVIEW_REQUIRED"
                best.reason = "Single source value under combined Oil / Water label; component assignment requires review"

        # Engineering validation
        validation = "ambiguous_composition" if compound_composition else self._validate_engineering(best.value, canonical, spec)

        # Confidence policy. A verified template anchor can be accepted as a
        # mapping method without pretending its numeric score is 0.99; typed
        # and engineering-invalid values always remain reviewable.
        decision = confidence_decision(best.final_score, critical)
        verified_template_anchor = preferred_authoritative or (
            best.source == "merge_cell"
            and best.row == row
            and (
                best.col == col
                or best.reason.startswith("Value right of merge-label")
            )
        )
        if verified_template_anchor and validation in {"valid", "missing"}:
            # A value selected through a repository-verified template anchor
            # is deterministic mapping evidence. Retain its measured score,
            # but do not classify it as confidence-review solely because the
            # generic spatial threshold expects 0.95/0.99.
            decision = "ACCEPT"
        if validation not in {"valid", "missing"} and status == "OK":
            status = "REVIEW_REQUIRED"
        elif best.source in NEVER_ACCEPTED_SOURCES and status == "OK":
            # M214: a fuzzy-label or purely spatial candidate is a suggestion, never an accepted fact - whatever
            # its numeric score.
            status = "REVIEW_REQUIRED"
        elif decision != "ACCEPT" and status == "OK":
            # A confidence-tier REVIEW/REJECT is not an accepted fact, even
            # when an explicit template coordinate selected the candidate.
            # Surface it in the persisted review matrix rather than only in a
            # summary counter.
            status = "REVIEW_REQUIRED"

        return ExtractionResult(
            canonical_field=canonical,
            value=best.value,
            original_value=best.original_value,
            normalized_value=best.value,
            status=status,
            confidence=best.final_score,
            certainty=mapping_certainty(best.final_score, method=best.source),
            source=best.source,
            cell=f"{self._col_letter(best.col)}{best.row}",
            row=best.row, col=best.col, sheet=sheet,
            original_label=best.label_text,
            reason=best.reason,
            candidates=[c.__dict__ for c in candidates[:5]],
            validation=validation,
            data_type=spec.quantity if spec else "text",
            canonical_unit=spec.unit if spec else "",
            engineering_bounds=get_engineering_bounds(canonical),
        )

    def _validate_engineering(self, value: Any, canonical: str, spec) -> str:
        """Engineering validation using canonical schema bounds."""
        if value is None:
            if spec and spec.critical:
                return "missing_required"
            return "missing"

        # Type check
        if spec and spec.quantity in ("length", "density", "pressure", "number", "integer",
                                       "force", "rpm", "angle", "rate", "dls", "area",
                                       "viscosity", "stress", "torque", "flow_rate", "volume"):
            try:
                num_val = float(str(value).replace(',', ''))
            except (ValueError, TypeError):
                return "invalid_type"

            # Mud weight arrives before its companion unit field may have been
            # visited. Its positive raw magnitude can exceed the canonical PCF
            # range (e.g. kg/m3), so defer upper-bound conversion until explicit
            # unit context is resolved; non-positive density is invalid in every
            # supported source unit and remains an immediate review.
            if canonical == "mud_report.mw":
                return "engineering_violation(mw<=0)" if num_val <= 0 else "valid"

            # Engineering bounds from canonical schema
            min_val, max_val = get_engineering_bounds(canonical)
            if min_val is not None and num_val < min_val:
                return f"below_minimum({min_val})"
            if max_val is not None and num_val > max_val:
                return f"above_maximum({max_val})"

            # Additional engineering rules
            key = canonical.split(".")[-1]
            if key in ("md", "tvd", "depth_in", "depth_out") and num_val < 0:
                return "engineering_violation(depth<0)"
            if key in ("inc",) and not (0 <= num_val <= 180):
                return "engineering_violation(inc_0_180)"
            if key in ("azi",) and not (0 <= num_val <= 360):
                return "engineering_violation(azi_0_360)"
            if key in ("dls",) and num_val < 0:
                return "engineering_violation(dls<0)"
            if key in ("mw",) and num_val <= 0:
                return "engineering_violation(mw<=0)"

        return "valid"

    NUMERIC_QUANTITIES = frozenset({
        "length", "density", "pressure", "number", "integer", "force", "rpm",
        "angle", "rate", "dls", "area", "viscosity", "stress", "torque",
        "flow_rate", "volume", "temperature", "currency",
    })

    # Unit tokens commonly embedded in DDR cell text after a number,
    # e.g. "72 pcf", "1234 m", "3 gpm". Matched ONLY as a trailing suffix,
    # so time-like strings ("24:00"), tokens ("N.C") and unit-only cells
    # ("m", "hr") are left untouched.
    _EMBEDDED_UNIT_RE = re.compile(
        r"^(-?\d+(?:[.,]\d+)?)\s*("
        r"pcf|ppg|sg|g/cc|g/cm3|kg/m3|kg/m\u00b3|lb/ft3|"
        r"m|ft|in|mm|cm|km|'|\u2032|"  # length
        r"psi|bar|kpa|mpa|kpsi|kg/cm2|"
        r"klbf|lbf|ton|mt|kg|lb|"
        r"rpm|gpm|lpm|l/min|m3/hr|m3/h|m/hr|m/h|ft/hr|ft/h|bbl/hr|bbl/min|spm|"
        r"bbl|m3|l|gal|cc|"
        r"cp|sec|s|"
        r"c|f|\u00b0c|\u00b0f|"
        r"hr|hrs|h|min|day|days|"
        r"deg|\u00b0|rad|"
        r"sqm|m2|m\u00b2|in2|in\u00b2|"
        r"ftlb|ft-lb|n-m|nm|kn-m|klbf-ft"
        r")$",
        re.IGNORECASE,
    )

    @staticmethod
    def _normalize_numeric_value(value: Any) -> Any:
        """Convert textual numeric formats used in real DDRs to numbers.

        Supported formats (for numeric quantities only):
            '17-1/2"'   -> 17.5     (mixed fraction)
            '18/32"'    -> 0.5625   (pure fraction)
            '3K'        -> 3000     (K shorthand, e.g. BOP working pressure)
            '72 pcf'    -> 72.0     (embedded unit suffix, e.g. '1234 m')
        Unparseable text is returned unchanged (validation/N.C policy applies).
        """
        if value is None or isinstance(value, (int, float)) or not isinstance(value, str):
            return value
        s = value.strip().replace('"', '').replace('\u201d', '').replace('\u201c', '')
        m = re.match(r"^(\d+)\s*-\s*(\d+)\s*/\s*(\d+)$", s)
        if m:
            return int(m.group(1)) + int(m.group(2)) / int(m.group(3))
        m = re.match(r"^(\d+)\s*/\s*(\d+)$", s)
        if m:
            return int(m.group(1)) / int(m.group(2))
        m = re.match(r"^(\d+(?:\.\d+)?)\s*[kK]$", s)
        if m:
            return float(m.group(1)) * 1000.0
        m = FieldExtractor._EMBEDDED_UNIT_RE.match(s)
        if m:
            return float(m.group(1).replace(",", ""))
        try:
            return float(s.replace(",", ""))
        except (ValueError, TypeError):
            return value

    @staticmethod
    def _get_aliases(canonical: str) -> List[str]:
        """Get aliases from canonical schema — THE centralized registry."""
        spec = FIELD_SPECS.get(canonical)
        if spec and spec.aliases:
            return list(spec.aliases)
        key = canonical.split(".")[-1].replace("_", " ")
        return [key]

    @staticmethod
    def _col_letter(col: int) -> str:
        result = ""
        while col > 0:
            col, remainder = divmod(col - 1, 26)
            result = chr(65 + remainder) + result
        return result


# ==================== Dynamic Table Extractor ====================

class DynamicTableExtractor:
    """Finds and extracts tables using header detection and row classification."""

    def __init__(self, cells: Dict[Tuple[int, int], Any], merge_analyzer: MergeCellAnalyzer):
        self.cells = cells
        self.merge = merge_analyzer

    def find_table_by_template(self, table_def: Dict, sheet: str = "") -> TableExtraction:
        """Extract table using template definition with dynamic fallback."""
        columns = table_def.get("columns", [])
        start_row = table_def.get("start_row", 0)

        if not columns or not start_row:
            return TableExtraction(name="unknown", sheet=sheet, status="INVALID_DEF")

        # Verify start_row has data
        has_data = any(
            self.cells.get((start_row, col_def.get("col", 0))) is not None
            for col_def in columns
        )

        actual_start = start_row
        if not has_data:
            # Dynamic search for header nearby
            header_keywords = [col_def.get("field", "") for col_def in columns[:3]]
            for r in range(max(1, start_row - 20), start_row + 20):
                matches = sum(
                    1 for col_def in columns
                    if self.cells.get((r, col_def.get("col", 0))) is not None
                    and any(kw.lower() in str(self.cells.get((r, col_def.get("col", 0)), "")).lower()
                           for kw in header_keywords if kw)
                )
                if matches >= 2:
                    actual_start = r + 1
                    break

        # Resolve configured columns against the nearest semantic header.  The
        # template's ``col`` remains a fallback/alias, not a hard positional
        # contract, so harmless inserted columns or reordered table fields do
        # not silently move values into the wrong canonical field.
        columns = self._resolve_semantic_columns(table_def, columns, actual_start)

        # Find end row with row classification
        end_row = actual_start
        blank_count = 0
        rejected_count = 0
        rejection_reasons = []
        end_marker = table_def.get("end_marker", "").lower()

        for r in range(actual_start, actual_start + 500):
            has_row_data = any(
                self.cells.get((r, col_def.get("col", 0))) is not None
                for col_def in columns
            )

            # Check end marker
            if end_marker:
                for c in range(1, 60):
                    val = self.cells.get((r, c))
                    if val and str(val).strip().lower() == end_marker:
                        return self._build_result(table_def, sheet, actual_start, r - 1,
                                                   columns, rejected_count, rejection_reasons)

            if has_row_data:
                # Classify the row
                row_class = self._classify_row(r, columns)
                if row_class == "data":
                    end_row = r
                    blank_count = 0
                else:
                    rejected_count += 1
                    rejection_reasons.append(f"R{r}: {row_class}")
            else:
                blank_count += 1
                if blank_count >= 3:
                    break

        return self._build_result(table_def, sheet, actual_start, end_row,
                                   columns, rejected_count, rejection_reasons)

    def _resolve_semantic_columns(self, table_def: Dict, columns: List[Dict], data_row: int) -> List[Dict]:
        """Resolve table columns from contextual header labels.

        Positional template coordinates are deliberately retained as a
        fallback because they are useful for sparse/merged legacy templates.
        When a nearby row contains semantic labels, however, the labels win.
        This is generic and configuration-driven; it contains no workbook or
        company-specific coordinates.
        """
        if not columns:
            return columns

        aliases = {
            "from": {"from", "start", "time from", "begin", "begin time"},
            "to": {"to", "end", "time to", "end time"},
            "hrs": {"hrs", "hours", "duration", "h", "hours worked"},
            "code": {"code", "main code", "activity code", "no"},
            "sub code": {"sub code", "sub-code", "subcategory"},
            "main phase": {"main phase", "phase", "activity"},
            "status": {"status", "state"},
            "rig activity": {"rig activity", "activity", "description", "remarks", "remark"},
            "activity": {"activity", "description", "remarks", "remark"},
        }

        def normalize(value):
            return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()

        expected = []
        for column in columns:
            label = normalize(column.get("field") or column.get("canonical", "").split(".")[-1])
            candidates = {label} | {normalize(item) for item in column.get("aliases", [])}
            candidates |= aliases.get(label, set())
            expected.append({normalize(item) for item in candidates if normalize(item)})

        explicit_header = table_def.get("header_row")
        candidate_rows = [explicit_header] if explicit_header else range(max(1, data_row - 6), data_row)
        best = None
        for row in candidate_rows:
            if not row:
                continue
            matches = []
            used = set()
            for col_index, candidates in enumerate(expected):
                found = None
                for (r, c), value in self.cells.items():
                    if r != row or c in used:
                        continue
                    token = normalize(value)
                    if token in candidates or any(token == item or token.startswith(item + " ") for item in candidates if len(item) >= 3):
                        found = c
                        break
                if found is not None:
                    matches.append((col_index, found))
                    used.add(found)
            if len(matches) >= 2 and (best is None or len(matches) > len(best)):
                best = matches
        if best is None:
            return columns
        resolved = [dict(column) for column in columns]
        for index, col in best:
            resolved[index]["col"] = col
        return resolved

    def _classify_row(self, row: int, columns: List[Dict]) -> str:
        """Classify a row as: data, header_repeat, subtotal, footer, note, unit_row, title."""
        values = []
        for col_def in columns:
            c = col_def.get("col", 0)
            val = self.cells.get((row, c))
            if val is None:
                val, _ = self.merge.get_value(row, c)
            if val is not None and str(val).strip():
                values.append(str(val).strip().lower())

        if not values:
            return "empty"
        if all(value.startswith("=") for value in values):
            # No cached measurement or entered source value in this row.
            # Formula expressions remain in RawDocument, not phantom records.
            return "formula_only"

        all_text = " ".join(values)

        # Check for repeated header
        header_keywords = [col_def.get("field", "").lower() for col_def in columns]
        header_match = sum(1 for v in values if any(kw in v for kw in header_keywords if kw))
        # Exact header-cell match (e.g. a "Name" cell inside a Boats table) is
        # always a repeated header, even when only one column matched.
        exact_header = any(
            any(str(v).strip() == kw for kw in header_keywords if kw)
            for v in values
        )
        if header_match >= len(columns) * 0.5 or exact_header:
            return "header_repeat"

        # Check for subtotal/footer — word-boundary match only, so
        # ordinary text containing the letters of a keyword ("Resume" has
        # 'sum' inside it) is never mistaken for a subtotal row.
        if re.search(r"\b(?:total|subtotal|sum|average|avg)\b", all_text, re.IGNORECASE):
            return "subtotal"

        # Footer / free-text blocks that must not leak into table records
        footer_markers = [
            "equipment to be sent back", "request:", "prepared by", "approved by",
            "note#", "note:", "notes:", "remark", "material request", "comment",
        ]
        if any(kw in all_text for kw in footer_markers):
            numeric_count = sum(1 for v in values if self._is_numeric(v))
            if numeric_count < len(values) * 0.3:
                return "note"

        # Check for notes — only STANDALONE placeholder tokens, never "-"
        # inside dates ('15-Oct-2024') or size strings ('17-1/2"'). A row
        # is a note only when PLACEHOLDER-DOMINATED (>= half its cells are
        # placeholder tokens): real BOP/equipment rows legitimately carry
        # "-" in one or two cells (e.g. rams="-" for an annular) and must
        # not be discarded.
        placeholder_tokens = ("-", "--", "n/a", "na", "not available", "n.c")
        placeholder_count = sum(1 for v in values if v in placeholder_tokens)
        if placeholder_count and placeholder_count >= len(values) * 0.5:
            numeric_count = sum(1 for v in values if self._is_numeric(v))
            if numeric_count < len(values) * 0.3:
                return "note"

        return "data"

    @staticmethod
    def _is_numeric(text: str) -> bool:
        try:
            float(text.replace(',', '').replace(' ', ''))
            return True
        except (ValueError, TypeError):
            return False

    def _build_result(self, table_def, sheet, start_row, end_row,
                       columns, rejected_count, rejection_reasons):
        records = []
        for r in range(start_row, end_row + 1):
            # The start row is a template anchor and can itself be a
            # repeated header / unit row (e.g. Boats tables whose only
            # populated row is the header). Every row inside the range is
            # classified so header/subtotal/footer/note rows never leak
            # into records as phantom data.
            row_class = self._classify_row(r, columns)
            if row_class != "data":
                reason = f"R{r}: {row_class}"
                if reason not in rejection_reasons:
                    rejected_count += 1
                    rejection_reasons.append(reason)
                continue
            record = {}
            has_value = False
            for col_def in columns:
                c = col_def.get("col", 0)
                val = self.cells.get((r, c))
                if val is None:
                    val, _ = self.merge.get_value(r, c)
                if val is not None:
                    has_value = True
                    canonical = col_def.get("canonical", "")
                    # P0-4: Preserve canonical namespace
                    if canonical:
                        key = canonical  # Keep full path: survey.md, bha.od
                        # Normalize textual numerics for numeric quantities
                        # (e.g. BOP working pressure '3K' -> 3000 psi).
                        spec = FIELD_SPECS.get(canonical)
                        if spec and spec.quantity in FieldExtractor.NUMERIC_QUANTITIES:
                            val = FieldExtractor._normalize_numeric_value(val)
                    else:
                        key = col_def.get("field", f"col_{c}")
                    record[key] = val
            if has_value and record:
                record["_source_row"] = r
                record["_source_cells"] = {
                    str(col_def.get("canonical") or col_def.get("field")): f"R{r}C{col_def.get('col')}"
                    for col_def in columns
                }
                is_morning_table = any(
                    str(column.get("canonical", "")).startswith("time_log_morning.")
                    for column in columns
                )
                if is_morning_table and record.get("time_log_morning.time_from") in (None, ""):
                    record["_classification"] = "continuation"
                    record["_review_reason"] = "Continuation text has no independent time anchor"
                records.append(record)

        return TableExtraction(
            name=table_def.get("columns", [{}])[0].get("field", "table") if table_def.get("columns") else "table",
            sheet=sheet,
            start_row=start_row,
            end_row=end_row,
            columns=columns,
            records=records,
            row_count=len(records),
            confidence=0.90 if records else 0.0,
            rejected_rows=rejected_count,
            rejection_reasons=rejection_reasons,
        )


# ==================== Excel Intelligence (Main Orchestrator) ====================

class ExcelIntelligence:
    """Main orchestrator for robust Excel extraction."""

    def __init__(
        self,
        workbook,
        template: Dict = None,
        source_file: Optional[str] = None,
        cached_workbook=None,
        profile=None,
    ):
        self.workbook = workbook
        self.report_profile = profile
        # openpyxl may discard the input path (notably when given a Path
        # object). The caller at the file boundary supplies it explicitly so
        # IR provenance never degrades to an empty source document.
        if source_file and not getattr(workbook, "filename", None):
            try:
                workbook.filename = str(source_file)
            except Exception:
                pass
        self.template = template or {}
        # Both Excel and MinerU are adapted to the same raw IR before the
        # canonical schema mapper runs.  It retains hidden/merged/formula
        # provenance without changing the established extraction semantics.
        self.raw_document = raw_document_from_workbook(
            workbook,
            cached_workbook=cached_workbook,
            source_file=source_file,
        )
        self.cell_cache = {}
        self.merge_analyzers = {}
        self.label_detectors = {}
        self._build_cache()
        self.activity_catalog = self._load_activity_catalog()

    def _load_activity_catalog(self) -> ComboCatalog:
        """Load the workbook's authoritative Activity Codes catalogue.

        The catalogue is read from the same Excel IR as all business values.
        If a workbook has no catalogue, the application DDR catalogue is used
        only for the proven DDR activity convention; values still go through
        the unresolved/review path when they do not match it.
        """
        rows = []
        for raw_cell in self.raw_document.cells:
            if "activity" not in str(raw_cell.location.sheet or "").casefold() and "code" not in str(raw_cell.location.sheet or "").casefold():
                continue
            rows.append(raw_cell)
        if not rows:
            return DEFAULT_ACTIVITY_CATALOG
        by_row = {}
        for cell in rows:
            by_row.setdefault(cell.location.row, {})[cell.location.column] = cell.value
        catalog_rows = [
            (values.get(1), values.get(2), values.get(3))
            for _row, values in sorted(by_row.items())
        ]
        catalog = ComboCatalog.from_activity_rows(catalog_rows)
        return catalog if catalog.main_labels or catalog.sub_labels else DEFAULT_ACTIVITY_CATALOG

    def _build_cache(self):
        """Build all mapping indexes from the common raw IR.

        The workbook is adapted once in ``__init__``.  Reading worksheet cells
        again here would create a second extraction architecture and could
        disagree on formulas, merges, or provenance.
        """
        by_sheet: Dict[str, List[Any]] = {}
        for raw_cell in self.raw_document.cells:
            sheet = raw_cell.location.sheet
            if not sheet:
                continue
            by_sheet.setdefault(sheet, []).append(raw_cell)

        for sheet, raw_cells in by_sheet.items():
            if sheet.lower() == "setting":
                continue
            cells = {
                (raw_cell.location.row, raw_cell.location.column): raw_cell.value
                for raw_cell in raw_cells
                if raw_cell.location.row is not None
                and isinstance(raw_cell.location.column, int)
                and raw_cell.value is not None
                and str(raw_cell.value).strip()
            }
            self.cell_cache[sheet] = cells
            self.merge_analyzers[sheet] = MergeCellAnalyzer.from_raw_cells(
                self.raw_document.cells, sheet
            )
            self.label_detectors[sheet] = LabelDetector(cells)

    # Quantities that must hold numeric values. Non-numeric source tokens
    # (e.g. "N.C") are converted to NULL and preserved as provenance.
    NUMERIC_QUANTITIES = frozenset({
        "length", "density", "pressure", "number", "integer", "force", "rpm",
        "angle", "rate", "dls", "area", "viscosity", "stress", "torque",
        "flow_rate", "volume", "temperature", "currency",
    })

    def extract_generic(self) -> ImportReport:
        """Extract generic-workbook proposals without treating proximity as truth.

        No generic workbook has template authority.  Every field candidate is
        therefore surfaced for operator review, and only an adjacent value is
        considered. Repeated labels, multiple nearby values, and unresolved
        labels remain explicit conflicts rather than first-match guesses.
        """
        started = time.time()
        report = ImportReport(
            file_name=getattr(self.workbook, "filename", ""),
            template_version="generic-ir",
            raw_document=self.raw_document,
        )
        canonical = {}
        from core.semantic_tables import detect_tables, header_key

        canonical_header_keys = {
            header_key(alias)
            for spec in FIELD_SPECS.values()
            for alias in spec.aliases
            if header_key(alias)
        }
        if self.report_profile is not None:
            canonical_header_keys.update(
                header_key(alias) for alias in self.report_profile.aliases
                if header_key(alias)
            )
        tables, consumed = detect_tables(self.cell_cache, profile=self.report_profile)
        for sheet, storage, mapping, first, last, rows in tables:
            normalized_rows = self._normalize_table_records(
                rows, storage, source_sheet=sheet,
                source_file=self.raw_document.source_file,
                activity_catalog=self.activity_catalog,
            )
            canonical.setdefault(storage, []).extend(normalized_rows)
            report.table_results.append(TableExtraction(
                name=storage, sheet=sheet, start_row=first, end_row=last,
                columns=[{"canonical": path, "col": col} for path, col in mapping.items()],
                records=rows, row_count=len(rows), confidence=0.8,
            ))
        report.tables_detected = len(tables)
        report.total_rows_extracted = sum(len(table[-1]) for table in tables)
        # Generic header recognition identifies row/column candidates, not
        # authoritative business values. Count every populated table cell as
        # requiring the same explicit review as generic scalar candidates.
        report.fields_detected += sum(
            1
            for _sheet, _storage, _mapping, _first, _last, rows in tables
            for record in rows
            for path, value in record.items()
            if not str(path).startswith("_") and value not in (None, "")
        )
        report.fields_review = report.fields_detected

        raw_cells = {
            (cell.location.sheet or "", cell.location.row, cell.location.column): cell
            for cell in self.raw_document.cells
        }
        observations = {}
        # Per-sheet insertion order of the cell cache, so the 5x5 neighbourhood
        # below can be read by direct lookup (formerly a full-sheet scan per
        # text cell, O(text cells x cells)) while keeping the original order.
        cell_order = {}
        for raw_cell in self.raw_document.cells:
            loc = raw_cell.location
            sheet = loc.sheet or ""
            row = loc.row or 0
            col = loc.column if isinstance(loc.column, int) else 0
            if (sheet, row, col) in consumed:
                continue
            if not isinstance(raw_cell.value, str) or not raw_cell.value.strip():
                continue
            label = raw_cell.value.strip()
            sheet_cells = self.cell_cache.get(sheet, {})
            order = cell_order.get(sheet)
            if order is None:
                order = cell_order[sheet] = {key: index for index, key in enumerate(sheet_cells)}
            nearby_values = [
                str(value).strip()
                for _index, value in sorted(
                    (order[(r, c)], sheet_cells[(r, c)])
                    for r in range(row - 2, row + 3)
                    for c in range(col - 2, col + 3)
                    if (r, c) in order
                )
                if value not in (None, "")
            ]
            context = " ".join(
                [f"{sheet} {raw_cell.table or ''} {raw_cell.section_title or ''}"]
                + nearby_values
            )
            profile_field = self.report_profile.resolve(label) if self.report_profile is not None else None
            field_path = profile_field or resolve_canonical_field(label, context)
            if not field_path:
                continue

            # Generic proximity is only a candidate generator. The old
            # seven-cell horizontal scan could borrow unrelated product codes
            # or values from another field; limit the search to a small,
            # local neighborhood and retain every competing candidate.
            candidate_cells = []
            candidate_groups = (
                ((row, col + 1), (row + 1, col)),
                ((row, col + 2), (row + 2, col)),
            )
            for candidate_group in candidate_groups:
                for candidate_row, candidate_col in candidate_group:
                    value = self.cell_cache.get(sheet, {}).get((candidate_row, candidate_col))
                    if value in (None, ""):
                        continue
                    # Use the candidate cell's own label identity, not the
                    # source label's contextual resolver (which can otherwise
                    # misclassify a section heading as a repeated alias).
                    if isinstance(value, str) and (
                        resolve_canonical_field(value.strip(), "")
                        or header_key(value) in canonical_header_keys
                    ):
                        continue
                    candidate_raw = raw_cells.get((sheet, candidate_row, candidate_col))
                    candidate_cells.append({
                        "value": value,
                        "row": candidate_row,
                        "column": candidate_col,
                        "cell": candidate_raw.location.cell if candidate_raw else f"R{candidate_row}C{candidate_col}",
                        "sheet": sheet,
                        "direction": "right" if candidate_row == row else "below",
                    })
                if candidate_cells:
                    break
            observations.setdefault(field_path, []).append({
                "label": label,
                "profile_mapped": bool(profile_field),
                "sheet": sheet,
                "row": row,
                "column": col,
                "cell": loc.cell,
                "candidates": candidate_cells,
            })

        for field_path, field_observations in observations.items():
            spec = FIELD_SPECS.get(field_path)
            first_observation = field_observations[0]
            field_profile_mapped = any(item.get("profile_mapped") for item in field_observations)
            all_candidates = [
                candidate
                for observation in field_observations
                for candidate in observation["candidates"]
            ]
            conflict = len(field_observations) != 1 or len(all_candidates) > 1
            chosen = all_candidates[0] if len(all_candidates) == 1 and not conflict else None
            if chosen is not None:
                normalized = normalize_canonical_value(chosen["value"], field_path)
                proposal = normalized.normalized_value if normalized.ok else None
                validation = normalized.validation_state
                reason = (
                    "Generic label/value proximity is a proposal only; operator confirmation is required."
                    if normalized.ok or normalized.missing
                    else normalized.review_reason or "Candidate failed canonical validation."
                )
                original_value = chosen["value"]
                source_cell = chosen["cell"]
                source_row = chosen["row"]
                source_column = chosen["column"]
                source_sheet = chosen["sheet"]
            else:
                normalized = None
                proposal = None
                validation = "ambiguous" if conflict else "unresolved"
                reason = (
                    "Repeated canonical labels or multiple nearby values make this mapping ambiguous."
                    if conflict
                    else "Canonical label has no adjacent source value."
                )
                original_value = None
                source_cell = first_observation["cell"]
                source_row = first_observation["row"]
                source_column = first_observation["column"]
                source_sheet = first_observation["sheet"]

            status = "CONFLICT" if conflict else "REVIEW_REQUIRED"
            candidate_metadata = [dict(candidate) for candidate in all_candidates]
            result = ExtractionResult(
                canonical_field=field_path,
                value=proposal,
                original_value=original_value,
                status=status,
                confidence=0.82 if chosen is not None else 0.0,
                certainty=mapping_certainty(0.82, "label_match") if chosen is not None else "LOW",
                source=(f"report-profile:{self.report_profile.key}:v{self.report_profile.version}"
                        if field_profile_mapped and self.report_profile is not None else "generic-semantic"),
                cell=source_cell,
                row=source_row,
                col=source_column,
                sheet=source_sheet,
                original_label=first_observation["label"],
                reason=reason,
                candidates=candidate_metadata,
                validation=validation,
                data_type=normalized.expected_type if normalized else (spec.quantity if spec else ""),
                canonical_unit=spec.unit if spec else "",
                engineering_bounds=get_engineering_bounds(field_path),
            )
            report.field_results.append(result)
            report.fields_detected += 1
            report.fields_review += 1
            if chosen is None:
                report.fields_unresolved += 1
            report.source_tokens[field_path] = {
                "original_value": original_value,
                "normalized_value": proposal,
                "sheet": source_sheet,
                "cell": source_cell,
                "expected_type": result.data_type,
                "status": "MAPPING_CONFLICT" if conflict else "REVIEW",
                "review": True,
                "candidates": candidate_metadata,
            }

            section, key = field_path.split(".", 1)
            storage_section = {
                "time_log": "time_logs_24h",
                "time_log_morning": "time_logs_morning",
            }.get(section, section)
            if storage_section in {"time_logs_24h", "time_logs_morning"}:
                canonical.setdefault(storage_section, [{}])[0][key] = proposal
            else:
                canonical.setdefault(storage_section, {})[key] = proposal
            report.field_provenance[field_path] = {
                "source_file": self.raw_document.source_file,
                "source_sheet": source_sheet,
                "source_cell": source_cell,
                "source_row": source_row,
                "source_column": source_column,
                "original_value": original_value,
                "normalized_value": proposal,
                "extraction_method": "generic-semantic",
                "confidence": result.confidence,
                "validation_state": validation,
                "review_state": "review",
                "candidate_sources": candidate_metadata,
            }

        self._rescue_missing_report_date(report, canonical)
        report.canonical_json = canonical
        report.extraction_time_ms = (time.time() - started) * 1000
        return report

    def extract(self) -> ImportReport:
        """Run full extraction pipeline."""
        start_time = time.time()
        report = ImportReport(
            file_name=getattr(self.workbook, 'filename', ''),
            template_version=self.template.get("version", "none"),
            raw_document=self.raw_document,
        )

        canonical = {}

        for sheet_key, sheet_data in self.template.items():
            if not sheet_key.startswith("sheet_"):
                continue

            actual_sheet = self._resolve_sheet(sheet_key)
            if not actual_sheet:
                continue

            cells = self.cell_cache.get(actual_sheet, {})
            merge = self.merge_analyzers.get(actual_sheet)
            labels = self.label_detectors.get(actual_sheet)
            extractor = FieldExtractor(cells, merge, labels)
            table_extractor = DynamicTableExtractor(cells, merge)

            for section_name, section_data in sheet_data.items():
                if isinstance(section_data, list):
                    for field_def in section_data:
                        canonical_path = field_def.get("canonical", "")
                        if not canonical_path:
                            continue

                        result = extractor.extract(field_def, canonical_path, actual_sheet)
                        report.field_results.append(result)

                        # FieldExtractor owns the final status decision after
                        # applying confidence, template-anchor authority, and
                        # engineering validation. Do not recompute a second,
                        # conflicting confidence decision here.
                        if result.status in {"OK", "REVIEW_REQUIRED"}:
                            report.fields_detected += 1

                        if result.status == "OK":
                            report.fields_accepted += 1
                            self._store_scalar(report, canonical, canonical_path, result, actual_sheet)
                            if canonical_path in report.source_tokens:
                                # Typed normalization rejected the candidate;
                                # keep the record as NULL but force explicit
                                # review instead of silently accepting it.
                                report.fields_accepted = max(0, report.fields_accepted - 1)
                                result.status = "REVIEW_REQUIRED"
                                report.fields_review += 1
                        elif result.status == "REVIEW_REQUIRED":
                            report.fields_review += 1
                            self._store_scalar(report, canonical, canonical_path, result, actual_sheet)
                        elif result.status == "CONFLICT":
                            report.fields_conflict += 1
                            self._store_scalar(report, canonical, canonical_path, result, actual_sheet)
                        elif result.status == "UNRESOLVED":
                            report.fields_unresolved += 1

                        # Confidence distribution
                        if result.confidence >= 0.95:
                            report.confidence_distribution[">=0.95"] += 1
                        elif result.confidence >= 0.70:
                            report.confidence_distribution["0.70-0.94"] += 1
                        else:
                            report.confidence_distribution["<0.70"] += 1

                        # Validation errors
                        if result.validation and result.validation != "valid":
                            report.validation_errors += 1

                elif isinstance(section_data, dict):
                    if "columns" in section_data:
                        table_result = table_extractor.find_table_by_template(
                            section_data, actual_sheet
                        )
                        report.table_results.append(table_result)
                        report.tables_detected += 1
                        report.total_rows_extracted += table_result.row_count
                        report.rejected_rows += table_result.rejected_rows

                        if table_result.records:
                            first_canon = section_data["columns"][0].get("canonical", "")
                            if "." in first_canon:
                                section = first_canon.split(".")[0]
                            else:
                                section = section_name.lower().replace(" ", "_")
                            key_map = {
                                "time_log": "time_logs_24h",
                                "time_log_morning": "time_logs_morning",
                                "survey": "surveys",
                                "mud_chemical": "bulk_materials",
                                "bha": "bha_components",
                                "downhole": "downhole_equipment",
                                "drilling_param": "drilling_params_table",
                                "scr": "scr_data",
                                "bop": "bop_components",
                                "formation": "formation_data",
                                "solid_control": "solid_control",
                                "transport": "boats",
                                "lookahead": "lookahead",
                                "service": "service_companies",
                                "cement": "cement_additives",
                                "fuel_water": "fuel_water_data",
                                "casing": "casing_data",
                                "pob": "pob_data",
                                "time_breakdown": "time_breakdown",
                            }
                            storage_key = key_map.get(section, section)
                            normalized = self._normalize_table_records(
                                table_result.records, storage_key,
                                source_sheet=actual_sheet,
                                source_file=report.raw_document.source_file if report.raw_document is not None else report.file_name,
                                activity_catalog=self.activity_catalog,
                            )
                            canonical.setdefault(storage_key, []).extend(normalized)
                    else:
                        for sub_key, sub_data in section_data.items():
                            if isinstance(sub_data, list):
                                for field_def in sub_data:
                                    canon = field_def.get("canonical", "")
                                    if canon:
                                        result = extractor.extract(field_def, canon, actual_sheet)
                                        report.field_results.append(result)
                                        if result.status == "OK" and result.confidence >= 0.70:
                                            report.fields_detected += 1
                                            self._store_scalar(report, canonical, canon, result, actual_sheet)
                            elif isinstance(sub_data, dict) and "columns" in sub_data:
                                table_result = table_extractor.find_table_by_template(sub_data, actual_sheet)
                                report.table_results.append(table_result)
                                report.tables_detected += 1
                                report.total_rows_extracted += table_result.row_count
                                if table_result.records:
                                    first_canon = sub_data["columns"][0].get("canonical", "")
                                    section = first_canon.split(".")[0] if "." in first_canon else sub_key
                                    key_map = {
                                        "time_log": "time_logs_24h",
                                        "time_log_morning": "time_logs_morning",
                                        "survey": "surveys",
                                        "mud_chemical": "bulk_materials",
                                        "bha": "bha_components",
                                        "downhole": "downhole_equipment",
                                        "drilling_param": "drilling_params_table",
                                        "scr": "scr_data",
                                        "bop": "bop_components",
                                        "formation": "formation_data",
                                        "solid_control": "solid_control",
                                        "transport": "boats",
                                        "lookahead": "lookahead",
                                        "service": "service_companies",
                                        "cement": "cement_additives",
                                        "fuel_water": "fuel_water_data",
                                        "casing": "casing_data",
                                        "pob": "pob_data",
                                        "time_breakdown": "time_breakdown",
                                    }
                                    storage_key = key_map.get(section, section)
                                    normalized = self._normalize_table_records(
                                        table_result.records, storage_key,
                                        source_sheet=actual_sheet,
                                        source_file=report.raw_document.source_file if report.raw_document is not None else report.file_name,
                                        activity_catalog=self.activity_catalog,
                                    )
                                    canonical.setdefault(storage_key, []).extend(normalized)

        # Assemble report_date from report_year/report_month/report_day when
        # the template provides the parts but the workbook has no single
        # date cell (OEOC DDR Remark: 2024 / Oct / 22).
        daily = canonical.get("daily_report")
        if isinstance(daily, dict) and not daily.get("report_date"):
            assembled = self._assemble_date(
                daily.get("report_year"), daily.get("report_month"),
                daily.get("report_day"),
            )
            if assembled is not None:
                daily["report_date"] = assembled.isoformat()
                daily["report_date_source"] = "assembled(year/month/day)"
                components = [
                    report.field_provenance.get(f"daily_report.{part}")
                    for part in ("report_year", "report_month", "report_day")
                ]
                components = [component for component in components if component]
                source_sheets = list(dict.fromkeys(component.get("source_sheet", "") for component in components))
                report.field_provenance["daily_report.report_date"] = {
                    "source_file": report.raw_document.source_file if report.raw_document is not None else "",
                    "source_sheet": source_sheets[0] if len(source_sheets) == 1 else source_sheets,
                    "source_cell": [component.get("source_cell") for component in components],
                    "merged_cell": [component.get("merged_cell") for component in components],
                    "source_header": [component.get("source_header") for component in components],
                    "source_row": [component.get("source_row") for component in components],
                    "source_column": [component.get("source_column") for component in components],
                    "original_value": [component.get("original_value") for component in components],
                    "normalized_value": daily["report_date"],
                    "extraction_method": "assembled-date",
                    "confidence": min((component.get("confidence", 0.0) for component in components), default=0.0),
                    "validation_state": "valid",
                    "review_state": "accepted",
                    "components": components,
                }

        # Best-effort rescue for report_date when assembly/mapping missed it.
        self._rescue_missing_report_date(report, canonical)

        # Resolve the companion unit only after all scalar anchors have been
        # visited: OEOC places MW Unit on the row below Mud Weight. The
        # canonical payload is pcf; the untouched source magnitude/unit remain
        # in source_tokens, field_provenance, and the raw-cell IR.
        mud_values = canonical.get("mud_report")
        if isinstance(mud_values, dict) and mud_values.get("mw") not in (None, ""):
            import re
            from core.mud_records import mud_density_pcf
            from core.unit_manager import UnitManager

            canonical_path = "mud_report.mw"
            provenance = report.field_provenance.get(canonical_path, {})
            field_result = next((result for result in report.field_results
                                 if result.canonical_field == canonical_path
                                 and result.cell == provenance.get("source_cell")), None)
            source_token = report.source_tokens.get(canonical_path, {})
            original = provenance.get("original_value", source_token.get("original_value", mud_values.get("mw")))
            source_unit = str(mud_values.get("mw_unit") or "").strip()
            if not source_unit and isinstance(original, str):
                _magnitude, suffix = UnitManager.detect_unit(original)
                source_unit = suffix
            if not source_unit:
                label = " ".join(str(item or "") for item in (
                    provenance.get("source_header"),
                    field_result.original_label if field_result else "",
                ))
                match = re.search(r"(?<![A-Za-z])(pcf|lb/ft(?:3|³)|ppg|lb/gal|sg|kg/m3)(?![A-Za-z])", label, re.I)
                source_unit = match.group(1) if match else ""

            try:
                normalized_mud, density_lineage = mud_density_pcf({"mw": original, "mw_unit": source_unit})
            except (TypeError, ValueError, OverflowError) as exc:
                mud_values["mw_source"] = original
                mud_values["mw"] = None
                if source_unit:
                    mud_values["mw_unit"] = source_unit
                else:
                    mud_values.pop("mw_unit", None)
                review = {
                    "original_value": original,
                    "normalized_value": None,
                    "source_unit": source_unit or None,
                    "cell": provenance.get("source_cell", ""),
                    "sheet": provenance.get("source_sheet", ""),
                    "expected_type": "density",
                    "status": "SOURCE_UNIT_REQUIRED" if not source_unit else "ENGINEERING_REVIEW",
                    "review": True,
                    "reason": str(exc),
                }
                report.source_tokens[canonical_path] = review
                provenance.update({
                    "original_value": original,
                    "normalized_value": None,
                    "source_unit": source_unit or None,
                    "normalized_unit": None,
                    "validation_state": "needs_review",
                    "review_state": "review",
                    "unit_resolution_error": str(exc),
                })
                if field_result is not None:
                    was_accepted = field_result.status == "OK"
                    field_result.value = None
                    field_result.normalized_value = None
                    field_result.canonical_unit = "pcf"
                    field_result.validation = "unit_required" if not source_unit else "invalid_unit_conversion"
                    field_result.status = "REVIEW_REQUIRED"
                    field_result.reason = str(exc)
                    if was_accepted:
                        report.fields_accepted = max(0, report.fields_accepted - 1)
                        report.fields_review += 1
                for raw_cell in report.raw_document.cells if report.raw_document is not None else ():
                    if raw_cell.location.sheet == provenance.get("source_sheet") and raw_cell.location.cell == provenance.get("source_cell"):
                        raw_cell.normalized_value = None
                        raw_cell.normalized_unit = None
                        raw_cell.validation_state = "needs_review"
                        raw_cell.review_state = "review"
                        break
            else:
                mud_values["mw"] = normalized_mud["mw"]
                mud_values["mw_unit"] = "PCF"
                report.source_tokens[canonical_path] = {
                    "original_value": original,
                    "normalized_value": normalized_mud["mw"],
                    "source_unit": density_lineage["source_unit"],
                    "normalized_unit": "pcf",
                    "conversion_rule": density_lineage["conversion_rule"],
                    "unit_record": density_lineage,
                    "cell": provenance.get("source_cell", ""),
                    "sheet": provenance.get("source_sheet", ""),
                    "expected_type": "density",
                    "status": "SOURCE_UNIT_RESOLVED",
                    "review": False,
                }
                mud_values.pop("mw_source", None)
                provenance.update({
                    "original_value": original,
                    "normalized_value": normalized_mud["mw"],
                    "source_unit": density_lineage["source_unit"],
                    "normalized_unit": "pcf",
                    "conversion_rule": density_lineage["conversion_rule"],
                    "unit_record": density_lineage,
                    "validation_state": "valid",
                })
                if field_result is not None and field_result.validation in {"valid", "missing"}:
                    field_result.value = normalized_mud["mw"]
                    field_result.normalized_value = normalized_mud["mw"]
                    field_result.canonical_unit = "pcf"
                    field_result.validation = "valid"
                    if field_result.status == "OK":
                        field_result.reason = "Explicit source density converted to canonical pcf"
                if field_result is not None:
                    provenance["review_state"] = "accepted" if field_result.status == "OK" else "review"
                for raw_cell in report.raw_document.cells if report.raw_document is not None else ():
                    if raw_cell.location.sheet == provenance.get("source_sheet") and raw_cell.location.cell == provenance.get("source_cell"):
                        raw_cell.normalized_value = normalized_mud["mw"]
                        raw_cell.normalized_unit = "pcf"
                        raw_cell.validation_state = "valid"
                        raw_cell.review_state = "accepted" if field_result is None or field_result.status == "OK" else "review"
                        break
                if UnitManager.normalize(density_lineage["source_unit"]) != "pcf":
                    report.unit_conversions += 1

        # The DDR Remark header field has its own explicit PCF semantic and
        # persistence slot. It is not the mud-sample value normalized above.
        header_mw = (canonical.get("daily_report") or {}).get("mw_pcf")
        header_provenance = report.field_provenance.get("daily_report.mw_pcf")
        if header_mw not in (None, "") and header_provenance is not None:
            header_provenance.update({
                "source_unit": "pcf",
                "normalized_unit": "pcf",
                "conversion_rule": "pcf->pcf identity (DDR header field mapping)",
            })

        report.canonical_json = canonical
        report.extraction_time_ms = (time.time() - start_time) * 1000
        return report

    def _rescue_missing_report_date(self, report: ImportReport, canonical: Dict) -> None:
        """Best-effort report_date rescue for real-world DDR sheets.

        Runs only when daily_report.report_date is still missing. Tries:
        1) well_info.report_date (already extracted)
        2) a single unambiguous date cell near a report/date label in the workbook
        Never guesses ambiguous dates.
        """
        daily = canonical.get("daily_report")
        if not isinstance(daily, dict) or daily.get("report_date") not in (None, ""):
            return
        # 1) copy from well_info
        well_info = canonical.get("well_info")
        if isinstance(well_info, dict) and well_info.get("report_date") not in (None, ""):
            daily["report_date"] = well_info["report_date"]
            daily["report_date_source"] = "copied_from_well_info"
            report.field_provenance["daily_report.report_date"] = {
                "source_file": report.raw_document.source_file if report.raw_document is not None else "",
                "source_sheet": "",
                "source_cell": "well_info.report_date",
                "original_value": well_info.get("report_date"),
                "normalized_value": daily["report_date"],
                "extraction_method": "cross-section-copy",
                "confidence": 0.95,
                "validation_state": "valid",
                "review_state": "accepted",
            }
            return
        # 2) scan workbook for label+date cell
        found = self._scan_workbook_for_report_date()
        if not found:
            return
        daily["report_date"] = found["value"]
        daily["report_date_source"] = "label_scan"
        report.field_provenance["daily_report.report_date"] = {
            "source_file": report.raw_document.source_file if report.raw_document is not None else "",
            "source_sheet": found.get("sheet", ""),
            "source_cell": found.get("cell", ""),
            "original_value": found.get("original"),
            "normalized_value": found["value"],
            "extraction_method": "label-scan",
            "confidence": 0.8,
            "validation_state": "warning",
            "review_state": "accepted_with_warning",
            "label": found.get("label", ""),
        }

    def _scan_workbook_for_report_date(self):
        """Find a single unambiguous report-date cell by scanning label/value pairs."""
        from datetime import date, datetime
        import re as _re

        def _parse_date_value(v):
            if v in (None, ""):
                return None
            if isinstance(v, datetime):
                return v.date().isoformat()
            if isinstance(v, date):
                return v.isoformat()
            s = str(v).strip()
            if not s:
                return None
            m = _re.search(r"(?<!\d)(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)", s)
            if m:
                try:
                    return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
                except ValueError:
                    return None
            m = _re.search(r"(?<!\d)(\d{1,2})[-\s]([A-Za-z]{3,9})[-\s](20\d{2})(?!\d)", s)
            if m:
                months = {"jan":1,"feb":2,"mar":3,"apr":4,"may":5,"jun":6,"jul":7,"aug":8,"sep":9,"oct":10,"nov":11,"dec":12}
                mo = months.get(m.group(2)[:3].lower())
                if mo:
                    try:
                        return date(int(m.group(3)), mo, int(m.group(1))).isoformat()
                    except ValueError:
                        return None
            m = _re.search(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](20\d{2})(?!\d)", s)
            if m:
                a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
                day = month = None
                if a > 12 and 1 <= b <= 12:
                    day, month = a, b
                elif b > 12 and 1 <= a <= 12:
                    day, month = b, a
                if day and month:
                    try:
                        return date(y, month, day).isoformat()
                    except ValueError:
                        return None
            return None

        def _norm_label(v):
            return _re.sub(r"[^a-z0-9]+", " ", str(v or "").lower()).strip()

        date_labels = {
            "date", "report date", "reporting date", "daily report date", "ddr date",
            "rpt date", "report day date", "report_date",
        }
        candidates = []
        wb = self.workbook
        if wb is None:
            return None
        for ws in wb.worksheets:
            # scan top area and also any cell with date-like label
            max_row = min(ws.max_row or 0, 120)
            max_col = min(ws.max_column or 0, 40)
            for r in range(1, max_row + 1):
                for c in range(1, max_col + 1):
                    cell = ws.cell(row=r, column=c)
                    label = _norm_label(cell.value)
                    if not label or label not in date_labels:
                        continue
                    # look right and below for a value
                    for rr, cc in ((r, c + 1), (r, c + 2), (r + 1, c), (r + 1, c + 1)):
                        if rr < 1 or rr > (ws.max_row or 0) or cc < 1 or cc > (ws.max_column or 0):
                            continue
                        v = ws.cell(row=rr, column=cc).value
                        parsed = _parse_date_value(v)
                        if not parsed:
                            continue
                        candidates.append({
                            "value": parsed,
                            "sheet": ws.title,
                            "cell": ws.cell(row=rr, column=cc).coordinate,
                            "original": v.isoformat() if hasattr(v, "isoformat") else str(v),
                            "label": str(cell.value),
                        })
                        break
        # unique values only
        uniq = {}
        for cand in candidates:
            uniq.setdefault(cand["value"], cand)
        if len(uniq) == 1:
            return next(iter(uniq.values()))
        return None

    @staticmethod
    def _assemble_date(year, month, day):
        """Assemble a date from Y/M/D parts; supports numeric months and
        English month names ('Oct', 'October'). Returns date or None."""
        import calendar
        try:
            year_i = int(str(year).strip())
            day_i = int(str(day).strip())
        except (ValueError, TypeError):
            return None
        if month is None:
            return None
        month_s = str(month).strip()
        month_i = None
        if month_s.isdigit():
            month_i = int(month_s)
        else:
            lowered = month_s.lower()
            for idx, abbr in enumerate(calendar.month_abbr):
                if abbr and abbr.lower() == lowered[:3]:
                    month_i = idx
                    break
            if month_i is None:
                for idx, full in enumerate(calendar.month_name):
                    if full and full.lower() == lowered:
                        month_i = idx
                        break
        if month_i is None or not 1 <= month_i <= 12:
            return None
        try:
            return date(year_i, month_i, day_i)
        except ValueError:
            return None

    def _store_scalar(self, report: ImportReport, canonical: Dict,
                      canonical_path: str, result: ExtractionResult,
                      actual_sheet: str) -> None:
        """Store one scalar extraction result into the canonical dict.

        Non-numeric tokens on numeric fields (e.g. "N.C") are stored as NULL
        with their original token preserved in provenance, so the three states
        stay distinguishable:
            missing  -> key absent
            N.C      -> key = None + key_source = "N.C"
            zero     -> key = 0
        """
        section, key = canonical_path.split(".", 1)
        spec = FIELD_SPECS.get(canonical_path)
        target = canonical.setdefault(section, {})
        missing = object()
        existing_value = target.get(key, missing)
        existing_source_token = report.source_tokens.get(canonical_path)
        value = result.value
        original_value = result.original_value if result.original_value is not None else value
        if spec is not None:
            normalization = normalize_canonical_value(value, canonical_path)
            if normalization.missing:
                value = None
                if isinstance(original_value, str) and original_value.strip():
                    token = original_value.strip()
                    report.source_tokens[canonical_path] = {
                        "original_value": original_value,
                        "normalized_value": None,
                        "cell": result.cell,
                        "sheet": actual_sheet or result.sheet,
                        "expected_type": normalization.expected_type,
                        "status": "PLACEHOLDER",
                        "review": True,
                    }
                    canonical.setdefault(section, {})[key + "_source"] = token
            elif normalization.ok and result.validation not in {"valid", "missing"}:
                # Engineering bounds/type checks are a second semantic
                # boundary.  A value can be syntactically numeric yet still
                # be wrong for the field (for example a PCF token selected for
                # the ppg mud-weight field).  An explicit source suffix is
                # safe to retain for the later UnitManager conversion; a bare
                # out-of-range value remains NULL/reviewable.
                source_unit_match = re.search(
                    r"(?:^|\s)(pcf|ppg|sg)\s*$", str(original_value or ""), re.IGNORECASE
                )
                explicit_source_unit = source_unit_match.group(1).lower() if source_unit_match else ""
                if canonical_path == "mud_report.mw" and explicit_source_unit:
                    value = normalization.value
                    target.setdefault("mw_unit", explicit_source_unit.upper())
                    report.source_tokens[canonical_path] = {
                        "original_value": original_value,
                        "normalized_value": value,
                        "source_unit": explicit_source_unit,
                        "cell": result.cell,
                        "sheet": actual_sheet or result.sheet,
                        "expected_type": normalization.expected_type,
                        "status": "SOURCE_UNIT_PENDING",
                        "review": True,
                    }
                else:
                    report.source_tokens[canonical_path] = {
                        "original_value": original_value,
                        "normalized_value": None,
                        "cell": result.cell,
                        "sheet": actual_sheet or result.sheet,
                        "expected_type": normalization.expected_type,
                        "status": "ENGINEERING_REVIEW",
                        "review": True,
                    }
                    value = None
                    canonical.setdefault(section, {})[key + "_source"] = original_value
            elif normalization.ok:
                # Canonical JSON keeps legacy serializable date/time tokens
                # and raw Excel timedelta semantics.  The typed normalizer
                # still validates them; UI/DB boundaries perform the final
                # explicit conversion.
                if spec.quantity in {"date", "datetime", "timestamp"} and isinstance(value, (str, bytes)):
                    value = str(value).strip()
                elif spec.quantity in {"time", "duration", "timedelta"} and isinstance(value, (str, bytes)):
                    value = str(value).strip()
                elif spec.quantity in {"time", "duration", "timedelta"} and isinstance(value, (dt_time, timedelta)):
                    value = value
                elif spec.quantity in {"date", "datetime", "timestamp"} and hasattr(normalization.value, "isoformat"):
                    value = normalization.value.isoformat()
                else:
                    value = normalization.value
            elif normalization.needs_review:
                token = str(value).strip()
                report.source_tokens[canonical_path] = {
                    "original_value": value,
                    "normalized_value": None,
                    "cell": result.cell,
                    "sheet": actual_sheet or result.sheet,
                    "expected_type": normalization.expected_type,
                    "status": "NON_NUMERIC",
                    "review": True,
                }
                value = None
                canonical.setdefault(section, {})[key + "_source"] = token
        # A template can expose the same DDR date more than once (for
        # example, direct cells on DDR Remark and formula links on DDR Data).
        # A lower-quality duplicate must never erase an already normalized
        # value. This is deterministic duplicate resolution, not a company
        # or workbook-specific hardcode.
        preserve_existing = (
            existing_value is not missing
            and existing_value not in (None, "")
            and value in (None, "")
        )
        conflict_with_existing = (
            existing_value is not missing
            and existing_value not in (None, "")
            and value not in (None, "")
            and existing_value != value
        )
        duplicate_with_existing = (
            existing_value is not missing
            and existing_value not in (None, "")
            and value not in (None, "")
            and existing_value == value
            and report.field_provenance.get(canonical_path, {}).get("source_cell") != result.cell
        )
        if preserve_existing or conflict_with_existing or duplicate_with_existing:
            value = existing_value
            if existing_source_token is None:
                report.source_tokens.pop(canonical_path, None)
                target.pop(key + "_source", None)
        else:
            target[key] = value
            if value not in (None, "") and existing_source_token is not None:
                report.source_tokens.pop(canonical_path, None)
                target.pop(key + "_source", None)

        source_ir_cell = next(
            (
                raw_cell for raw_cell in (report.raw_document.cells if report.raw_document is not None else ())
                if raw_cell.location.sheet == actual_sheet and raw_cell.location.cell == result.cell
            ),
            None,
        )
        if canonical_path not in report.field_provenance or not (
            preserve_existing or conflict_with_existing or duplicate_with_existing
        ):
            report.field_provenance[canonical_path] = {
                "source_file": report.raw_document.source_file if report.raw_document is not None else "",
                "source_sheet": actual_sheet or result.sheet,
                "source_cell": result.cell,
                "merged_cell": (
                    source_ir_cell.merge_anchor or result.cell
                    if source_ir_cell is not None and source_ir_cell.merged
                    else None
                ),
                "source_header": result.original_label,
                "source_row": result.row,
                "source_column": result.col,
                "original_value": original_value,
                "normalized_value": value,
                "extraction_method": result.source or "excel-template",
                "confidence": result.confidence,
                "validation_state": result.validation or "unvalidated",
                "review_state": "accepted" if result.status == "OK" else "review",
            }
        if conflict_with_existing:
            report.field_provenance[canonical_path].setdefault("alternates", []).append({
                "source_sheet": actual_sheet or result.sheet,
                "source_cell": result.cell,
                "original_value": original_value,
                "normalized_value": value,
                "status": "CONFLICT",
            })
        if duplicate_with_existing:
            duplicate = {
                "source_file": report.raw_document.source_file if report.raw_document is not None else report.file_name,
                "source_sheet": actual_sheet or result.sheet,
                "source_cell": result.cell,
                "original_value": original_value,
                "normalized_value": value,
                "status": "DUPLICATE_CONFIRMED",
                "classification": "duplicate-same-value",
            }
            report.field_provenance[canonical_path].setdefault("duplicates", []).append(duplicate)
            report.duplicate_mappings.append({
                "canonical_field": canonical_path,
                "primary": report.field_provenance[canonical_path].get("source_cell", ""),
                **duplicate,
            })

        # Keep the common IR synchronized with the mapping result.  The
        # source token remains in ``original_value``; only the explicit
        # normalized/state fields are changed.
        for raw_cell in report.raw_document.cells if report.raw_document is not None else ():
            if (
                raw_cell.location.sheet == actual_sheet
                and raw_cell.location.cell == result.cell
            ):
                raw_cell.normalized_value = value
                raw_cell.normalized_unit = spec.unit if spec is not None else None
                raw_cell.confidence = result.confidence
                raw_cell.validation_state = (
                    "valid" if not result.validation or result.validation == "valid"
                    else "needs_review"
                )
                raw_cell.review_state = (
                    "accepted" if result.status == "OK" and raw_cell.validation_state == "valid"
                    else "review"
                )
                break

    @staticmethod
    def _normalize_table_records(
        records: List[Dict],
        storage_key: str,
        *,
        source_sheet: str = "",
        source_file: str = "",
        activity_catalog: Optional[ComboCatalog] = None,
    ) -> List[Dict]:
        """Normalize raw table records into canonical short-key records.

        * Full canonical paths ("time_log.time_from") become short keys
          ("time_from") — the section is already expressed by the storage key.
        * Floating-point durations are rounded to 2 decimals so 24h totals
          validate without float noise.
        * Mud chemical rows are also exposed as bulk materials
          (product_type -> material_name) for the DB layer.
        """
        out = []
        for rec in records:
            if not isinstance(rec, dict):
                continue
            short = {}
            for k, v in rec.items():
                if k is None:
                    continue
                canonical_path = str(k)
                key = canonical_path.split(".")[-1]
                spec = FIELD_SPECS.get(canonical_path)
                if spec is not None:
                    normalization = normalize_canonical_value(v, canonical_path)
                    if normalization.missing:
                        if isinstance(v, str) and v.strip():
                            short[key + "_source"] = v.strip()
                        v = None
                    elif normalization.ok:
                        if spec.quantity in {"date", "datetime", "timestamp"} and isinstance(v, (str, bytes)):
                            v = str(v).strip()
                        elif spec.quantity in {"date", "datetime", "timestamp"} and hasattr(normalization.value, "isoformat"):
                            v = normalization.value.isoformat()
                        elif spec.quantity in {"time", "duration", "timedelta"} and isinstance(v, (str, bytes, dt_time, timedelta)):
                            v = str(v).strip() if isinstance(v, (str, bytes)) else v
                        else:
                            v = normalization.value
                    elif normalization.needs_review:
                        # Retain the original source token beside a NULL
                        # typed value; the review matrix can show it without
                        # risking an ORM Float/Integer conversion.
                        short[key + "_source"] = v
                        v = None
                if key == "duration" and isinstance(v, (int, float)) and not isinstance(v, bool):
                    v = round(float(v), 2)
                short[key] = v
            if not any(v is not None and str(v).strip() != "" for v in short.values()):
                continue
            if storage_key == "bulk_materials":
                if short.get("product_type") and not short.get("material_name"):
                    short["material_name"] = short["product_type"]
            # Keep table provenance beside canonical row values.  Persistence
            # and ReviewItem construction can therefore report the original
            # worksheet/table without reconstructing it from a bare row index.
            if source_sheet:
                short["_source_sheet"] = source_sheet
            if source_file:
                short["_source_file"] = source_file
            short["_source_location"] = {
                "file": source_file,
                "sheet": source_sheet,
                "row": short.get("_source_row"),
                "cells": short.get("_source_cells", {}),
                "table": storage_key,
            }
            if storage_key in {"time_logs_24h", "time_logs_morning"}:
                catalog = activity_catalog or DEFAULT_ACTIVITY_CATALOG
                prefix = "time_log_morning" if storage_key == "time_logs_morning" else "time_log"
                raw_main = short.get("main_code")
                raw_sub = short.get("sub_code")
                main_result = catalog.resolve_main(raw_main, field=f"{prefix}.main_code")
                sub_result = catalog.resolve_sub(raw_sub, raw_main, field=f"{prefix}.sub_code")
                # The UI/domain identity is persisted, never the DDR ordinal.
                # Original source tokens and resolution diagnostics remain on
                # the row so ReviewItem creation is lossless.
                if main_result.accepted:
                    short["main_code"] = main_result.identity
                else:
                    short["main_code"] = None
                    short["main_code_source"] = raw_main
                if sub_result.accepted:
                    short["sub_code"] = sub_result.identity
                else:
                    short["sub_code"] = None
                    short["sub_code_source"] = raw_sub
                short["_combo_resolution"] = {
                    "main_code": main_result.to_dict(),
                    "sub_code": sub_result.to_dict(),
                }
            out.append(short)
        return out

    def _resolve_sheet(self, sheet_key: str) -> Optional[str]:
        parts = sheet_key.split("_", 2)
        if len(parts) >= 3:
            hint = parts[2].replace("_", " ").strip().casefold()
            if not hint:
                return None
            names = list(self.cell_cache)
            exact = [name for name in names if name.strip().casefold() == hint]
            if len(exact) == 1:
                return exact[0]
            if exact:
                return None
            partial = [
                name for name in names
                if hint in name.strip().casefold() or name.strip().casefold() in hint
            ]
            # A partial name is a useful compatibility fallback only if it
            # identifies exactly one sheet. Never bind a named template to
            # the first workbook sheet merely because its hint is absent or
            # ambiguous: that can turn unrelated source cells into accepted
            # canonical values.
            return partial[0] if len(partial) == 1 else None
        # Legacy generic keys (for example ``sheet_1``) intentionally mean the
        # workbook's first sheet. Named keys above must resolve by identity.
        if self.cell_cache:
            return list(self.cell_cache.keys())[0]
        return None
