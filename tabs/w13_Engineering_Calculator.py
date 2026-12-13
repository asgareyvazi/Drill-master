# tabs/w13_Engineering_Calculator.py
# ادغام Drilling Calculator نرم‌افزار قدیمی
"""
Engineering Calculator - ادغام شده از نرم‌افزار قبلی
تمام محاسبات حفاری در یک تب مستقل
"""
import math
import logging
import os
import warnings
from typing import Optional

import pandas as pd

from PySide6.QtCore import QAbstractTableModel, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGridLayout,
    QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton,
    QRadioButton,
    QScrollArea, QSpinBox, QSplitter, QTabWidget, QTableView, QTableWidget, QTableWidgetItem,
    QTextEdit, QVBoxLayout, QWidget,
)

from core.base_tab import DrillTabBase
from core.common_widgets import safe_replace_chart

logger = logging.getLogger(__name__)


class DrillingCalculationEngine:
    """
    Legacy calculation facade for the Engineering Calculator tab (W13).

    No engineering formula lives here any more: every method delegates to
    the canonical engines under core/ (single source of truth) and only
    converts units / maps result shapes. See ENGINEERING_ARCHITECTURE.md.
    """

    # -------- Bit hydraulics (canonical: core/hydraulics_engine.py) --------
    @staticmethod
    def calc_pump_output(liner_size: float, stroke_len: float, efficiency: float) -> float:
        """Pump output — delegates to canonical AdvancedHydraulicsEngine."""
        from core.hydraulics_engine import AdvancedHydraulicsEngine
        return AdvancedHydraulicsEngine.calc_pump_output(
            liner_size, stroke_len, efficiency)

    @staticmethod
    def calc_tfa_from_pressure(gpm: float, mw: float, delta_p: float) -> float:
        """TFA from ΔP — canonical AdvancedHydraulicsEngine.calc_tfa_from_pressure_drop."""
        from core.hydraulics_engine import AdvancedHydraulicsEngine
        return round(AdvancedHydraulicsEngine.calc_tfa_from_pressure_drop(gpm, mw, delta_p), 4)

    @staticmethod
    def calc_bit_hhp(gpm: float, delta_p: float) -> float:
        """Bit HHP — canonical AdvancedHydraulicsEngine.calc_bit_hhp."""
        from core.hydraulics_engine import AdvancedHydraulicsEngine
        return round(AdvancedHydraulicsEngine.calc_bit_hhp(gpm, delta_p), 2)

    @staticmethod
    def calc_jet_velocity(gpm: float, nozzle_sizes: list) -> float:
        """Jet velocity — canonical AdvancedHydraulicsEngine.calc_jet_velocity.

        TFA is computed by the canonical BitEngine.calculate_tfa
        (Σ π/4·(size/32)²) — never re-implemented here.
        """
        import math
        from core.hydraulics_engine import AdvancedHydraulicsEngine
        from core.engineering.core import BitEngine
        sizes = list(nozzle_sizes)
        if not sizes:
            raise ValueError("nozzle sizes are required")
        if any(
            not isinstance(size, (int, float)) or isinstance(size, bool)
            or not math.isfinite(size) or size <= 0
            for size in sizes
        ):
            raise ValueError("nozzle sizes must be finite and positive")
        tfa = BitEngine.calculate_tfa(sizes)
        return round(AdvancedHydraulicsEngine.calc_jet_velocity(gpm, tfa), 2)

    @staticmethod
    def calc_impact_force(gpm: float, mw: float, jet_velocity: float) -> float:
        """Impact force — canonical AdvancedHydraulicsEngine.calc_impact_force."""
        from core.hydraulics_engine import AdvancedHydraulicsEngine
        return round(AdvancedHydraulicsEngine.calc_impact_force(mw, gpm, jet_velocity), 2)

    # -------- Nozzle Optimization (canonical: AdvancedHydraulicsEngine) --------
    @staticmethod
    def optimize_nozzles(
        hhp: float, max_press: float,
        fr1: float, spp1: float, fr2: float, spp2: float,
        prev_tfa: float, mw: float, n_nozzles: int,
        model: str = "HP"
    ) -> dict:
        """Legacy wrapper — delegates to canonical
        AdvancedHydraulicsEngine.optimize_nozzles()."""
        from core.hydraulics_engine import AdvancedHydraulicsEngine
        return AdvancedHydraulicsEngine.optimize_nozzles(
            hhp=hhp, max_press=max_press, fr1=fr1, spp1=spp1, fr2=fr2,
            spp2=spp2, prev_tfa=prev_tfa, mw_ppg=mw, n_nozzles=n_nozzles,
            model=model)

    # -------- Fishing / Stuck-pipe (canonical: FishingEngine) --------
    @staticmethod
    def calc_free_point(diff_stretch: float, pipe_wt: float, pull_force: float) -> float:
        """Free point (ft) — canonical FishingEngine.free_point."""
        from core.engineering.engines.fishing import calculate_free_point
        return calculate_free_point(diff_stretch, pipe_wt, pull_force)

    @staticmethod
    def calc_free_point_result(stretch_in, pipe_wt_ppf, pull_lbf):
        """Canonical result path for W13; failures remain non-numeric."""
        from core.engineering.engines.fishing import FishingEngine
        return FishingEngine.free_point(stretch_in, pipe_wt_ppf, pull_lbf)

    @staticmethod
    def calc_string_stretch_result(length_m, mud_weight_pcf):
        """Convert the W13 display units, then retain the canonical result."""
        from core.engineering.engines.fishing import FishingEngine
        from core.engineering.result import EngineeringError, MissingInputError, failed, missing, require_number
        from core.unit_manager import UnitManager

        try:
            length_m = require_number(length_m, "length_m")
            mud_weight_pcf = require_number(mud_weight_pcf, "mud_weight_pcf")
            if mud_weight_pcf <= 0:
                return failed("mud_weight_pcf must be > 0")
            length_ft = UnitManager.convert(length_m, "length", "m", "ft")
            mud_weight_ppg = UnitManager.convert(mud_weight_pcf, "density", "pcf", "ppg")
            result = FishingEngine.string_stretch(length_ft, mud_weight_ppg)
            result.metadata = {
                **result.metadata,
                "ui_inputs": {"length_m": length_m, "mud_weight_pcf": mud_weight_pcf},
                "converted_inputs": {"length_ft": length_ft, "mud_weight_ppg": mud_weight_ppg},
            }
            return result
        except MissingInputError as exc:
            return missing(exc.field)
        except (EngineeringError, TypeError, ValueError, OverflowError) as exc:
            return failed(str(exc))

    @staticmethod
    def calc_backoff_depth_result(stretch_in, pipe_wt_ppf, modulus_psi=30.0e6):
        """Canonical screening result; never turn a failed estimate into zero."""
        from core.engineering.engines.fishing import FishingEngine
        return FishingEngine.backoff_depth(stretch_in, pipe_wt_ppf, modulus_psi)

    @staticmethod
    def calc_adjusted_weight_result(od_in, id_in):
        from core.engineering.engines.fishing import FishingEngine
        return FishingEngine.adjusted_weight(od_in, id_in)

    @staticmethod
    def format_screening_result(result, precision=1):
        """Result-aware UI string; a missing/failed calculation is never numeric."""
        import math
        if not result.success or result.value is None:
            detail = result.error or result.validation_status.replace("_", " ").upper()
            return f"NOT ASSESSED — {detail}"
        try:
            value = float(result.value)
        except (TypeError, ValueError, OverflowError):  # silent-ok: shown to the user as NOT ASSESSED
            return "NOT ASSESSED — invalid result value"
        if not math.isfinite(value):
            return "NOT ASSESSED — non-finite result"
        return f"SCREENING ≈ {value:.{precision}f} {result.unit}".rstrip()

    @staticmethod
    def _screening_tooltip(result):
        parts = [part for part in (
            result.method,
            f"Formula: {result.formula}" if result.formula else "",
            "Assumptions: " + "; ".join(result.assumptions) if result.assumptions else "",
            "Warnings: " + "; ".join(result.warnings) if result.warnings else "",
            "Error: " + result.error if result.error else "",
        ) if part]
        return "\n".join(parts) or "Engineering screening result"

    @staticmethod
    def calc_string_stretch(length: float, mw: float) -> float:
        """Legacy float API retained for compatibility; W13 UI uses the result path."""
        from core.engineering.engines.fishing import calculate_string_stretch
        return calculate_string_stretch(length, mw)

    @staticmethod
    def calc_adjusted_weight(od: float, id_: float) -> float:
        """Adjusted pipe weight (lb/ft) — canonical FishingEngine.adjusted_weight."""
        from core.engineering.engines.fishing import FishingEngine
        r = FishingEngine.adjusted_weight(od, id_)
        return r.value if r.success else 0.0

    @staticmethod
    def calc_buoyancy_factor(mud_weight_pcf, steel_density=490) -> float:
        """Buoyancy factor — canonical TorqueDragEngine.buoyancy_factor.

        Input is pcf; converted to ppg at this boundary (unit conversion
        only — the formula lives in the engine).
        """
        from core.engineering.engines.torque_drag import TorqueDragEngine
        from core.engineering.result import EngineeringError
        if not mud_weight_pcf or mud_weight_pcf <= 0:
            return 0.0
        mw_ppg = mud_weight_pcf / 7.48
        steel_ppg = steel_density / 7.48
        try:
            return round(TorqueDragEngine.buoyancy_factor(mw_ppg, steel_ppg), 4)
        except EngineeringError:  # silent-ok: legacy scalar, 0.0 = not assessed; the UI uses calc_buoyancy_factor_result
            return 0.0

    @staticmethod
    def calc_buoyancy_factor_result(mud_weight_pcf, steel_density_pcf=490):
        """Result-aware W13 adapter for the legacy buoyancy-factor scalar."""
        from core.engineering.engines.torque_drag import TorqueDragEngine
        from core.engineering.result import EngineeringError, MissingInputError, failed, missing, ok, require_number
        from core.unit_manager import UnitManager

        try:
            mud_weight_pcf = require_number(mud_weight_pcf, "mud_weight_pcf")
            steel_density_pcf = require_number(steel_density_pcf, "steel_density_pcf")
            mud_ppg = UnitManager.convert(mud_weight_pcf, "density", "pcf", "ppg")
            steel_ppg = UnitManager.convert(steel_density_pcf, "density", "pcf", "ppg")
            bf = TorqueDragEngine.buoyancy_factor(mud_ppg, steel_ppg)
            return ok(
                round(bf, 4),
                values={"mud_weight_pcf": mud_weight_pcf, "steel_density_pcf": steel_density_pcf,
                        "mud_weight_ppg": mud_ppg, "steel_density_ppg": steel_ppg,
                        "buoyancy_factor": round(bf, 4)},
                unit="dimensionless",
                formula="BF = 1 − mud_density / steel_density",
                method="Simple buoyancy-factor card — SCREENING",
                assumptions=["Simple density ratio only; no pressure-area buoyancy term"],
                scope="PARTIAL / SCREENING",
            )
        except MissingInputError as exc:
            return missing(exc.field)
        except (EngineeringError, TypeError, ValueError, OverflowError) as exc:
            return failed(str(exc))

    @staticmethod
    def calc_casing_landing_load_result(casing_weight_ppf, length_ft,
                                        buoyancy_factor, friction_factor=0):
        from core.engineering.engines.torque_drag import TorqueDragEngine
        return TorqueDragEngine.casing_landing_load(
            casing_weight_ppf, length_ft, buoyancy_factor, friction_factor
        )

    @staticmethod
    def calc_casing_landing_load(casing_weight_ppf, length_ft,
                                   buoyancy_factor, friction_factor=0) -> dict:
        """Casing landing-load card — canonical TorqueDragEngine delegate."""
        from core.engineering.engines.torque_drag import TorqueDragEngine
        result = TorqueDragEngine.casing_landing_load(
            casing_weight_ppf,
            length_ft,
            buoyancy_factor,
            friction_factor,
        )
        if not result.success:
            return {"error": result.error}
        values = result.values
        return {
            "air_weight_lbs": round(values["total_air_weight_lbs"], 0),
            "buoyant_weight_lbs": round(values["buoyed_weight_lbs"], 0),
            "friction_load_lbs": round(values["friction_load_lbs"], 0),
            "hook_load_lbs": round(values["hook_load_lbs"], 0),
        }

    # -------- Well Control (canonical: WellControlEngine) --------
    @staticmethod
    def calc_kick_tolerance(frac_mw_ppg, current_mw_ppg, tvd_ft,
                             shoe_tvd_ft, annular_vol_bbl,
                             influx_gradient_psi_ft=None,
                             annular_capacity_bbl_ft=None,
                             formation_emw_ppg=None) -> dict:
        """Kick tolerance — canonical WellControlEngine.kick_tolerance.

        ``annular_vol_bbl`` is retained for compatibility but is explicitly
        rejected when supplied: a total volume cannot define depth-dependent
        capacity. Use ``annular_capacity_bbl_ft`` instead. No invented influx
        gradient or annular capacity: missing inputs produce an error dict.
        """
        from core.engineering.engines.well_control import WellControlEngine
        r = WellControlEngine.kick_tolerance(
            mw_ppg=current_mw_ppg,
            shoe_tvd_ft=shoe_tvd_ft,
            current_tvd_ft=tvd_ft,
            frac_mw_ppg=frac_mw_ppg,
            influx_gradient_psi_ft=influx_gradient_psi_ft,
            annular_vol_bbl=annular_vol_bbl,
            annular_capacity_bbl_ft=annular_capacity_bbl_ft,
            formation_emw_ppg=formation_emw_ppg,
        )
        if not r.success:
            return {"error": r.error}
        return r.values

    @staticmethod
    def calc_formation_pressure(mw_pcf, tvd_ft, sidpp) -> dict:
        """Formation pressure card — canonical
        WellControlEngine.formation_pressure (pcf → ppg conversion here).

        Legacy output keys/shapes preserved. When TVD is missing the card
        returns zeroed fields (legacy behaviour) instead of guessing.
        """
        from core.engineering.engines.well_control import WellControlEngine
        mw_ppg = mw_pcf / 7.48
        r = WellControlEngine.formation_pressure(
            mw_ppg=mw_ppg, tvd_ft=tvd_ft, sidpp_psi=sidpp)
        if not r.success:
            # Keep legacy dictionary keys for callers, but mark the result as
            # failed so zero placeholders can never be mistaken for a
            # pressure calculation.
            return {
                "error": r.error,
                "hydrostatic_psi": 0.0,
                "formation_pressure_psi": round(float(sidpp or 0), 0),
                "pressure_gradient_psi_ft": 0.0,
                "equivalent_mw_ppg": 0.0,
                "equivalent_mw_pcf": 0.0,
            }
        v = r.values
        return {
            "hydrostatic_psi": round(v["hydrostatic_psi"], 0),
            "formation_pressure_psi": round(v["formation_pressure_psi"], 0),
            "pressure_gradient_psi_ft": round(v["pressure_gradient_psi_ft"], 4),
            "equivalent_mw_ppg": round(v["equivalent_mw_ppg"], 2),
            "equivalent_mw_pcf": round(v["equivalent_mw_ppg"] * 7.48, 2),
        }

    # -------- Directional (canonical: TrajectoryEngine) --------
    @staticmethod
    def calc_build_rate(initial_inc, final_inc, md_interval) -> float:
        """Build rate (°/30 m) — canonical TrajectoryEngine.calculate_build_rate."""
        from core.engineering.core import TrajectoryEngine
        if md_interval <= 0:
            return 0.0
        return round(TrajectoryEngine.calculate_build_rate(
            initial_inc, final_inc, md_interval), 2)

    @staticmethod
    def calc_turn_rate(initial_azi, final_azi, md_interval) -> float:
        """Turn rate (°/30 m) — canonical TrajectoryEngine.calculate_turn_rate
        (shortest azimuth change, same wrap as the survey engine)."""
        from core.engineering.core import TrajectoryEngine
        if md_interval <= 0:
            return 0.0
        return round(TrajectoryEngine.calculate_turn_rate(
            initial_azi, final_azi, md_interval), 2)

    # -------- Fishing sizing rules (canonical: FishingEngine) --------
    @staticmethod
    def calc_fish_neck_ot(fish_od, overshot_id) -> dict:
        """Overshot sizing — canonical FishingEngine.overshot_fit."""
        from core.engineering.engines.fishing import FishingEngine
        r = FishingEngine.overshot_fit(fish_od, overshot_id)
        if not r.success:
            return {"clearance_in": 0.0, "compatible": False, "recommendation": "Check sizing"}
        return {
            "clearance_in": r.values["clearance_in"],
            "compatible": r.values["compatible"],
            "recommendation": r.values["recommendation"],
        }

    @staticmethod
    def calc_jar_operating_range(string_weight_lbs, buoyancy_factor,
                                  overpull_lbs) -> dict:
        """Jar range — canonical FishingEngine.jar_operating_range."""
        from core.engineering.engines.fishing import FishingEngine
        r = FishingEngine.jar_operating_range(
            string_weight_lbs, buoyancy_factor, overpull_lbs)
        if not r.success:
            return {"error": r.error}
        return r.values

    @staticmethod
    def calc_backoff_depth(stretch_in, pipe_weight_ppf,
                            modulus=30e6) -> float:
        """Back-off free point (ft) — canonical FishingEngine.backoff_depth."""
        from core.engineering.engines.fishing import calculate_backoff_depth
        if pipe_weight_ppf <= 0:
            return 0.0
        r = calculate_backoff_depth(stretch_in, pipe_weight_ppf, modulus_psi=modulus)
        return round(r, 1)

    # -------- Mud (canonical: MudVolumeEngine / MudEngineering) --------
    @staticmethod
    def calc_mud_weight_increase(current_mw, target_mw, system_vol,
                                 additive_density=None) -> dict:
        """Weight-up — canonical MudVolumeEngine.weight_up (additive required)."""
        from core.engineering.engines.mud_volume import MudVolumeEngine
        r = MudVolumeEngine.weight_up(current_mw, target_mw, system_vol, additive_density)
        if not r.success:
            return {"error": r.error}
        return {
            "sacks_barite": r.values["sacks"],
            "volume_increase_bbl": r.values["volume_increase_bbl"],
            "final_volume_bbl": r.values["final_volume_bbl"],
        }

    @staticmethod
    def calc_mud_dilution(current_mw, target_mw, system_vol,
                          dilutant_mw=None) -> dict:
        """Dilution — canonical MudVolumeEngine.dilution (dilutant required)."""
        from core.engineering.engines.mud_volume import MudVolumeEngine
        r = MudVolumeEngine.dilution(current_mw, target_mw, system_vol, dilutant_mw)
        if not r.success:
            return {"error": r.error}
        return {
            "water_required_bbl": r.values["water_required_bbl"],
            "final_volume_bbl": r.values["final_volume_bbl"],
        }

    @staticmethod
    def calc_mud_mixing(mw1, vol1, mw2, vol2) -> dict:
        """Mixing — canonical MudVolumeEngine.mix."""
        from core.engineering.engines.mud_volume import MudVolumeEngine
        r = MudVolumeEngine.mix(mw1, vol1, mw2, vol2)
        if not r.success:
            return {"error": r.error}
        return {
            "final_mw_pcf": r.values["final_mw"],
            "total_volume_bbl": r.values["total_volume"],
        }

    @staticmethod
    def calc_oil_water_ratio(oil_percent, water_percent) -> dict:
        """OWR — canonical MudEngineering.oil_water_ratio."""
        from core.engineering.extended import MudEngineering
        try:
            r = MudEngineering.oil_water_ratio(oil_percent, water_percent)
        except Exception as exc:
            return {"error": str(exc)}
        return {
            "oil_ratio": r["oil_percent"],
            "water_ratio": r["water_percent"],
            "OWR": r["owr"].replace(":", "/"),
        }


# ==================== UI TAB ====================
class EngineeringCalculatorTab(DrillTabBase):
    """
    تب ماشین حساب مهندسی - ادغام شده از نرم‌افزار قبلی
    """

    def __init__(self, db_manager=None, parent=None):
        super().__init__("EngineeringCalculatorTab", db_manager, parent)
        self.engine = DrillingCalculationEngine()
        # Do NOT reset current_well_id here: DrillTabBase.__init__ already
        # seeded it (and current_well_data) from the SelectionManager. Forcing
        # None dropped a well that was selected before this tab was first
        # opened, so saved calculations could be attributed to no well even
        # though the app had an active selection.
        self._drill_pipe_df = None
        self.init_ui()
        self._load_drill_pipe_db()

    def _load_drill_pipe_db(self):
        """بارگذاری دیتابیس DrillPipe از فایل Excel"""
        from core.runtime_config import drill_pipe_reference_paths
        possible_paths = drill_pipe_reference_paths()
        for path in possible_paths:
            if os.path.exists(path):
                try:
                    with warnings.catch_warnings():   # M160: read-only; dropdown extensions are irrelevant
                        warnings.filterwarnings("ignore", message="Data Validation extension is not supported")
                        self._drill_pipe_df = pd.read_excel(path, sheet_name="Aa", engine="openpyxl")
                    logger.info(f"DrillPipe.xlsx loaded from {path}")
                    return
                except Exception as e:
                    logger.warning(f"Could not load DrillPipe.xlsx: {e}")
        # M160: an optional resource that is simply absent is not a fault (INFO); a file that exists but cannot be
        # read is logged as a WARNING above.
        logger.info("Optional DrillPipe vendor reference unavailable. Set DRILLMASTER_DRILLPIPE_PATH or place DrillPipe.xlsx in the application data directory. Other calculations remain available. Searched: %s", possible_paths)

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(5, 5, 5, 5)

        # Header
        header = QLabel("⚙️ Drilling Engineering Calculator")
        header.setStyleSheet("""
            QLabel {
                font-size: 16px; font-weight: bold;
                color: #ecf0f1; padding: 8px;
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #2c3e50, stop:1 #34495e);
                border-radius: 5px;
                border: none;
            }
        """)
        main_layout.addWidget(header)

        # Well-context banner. Saved calculations are attributed to the current
        # well, so the engineer must always see which well is active before
        # calculating/saving (avoids silently saving to the wrong well or to no
        # well). Reflects the SelectionManager context propagated via
        # DrillTabBase.on_well_changed.
        self.well_context_label = QLabel()
        self.well_context_label.setStyleSheet(
            "QLabel { font-size: 12px; font-weight: bold; padding: 4px 8px;"
            " border-radius: 4px; }"
        )
        main_layout.addWidget(self.well_context_label)
        self._update_well_context_label()

        # Tabs
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("""
            QTabWidget::pane { background: #2a2d44; border: 1px solid #444; }
            QTabBar::tab {
                background: #2e3250; color: white;
                padding: 8px 16px; font-size: 11px; font-weight: bold;
            }
            QTabBar::tab:selected { background: #3498db; }
            QTabBar::tab:hover { background: #41476e; }
        """)

        self.tabs.addTab(self._create_volume_tab(), "📊 Volume")
        self.tabs.addTab(self._create_hydraulics_tab(), "💧 Hydraulics")
        self.tabs.addTab(self._create_bit_tab(), "🔵 Bit Hydraulics")
        self.tabs.addTab(self._create_weight_tab(), "⚖️ Weight")
        self.tabs.addTab(self._create_stuck_tab(), "🔴 Stuck Pipe")
        self.tabs.addTab(self._create_mud_tab(), "🧪 Mud")
        self.tabs.addTab(self._create_casing_cement_tab(), "🛢️ CSG/CMT")
        self.tabs.addTab(self._create_well_control_tab(), "🛡️ Well Control")
        self.tabs.addTab(self._create_directional_tab(), "🧭 Directional")
        self.tabs.addTab(self._create_fishing_tab(), "🎣 Fishing")
        self.tabs.addTab(self._create_dp_table_tab(), "📋 DP Database")

        # M56: find / favourite / reopen calculators (index built from the live tabs above)
        from tabs.calculator_finder import CalculatorFinder
        self.calculator_finder = CalculatorFinder(self.tabs, parent=self)
        main_layout.addWidget(self.calculator_finder)
        # M63: named, immutable calculation cases for the open calculator
        from tabs.calculation_cases_panel import CaseBar
        self.case_bar = CaseBar(self.tabs, self.calculator_finder, db=self.db, owner=self, parent=self)
        from tabs.calculation_cases_panel import stamp_contract_widgets
        stamp_contract_widgets(self)        # M87: stable object names for contract field binding
        main_layout.addWidget(self.case_bar)
        main_layout.addWidget(self.tabs)
        from core.ui_scale import apply_font_scale
        apply_font_scale(self)              # U-1: pixel font sizes follow the application font

    # ==================== Tab Creators ====================

    def _create_volume_tab(self) -> QWidget:
        """تب حجم - حرفه‌ای با دیالوگ"""
        self.vol_pumps = []
        self.vol_pipes = []
        self.vol_casings = []

        tab, container, layout = self._make_scroll_tab()

        inner_tabs = QTabWidget()
        layout.addWidget(inner_tabs)

        # ===== Sub-tab 1: Quick Capacity/Displacement =====
        cap_tab = QWidget()
        cap_layout = QVBoxLayout(cap_tab)

        g1 = QGroupBox("🔩 Quick Pipe Capacity & Displacement")
        f1 = QFormLayout(g1)

        self.v_od = self._make_dspin(5.0, 0, 200, 3, " in")
        self.v_id = self._make_dspin(4.276, 0, 200, 3, " in")
        self.v_length = self._make_dspin(1000, 0, 20000, 1, " m")

        f1.addRow("OD:", self.v_od)
        f1.addRow("ID:", self.v_id)
        f1.addRow("Length:", self.v_length)

        # Quick select button
        quick_btn = QPushButton("📋 Select from Database")
        quick_btn.setStyleSheet("background: #3498db; color: white; padding: 5px; border-radius: 3px; border: none;")
        quick_btn.clicked.connect(self._vol_quick_select_pipe)
        f1.addRow(quick_btn)

        self.v_cap = self._result_label("#2ecc71")
        self.v_dis = self._result_label("#3498db")
        self.v_vol = self._result_label("#e67e22")
        self.v_weight = self._result_label("#9b59b6")

        f1.addRow("Capacity:", self.v_cap)
        f1.addRow("Displacement:", self.v_dis)
        f1.addRow("Volume:", self.v_vol)
        f1.addRow("Metal Volume:", self.v_weight)

        cap_layout.addWidget(g1)

        # Annular
        g2 = QGroupBox("🌊 Annular Capacity")
        f2 = QFormLayout(g2)
        self.v_hole = self._make_dspin(8.5, 0, 50, 3, " in")
        self.v_pipe_od = self._make_dspin(5.0, 0, 50, 3, " in")
        self.v_ann_len = self._make_dspin(1000, 0, 20000, 1, " m")
        f2.addRow("Hole/CSG ID:", self.v_hole)
        f2.addRow("Pipe OD:", self.v_pipe_od)
        f2.addRow("Length:", self.v_ann_len)

        self.v_ann_cap = self._result_label("#1abc9c")
        self.v_ann_vol = self._result_label("#e74c3c")
        f2.addRow("Ann. Capacity:", self.v_ann_cap)
        f2.addRow("Ann. Volume:", self.v_ann_vol)

        cap_layout.addWidget(g2)
        cap_layout.addStretch()

        # Auto-calculate connections
        for w in [self.v_od, self.v_id, self.v_length]:
            w.valueChanged.connect(self._vol_update_quick)
        for w in [self.v_hole, self.v_pipe_od, self.v_ann_len]:
            w.valueChanged.connect(self._vol_update_annular)

        self._vol_update_quick()
        self._vol_update_annular()

        inner_tabs.addTab(cap_tab, "🔩 Quick Calc")

        # ===== Sub-tab 2: Full Well Volume (with dialogs) =====
        wv_tab = QWidget()
        wv_layout = QVBoxLayout(wv_tab)

        # Splitter
        wv_splitter = QSplitter(Qt.Horizontal)

        # LEFT: Input
        wv_left = QWidget()
        wv_left.setMaximumWidth(480)
        wv_ll = QVBoxLayout(wv_left)
        wv_ll.setSpacing(4)

        # --- Pumps ---
        gp = QGroupBox("💧 Mud Pumps")
        gp_lay = QVBoxLayout(gp)
        gp_btns = QHBoxLayout()
        add_p = QPushButton("➕ Add Pump")
        add_p.setStyleSheet("background: #27ae60; color: white; padding: 4px 10px; border-radius: 3px; border: none;")
        add_p.clicked.connect(self._vol_add_pump)
        edit_p = QPushButton("✏️")
        edit_p.setFixedWidth(30)
        edit_p.clicked.connect(self._vol_edit_pump)
        rem_p = QPushButton("🗑️")
        rem_p.setFixedWidth(30)
        rem_p.clicked.connect(self._vol_rem_pump)
        gp_btns.addWidget(add_p)
        gp_btns.addWidget(edit_p)
        gp_btns.addWidget(rem_p)
        gp_btns.addStretch()
        gp_lay.addLayout(gp_btns)

        self.vol_pump_table = QTableWidget(0, 5)
        self.vol_pump_table.setHorizontalHeaderLabels(["Name", "Liner", "SPM", "Output(bbl/stk)", "GPM"])
        self.vol_pump_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.vol_pump_table.setMaximumHeight(90)
        self.vol_pump_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.vol_pump_table.setSelectionBehavior(QTableWidget.SelectRows)
        gp_lay.addWidget(self.vol_pump_table)

        self.vol_total_gpm = QLabel("Total: 0 gpm")
        self.vol_total_gpm.setStyleSheet("font-weight: bold; color: #3498db; padding: 2px;")
        gp_lay.addWidget(self.vol_total_gpm)
        wv_ll.addWidget(gp)

        # --- Drill String ---
        gds = QGroupBox("🔩 Drill String")
        gds_lay = QVBoxLayout(gds)
        ds_btns = QHBoxLayout()
        add_ds = QPushButton("➕ Add Component")
        add_ds.setStyleSheet("background: #27ae60; color: white; padding: 4px 10px; border-radius: 3px; border: none;")
        add_ds.clicked.connect(self._vol_add_pipe)
        edit_ds = QPushButton("✏️")
        edit_ds.setFixedWidth(30)
        edit_ds.clicked.connect(self._vol_edit_pipe)
        rem_ds = QPushButton("🗑️")
        rem_ds.setFixedWidth(30)
        rem_ds.clicked.connect(self._vol_rem_pipe)
        ds_btns.addWidget(add_ds)
        ds_btns.addWidget(edit_ds)
        ds_btns.addWidget(rem_ds)
        ds_btns.addStretch()
        gds_lay.addLayout(ds_btns)

        self.vol_pipe_table = QTableWidget(0, 5)
        self.vol_pipe_table.setHorizontalHeaderLabels(["Type", "OD", "ID", "Length(m)", "Cap(bbl)"])
        self.vol_pipe_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.vol_pipe_table.setMaximumHeight(140)
        self.vol_pipe_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.vol_pipe_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.vol_pipe_table.doubleClicked.connect(self._vol_edit_pipe)
        gds_lay.addWidget(self.vol_pipe_table)
        wv_ll.addWidget(gds)

        # --- Casing/Wellbore ---
        gcsg = QGroupBox("🛢️ Casing / Wellbore")
        gcsg_lay = QVBoxLayout(gcsg)
        csg_btns = QHBoxLayout()
        add_csg = QPushButton("➕ Add Section")
        add_csg.setStyleSheet("background: #27ae60; color: white; padding: 4px 10px; border-radius: 3px; border: none;")
        add_csg.clicked.connect(self._vol_add_casing)
        edit_csg = QPushButton("✏️")
        edit_csg.setFixedWidth(30)
        edit_csg.clicked.connect(self._vol_edit_casing)
        rem_csg = QPushButton("🗑️")
        rem_csg.setFixedWidth(30)
        rem_csg.clicked.connect(self._vol_rem_casing)
        csg_btns.addWidget(add_csg)
        csg_btns.addWidget(edit_csg)
        csg_btns.addWidget(rem_csg)
        csg_btns.addStretch()
        gcsg_lay.addLayout(csg_btns)

        self.vol_csg_table = QTableWidget(0, 5)
        self.vol_csg_table.setHorizontalHeaderLabels(["Type", "OD/Hole", "ID", "From(m)", "To(m)"])
        self.vol_csg_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.vol_csg_table.setMaximumHeight(120)
        self.vol_csg_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.vol_csg_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.vol_csg_table.doubleClicked.connect(self._vol_edit_casing)
        gcsg_lay.addWidget(self.vol_csg_table)
        wv_ll.addWidget(gcsg)

        # --- Well Data ---
        gwd = QGroupBox("📏 Well Data")
        wd_f = QFormLayout(gwd)
        self.vol_depth = self._make_dspin(3000, 0, 20000, 0, " m")
        self.vol_loss = self._make_dspin(0, 0, 1000, 1, " bbl/hr")
        wd_f.addRow("Bit Depth:", self.vol_depth)
        wd_f.addRow("Loss Rate:", self.vol_loss)
        wv_ll.addWidget(gwd)

        # Calculate button
        calc_btn = QPushButton("🔄 Calculate Well Volumes")
        calc_btn.setStyleSheet("background: #e74c3c; color: white; font-weight: bold; padding: 10px; border-radius: 5px; border: none; font-size: 13px;")
        calc_btn.clicked.connect(self._vol_calculate)
        wv_ll.addWidget(calc_btn)
        wv_ll.addStretch()

        wv_splitter.addWidget(wv_left)

        # RIGHT: Results
        wv_right = QWidget()
        wv_rl = QVBoxLayout(wv_right)

        # KPI Cards
        cards = QWidget()
        cl = QHBoxLayout(cards)
        cl.setContentsMargins(0, 0, 0, 0)
        self.vol_card_string = self._make_card("String Vol", "0", "bbl", "#3498db")
        self.vol_card_annular = self._make_card("Annular Vol", "0", "bbl", "#e67e22")
        self.vol_card_total = self._make_card("Total Vol", "0", "bbl", "#27ae60")
        self.vol_card_lag = self._make_card("Lag Time", "0", "min", "#9b59b6")
        cl.addWidget(self.vol_card_string)
        cl.addWidget(self.vol_card_annular)
        cl.addWidget(self.vol_card_total)
        cl.addWidget(self.vol_card_lag)
        wv_rl.addWidget(cards)

        # Results detail
        self.vol_results = QTextEdit()
        self.vol_results.setReadOnly(True)
        self.vol_results.setStyleSheet("background: #1e1e2e; color: #ecf0f1; font-family: Consolas; font-size: 12px;")
        wv_rl.addWidget(self.vol_results)

        wv_splitter.addWidget(wv_right)
        wv_splitter.setSizes([420, 500])
        wv_layout.addWidget(wv_splitter)

        inner_tabs.addTab(wv_tab, "🛢️ Well Volumes")

        return tab
        
    # ========== Volume - Quick Calc ==========

    def _result_label(self, color="#2c3e50"):
        lbl = QLabel("--")
        lbl.setStyleSheet(
            f"font-weight: bold; color: {color}; padding: 5px; "
            f"border: 1px solid {color}; border-radius: 3px; font-size: 11px;"
        )
        return lbl

    def _vol_quick_select_pipe(self):
        """انتخاب سریع لوله از دیتابیس"""
        from dialogs.engineering_dialogs import AddPipeDialog
        dlg = AddPipeDialog(self)
        if dlg.exec():
            data = dlg.get_result()
            if data:
                self.v_od.setValue(data['od'])
                self.v_id.setValue(data['id'])
                if data.get('length', 0) > 0:
                    self.v_length.setValue(data['length'])

    def _vol_update_quick(self):
        """آپدیت محاسبات سریع"""
        od = self.v_od.value()
        id_ = self.v_id.value()
        L = self.v_length.value()
        from core.hydraulics_engine import AdvancedHydraulicsEngine as A

        if od > id_ > 0:
            cap_ft = A.calc_pipe_capacity_bbl_ft(id_)
            dis_ft = A.calc_pipe_displacement_bbl_ft(od, id_)
            cap = cap_ft * 3.28084      # bbl/m  (unit conversion of canonical bbl/ft)
            dis = dis_ft * 3.28084      # bbl/m
            self.v_cap.setText(f"{cap:.5f} bbl/m  |  {cap_ft:.5f} bbl/ft")
            self.v_dis.setText(f"{dis:.5f} bbl/m  |  {dis_ft:.5f} bbl/ft")
            if L > 0:
                vol = cap * L
                metal = dis * L
                self.v_vol.setText(f"{vol:.2f} bbl  (for {L:.0f} m)")
                self.v_weight.setText(f"{metal:.2f} bbl  (metal displacement)")
            else:
                self.v_vol.setText("-- (enter length)")
                self.v_weight.setText("--")
        else:
            self.v_cap.setText("❌ OD must > ID")
            self.v_dis.setText("")

    def _vol_update_annular(self):
        """آپدیت محاسبات آنولوس"""
        hole = self.v_hole.value()
        pipe = self.v_pipe_od.value()
        L = self.v_ann_len.value()
        from core.hydraulics_engine import AdvancedHydraulicsEngine as A

        if hole > pipe > 0:
            ann_cap_ft = A.calc_annular_capacity_bbl_ft(hole, pipe)
            ann_cap = ann_cap_ft * 3.28084   # bbl/m
            self.v_ann_cap.setText(f"{ann_cap:.5f} bbl/m  |  {ann_cap_ft:.5f} bbl/ft")
            if L > 0:
                ann_vol = ann_cap * L
                self.v_ann_vol.setText(f"{ann_vol:.2f} bbl  (for {L:.0f} m)")
            else:
                self.v_ann_vol.setText("-- (enter length)")
        else:
            self.v_ann_cap.setText("❌ Hole must > Pipe OD")

    # ========== Volume - Pump Dialog ==========

    def _vol_add_pump(self):
        from dialogs.engineering_dialogs import AddPumpDialog
        dlg = AddPumpDialog(self)
        if dlg.exec():
            data = dlg.get_result()
            if data:
                self.vol_pumps.append(data)
                self._vol_refresh_pump_table()

    def _vol_edit_pump(self):
        row = self.vol_pump_table.currentRow()
        if 0 <= row < len(self.vol_pumps):
            from dialogs.engineering_dialogs import AddPumpDialog
            dlg = AddPumpDialog(self, edit_data=self.vol_pumps[row])
            if dlg.exec():
                data = dlg.get_result()
                if data:
                    self.vol_pumps[row] = data
                    self._vol_refresh_pump_table()

    def _vol_rem_pump(self):
        row = self.vol_pump_table.currentRow()
        if 0 <= row < len(self.vol_pumps):
            self.vol_pumps.pop(row)
            self._vol_refresh_pump_table()

    def _vol_refresh_pump_table(self):
        self.vol_pump_table.setRowCount(0)
        total_gpm = 0
        for p in self.vol_pumps:
            row = self.vol_pump_table.rowCount()
            self.vol_pump_table.insertRow(row)
            output = p.get('output_bbl_stk', 0)
            spm = p.get('spm', 0)
            gpm = output * spm * 42
            total_gpm += gpm

            self.vol_pump_table.setItem(row, 0, QTableWidgetItem(p.get('name', '')))
            self.vol_pump_table.setItem(row, 1, QTableWidgetItem(f"{p.get('liner', 0):.1f}\""))
            self.vol_pump_table.setItem(row, 2, QTableWidgetItem(f"{spm:.0f}"))
            self.vol_pump_table.setItem(row, 3, QTableWidgetItem(f"{output:.5f}"))
            gi = QTableWidgetItem(f"{gpm:.1f}")
            gi.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.vol_pump_table.setItem(row, 4, gi)

        self.vol_total_gpm.setText(f"Total Flow Rate: {total_gpm:.1f} gpm")

    # ========== Volume - Pipe Dialog ==========

    def _vol_add_pipe(self):
        from dialogs.engineering_dialogs import AddPipeDialog
        dlg = AddPipeDialog(self)
        if dlg.exec():
            data = dlg.get_result()
            if data:
                self.vol_pipes.append(data)
                self._vol_refresh_pipe_table()

    def _vol_edit_pipe(self):
        row = self.vol_pipe_table.currentRow()
        if 0 <= row < len(self.vol_pipes):
            from dialogs.engineering_dialogs import AddPipeDialog
            dlg = AddPipeDialog(self, edit_data=self.vol_pipes[row])
            if dlg.exec():
                data = dlg.get_result()
                if data:
                    self.vol_pipes[row] = data
                    self._vol_refresh_pipe_table()

    def _vol_rem_pipe(self):
        row = self.vol_pipe_table.currentRow()
        if 0 <= row < len(self.vol_pipes):
            self.vol_pipes.pop(row)
            self._vol_refresh_pipe_table()

    def _vol_refresh_pipe_table(self):
        self.vol_pipe_table.setRowCount(0)
        from core.hydraulics_engine import AdvancedHydraulicsEngine as A
        for p in self.vol_pipes:
            row = self.vol_pipe_table.rowCount()
            self.vol_pipe_table.insertRow(row)
            id_ = p.get('id', 0)
            L = p.get('length', 0)
            cap_bbl = (A.calc_pipe_capacity_bbl_ft(id_) * (L * 3.28084)
                       if id_ > 0 and L > 0 else 0)

            self.vol_pipe_table.setItem(row, 0, QTableWidgetItem(p.get('type', '')))
            self.vol_pipe_table.setItem(row, 1, QTableWidgetItem(f"{p.get('od', 0):.3f}\""))
            self.vol_pipe_table.setItem(row, 2, QTableWidgetItem(f"{id_:.3f}\""))
            self.vol_pipe_table.setItem(row, 3, QTableWidgetItem(f"{L:.1f}"))
            ci = QTableWidgetItem(f"{cap_bbl:.2f}")
            ci.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.vol_pipe_table.setItem(row, 4, ci)

    # ========== Volume - Casing Dialog ==========

    def _vol_add_casing(self):
        from dialogs.engineering_dialogs import AddCasingDialog
        dlg = AddCasingDialog(self)
        if dlg.exec():
            data = dlg.get_result()
            if data:
                self.vol_casings.append(data)
                self._vol_refresh_csg_table()

    def _vol_edit_casing(self):
        row = self.vol_csg_table.currentRow()
        if 0 <= row < len(self.vol_casings):
            from dialogs.engineering_dialogs import AddCasingDialog
            dlg = AddCasingDialog(self, edit_data=self.vol_casings[row])
            if dlg.exec():
                data = dlg.get_result()
                if data:
                    self.vol_casings[row] = data
                    self._vol_refresh_csg_table()

    def _vol_rem_casing(self):
        row = self.vol_csg_table.currentRow()
        if 0 <= row < len(self.vol_casings):
            self.vol_casings.pop(row)
            self._vol_refresh_csg_table()

    def _vol_refresh_csg_table(self):
        self.vol_csg_table.setRowCount(0)
        for c in self.vol_casings:
            row = self.vol_csg_table.rowCount()
            self.vol_csg_table.insertRow(row)
            self.vol_csg_table.setItem(row, 0, QTableWidgetItem(c.get('type', '')))
            self.vol_csg_table.setItem(row, 1, QTableWidgetItem(f"{c.get('od', 0):.3f}\""))
            self.vol_csg_table.setItem(row, 2, QTableWidgetItem(f"{c.get('id', 0):.3f}\""))
            self.vol_csg_table.setItem(row, 3, QTableWidgetItem(f"{c.get('from', 0):.1f}"))
            self.vol_csg_table.setItem(row, 4, QTableWidgetItem(f"{c.get('to', 0):.1f}"))

    # ========== Volume - Calculate ==========

    def _vol_calculate(self):
        """Well volumes from the pump, drill-string and casing tables (M126 ``core.well_volumes``).

        The string is placed from the surface down to the bit; a gap, an overlap, a string that does not reach
        the bit or a missing dimension is NOT ASSESSED - nothing is assumed (D39)."""
        from core import well_volumes
        out = well_volumes.assess(self.vol_pumps, self.vol_pipes, self.vol_casings, self.vol_depth.value())
        self.vol_assessment = out
        res = out["results"]

        def show(value, digits):
            return "—" if value is None else f"{value:.{digits}f}"

        self._update_card(self.vol_card_string, show(res["string_volume_bbl"], 1), "bbl")
        self._update_card(self.vol_card_annular, show(res["annular_volume_bbl"], 1), "bbl")
        self._update_card(self.vol_card_total, show(res["circulating_volume_bbl"], 1), "bbl")
        self._update_card(self.vol_card_lag, show(res["lag_time_min"], 1), "min")
        if out["status"] != "ASSESSED":
            self.vol_results.setText("NOT ASSESSED - " + well_volumes.METHOD_VERSION + "\n\n"
                                     + "\n".join(f"  • {reason}" for reason in out["reasons"]))
            return
        lines = [f"WELL VOLUMES - {well_volumes.METHOD_VERSION} (calculation of the entered geometry)", "",
                 "PUMPS:"]
        for row in out["components"]:
            if row["kind"] == "pump":
                lines.append(f"  {row['name']}: {row['output_bbl_stk']:.5f} bbl/stk x {row['spm']:.0f} spm = "
                             f"{row['rate_gpm']:.1f} gpm")
        lines += [f"  TOTAL FLOW RATE: {show(res['flow_rate_gpm'], 1)} gpm", "", "STRING (inside pipe, surface down):"]
        for row in out["components"]:
            if row["kind"] == "string":
                lines.append(f"  {row['name']:<28} {row['top_m']:>8.1f}-{row['bottom_m']:<8.1f} m "
                             f"{row['volume_bbl']:>9.2f} bbl")
        lines += [f"  {'TOTAL STRING:':<45} {res['string_volume_bbl']:>9.2f} bbl", "", "ANNULUS (placed intervals):"]
        for row in out["components"]:
            if row["kind"] == "annulus":
                lines.append(f"  {row['name']:<40} {row['top_m']:>8.1f}-{row['bottom_m']:<8.1f} m "
                             f"{row['volume_bbl']:>9.2f} bbl")
        lines += [f"  {'TOTAL ANNULUS:':<58} {res['annular_volume_bbl']:>9.2f} bbl", "",
                  f"  Circulating volume (string + annulus): {res['circulating_volume_bbl']:.2f} bbl",
                  f"  Surface to bit: {show(res['surface_to_bit_min'], 1)} min",
                  f"  Lag time (bottoms up): {show(res['lag_time_min'], 1)} min",
                  f"  Full circulation: {show(res['circulation_time_min'], 1)} min",
                  f"  Bottoms-up strokes per pump: {show(res['bottoms_up_strokes'], 0)} stk"]
        lines += [f"  NOTE: {note}" for note in out["notes"]]
        if self.vol_loss.value() > 0:
            lines.append(f"  Loss rate (entered, not used in the volumes): {self.vol_loss.value():.1f} bbl/hr")
        lines.append("  Excluded: surface lines, pits and the hole below the bit.")
        self.vol_results.setText("\n".join(lines))

    def _create_hydraulics_tab(self) -> QWidget:
        """تب هیدرولیک پیشرفته با دیالوگ‌ها"""
        from core.hydraulics_engine import (
            AdvancedHydraulicsEngine
        )

        self.adv_engine = AdvancedHydraulicsEngine()
        self.hy_result = None
        self.hy_pumps = []  # لیست پمپ‌ها

        tab, container, layout = self._make_scroll_tab()

        # Toolbar
        tb = QWidget()
        tb.setStyleSheet("background: #34495e; border-radius: 4px;")
        tb.setMaximumHeight(40)
        tb_lay = QHBoxLayout(tb)
        tb_lay.setContentsMargins(8, 3, 8, 3)

        self.hy_model = QComboBox()
        self.hy_model.addItems(["Bingham Plastic", "Power Law", "Herschel-Bulkley (unsupported)"])
        self.hy_model.setStyleSheet("background: #2c3e50; color: white; padding: 4px; border-radius: 3px;")
        # M126: one-row form layouts so the case capture records the labels of these contract inputs
        model_box = QWidget()
        model_form = QFormLayout(model_box)
        model_form.setContentsMargins(0, 0, 0, 0)
        model_label = QLabel("Model:")
        model_label.setStyleSheet("color:#bdc3c7")
        model_form.addRow(model_label, self.hy_model)
        tb_lay.addWidget(model_box)
        self.hy_confirm_defaults = QCheckBox(
            "Confirm displayed mud, surface, model and well-profile values"
        )
        self.hy_confirm_defaults.setChecked(False)
        self.hy_confirm_defaults.setToolTip(
            "Displayed numeric values, the initial Bingham model and the initial Vertical selection "
            "are UI seeds, not operator inputs, until this box is explicitly checked."
        )
        self.hy_confirm_defaults.setStyleSheet("color: #f8f9fa; padding: 2px 6px;")
        confirm_box = QWidget()
        confirm_form = QFormLayout(confirm_box)
        confirm_form.setContentsMargins(0, 0, 0, 0)
        confirm_label = QLabel("Confirm:")
        confirm_label.setStyleSheet("color:#bdc3c7")
        confirm_form.addRow(confirm_label, self.hy_confirm_defaults)
        tb_lay.addWidget(confirm_box)
        tb_lay.addStretch()

        for text, icon, slot, color in [
            ("🔄 Calculate", "", "_hy_run_calc", "#27ae60"),
            ("📉 Surge/Swab", "", "_hy_surge_dialog", "#9b59b6"),
            ("📊 Budget & Sensitivity", "", "_hy_workflow_dialog", "#16a085"),
            ("🧮 HB Annulus (R-HYD-2)", "", "_hy_hb_slot_dialog", "#2c3e50"),
            ("🧮 HB Annulus exact (laminar)", "", "_hy_hb_exact_dialog", "#34495e"),
            ("🧮 HB Annulus eccentric (laminar)", "", "_hy_hb_eccentric_dialog", "#3d566e"),
            ("📉 Surge/Swab HB (closed-end)", "", "_hy_surge_hb_dialog", "#8e44ad"),
            ("📉 Surge/Swab HB (open-end)", "", "_hy_surge_open_dialog", "#7d3c98"),
            ("📤 Export", "", "_hy_export", "#3498db"),
            ("🖨️ Print", "", "_hy_print", "#e67e22"),
        ]:
            btn = QPushButton(text)
            btn.setStyleSheet(f"background: {color}; color: white; font-weight: bold; padding: 5px 12px; border-radius: 3px; border: none;")
            btn.clicked.connect(getattr(self, slot))
            tb_lay.addWidget(btn)

        layout.addWidget(tb)

        # Main splitter
        splitter = QSplitter(Qt.Horizontal)

        # ========== LEFT: Inputs ==========
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setMaximumWidth(500)
        left_w = QWidget()
        ll = QVBoxLayout(left_w)
        ll.setSpacing(5)

        # --- Pumps ---
        g_pump = QGroupBox("💧 Mud Pumps")
        pump_lay = QVBoxLayout(g_pump)
        pump_btns = QHBoxLayout()
        add_pump = QPushButton("➕ Add Pump")
        add_pump.setStyleSheet("background: #27ae60; color: white; padding: 4px 10px; border-radius: 3px; border: none;")
        add_pump.clicked.connect(self._hy_add_pump_dialog)
        edit_pump = QPushButton("✏️ Edit")
        edit_pump.clicked.connect(self._hy_edit_pump)
        rem_pump = QPushButton("🗑️")
        rem_pump.setFixedWidth(30)
        rem_pump.clicked.connect(self._hy_rem_pump)
        pump_btns.addWidget(add_pump)
        pump_btns.addWidget(edit_pump)
        pump_btns.addWidget(rem_pump)
        pump_btns.addStretch()

        self.hy_pump_table = QTableWidget(0, 5)
        self.hy_pump_table.setHorizontalHeaderLabels(["Name", "Liner(in)", "SPM", "Output", "GPM"])
        self.hy_pump_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.hy_pump_table.setMaximumHeight(100)
        self.hy_pump_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.hy_pump_table.setSelectionBehavior(QTableWidget.SelectRows)

        self.hy_total_gpm_label = QLabel("Total Flow Rate: 0 gpm")
        self.hy_total_gpm_label.setStyleSheet("font-weight: bold; color: #3498db; padding: 3px;")

        pump_lay.addLayout(pump_btns)
        pump_lay.addWidget(self.hy_pump_table)
        pump_lay.addWidget(self.hy_total_gpm_label)
        ll.addWidget(g_pump)

        # --- Mud Properties ---
        g_mud = QGroupBox("🧪 Mud Properties")
        mud_f = QFormLayout(g_mud)
        self.hy_mw = self._make_dspin(90, 0, 200, 1, " pcf")
        self.hy_pv = self._make_dspin(15, 0, 200, 1, " cp")
        self.hy_yp = self._make_dspin(11, 0, 200, 1)
        self.hy_t600 = self._make_dspin(45, 0, 500, 0)
        self.hy_t300 = self._make_dspin(25, 0, 500, 0)
        self.hy_t6 = self._make_dspin(4, 0, 100, 0)
        self.hy_t3 = self._make_dspin(3, 0, 100, 0)
        mud_f.addRow("MW (pcf):", self.hy_mw)
        mud_f.addRow("PV (cp):", self.hy_pv)
        mud_f.addRow("YP:", self.hy_yp)
        mud_f.addRow("θ600:", self.hy_t600)
        mud_f.addRow("θ300:", self.hy_t300)
        mud_f.addRow("θ6:", self.hy_t6)
        mud_f.addRow("θ3:", self.hy_t3)
        ll.addWidget(g_mud)

        # --- Surface Equipment ---
        g_surf = QGroupBox("🏗️ Surface Equipment")
        sf = QFormLayout(g_surf)
        self.hy_sp_l = self._make_dspin(50, 0, 200, 0, " m")
        self.hy_sp_id = self._make_dspin(3.5, 0, 10, 2, " in")
        self.hy_hose_l = self._make_dspin(30, 0, 200, 0, " m")
        self.hy_hose_id = self._make_dspin(4.0, 0, 10, 2, " in")
        sf.addRow("Standpipe Len:", self.hy_sp_l)
        sf.addRow("Standpipe ID:", self.hy_sp_id)
        sf.addRow("Hose Len:", self.hy_hose_l)
        sf.addRow("Hose ID:", self.hy_hose_id)
        ll.addWidget(g_surf)

        # --- Drill String (with dialog) ---
        g_ds = QGroupBox("🔩 Drill String")
        ds_lay = QVBoxLayout(g_ds)
        ds_btns = QHBoxLayout()
        add_pipe = QPushButton("➕ Add Component")
        add_pipe.setStyleSheet("background: #27ae60; color: white; padding: 4px 10px; border-radius: 3px; border: none;")
        add_pipe.clicked.connect(self._hy_add_pipe_dialog)
        edit_pipe = QPushButton("✏️ Edit")
        edit_pipe.clicked.connect(self._hy_edit_pipe)
        rem_pipe = QPushButton("🗑️")
        rem_pipe.setFixedWidth(30)
        rem_pipe.clicked.connect(self._hy_rem_pipe)
        ds_btns.addWidget(add_pipe)
        ds_btns.addWidget(edit_pipe)
        ds_btns.addWidget(rem_pipe)
        ds_btns.addStretch()
        ds_lay.addLayout(ds_btns)

        self.hy_pipe_table = QTableWidget(0, 5)
        self.hy_pipe_table.setHorizontalHeaderLabels(["Type", "OD (in)", "ID (in)", "Len (m)", "Wt (ppf)"])
        self.hy_pipe_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.hy_pipe_table.setMaximumHeight(160)
        self.hy_pipe_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.hy_pipe_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.hy_pipe_table.doubleClicked.connect(self._hy_edit_pipe)
        ds_lay.addWidget(self.hy_pipe_table)
        ll.addWidget(g_ds)

        # --- Casing / Wellbore (with dialog) ---
        g_csg = QGroupBox("🛢️ Casing / Wellbore")
        csg_lay = QVBoxLayout(g_csg)
        csg_btns = QHBoxLayout()
        add_csg = QPushButton("➕ Add Section")
        add_csg.setStyleSheet("background: #27ae60; color: white; padding: 4px 10px; border-radius: 3px; border: none;")
        add_csg.clicked.connect(self._hy_add_casing_dialog)
        edit_csg = QPushButton("✏️ Edit")
        edit_csg.clicked.connect(self._hy_edit_casing)
        rem_csg = QPushButton("🗑️")
        rem_csg.setFixedWidth(30)
        rem_csg.clicked.connect(self._hy_rem_csg)
        csg_btns.addWidget(add_csg)
        csg_btns.addWidget(edit_csg)
        csg_btns.addWidget(rem_csg)
        csg_btns.addStretch()
        csg_lay.addLayout(csg_btns)

        self.hy_csg_table = QTableWidget(0, 5)
        self.hy_csg_table.setHorizontalHeaderLabels(["Type", "OD/Hole", "ID", "From(m)", "To(m)"])
        self.hy_csg_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.hy_csg_table.setMaximumHeight(140)
        self.hy_csg_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.hy_csg_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.hy_csg_table.doubleClicked.connect(self._hy_edit_casing)
        csg_lay.addWidget(self.hy_csg_table)
        ll.addWidget(g_csg)

        # --- Nozzles (with dialog) ---
        g_nzl = QGroupBox("🔵 Bit Nozzles")
        nzl_lay = QVBoxLayout(g_nzl)
        self.hy_bit_diameter = self._make_wc_spin(50, 2, " in")
        bit_box = QWidget()
        bit_form = QFormLayout(bit_box)
        bit_form.setContentsMargins(0, 0, 0, 0)
        bit_form.addRow(QLabel("Bit diameter for HSI:"), self.hy_bit_diameter)
        bit_form.addRow(QLabel("(optional; not inferred from drill-string OD)"))
        nzl_lay.addWidget(bit_box)
        nzl_btns = QHBoxLayout()
        add_nzl = QPushButton("➕ Add Nozzle")
        add_nzl.setStyleSheet("background: #27ae60; color: white; padding: 4px 10px; border-radius: 3px; border: none;")
        add_nzl.clicked.connect(self._hy_add_nozzle_dialog)
        rem_nzl = QPushButton("🗑️")
        rem_nzl.setFixedWidth(30)
        rem_nzl.clicked.connect(self._hy_rem_nzl)
        nzl_btns.addWidget(add_nzl)
        nzl_btns.addWidget(rem_nzl)
        nzl_btns.addStretch()
        self.hy_tfa_label = QLabel("TFA: 0.0000 in²")
        self.hy_tfa_label.setStyleSheet("font-weight: bold; color: #e67e22;")
        nzl_btns.addWidget(self.hy_tfa_label)
        nzl_lay.addLayout(nzl_btns)

        self.hy_nzl_table = QTableWidget(0, 4)
        self.hy_nzl_table.setHorizontalHeaderLabels(["#", "Size", "Qty", "Area (in²)"])
        self.hy_nzl_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.hy_nzl_table.setMaximumHeight(100)
        self.hy_nzl_table.setEditTriggers(QTableWidget.NoEditTriggers)
        nzl_lay.addWidget(self.hy_nzl_table)
        ll.addWidget(g_nzl)

        # --- Well Profile ---
        g_wp = QGroupBox("📐 Well Profile")
        wp_f = QFormLayout(g_wp)
        self.hy_wt = QComboBox()
        self.hy_wt.addItems(["Vertical", "Directional", "Horizontal", "S-Shape"])
        self.hy_kop = self._make_dspin(0, 0, 20000, 0, " m")
        self.hy_eob = self._make_dspin(0, 0, 20000, 0, " m")
        self.hy_inc = self._make_dspin(0, 0, 90, 1, " °")
        self.hy_br = self._make_dspin(2, 0, 15, 2, " °/30m")
        self.hy_bit_dep = self._make_dspin(3000, 0, 20000, 1, " m")
        wp_f.addRow("Well Type:", self.hy_wt)
        wp_f.addRow("KOP:", self.hy_kop)
        wp_f.addRow("EOB:", self.hy_eob)
        wp_f.addRow("Max Inc:", self.hy_inc)
        wp_f.addRow("Build Rate:", self.hy_br)
        wp_f.addRow("Bit Depth:", self.hy_bit_dep)
        ll.addWidget(g_wp)

        ll.addStretch()
        left_scroll.setWidget(left_w)
        splitter.addWidget(left_scroll)

        # ========== RIGHT: Results ==========
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_w = QWidget()
        rl = QVBoxLayout(right_w)
        rl.setSpacing(5)

        # KPI Cards
        cards = QWidget()
        cl = QHBoxLayout(cards)
        cl.setContentsMargins(0, 0, 0, 0)
        self.hy_card_spp = self._make_card("SPP", "0", "psi", "#e74c3c")
        self.hy_card_ecd = self._make_card("ECD@Bit", "0.0", "ppg", "#3498db")
        self.hy_card_bhp = self._make_card("Bit HP%", "0", "%", "#27ae60")
        self.hy_card_hsi = self._make_card("HSI", "0.0", "hp/in²", "#f39c12")
        cl.addWidget(self.hy_card_spp)
        cl.addWidget(self.hy_card_ecd)
        cl.addWidget(self.hy_card_bhp)
        cl.addWidget(self.hy_card_hsi)
        rl.addWidget(cards)

        # Pressure Table
        g_press = QGroupBox("📊 Pressure Breakdown")
        pl = QVBoxLayout(g_press)
        self.hy_press_t = QTableWidget(0, 3)
        self.hy_press_t.setHorizontalHeaderLabels(["Component", "ΔP (psi)", "% Total"])
        self.hy_press_t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.hy_press_t.setEditTriggers(QTableWidget.NoEditTriggers)
        self.hy_press_t.setAlternatingRowColors(True)
        self.hy_press_t.setMaximumHeight(220)
        pl.addWidget(self.hy_press_t)
        rl.addWidget(g_press)

        # AV + Regime
        g_av = QGroupBox("🌊 Annular Velocity & Flow Regime")
        avl = QVBoxLayout(g_av)
        self.hy_av_t = QTableWidget(0, 4)
        self.hy_av_t.setHorizontalHeaderLabels(["Section", "AV (ft/min)", "Regime", "Status"])
        self.hy_av_t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.hy_av_t.setEditTriggers(QTableWidget.NoEditTriggers)
        self.hy_av_t.setMaximumHeight(160)
        avl.addWidget(self.hy_av_t)
        rl.addWidget(g_av)

        # Critical Flow Rate (deepest annulus)
        g_qc = QGroupBox("⚡ Critical Flow Rate (Annulus)")
        qcl = QVBoxLayout(g_qc)
        self.hy_qc_lbl = QLabel("Run Calculate to evaluate laminar→turbulent limit.")
        self.hy_qc_lbl.setWordWrap(True)
        self.hy_qc_lbl.setStyleSheet("font-size: 12px; padding: 8px; background: #f8f9fa; border-radius: 4px;")
        qcl.addWidget(self.hy_qc_lbl)
        rl.addWidget(g_qc)

        # ECD Chart
        g_ecd = QGroupBox("📈 ECD vs Depth")
        ecl = QVBoxLayout(g_ecd)
        self.hy_ecd_w = QWidget()
        self.hy_ecd_w.setMinimumHeight(250)
        ecl.addWidget(self.hy_ecd_w)
        rl.addWidget(g_ecd)

        # Bit Results
        g_bit = QGroupBox("🔵 Bit Hydraulics")
        bl = QVBoxLayout(g_bit)
        self.hy_bit_lbl = QLabel("")
        self.hy_bit_lbl.setWordWrap(True)
        self.hy_bit_lbl.setStyleSheet("font-size: 12px; padding: 8px; background: #f8f9fa; border-radius: 4px;")
        bl.addWidget(self.hy_bit_lbl)
        rl.addWidget(g_bit)

        # Warnings
        self.hy_warn = QLabel("")
        self.hy_warn.setWordWrap(True)
        self.hy_warn.setStyleSheet("color: #e74c3c; font-size: 11px;")
        rl.addWidget(self.hy_warn)

        rl.addStretch()
        right_scroll.setWidget(right_w)
        splitter.addWidget(right_scroll)

        splitter.setSizes([420, 600])
        layout.addWidget(splitter)

        for widget in (
            self.hy_mw, self.hy_pv, self.hy_yp, self.hy_t600, self.hy_t300,
            self.hy_t6, self.hy_t3, self.hy_sp_l, self.hy_sp_id,
            self.hy_hose_l, self.hy_hose_id, self.hy_bit_diameter,
            self.hy_kop, self.hy_eob, self.hy_inc, self.hy_br, self.hy_bit_dep,
        ):
            widget.valueChanged.connect(self._hy_invalidate_results)
        self.hy_model.currentTextChanged.connect(self._hy_invalidate_results)
        self.hy_wt.currentTextChanged.connect(self._hy_invalidate_results)
        self.hy_confirm_defaults.toggled.connect(self._hy_invalidate_results)
        for table in (self.hy_pump_table, self.hy_pipe_table, self.hy_csg_table, self.hy_nzl_table):
            table.itemChanged.connect(self._hy_invalidate_results)
        return tab

    # ========== Pump Methods (Dialog) ==========

    def _hy_add_pump_dialog(self):
        from dialogs.engineering_dialogs import AddPumpDialog
        dlg = AddPumpDialog(self)
        if dlg.exec():
            data = dlg.get_result()
            if data:
                self.hy_pumps.append(data)
                self._hy_refresh_pump_table()

    def _hy_edit_pump(self):
        row = self.hy_pump_table.currentRow()
        if row < 0 or row >= len(self.hy_pumps):
            return
        from dialogs.engineering_dialogs import AddPumpDialog
        dlg = AddPumpDialog(self, edit_data=self.hy_pumps[row])
        if dlg.exec():
            data = dlg.get_result()
            if data:
                self.hy_pumps[row] = data
                self._hy_refresh_pump_table()

    def _hy_rem_pump(self):
        row = self.hy_pump_table.currentRow()
        if 0 <= row < len(self.hy_pumps):
            self.hy_pumps.pop(row)
            self._hy_refresh_pump_table()

    def _hy_refresh_pump_table(self):
        self._hy_invalidate_results()
        self.hy_pump_table.setRowCount(0)
        total_gpm = 0
        for p in self.hy_pumps:
            row = self.hy_pump_table.rowCount()
            self.hy_pump_table.insertRow(row)
            output = p.get('output_bbl_stk', 0)
            spm = p.get('spm', 0)
            gpm = output * spm * 42

            self.hy_pump_table.setItem(row, 0, QTableWidgetItem(p.get('name', '')))
            self.hy_pump_table.setItem(row, 1, QTableWidgetItem(f"{p.get('liner', 0):.1f}"))
            self.hy_pump_table.setItem(row, 2, QTableWidgetItem(f"{spm:.0f}"))
            self.hy_pump_table.setItem(row, 3, QTableWidgetItem(f"{output:.5f}"))
            self.hy_pump_table.setItem(row, 4, QTableWidgetItem(f"{gpm:.1f}"))
            total_gpm += gpm

        self.hy_total_gpm_label.setText(f"Total Flow Rate: {total_gpm:.1f} gpm")

    # ========== Pipe Methods (Dialog) ==========

    def _hy_add_pipe_dialog(self):
        from dialogs.engineering_dialogs import AddPipeDialog
        dlg = AddPipeDialog(self)
        if dlg.exec():
            data = dlg.get_result()
            if data:
                self._hy_insert_pipe_row(data)

    def _hy_edit_pipe(self):
        row = self.hy_pipe_table.currentRow()
        if row < 0:
            return
        # جمع‌آوری داده فعلی
        edit_data = {
            'type': self.hy_pipe_table.item(row, 0).text() if self.hy_pipe_table.item(row, 0) else "",
            'od': float(self.hy_pipe_table.item(row, 1).text()) if self.hy_pipe_table.item(row, 1) else 0,
            'id': float(self.hy_pipe_table.item(row, 2).text()) if self.hy_pipe_table.item(row, 2) else 0,
            'length': float(self.hy_pipe_table.item(row, 3).text()) if self.hy_pipe_table.item(row, 3) else 0,
            'weight': float(self.hy_pipe_table.item(row, 4).text()) if self.hy_pipe_table.item(row, 4) else 0,
        }
        binding = self._hy_row_binding(row)
        if binding:                                      # M185: the library snapshot travels with the row
            edit_data.update({k: self._hy_cell(self.hy_pipe_table, row, c) for c, k in ((1, 'od'), (2, 'id'),
                                                                                    (3, 'length'), (4, 'weight'))})
            from core.engineering import reference_binding as rb
            edit_data.update({k: v for k, v in rb.bound_values(binding).items() if k in ('grade', 'connection', 'tj_od')})
            edit_data['tubular_reference'] = binding
        from dialogs.engineering_dialogs import AddPipeDialog
        dlg = AddPipeDialog(self, edit_data=edit_data)
        if dlg.exec():
            data = dlg.get_result()
            if data:
                self.hy_pipe_table.removeRow(row)
                self._hy_insert_pipe_row(data, row)

    def _hy_insert_pipe_row(self, data, position=-1):
        self._hy_invalidate_results()
        row = self.hy_pipe_table.rowCount() if position == -1 else position
        self.hy_pipe_table.insertRow(row)
        type_item = QTableWidgetItem(data.get('type', ''))
        binding = data.get('tubular_reference')
        if isinstance(binding, dict):                    # M185: kept with the row; checked when rows are read
            type_item.setData(Qt.UserRole, binding)
            type_item.setToolTip(f"Library: {binding.get('snapshot', {}).get('spec', {}).get('designation')}")
        self.hy_pipe_table.setItem(row, 0, type_item)
        # D41 (M126): the cell shows rounded text; the entered value is kept exactly in Qt.UserRole
        for col, key, fmt in ((1, 'od', '.3f'), (2, 'id', '.3f'), (3, 'length', '.1f'), (4, 'weight', '.1f')):
            self.hy_pipe_table.setItem(row, col, self._hy_value_item(data.get(key), fmt))

    def _hy_rem_pipe(self):
        row = self.hy_pipe_table.currentRow()
        if row >= 0:
            self.hy_pipe_table.removeRow(row)
            self._hy_invalidate_results()

    # ========== Casing Methods (Dialog) ==========

    def _hy_add_casing_dialog(self):
        from dialogs.engineering_dialogs import AddCasingDialog
        dlg = AddCasingDialog(self)
        if dlg.exec():
            data = dlg.get_result()
            if data:
                self._hy_insert_csg_row(data)

    def _hy_edit_casing(self):
        row = self.hy_csg_table.currentRow()
        if row < 0:
            return
        edit_data = {
            'type': self.hy_csg_table.item(row, 0).text() if self.hy_csg_table.item(row, 0) else "",
            'od': float(self.hy_csg_table.item(row, 1).text()) if self.hy_csg_table.item(row, 1) else 0,
            'id': float(self.hy_csg_table.item(row, 2).text()) if self.hy_csg_table.item(row, 2) else 0,
            'from': float(self.hy_csg_table.item(row, 3).text()) if self.hy_csg_table.item(row, 3) else 0,
            'to': float(self.hy_csg_table.item(row, 4).text()) if self.hy_csg_table.item(row, 4) else 0,
        }
        from dialogs.engineering_dialogs import AddCasingDialog
        dlg = AddCasingDialog(self, edit_data=edit_data)
        if dlg.exec():
            data = dlg.get_result()
            if data:
                self.hy_csg_table.removeRow(row)
                self._hy_insert_csg_row(data, row)

    def _hy_insert_csg_row(self, data, position=-1):
        self._hy_invalidate_results()
        row = self.hy_csg_table.rowCount() if position == -1 else position
        self.hy_csg_table.insertRow(row)
        self.hy_csg_table.setItem(row, 0, QTableWidgetItem(data.get('type', '')))
        for col, key, fmt in ((1, 'od', '.3f'), (2, 'id', '.3f'), (3, 'from', '.1f'), (4, 'to', '.1f')):
            self.hy_csg_table.setItem(row, col, self._hy_value_item(data.get(key), fmt))

    def _hy_rem_csg(self):
        row = self.hy_csg_table.currentRow()
        if row >= 0:
            self.hy_csg_table.removeRow(row)
            self._hy_invalidate_results()

    # ========== Nozzle Methods (Dialog) ==========

    def _hy_add_nozzle_dialog(self):
        from dialogs.engineering_dialogs import AddNozzleDialog
        dlg = AddNozzleDialog(self)
        if dlg.exec():
            data = dlg.get_result()
            if data:
                self._hy_insert_nzl_row(data)
                self._hy_update_tfa()

    def _hy_insert_nzl_row(self, data):
        from core.engineering.core import BitEngine

        size = data.get("size")
        qty = data.get("qty")
        if (
            not isinstance(size, (int, float)) or isinstance(size, bool)
            or not math.isfinite(size) or size <= 0
            or not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0
        ):
            self.hy_tfa_label.setText("TFA: not assessed; explicit nozzle size and quantity required")
            return
        area = BitEngine.calculate_tfa([size] * qty)
        row = self.hy_nzl_table.rowCount()
        self.hy_nzl_table.insertRow(row)

        self.hy_nzl_table.setItem(row, 0, QTableWidgetItem(str(row + 1)))
        self.hy_nzl_table.setItem(row, 1, QTableWidgetItem(f"{size}/32\""))
        self.hy_nzl_table.setItem(row, 2, QTableWidgetItem(str(qty)))
        ai = QTableWidgetItem(f"{area:.4f}")
        ai.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.hy_nzl_table.setItem(row, 3, ai)

    def _hy_rem_nzl(self):
        row = self.hy_nzl_table.currentRow()
        if row >= 0:
            self.hy_nzl_table.removeRow(row)
            # Renumber
            for i in range(self.hy_nzl_table.rowCount()):
                self.hy_nzl_table.setItem(i, 0, QTableWidgetItem(str(i + 1)))
            self._hy_update_tfa()

    def _hy_update_tfa(self):
        from core.engineering.core import BitEngine

        sizes = []
        try:
            for row in range(self.hy_nzl_table.rowCount()):
                size_item = self.hy_nzl_table.item(row, 1)
                qty_item = self.hy_nzl_table.item(row, 2)
                if size_item is None or qty_item is None:
                    raise ValueError("nozzle size and quantity are missing")
                size = float(size_item.text().split("/")[0])
                qty = int(qty_item.text())
                if not math.isfinite(size) or size <= 0 or qty <= 0:
                    raise ValueError("nozzle size and quantity must be positive")
                sizes.extend([size] * qty)
            total = BitEngine.calculate_tfa(sizes) if sizes else None
        except (TypeError, ValueError) as exc:
            self.hy_tfa_label.setText(f"TFA: not assessed ({exc})")
            self._hy_invalidate_results()
            return
        self.hy_tfa_label.setText(
            f"TFA: {total:.4f} in²" if total is not None else "TFA: not supplied"
        )
        self._hy_invalidate_results()
  
    # ========== Collect & Calculate ==========

    def _hy_get_total_gpm(self):
        """محاسبه GPM کل از جدول پمپ‌ها"""
        total = 0
        for p in self.hy_pumps:
            output = p.get('output_bbl_stk', 0)
            spm = p.get('spm', 0)
            total += output * spm * 42
        return total

    def _hy_values(self):
        """The page values by contract field id - the same reading as the case capture (M126)."""
        return {
            "pumps": self.hy_pumps, "pipes": self.hy_pipe_rows, "casings": self.hy_csg_rows,
            "nozzles": self.hy_nzl_rows, "model": self.hy_model.currentText(),
            "confirmed": self.hy_confirm_defaults.isChecked(), "mw": self.hy_mw.value(), "pv": self.hy_pv.value(),
            "yp": self.hy_yp.value(), "t600": self.hy_t600.value(), "t300": self.hy_t300.value(),
            "t6": self.hy_t6.value(), "t3": self.hy_t3.value(), "standpipe_length": self.hy_sp_l.value(),
            "standpipe_id": self.hy_sp_id.value(), "hose_length": self.hy_hose_l.value(),
            "hose_id": self.hy_hose_id.value(), "bit_diameter": self._wc_value(self.hy_bit_diameter),
            "well_type": self.hy_wt.currentText(), "kop": self.hy_kop.value(), "eob": self.hy_eob.value(),
            "max_inc": self.hy_inc.value(), "build_rate": self.hy_br.value(), "bit_depth": self.hy_bit_dep.value(),
        }

    @staticmethod
    def _hy_value_item(value, fmt):
        """A table cell showing ``value`` rounded but holding it exactly (D41); a missing value shows '—'."""
        number = value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
        item = QTableWidgetItem("—" if number is None else format(number, fmt))
        if number is not None:
            item.setData(Qt.UserRole, float(number))
        return item

    @staticmethod
    def _hy_cell(table, row, col, kind=float):
        """The exact entered value of a cell (D41), else its text; an unreadable cell is None."""
        item = table.item(row, col)
        if item is None:
            return None
        exact = item.data(Qt.UserRole)
        if isinstance(exact, (int, float)) and not isinstance(exact, bool) and kind is float:
            return float(exact)
        try:
            return kind(item.text().split("/")[0])
        except ValueError:  # silent-ok: an unreadable cell is None (unknown, refused by the engine set-up), never 0
            return None

    def _hy_row_binding(self, row):
        item = self.hy_pipe_table.item(row, 0)
        value = item.data(Qt.UserRole) if item is not None else None
        return value if isinstance(value, dict) else None

    @property
    def hy_pipe_rows(self):
        """Drill-string rows as shown (surface down); an unreadable cell stays None (M126 case extra).

        M185: a row picked from the tubular library carries its binding while the bound values are unchanged.
        """
        from core.engineering import reference_binding as rb

        t = self.hy_pipe_table
        return [rb.attach({"type": t.item(r, 0).text() if t.item(r, 0) else "", "od": self._hy_cell(t, r, 1),
                           "id": self._hy_cell(t, r, 2), "length": self._hy_cell(t, r, 3),
                           "weight": self._hy_cell(t, r, 4)}, self._hy_row_binding(r))
                for r in range(t.rowCount())]

    @hy_pipe_rows.setter
    def hy_pipe_rows(self, rows):
        self.hy_pipe_table.setRowCount(0)
        for row in rows or []:
            self._hy_insert_pipe_row(row)

    @property
    def hy_csg_rows(self):
        t = self.hy_csg_table
        return [{"type": t.item(r, 0).text() if t.item(r, 0) else "", "od": self._hy_cell(t, r, 1),
                 "id": self._hy_cell(t, r, 2), "from": self._hy_cell(t, r, 3), "to": self._hy_cell(t, r, 4)}
                for r in range(t.rowCount())]

    @hy_csg_rows.setter
    def hy_csg_rows(self, rows):
        self.hy_csg_table.setRowCount(0)
        for row in rows or []:
            self._hy_insert_csg_row(row)

    @property
    def hy_nzl_rows(self):
        t = self.hy_nzl_table
        return [{"size": self._hy_cell(t, r, 1, int), "qty": self._hy_cell(t, r, 2, int)} for r in range(t.rowCount())]

    @hy_nzl_rows.setter
    def hy_nzl_rows(self, rows):
        self.hy_nzl_table.setRowCount(0)
        for row in rows or []:
            self._hy_insert_nzl_row(row)

    def _hy_collect(self):
        """Load the page into the engine through the same function the case contract uses (M126)."""
        from core import w13_hydraulics
        w13_hydraulics.configure(self.adv_engine, self._hy_values())

    def _hy_invalidate_results(self, *_args):
        self._hy_clear_results("Not assessed: inputs changed; recalculate hydraulics.")

    def _hy_clear_results(self, message="Not assessed: run a calculation with valid, confirmed inputs."):
        """Remove stale hydraulics values and plots after input changes or failure."""
        self.hy_result = None
        for card in (self.hy_card_spp, self.hy_card_ecd, self.hy_card_bhp, self.hy_card_hsi):
            self._update_card(card, "—", "")
        self.hy_press_t.setRowCount(0)
        self.hy_av_t.setRowCount(0)
        self.hy_bit_lbl.setText(message)
        self.hy_qc_lbl.setText(message)
        self.hy_warn.setText(message)
        self._draw_ecd([])

    def _hy_run_calc(self):
        """Run only after display-seeded values are explicitly confirmed."""
        if not self.hy_confirm_defaults.isChecked():
            self._hy_clear_results(
                "Not assessed: confirm the displayed mud, surface-equipment, "
                "rheology-model, well-profile and bit-depth inputs before calculation."
            )
            return
        self._hy_clear_results("Calculation pending; previous output cleared.")
        try:
            self._hy_collect()
            r = self.adv_engine.calculate()
            self.hy_result = r
            self._hy_display(r)
        except Exception as ex:
            logger.error(f"Hydraulics calc error: {ex}")
            self._hy_clear_results(f"Not assessed: calculation failed: {ex}")
            QMessageBox.critical(self, "Error", f"Calculation failed:\n{str(ex)}")

    def _hy_display(self, r):
        """Render assessed results; refuse numeric-looking zeros on missing inputs."""
        if r.errors:
            for card in (self.hy_card_spp, self.hy_card_ecd, self.hy_card_bhp, self.hy_card_hsi):
                self._update_card(card, "—", "")
            self.hy_warn.setText("<br>".join(r.errors))
            self.hy_press_t.setRowCount(0)
            self.hy_av_t.setRowCount(0)
            self.hy_bit_lbl.setText("Not assessed: required operating or geometry inputs are missing.")
            self.hy_qc_lbl.setText("Not assessed: required operating or geometry inputs are missing.")
            self._draw_ecd([])
            return
        # Cards
        self._update_card(self.hy_card_spp, f"{r.total_loss_psi:.0f}", "psi")
        self._update_card(self.hy_card_ecd, f"{r.ecd_at_bit_ppg:.2f}", "ppg")
        self._update_card(self.hy_card_bhp, f"{r.percent_bit_hp:.0f}", "%")
        self._update_card(
            self.hy_card_hsi,
            f"{r.hsi:.2f}" if self.adv_engine.bit_diameter_in else "—",
            "hp/in²" if self.adv_engine.bit_diameter_in else "",
        )

        # Pressure Table
        self.hy_press_t.setRowCount(0)
        t = r.total_loss_psi if r.total_loss_psi > 0 else 1
        entries = [("Surface Equipment", r.surface_loss_psi)]
        entries += [(n, segment_loss) for n, segment_loss in r.pipe_losses]
        entries += [(n, segment_loss) for n, segment_loss in r.annulus_losses]
        entries.append(("Bit Nozzles", r.bit_loss_psi))
        entries.append(("═══ TOTAL ═══", r.total_loss_psi))

        for name, loss in entries:
            row = self.hy_press_t.rowCount()
            self.hy_press_t.insertRow(row)
            self.hy_press_t.setItem(row, 0, QTableWidgetItem(name))
            li = QTableWidgetItem(f"{loss:.1f}")
            li.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.hy_press_t.setItem(row, 1, li)
            pi = QTableWidgetItem(f"{loss/t*100:.1f}%")
            pi.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.hy_press_t.setItem(row, 2, pi)
            if "TOTAL" in name:
                for c in range(3):
                    it = self.hy_press_t.item(row, c)
                    if it:
                        f = it.font()
                        f.setBold(True)
                        it.setFont(f)
                        it.setBackground(QColor("#d5f5e3"))

        # AV Table
        self.hy_av_t.setRowCount(0)
        for name, av in r.annular_velocities:
            row = self.hy_av_t.rowCount()
            self.hy_av_t.insertRow(row)
            self.hy_av_t.setItem(row, 0, QTableWidgetItem(name))
            ai = QTableWidgetItem(f"{av:.0f}")
            ai.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.hy_av_t.setItem(row, 1, ai)
            regime = ""
            for rn, rt in r.flow_regimes_annulus:
                if rn == name:
                    regime = rt
                    break
            self.hy_av_t.setItem(row, 2, QTableWidgetItem(regime))
            si = QTableWidgetItem("✅ OK" if av >= 100 else "⚠️ Low")
            si.setForeground(QColor("#27ae60" if av >= 100 else "#e74c3c"))
            self.hy_av_t.setItem(row, 3, si)

        # Critical flow rate
        if (getattr(r, "critical_flow_rate_gpm", None) or 0) > 0:
            q_running = r.flow_rate_gpm
            status = ("🟢 Turbulent" if q_running >= r.critical_flow_rate_gpm
                      else "🟡 Laminar")
            self.hy_qc_lbl.setText(
                f"<b>Section:</b> {r.critical_section}<br>"
                f"<b>Vc:</b> {r.critical_velocity_ft_min:.0f} ft/min | "
                f"<b>Qc:</b> {r.critical_flow_rate_gpm:.0f} gpm<br>"
                f"<b>Current Q:</b> {q_running:.0f} gpm → {status}"
            )
        else:
            self.hy_qc_lbl.setText("No annular section available for Qc.")

        # Bit
        hsi_label = (
            f"<b>HSI:</b> {r.hsi:.2f} hp/in²"
            if self.adv_engine.bit_diameter_in
            else "<b>HSI:</b> not assessed (bit diameter missing)"
        )
        self.hy_bit_lbl.setText(
            f"<b>TFA:</b> {r.tfa_in2:.4f} in² | "
            f"<b>ΔP:</b> {r.bit_loss_psi:.0f} psi | "
            f"<b>HHP:</b> {r.bit_hhp:.1f} hp | {hsi_label}<br>"
            f"<b>Jet Vel:</b> {r.jet_velocity_fps:.0f} ft/s | "
            f"<b>IF:</b> {r.impact_force_lbs:.0f} lbs | "
            f"<b>Bit HP%:</b> {r.percent_bit_hp:.1f}%"
        )

        # ECD Chart
        self._draw_ecd(r.ecd_profile)

        # Warnings
        status = [f"Scope: {r.scope}"]
        status.extend(r.warnings)
        self.hy_warn.setText("⚠️ " + "\n⚠️ ".join(status))

    def _draw_ecd(self, profile):
        """Render a fresh ECD chart, with a Qt-safe static Agg fallback."""
        def show_status(message):
            safe_replace_chart(self.hy_ecd_w, QLabel(message))

        # Clear any previous chart before handling empty/failed results; a stale
        # ECD profile must not look like the result of the latest calculation.
        show_status("ECD profile unavailable" if not profile else "Rendering ECD…")
        if not profile:
            return
        try:
            from matplotlib.figure import Figure
            from core.matplotlib_widgets import (
                AggFigureCanvasWidget,
                select_figure_canvas,
            )

            depths = [p[0] for p in profile]
            ecds = [p[1] for p in profile]

            fig = Figure(figsize=(5, 3), facecolor="#f8f9fa")
            ax = fig.subplots()
            ax.set_facecolor("#f8f9fa")
            ax.plot(ecds, depths, "b-o", lw=2, ms=3, label="ECD")
            mw_ppg = self.hy_mw.value() / 7.48
            ax.axvline(
                x=mw_ppg, color="green", ls="--", lw=1,
                label=f"MW={mw_ppg:.2f}",
            )
            ax.set_xlabel("ECD (ppg)")
            ax.set_ylabel("Depth (m)")
            ax.set_title("ECD vs Depth", fontweight="bold")
            ax.invert_yaxis()
            ax.grid(True, alpha=0.3)
            ax.legend(fontsize=7)
            fig.tight_layout()

            canvas_type, qt_backend_available = select_figure_canvas()
            if canvas_type is None:
                raise RuntimeError("No Matplotlib canvas backend is available")
            try:
                canvas = canvas_type(fig)
            except Exception:
                if not qt_backend_available:
                    raise
                # A Qt backend may import yet fail to initialize in a restricted
                # runtime. Agg still paints through a real QWidget.
                canvas = AggFigureCanvasWidget(fig)
            safe_replace_chart(self.hy_ecd_w, canvas)
        except Exception as e:
            logger.error(f"ECD chart: {e}")
            show_status("ECD chart unavailable")

    # ========== M366 Budget & Sensitivity ==========
    def hy_workflow_dialog(self):
        """Open the M366 workflow on a frozen copy of the page values (None when inputs are not confirmed)."""
        from dialogs.hydraulics_workflow_dialog import HydraulicsWorkflowDialog

        if not self.hy_confirm_defaults.isChecked():
            self.hy_warn.setText("Not assessed: confirm the displayed hydraulics inputs before the budget and "
                                 "sensitivity workflow.")
            return None
        return HydraulicsWorkflowDialog(self._hy_values(), db=getattr(self, "db", None),
                                        well_id=getattr(self, "current_well_id", None), parent=self)

    def _hy_workflow_dialog(self, _checked=False):
        dialog = self.hy_workflow_dialog()
        if dialog is not None:
            dialog.exec()

    # ========== M418 / M421 declared-input services ==========
    def hy_hb_slot_dialog(self):
        """M418: R-HYD-2 Herschel-Bulkley slot annulus. Every input is declared in the dialog (the page holds Bingham /
        power-law readings in pcf, not HB parameters; nothing is converted or guessed here)."""
        from dialogs.engineering_service_dialog import hb_slot_dialog

        return hb_slot_dialog(db=getattr(self, "db", None), well_id=getattr(self, "current_well_id", None),
                              parent=self)

    def _hy_hb_slot_dialog(self, _checked=False):
        self.hy_hb_slot_dialog().exec()

    def hy_hb_exact_dialog(self):
        """M538: exact laminar HB concentric annulus for any 0.01 <= kappa <= 0.99 (declared inputs only; M416 is
        unchanged and remains the method for transitional / turbulent flow)."""
        from dialogs.engineering_service_dialog import hb_exact_annulus_dialog

        return hb_exact_annulus_dialog(db=getattr(self, "db", None), well_id=getattr(self, "current_well_id", None),
                                       parent=self)

    def _hy_hb_exact_dialog(self, _checked=False):
        self.hy_hb_exact_dialog().exec()

    def hy_hb_eccentric_dialog(self):
        """M627: laminar HB eccentric annulus, numerical (declared inputs only; M416 and M538 are unchanged)."""
        from dialogs.engineering_service_dialog import hb_eccentric_annulus_dialog

        return hb_eccentric_annulus_dialog(db=getattr(self, "db", None),
                                           well_id=getattr(self, "current_well_id", None), parent=self)

    def _hy_hb_eccentric_dialog(self, _checked=False):
        self.hy_hb_eccentric_dialog().exec()

    def hy_surge_hb_dialog(self):
        """M421: quasi-steady closed-end surge/swab on the R-HYD-2 HB slot model (declared inputs only)."""
        from dialogs.engineering_service_dialog import surge_swab_dialog

        return surge_swab_dialog(db=getattr(self, "db", None), well_id=getattr(self, "current_well_id", None),
                                 parent=self)

    def _hy_surge_hb_dialog(self, _checked=False):
        self.hy_surge_hb_dialog().exec()

    def hy_surge_open_dialog(self):
        """M617: steady laminar surge/swab for an open-ended string (declared inputs only; M420 is unchanged)."""
        from dialogs.engineering_service_dialog import surge_open_end_dialog

        return surge_open_end_dialog(db=getattr(self, "db", None), well_id=getattr(self, "current_well_id", None),
                                     parent=self)

    def _hy_surge_open_dialog(self, _checked=False):
        self.hy_surge_open_dialog().exec()

    # ========== Surge/Swab Dialog ==========

    def _hy_surge_dialog(self):
        """Show the screening surge/swab estimate only for confirmed inputs."""
        if not self.hy_confirm_defaults.isChecked():
            QMessageBox.warning(
                self, "Inputs not confirmed",
                "Confirm the displayed mud, rheology-model, surface and well-profile values before calculation.",
            )
            return
        self._hy_collect()
        dlg = QDialog(self)
        dlg.setWindowTitle("📉 Surge / Swab Calculator")
        dlg.setMinimumSize(500, 400)
        lay = QVBoxLayout(dlg)

        form = QFormLayout()
        speed = self._make_dspin(0, 0, 300, 0, " ft/min")
        op = QComboBox()
        op.addItem("Select operation")
        op.addItems(["POOH (Swab)", "RIH (Surge)"])
        ps = QComboBox()
        ps.addItem("Select pipe status")
        ps.addItems(["Open Pipe", "Closed Pipe"])
        form.addRow("Trip Speed:", speed)
        form.addRow("Operation:", op)
        form.addRow("Pipe Status:", ps)
        lay.addLayout(form)

        rt = QTextEdit()
        rt.setReadOnly(True)
        rt.setStyleSheet("font-family: Consolas; font-size: 11px;")
        lay.addWidget(rt)

        def calc():
            r = self.adv_engine.calc_surge_swab(
                trip_speed_fpm=speed.value(),
                operation=("POOH" if op.currentIndex() == 1 else "RIH" if op.currentIndex() == 2 else None),
                pipe_open=(True if ps.currentIndex() == 1 else False if ps.currentIndex() == 2 else None),
            )
            txt = f"═══ {r['type']} Analysis — {r['scope']} ═══\n"
            txt += f"Speed: {r['trip_speed_fpm']} ft/min | Pipe: {r['pipe_status']}\n\n"
            if r["scope"] == "NOT_ASSESSED":
                txt += "Not assessed: supplied pipe and casing/open-hole geometry do not cover the interval.\n"
            else:
                txt += f"Total ΔP: {r['total_pressure_psi']:.1f} psi\n"
                txt += f"Equiv MW: {r['equiv_mw_ppg']:.3f} ppg ({r['equiv_mw_pcf']:.2f} pcf)\n"
                for s in r.get('segments', []):
                    txt += f"  {s['segment']}: {s['pressure_psi']:.2f} psi\n"
            txt += "\n".join(r.get("warnings", []))
            rt.setText(txt)

        b = QPushButton("🔄 Calculate")
        b.setStyleSheet("background: #27ae60; color: white; font-weight: bold; padding: 8px; border-radius: 4px; border: none;")
        b.clicked.connect(calc)
        lay.addWidget(b)
        from core.ui_scale import apply_font_scale
        apply_font_scale(dlg)               # U-1
        dlg.exec()

    # ========== Export & Print ==========

    def _hy_export(self):
        """اکسپورت نتایج"""
        if not self.hy_result:
            QMessageBox.warning(self, "No Data", "Run calculation first.")
            return
        if self.hy_result.errors:
            QMessageBox.warning(self, "Not assessed", "\n".join(self.hy_result.errors))
            return
        from datetime import datetime
        fn, _ = QFileDialog.getSaveFileName(
            self, "Export", f"hydraulics_{datetime.now().strftime('%Y%m%d')}.csv", "CSV (*.csv)"
        )
        if not fn:
            return
        import csv
        r = self.hy_result
        t = r.total_loss_psi if r.total_loss_psi > 0 else 1
        with open(fn, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(["Calculation scope", r.scope])
            w.writerow(["Rheology model", self.adv_engine.model])
            w.writerow(["Flow rate", f"{self.adv_engine.flow_rate_gpm:.3f} gpm"])
            w.writerow(["Bit measured depth", f"{self.adv_engine.bit_depth_m:.3f} m"])
            w.writerow(["Mud density", f"{self.adv_engine.mud.mw_pcf:.3f} pcf"])
            w.writerow(["Plastic viscosity", f"{self.adv_engine.mud.pv:.3f} cP"])
            w.writerow(["Yield point", f"{self.adv_engine.mud.yp:.3f} lbf/100 ft²"])
            w.writerow(["Explicit surface equipment", "length (m), ID (in)"])
            surface = self.adv_engine.surface_equipment
            for name, length, diameter in (
                ("Standpipe", surface.standpipe_length_m, surface.standpipe_id_inch),
                ("Hose", surface.hose_length_m, surface.hose_id_inch),
                ("Swivel", surface.swivel_length_m, surface.swivel_id_inch),
                ("Kelly", surface.kelly_length_m, surface.kelly_id_inch),
            ):
                if length > 0 and diameter > 0:
                    w.writerow([name, f"{length:.3f} m", f"{diameter:.3f} in"])
            w.writerow(["Pipe segments", "OD (in), ID (in), length (m)"])
            for segment in self.adv_engine.pipe_segments:
                w.writerow([segment.name, f"{segment.od:.3f} in", f"{segment.id:.3f} in", f"{segment.length:.3f} m"])
            w.writerow(["Bore sections", "ID (in), top MD (m), bottom MD (m), type"])
            for section in self.adv_engine.casing_sections:
                w.writerow([section.name, f"{section.id:.3f} in", f"{section.top_md:.3f} m",
                            f"{section.bottom_md:.3f} m", section.section_type])
            w.writerows([["Assumption", item] for item in r.assumptions])
            w.writerows([["Warning", item] for item in r.warnings])
            w.writerow([])
            w.writerow(["Component", "ΔP (psi)", "% Total"])
            w.writerow(["Surface", f"{r.surface_loss_psi:.1f}", f"{r.surface_loss_psi/t*100:.1f}%"])
            for n, segment_loss in r.pipe_losses:
                w.writerow([f"Pipe: {n}", f"{segment_loss:.1f}", f"{segment_loss/t*100:.1f}%"])
            for n, segment_loss in r.annulus_losses:
                w.writerow([f"Ann: {n}", f"{segment_loss:.1f}", f"{segment_loss/t*100:.1f}%"])
            w.writerow(["Bit", f"{r.bit_loss_psi:.1f}", f"{r.bit_loss_psi/t*100:.1f}%"])
            w.writerow(["TOTAL", f"{r.total_loss_psi:.1f}", "100%"])
            w.writerow([])
            w.writerow(["Depth(m)", "ECD(ppg)"])
            for d, e in r.ecd_profile:
                w.writerow([f"{d:.1f}", f"{e:.3f}"])
        self.show_success(f"Exported: {fn}")

    def _hy_print(self):
        """Print assessed hydraulics results."""
        if not self.hy_result:
            QMessageBox.warning(self, "No Data", "Run calculation first.")
            return
        if self.hy_result.errors:
            QMessageBox.warning(self, "Not assessed", "\n".join(self.hy_result.errors))
            return
        from PySide6.QtPrintSupport import QPrinter, QPrintDialog
        from PySide6.QtGui import QTextDocument
        r = self.hy_result
        html = f"""
        <h2>Hydraulics Report</h2>
        <p><b>Scope: {r.scope}</b> | Model: {self.hy_model.currentText()} | Flow: {self.adv_engine.flow_rate_gpm:.1f} gpm | MW: {self.hy_mw.value():.1f} pcf</p>
        <p>Bit MD: {self.adv_engine.bit_depth_m:.1f} m. Pressure loss totals include only the explicit geometry listed in this report.</p>
        <p><b>Total SPP: {r.total_loss_psi:.0f} psi</b> | ECD: {r.ecd_at_bit_ppg:.3f} ppg | HSI: {f'{r.hsi:.2f}' if self.adv_engine.bit_diameter_in else 'not assessed'}</p>
        <p>Assumptions and limitations: {'; '.join(r.assumptions + r.warnings) or 'None recorded'}</p>
        <h3>Pressure Breakdown</h3>
        <table border="1" cellpadding="4"><tr><th>Component</th><th>ΔP (psi)</th></tr>
        <tr><td>Surface</td><td>{r.surface_loss_psi:.1f}</td></tr>
        """
        for n, segment_loss in r.pipe_losses:
            html += f"<tr><td>Pipe: {n}</td><td>{segment_loss:.1f}</td></tr>"
        for n, segment_loss in r.annulus_losses:
            html += f"<tr><td>Ann: {n}</td><td>{segment_loss:.1f}</td></tr>"
        html += f"""
        <tr><td>Bit</td><td>{r.bit_loss_psi:.1f}</td></tr>
        <tr><td><b>TOTAL</b></td><td><b>{r.total_loss_psi:.1f}</b></td></tr>
        </table>
        """
        printer = QPrinter(QPrinter.HighResolution)
        dlg = QPrintDialog(printer, self)
        if dlg.exec() == QPrintDialog.Accepted:
            doc = QTextDocument()
            doc.setHtml(html)
            doc.print_(printer)
 
    def _make_card(self, title, value, unit, color):
        """ساخت KPI Card"""
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background: {color}15; border-left: 4px solid {color}; "
            f"border-radius: 4px; padding: 5px; margin: 2px; }}"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(5, 3, 5, 3)
        layout.setSpacing(2)

        t = QLabel(title)
        t.setStyleSheet("font-size: 10px; color: #7f8c8d; font-weight: bold;")
        layout.addWidget(t)

        v = QLabel(f"<b>{value}</b> {unit}")
        v.setStyleSheet(f"font-size: 16px; color: {color};")
        layout.addWidget(v)

        card.value_label = v
        return card

    def _update_card(self, card, value, unit=""):
        """آپدیت مقدار KPI Card"""
        if hasattr(card, 'value_label'):
            card.value_label.setText(f"<b>{value}</b> {unit}")
            

    def _create_bit_tab(self) -> QWidget:
        """تب Bit Hydraulics - حرفه‌ای با دیالوگ نازل"""
        self.bit_nozzles = []  # لیست نازل‌ها

        tab, container, layout = self._make_scroll_tab()

        inner_tabs = QTabWidget()
        layout.addWidget(inner_tabs)

        # ===== Sub-tab 1: Bit Hydraulics =====
        bh_tab = QWidget()
        bh_layout = QVBoxLayout(bh_tab)

        # Nozzle Management
        g_nzl = QGroupBox("🔵 Bit Nozzle Configuration")
        nzl_lay = QVBoxLayout(g_nzl)
        nzl_btns = QHBoxLayout()

        add_nzl = QPushButton("➕ Add Nozzle")
        add_nzl.setStyleSheet("background: #27ae60; color: white; padding: 4px 10px; border-radius: 3px; border: none;")
        add_nzl.clicked.connect(self._bit_add_nozzle)
        rem_nzl = QPushButton("🗑️ Remove")
        rem_nzl.clicked.connect(self._bit_rem_nozzle)
        clear_nzl = QPushButton("🧹 Clear All")
        clear_nzl.clicked.connect(self._bit_clear_nozzles)
        nzl_btns.addWidget(add_nzl)
        nzl_btns.addWidget(rem_nzl)
        nzl_btns.addWidget(clear_nzl)
        nzl_btns.addStretch()
        nzl_lay.addLayout(nzl_btns)

        self.bit_nzl_table = QTableWidget(0, 4)
        self.bit_nzl_table.setHorizontalHeaderLabels(["#", "Size (1/32\")", "Qty", "Area (in²)"])
        self.bit_nzl_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.bit_nzl_table.setMaximumHeight(120)
        self.bit_nzl_table.setEditTriggers(QTableWidget.NoEditTriggers)
        nzl_lay.addWidget(self.bit_nzl_table)

        # TFA Summary
        tfa_layout = QHBoxLayout()
        self.bit_tfa_label = QLabel("TFA: 0.0000 in²")
        self.bit_tfa_label.setStyleSheet("font-weight: bold; color: #e67e22; font-size: 13px; padding: 3px;")
        self.bit_nzl_summary = QLabel("")
        self.bit_nzl_summary.setStyleSheet("color: #7f8c8d; font-size: 11px;")
        tfa_layout.addWidget(self.bit_tfa_label)
        tfa_layout.addWidget(self.bit_nzl_summary)
        tfa_layout.addStretch()
        nzl_lay.addLayout(tfa_layout)
        bh_layout.addWidget(g_nzl)

        # Input Parameters
        g_input = QGroupBox("📊 Input Parameters")
        input_form = QFormLayout(g_input)

        # No example operating values are treated as selected calculation inputs.
        self.bit_gpm = self._make_dspin(0, 0, 5000, 0, " gpm")
        self.bit_mw = self._make_dspin(0, 0, 200, 1, " pcf")
        self.bit_od = self._make_dspin(0, 0, 50, 3, " in")
        self.bit_wob = self._make_dspin(0, 0, 200, 1, " klbf")
        self.bit_rpm = self._make_dspin(0, 0, 400, 0, " rpm")
        self.bit_tq = self._make_dspin(0, 0, 80000, 0, " ft-lbf")
        self.bit_rop = self._make_dspin(0, 0, 500, 1, " ft/hr")

        input_form.addRow("Flow Rate:", self.bit_gpm)
        input_form.addRow("Mud Weight:", self.bit_mw)
        input_form.addRow("Bit Size:", self.bit_od)
        input_form.addRow("WOB:", self.bit_wob)
        input_form.addRow("RPM:", self.bit_rpm)
        input_form.addRow("Torque:", self.bit_tq)
        input_form.addRow("ROP:", self.bit_rop)
        for widget in (self.bit_gpm, self.bit_mw, self.bit_od):
            widget.valueChanged.connect(self._bit_input_changed)
        for widget in (self.bit_od, self.bit_wob, self.bit_rpm, self.bit_tq, self.bit_rop):
            widget.valueChanged.connect(self._mse_input_changed)

        calc_btn = QPushButton("🔄 Calculate Bit Hydraulics")
        calc_btn.setStyleSheet("background: #e74c3c; color: white; font-weight: bold; padding: 8px; border-radius: 4px; border: none;")
        calc_btn.clicked.connect(self._bit_calculate)
        input_form.addRow(calc_btn)

        bh_layout.addWidget(g_input)

        # Results
        g_results = QGroupBox("📊 Results")
        res_layout = QGridLayout(g_results)

        self.bit_res_dp = self._result_label("#e74c3c")
        self.bit_res_hhp = self._result_label("#27ae60")
        self.bit_res_hsi = self._result_label("#3498db")
        self.bit_res_jv = self._result_label("#9b59b6")
        self.bit_res_if = self._result_label("#e67e22")
        self.bit_res_pct = self._result_label("#1abc9c")
        self.bit_res_mse = self._result_label("#8e44ad")

        res_layout.addWidget(QLabel("Bit ΔP:"), 0, 0)
        res_layout.addWidget(self.bit_res_dp, 0, 1)
        res_layout.addWidget(QLabel("Bit HHP:"), 0, 2)
        res_layout.addWidget(self.bit_res_hhp, 0, 3)
        res_layout.addWidget(QLabel("HSI:"), 1, 0)
        res_layout.addWidget(self.bit_res_hsi, 1, 1)
        res_layout.addWidget(QLabel("Jet Velocity:"), 1, 2)
        res_layout.addWidget(self.bit_res_jv, 1, 3)
        res_layout.addWidget(QLabel("Impact Force:"), 2, 0)
        res_layout.addWidget(self.bit_res_if, 2, 1)
        res_layout.addWidget(QLabel("Nozzle Vel:"), 2, 2)
        res_layout.addWidget(self.bit_res_pct, 2, 3)
        res_layout.addWidget(QLabel("MSE (Teale):"), 3, 0)
        res_layout.addWidget(self.bit_res_mse, 3, 1)

        mse_calc = QPushButton("🔄 Calculate MSE")
        mse_calc.setToolTip(
            "Compute MSE (Teale) from WOB/RPM/torque/ROP/bit-size only. "
            "Independent of nozzles and bit hydraulics.")
        mse_calc.clicked.connect(self._mse_calculate)
        res_layout.addWidget(mse_calc, 4, 0)

        mse_save = QPushButton("💾 Save MSE")
        mse_save.setToolTip(
            "Persist this MSE (Teale) run as a reproducible historical record "
            "(inputs snapshot + full result).")
        mse_save.clicked.connect(self._mse_save_calculation)
        res_layout.addWidget(mse_save, 4, 1)

        mse_history = QPushButton("📜 MSE History")
        mse_history.setToolTip(
            "Browse, inspect and verify previously saved MSE (Teale) runs.")
        mse_history.clicked.connect(self._mse_open_history)
        res_layout.addWidget(mse_history, 4, 2)
        self.mse_drilloff_btn = QPushButton("📈 Drill-off test (founder)…")
        self.mse_drilloff_btn.setObjectName("mse_drilloff_btn")
        self.mse_drilloff_btn.setToolTip("M372: WOB step test at constant RPM - founder point, per-step MSE and "
                                         "drilling efficiency (CCS / MSE when CCS is declared). SCREENING.")
        self.mse_drilloff_btn.clicked.connect(self._mse_drilloff_dialog)
        res_layout.addWidget(self.mse_drilloff_btn, 4, 3)
        self.drilloff_fitted_btn = QPushButton("📐 Drill-off fitted line…")
        self.drilloff_fitted_btn.setObjectName("drilloff_fitted_btn")
        self.drilloff_fitted_btn.setToolTip("M423: continuous two-segment least-squares fit of ROP on WOB (separate "
                                            "method version; the M372 founder test is unchanged). SCREENING.")
        self.drilloff_fitted_btn.clicked.connect(self._drilloff_fitted_dialog)
        res_layout.addWidget(self.drilloff_fitted_btn, 6, 0, 1, 2)
        self.drilloff_robust_btn = QPushButton("🛡 Drill-off robust (L1) line…")
        self.drilloff_robust_btn.setObjectName("drilloff_robust_btn")
        self.drilloff_robust_btn.setToolTip("M475: least-absolute-deviations two-segment fit of ROP on WOB with a "
                                            "declared WOB basis (surface or downhole, never converted). M372 and M423 "
                                            "are unchanged. SCREENING.")
        self.drilloff_robust_btn.clicked.connect(self._drilloff_robust_dialog)
        res_layout.addWidget(self.drilloff_robust_btn, 7, 0, 1, 2)
        self.dull_grade_btn = QPushButton("🦷 Bit dull grade (IADC)…")
        self.dull_grade_btn.setObjectName("dull_grade_btn")
        self.dull_grade_btn.setToolTip("M427: record and validate an IADC dull grade for the selected well; trend "
                                       "of saved grades. No wear prediction.")
        self.dull_grade_btn.clicked.connect(self._dull_grade_dialog)
        res_layout.addWidget(self.dull_grade_btn, 6, 2, 1, 2)

        # M123 (D6): the measured depth of the run is recorded ONLY when the user enters it here (with the
        # wellbore it was measured in); nothing derives it from a report, a survey or the selection.
        self.mse_md_check = QCheckBox("Record the measured depth of this run")
        self.mse_md_check.setToolTip(
            "Optional. Enter the MD at which these parameters were measured. Without it the saved run has no "
            "depth (shown as 'MD not recorded') and is not depth-reproducible.")
        self.mse_md_value = QDoubleSpinBox()
        self.mse_md_value.setRange(0.0, 20000.0)
        self.mse_md_value.setDecimals(2)
        self.mse_md_value.setEnabled(False)
        self.mse_md_unit = QComboBox()
        self.mse_md_unit.addItems(["m", "ft"])
        self.mse_md_unit.setEnabled(False)
        self.mse_md_check.toggled.connect(self.mse_md_value.setEnabled)
        self.mse_md_check.toggled.connect(self.mse_md_unit.setEnabled)
        res_layout.addWidget(self.mse_md_check, 5, 0, 1, 2)
        res_layout.addWidget(self.mse_md_value, 5, 2)
        res_layout.addWidget(self.mse_md_unit, 5, 3)

        bh_layout.addWidget(g_results)

        self.bit_reco = QLabel("")
        self.bit_reco.setWordWrap(True)
        self.bit_reco.setStyleSheet(
            "font-size: 12px; padding: 8px; background: #fef9e7; "
            "border: 1px solid #f1c40f; border-radius: 4px;")
        bh_layout.addWidget(self.bit_reco)

        # Bit Economics — Cost per Foot (Bourgoyne)
        g_econ = QGroupBox("💰 Bit Economics — Cost per Foot")
        econ_form = QFormLayout(g_econ)
        self.bit_rig_day = self._make_dspin(40000, 0, 1000000, 0, " $/day")
        self.bit_trip_h = self._make_dspin(6, 0, 100, 1, " hr")
        self.bit_rot_h = self._make_dspin(20, 0, 500, 1, " hr")
        self.bit_cost = self._make_dspin(2000, 0, 100000, 0, " $")
        self.bit_footage = self._make_dspin(500, 1, 100000, 0, " ft")
        econ_form.addRow("Rig cost:", self.bit_rig_day)
        econ_form.addRow("Trip time:", self.bit_trip_h)
        econ_form.addRow("Rotating time:", self.bit_rot_h)
        econ_form.addRow("Bit cost:", self.bit_cost)
        econ_form.addRow("Footage:", self.bit_footage)
        econ_btn = QPushButton("🔄 C/ft = (C_rig×T_trip + C_bit) / footage")
        econ_btn.setStyleSheet("background: #1abc9c; color: white; font-weight: bold; padding: 6px; border-radius: 4px; border: none;")
        econ_btn.clicked.connect(self._bit_cost_per_foot)
        econ_form.addRow(econ_btn)
        self.bit_econ_res = self._result_label("#1abc9c")
        econ_form.addRow("Cost per foot:", self.bit_econ_res)
        bh_layout.addWidget(g_econ)

        bh_layout.addStretch()
        inner_tabs.addTab(bh_tab, "🔵 Bit Hydraulics")

        # ===== Sub-tab 2: Nozzle Optimization =====
        opt_tab = QWidget()
        opt_layout = QVBoxLayout(opt_tab)

        g_opt = QGroupBox("🌀 Nozzle Optimization")
        opt_form = QFormLayout(g_opt)

        self.opt_hhp = self._make_dspin(1000, 0, 50000, 0, " HP")
        self.opt_max_press = self._make_dspin(3500, 0, 15000, 0, " psi")
        self.opt_fr1 = self._make_dspin(250, 0, 5000, 0, " gpm")
        self.opt_spp1 = self._make_dspin(3000, 0, 15000, 0, " psi")
        self.opt_fr2 = self._make_dspin(200, 0, 5000, 0, " gpm")
        self.opt_spp2 = self._make_dspin(2500, 0, 15000, 0, " psi")
        self.opt_tfa = self._make_dspin(0.5, 0, 10, 4, " in²")
        self.opt_mw = self._make_dspin(12, 0, 25, 2, " ppg")
        self.opt_n_nzl = QSpinBox()
        self.opt_n_nzl.setRange(1, 8)
        self.opt_n_nzl.setValue(3)

        model_layout = QHBoxLayout()
        self.opt_hp_model = QRadioButton("Max Bit HP")
        self.opt_if_model = QRadioButton("Max Impact Force")
        self.opt_hp_model.setChecked(True)
        model_layout.addWidget(self.opt_hp_model)
        model_layout.addWidget(self.opt_if_model)

        opt_form.addRow("Available HHP:", self.opt_hhp)
        opt_form.addRow("Max Pump Press:", self.opt_max_press)
        opt_form.addRow("Flow Rate #1:", self.opt_fr1)
        opt_form.addRow("SPP #1:", self.opt_spp1)
        opt_form.addRow("Flow Rate #2:", self.opt_fr2)
        opt_form.addRow("SPP #2:", self.opt_spp2)
        opt_form.addRow("Current TFA:", self.opt_tfa)
        opt_form.addRow("Mud Weight:", self.opt_mw)
        opt_form.addRow("No. of Nozzles:", self.opt_n_nzl)
        opt_form.addRow("Model:", model_layout)

        opt_calc = QPushButton("🌀 Optimize Nozzles")
        opt_calc.setStyleSheet("background: #9b59b6; color: white; font-weight: bold; padding: 10px; border-radius: 5px; border: none;")
        opt_calc.clicked.connect(self._bit_optimize)
        opt_form.addRow(opt_calc)

        self.opt_results = QTextEdit()
        self.opt_results.setReadOnly(True)
        self.opt_results.setMinimumHeight(180)
        self.opt_results.setStyleSheet("background: #1e1e2e; color: #ecf0f1; font-family: Consolas; font-size: 12px;")
        opt_form.addRow("Results:", self.opt_results)

        opt_layout.addWidget(g_opt)
        opt_layout.addStretch()
        inner_tabs.addTab(opt_tab, "🌀 Nozzle Optimization")

        # ===== Sub-tab 3: TFA Calculator =====
        tfa_tab = QWidget()
        tfa_layout = QVBoxLayout(tfa_tab)

        g_tfa = QGroupBox("🔵 TFA from Pressure Drop")
        tfa_form = QFormLayout(g_tfa)
        self.tfa_gpm = self._make_dspin(250, 0, 5000, 0, " gpm")
        self.tfa_mw = self._make_dspin(12, 0, 25, 2, " ppg")
        self.tfa_dp = self._make_dspin(1000, 0, 10000, 0, " psi")
        tfa_form.addRow("Flow Rate:", self.tfa_gpm)
        tfa_form.addRow("Mud Weight:", self.tfa_mw)
        tfa_form.addRow("Bit ΔP:", self.tfa_dp)

        tfa_calc = QPushButton("🔄 Calculate TFA")
        tfa_calc.clicked.connect(self._bit_calc_tfa)
        tfa_form.addRow(tfa_calc)

        self.tfa_result = self._result_label("#e67e22")
        tfa_form.addRow("Required TFA:", self.tfa_result)

        tfa_layout.addWidget(g_tfa)
        tfa_layout.addStretch()
        inner_tabs.addTab(tfa_tab, "📐 TFA Calculator")

        return tab
  
    # ========== Bit - Nozzle Management ==========

    def _bit_cost_per_foot(self):
        from core.engineering.engines.bit_performance import BitPerformanceEngine
        r = BitPerformanceEngine.cost_per_foot(
            rig_cost_per_day=self.bit_rig_day.value(),
            trip_hours=self.bit_trip_h.value(),
            bit_cost=self.bit_cost.value(),
            footage=self.bit_footage.value(),
            rotating_hours=self.bit_rot_h.value(),
        )
        if r.success:
            v = r.values
            self.bit_econ_res.setText(
                f"${v['cost_per_ft']:.2f}/ft  (total ${v['total_cost']:,.0f}, "
                f"rig ${v['rig_cost_per_hr']:.0f}/hr)")
        else:
            self.bit_econ_res.setText(f"⚠️ {r.error}")

    def _mse_repo(self):
        """Lazily build the MSE calculation-history repository (or None)."""
        if getattr(self, "db", None) is None:
            return None
        repo = getattr(self, "_mse_calc_repo", None)
        if repo is None:
            try:
                from core.repositories.mse_repository import (
                    MSECalculationRepository,
                )
                repo = MSECalculationRepository(self.db)
            except Exception:
                logger.exception("Could not build MSE calculation repository")
                repo = None
            self._mse_calc_repo = repo
        return repo

    def _mse_calculate(self):
        """Compute MSE (Teale) from its OWN inputs and cache the run.

        MSE depends only on WOB/RPM/torque/ROP/bit-diameter — none of the bit
        hydraulics or nozzle state. It is therefore computed independently of
        ``_bit_calculate``'s nozzle gate so it (and Save) work with or without a
        nozzle program. The single WOB klbf→lbf conversion is owned here and
        applied once, before the engine call and before the snapshot.
        """
        from core.engineering.engines.mse import MSEEngine
        mse_inputs = dict(
            wob_lbf=self.bit_wob.value() * 1000.0,
            rpm=self.bit_rpm.value(),
            torque_ft_lbf=self.bit_tq.value(),
            rop_ft_hr=self.bit_rop.value(),
            bit_diameter_in=self.bit_od.value(),
        )
        mse = MSEEngine.calculate(**mse_inputs)
        if mse.success:
            self.bit_res_mse.setText(f"{mse.value:,.0f} psi")
            # Cache the exact canonical inputs + full result of this successful
            # run so it can be persisted verbatim (the snapshot is built from
            # these, not re-read from widgets, so a later widget edit cannot
            # alter a saved run).
            self._mse_last_run = {
                "inputs": mse_inputs,
                "result_values": mse.values,
                "method": MSEEngine.METHOD,
            }
        else:
            self.bit_res_mse.setText(f"❌ {mse.error}")
            self._mse_last_run = None

    def _mse_save_calculation(self):
        """Persist the last successful MSE run as a reproducible record."""
        run = getattr(self, "_mse_last_run", None)
        if not run:
            QMessageBox.information(
                self, "Save Calculation",
                "Run the independent MSE calculation first so a current value is available to save.")
            return
        repo = self._mse_repo()
        if repo is None:
            QMessageBox.warning(
                self, "Save Calculation",
                "No database is available, so calculations cannot be saved.")
            return
        lineage = self._mse_lineage()
        md = self._mse_entered_md()
        if md and lineage.get("wellbore_id") is None:
            QMessageBox.information(
                self, "Save Calculation",
                "A measured depth can only be recorded with the wellbore it was measured in. Select the "
                "wellbore, or clear 'Record the measured depth of this run'.")
            return
        try:
            calc_id = repo.save_run(
                inputs=run["inputs"],
                result_values=run["result_values"],
                method=run["method"],
                label="MSE (Teale)",
                well_id=getattr(self, "current_well_id", None),
                **lineage,
                **md,
            )
        except Exception as exc:
            logger.exception("Failed to save MSE calculation")
            QMessageBox.critical(self, "Save Calculation",
                                 f"Could not save calculation:\n{exc}")
            return
        v = run["result_values"]
        QMessageBox.information(
            self, "Calculation saved",
            f"Saved MSE (Teale) run #{calc_id}.\n"
            f"MSE {v.get('mse_psi')} psi "
            f"(axial {v.get('axial_term_psi')} + rotary {v.get('rotary_term_psi')}).\n"
            f"{self._save_attribution_line()}"
            "Inputs and full result were stored for reproducibility.")

    def _mse_entered_md(self) -> dict:
        """M123: the MD the user entered for this run ({} when not entered); never derived."""
        check = getattr(self, "mse_md_check", None)
        if check is None or not check.isChecked():
            return {}
        return {"md_value": self.mse_md_value.value(), "md_unit": self.mse_md_unit.currentText()}

    def _mse_lineage(self) -> dict:
        """M104: the wellbore and report selected now (the selection already withholds foreign ones)."""
        if getattr(self, "current_well_id", None) is None:
            return {}
        context = getattr(self, "current_context", None)
        same_well = context is not None and getattr(context, "well_id", None) == self.current_well_id
        return {"wellbore_id": getattr(self, "current_wellbore_id", None),
                "report_id": getattr(context, "report_id", None) if same_well else None}

    def _mse_open_history(self):
        """Open the read-only MSE calculation-history browser."""
        repo = self._mse_repo()
        if repo is None:
            QMessageBox.warning(
                self, "Calculation History",
                "No database is available, so calculation history cannot be "
                "opened.")
            return
        try:
            from dialogs.mse_history_dialog import MSEHistoryDialog
            from core.engineering.engines.mse import MSEEngine
            dlg = MSEHistoryDialog(
                repo, current_method=MSEEngine.METHOD, parent=self,
                well_id=self.current_well_id,
                well_label=self._current_well_label_text() or None)
            dlg.exec()
        except Exception as exc:
            logger.exception("Failed to open MSE calculation history")
            QMessageBox.critical(self, "Calculation History",
                                 f"Could not open history:\n{exc}")

    def _bit_add_nozzle(self):
        from dialogs.engineering_dialogs import AddNozzleDialog
        dlg = AddNozzleDialog(self)
        if dlg.exec():
            data = dlg.get_result()
            if data:
                self.bit_nozzles.append(data)
                self._bit_refresh_nozzles()

    def _bit_rem_nozzle(self):
        row = self.bit_nzl_table.currentRow()
        if 0 <= row < len(self.bit_nozzles):
            self.bit_nozzles.pop(row)
            self._bit_refresh_nozzles()

    def _bit_clear_nozzles(self):
        self.bit_nozzles.clear()
        self._bit_refresh_nozzles()

    def _bit_clear_hydraulic_outputs(self, message="Not assessed: nozzle inputs changed; recalculate."):
        for label in (
            self.bit_res_dp, self.bit_res_hhp, self.bit_res_hsi,
            self.bit_res_jv, self.bit_res_if, self.bit_res_pct,
        ):
            if hasattr(label, "setText"):
                label.setText(message)

    def _bit_refresh_nozzles(self):
        from core.engineering.core import BitEngine

        self._bit_clear_hydraulic_outputs()
        self.bit_nzl_table.setRowCount(0)
        all_sizes = []
        nzl_summary_parts = []
        try:
            normalized = []
            for nozzle in self.bit_nozzles:
                size = nozzle.get("size")
                qty = nozzle.get("qty")
                if (
                    not isinstance(size, (int, float)) or isinstance(size, bool)
                    or not math.isfinite(size) or size <= 0
                    or not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0
                ):
                    raise ValueError("each nozzle needs an explicit positive size and integer quantity")
                sizes = [size] * qty
                area = BitEngine.calculate_tfa(sizes)
                normalized.append((size, qty, area))
                all_sizes.extend(sizes)
            total_tfa = BitEngine.calculate_tfa(all_sizes) if all_sizes else None
        except (TypeError, ValueError) as exc:
            self.bit_tfa_label.setText(f"TFA not assessed: {exc}")
            self.bit_nzl_summary.setText("")
            return

        for i, (size, qty, area) in enumerate(normalized):
            row = self.bit_nzl_table.rowCount()
            self.bit_nzl_table.insertRow(row)
            self.bit_nzl_table.setItem(row, 0, QTableWidgetItem(str(i + 1)))
            self.bit_nzl_table.setItem(row, 1, QTableWidgetItem(f"{size}/32\""))
            self.bit_nzl_table.setItem(row, 2, QTableWidgetItem(str(qty)))
            ai = QTableWidgetItem(f"{area:.4f}")
            ai.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.bit_nzl_table.setItem(row, 3, ai)
            nzl_summary_parts.append(f"{qty}×{size}")

        self.bit_tfa_label.setText(
            f"TFA: {total_tfa:.4f} in²" if total_tfa is not None else "TFA: not supplied"
        )
        self.bit_nzl_summary.setText(
            f"({' + '.join(nzl_summary_parts)}) /32\"" if nzl_summary_parts else ""
        )

    # ========== Bit - Calculate ==========

    def _bit_input_changed(self, *_args):
        """Invalidate hydraulics output when a consumed input changes."""
        self._bit_clear_hydraulic_outputs("Not assessed: inputs changed; recalculate.")

    def _mse_input_changed(self, *_args):
        """Invalidate MSE independently when one of its own inputs changes."""
        self.bit_res_mse.setText("Not assessed: MSE inputs changed; recalculate.")
        self._mse_last_run = None

    def _bit_calculate(self):
        from core.hydraulics_engine import AdvancedHydraulicsEngine
        from core.engineering.core import BitEngine

        # Clear every prior value before a calculation that can fail.
        for label in (
            self.bit_res_dp, self.bit_res_hhp, self.bit_res_hsi,
            self.bit_res_jv, self.bit_res_if, self.bit_res_pct,
        ):
            label.setText("—")
        self._mse_calculate()  # MSE remains an independent calculation.

        gpm = self.bit_gpm.value()
        mw_pcf = self.bit_mw.value()
        mw_ppg = mw_pcf / 7.48052 if mw_pcf > 0 else 0.0
        bit_od = self.bit_od.value()
        try:
            if gpm <= 0 or mw_ppg <= 0 or bit_od <= 0:
                raise ValueError("positive flow rate, mud weight and bit diameter are required")
            if not self.bit_nozzles:
                raise ValueError("explicit nozzle sizes and quantities are required")
            sizes = []
            for nozzle in self.bit_nozzles:
                size = nozzle.get("size")
                qty = nozzle.get("qty")
                if (
                    not isinstance(size, (int, float)) or isinstance(size, bool)
                    or not math.isfinite(size) or size <= 0
                    or not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0
                ):
                    raise ValueError("each nozzle needs an explicit positive size and integer quantity")
                sizes.extend([size] * qty)
            tfa = BitEngine.calculate_tfa(sizes)
            bh = AdvancedHydraulicsEngine.calc_bit_hydraulics(gpm, mw_ppg, tfa, bit_od)
        except (TypeError, ValueError) as exc:
            message = f"Not assessed: {exc}"
            for label in (
                self.bit_res_dp, self.bit_res_hhp, self.bit_res_hsi,
                self.bit_res_jv, self.bit_res_if, self.bit_res_pct,
            ):
                label.setText(message)
            return

        self.bit_res_dp.setText(f"{bh['bit_pressure_drop_psi']:.0f} psi")
        self.bit_res_hhp.setText(f"{bh['bit_hhp']:.1f} HP")
        self.bit_res_hsi.setText(f"{bh['hsi']:.2f} hp/in²")
        self.bit_res_jv.setText(f"{bh['jet_velocity_fps']:.0f} ft/s")
        self.bit_res_if.setText(f"{bh['impact_force_lbs']:.0f} lbs")
        total_nzl_count = sum(nozzle["qty"] for nozzle in self.bit_nozzles)
        self.bit_res_pct.setText(
            f"{bh['jet_velocity_fps']:.0f} ft/s ({total_nzl_count} nozzles)")


        # Engineering recommendation (grounded field ranges; no invented inputs)
        reco = []
        hsi = bh['hsi']
        jv = bh['jet_velocity_fps']
        if hsi < 2.0:
            reco.append(f"HSI {hsi:.2f} hp/in² is low (< 2.0) — weak bottom-hole "
                        "cleaning; reduce TFA (smaller nozzles) or increase flow.")
        elif hsi <= 7.0:
            reco.append(f"HSI {hsi:.2f} hp/in² is in the typical 2–7 hp/in² range.")
        else:
            reco.append(f"HSI {hsi:.2f} hp/in² is high (> 7.0) — possible "
                        "bit/formation erosion; increase TFA.")
        if jv < 300:
            reco.append(f"Jet velocity {jv:.0f} ft/s is below 300 ft/s — "
                        "marginal bit cleaning; reduce TFA.")
        elif jv > 450:
            reco.append(f"Jet velocity {jv:.0f} ft/s exceeds 450 ft/s — "
                        "erosion risk; increase TFA.")
        else:
            reco.append(f"Jet velocity {jv:.0f} ft/s is in the 300–450 ft/s target band.")
        reco.append("Use the 🌀 Nozzle Optimization sub-tab to pick the optimum "
                    "TFA (Max Bit HP vs Max Impact Force) for the available HHP.")
        self.bit_reco.setText("💡 " + " ".join(reco))

    # ========== Bit - Nozzle Optimization ==========

    def _bit_optimize(self):
        model = "HP" if self.opt_hp_model.isChecked() else "IF"
        result = self.engine.optimize_nozzles(
            hhp=self.opt_hhp.value(),
            max_press=self.opt_max_press.value(),
            fr1=self.opt_fr1.value(),
            spp1=self.opt_spp1.value(),
            fr2=self.opt_fr2.value(),
            spp2=self.opt_spp2.value(),
            prev_tfa=self.opt_tfa.value(),
            mw=self.opt_mw.value(),
            n_nozzles=self.opt_n_nzl.value(),
            model=model,
        )

        nozzles = result.get("selected_nozzles", [])
        combo_str = " + ".join(f"{s}/32\"" for s in nozzles)

        text = "╔═══════════════════════════════════════════╗\n"
        text += "║       NOZZLE OPTIMIZATION RESULTS         ║\n"
        text += "╠═══════════════════════════════════════════╣\n"
        text += f"║ Model:              {model} Model\n"
        text += f"║ Max Flow Rate:      {result['max_flow_rate_gpm']:.1f} gpm\n"
        text += f"║ Optimal Flow Rate:  {result['optimal_flow_rate_gpm']:.1f} gpm\n"
        n_source = result.get("friction_exponent_source", "unknown")
        n_label = ("ASSUMED fallback" if n_source == "assumed_fallback"
                   else "two-point pump test" if n_source == "two_point_pump_test"
                   else "source unavailable")
        text += f"║ Friction exponent:  n={result.get('friction_exponent', 1.0):.3f} — {n_label}\n"
        text += f"║ Target TFA:         {result['optimal_tfa_in2']:.4f} in²\n"
        text += "╠═══════════════════════════════════════════╣\n"
        text += "║ SELECTED NOZZLES:\n"
        text += f"║   {combo_str}\n"
        text += f"║ Actual TFA:         {result['actual_tfa_in2']:.4f} in²\n"
        text += f"║ TFA Error:          {result['tfa_error']:.4f} in²\n"
        text += "╚═══════════════════════════════════════════╝"

        self.opt_results.setText(text)

    # ========== Bit - TFA from ΔP ==========

    def _bit_calc_tfa(self):
        tfa = self.engine.calc_tfa_from_pressure(
            gpm=self.tfa_gpm.value(),
            mw=self.tfa_mw.value(),
            delta_p=self.tfa_dp.value(),
        )
        self.tfa_result.setText(f"{tfa:.4f} in²")
        
    def _create_weight_tab(self) -> QWidget:
        """تب وزن - حرفه‌ای با دیالوگ"""
        self.wt_pipes = []

        tab, container, layout = self._make_scroll_tab()

        # Drill String
        g_ds = QGroupBox("🔩 Drill String Components")
        ds_lay = QVBoxLayout(g_ds)
        ds_btns = QHBoxLayout()
        add_btn = QPushButton("➕ Add Component")
        add_btn.setStyleSheet("background: #27ae60; color: white; padding: 4px 10px; border-radius: 3px; border: none;")
        add_btn.clicked.connect(self._wt_add_pipe)
        edit_btn = QPushButton("✏️ Edit")
        edit_btn.clicked.connect(self._wt_edit_pipe)
        rem_btn = QPushButton("🗑️")
        rem_btn.setFixedWidth(30)
        rem_btn.clicked.connect(self._wt_rem_pipe)
        import_btn = QPushButton("📥 Import Reference Catalog…")
        import_btn.setToolTip(
            "Import a vendor drill-pipe workbook (.xlsx) into the persisted "
            "reference catalog. Imported specs then appear (marked ◆) in Quick "
            "Select when adding a component."
        )
        import_btn.clicked.connect(self._wt_import_reference_catalog)
        ds_btns.addWidget(add_btn)
        ds_btns.addWidget(edit_btn)
        ds_btns.addWidget(rem_btn)
        ds_btns.addWidget(import_btn)
        ds_btns.addStretch()
        ds_lay.addLayout(ds_btns)

        self.wt_pipe_table = QTableWidget(0, 6)
        self.wt_pipe_table.setHorizontalHeaderLabels(["Type", "OD", "ID", "Length(m)", "Wt(ppf)", "Total(lbs)"])
        self.wt_pipe_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.wt_pipe_table.setMaximumHeight(180)
        self.wt_pipe_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.wt_pipe_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.wt_pipe_table.doubleClicked.connect(self._wt_edit_pipe)
        ds_lay.addWidget(self.wt_pipe_table)
        layout.addWidget(g_ds)

        # Parameters
        g_params = QGroupBox("⚙️ Parameters")
        pf = QFormLayout(g_params)
        self.wt_tds = self._make_dspin(58, 0, 500, 1, " klbs")
        self.wt_mw = self._make_dspin(90, 0, 200, 1, " pcf")
        self.wt_inc = self._make_dspin(0, 0, 90, 1, " °")
        self.wt_friction = self._make_dspin(0, 0, 1, 3)
        pf.addRow("TDS/Block Wt:", self.wt_tds)
        pf.addRow("Mud Weight:", self.wt_mw)
        pf.addRow("Inclination:", self.wt_inc)
        pf.addRow("Friction Factor:", self.wt_friction)
        self.wt_hole = self._make_dspin(8.5, 0, 30, 3, " in")
        self.wt_hole.setSpecialValueText("Not recorded")     # M127: 0 = hole ID not recorded (no buckling)
        self.wt_wob = self._make_dspin(0, 0, 200, 1, " klbf")
        pf.addRow("Hole ID (T&D buckling):", self.wt_hole)
        pf.addRow("WOB (T&D):", self.wt_wob)
        # M127: T&D runs on an explicitly pinned survey revision of the selected well
        survey_row = QHBoxLayout()
        self.wt_survey_combo = QComboBox()
        self.wt_survey_combo.setObjectName("wt_survey_combo")
        self.wt_survey_combo.setProperty("w13_selector", True)   # the pin (case extra) records the choice
        self.wt_survey_combo.setToolTip("Survey revision used for torque and drag; its stations are pinned "
                                        "with the revision identity and SHA-256.")
        self.wt_survey_combo.activated.connect(self._wt_select_survey)
        survey_reload = QPushButton("↻")
        survey_reload.setToolTip("Reload the survey revisions of the selected well")
        survey_reload.clicked.connect(self._wt_reload_survey_revisions)
        survey_row.addWidget(self.wt_survey_combo, 1)
        survey_row.addWidget(survey_reload)
        pf.addRow("Survey revision:", survey_row)
        self.wt_survey_label = QLabel()
        self.wt_survey_label.setWordWrap(True)
        pf.addRow(self.wt_survey_label)
        self.wt_survey_combo.addItem("— none: torque and drag NOT ASSESSED —", None)
        self._wt_show_survey_pin()

        calc_btn = QPushButton("🔄 Calculate Hook Load")
        calc_btn.setStyleSheet("background: #3498db; color: white; font-weight: bold; padding: 8px; border-radius: 4px; border: none;")
        calc_btn.clicked.connect(self._wt_calculate)
        pf.addRow(calc_btn)

        save_calc_btn = QPushButton("💾 Save Calculation")
        save_calc_btn.setToolTip(
            "Persist this Torque & Drag run as a reproducible historical record "
            "(inputs snapshot + result + reference traceability)."
        )
        save_calc_btn.clicked.connect(self._wt_save_calculation)
        pf.addRow(save_calc_btn)

        history_btn = QPushButton("📜 Calculation History")
        history_btn.setToolTip(
            "Browse, inspect and verify previously saved Torque & Drag runs."
        )
        history_btn.clicked.connect(self._wt_open_history)
        pf.addRow(history_btn)
        layout.addWidget(g_params)

        # Results
        g_res = QGroupBox("📊 Results")
        res_grid = QGridLayout(g_res)

        self.wt_air = self._result_label("#e74c3c")
        self.wt_mud = self._result_label("#3498db")
        self.wt_hl = self._result_label("#27ae60")
        self.wt_buoy = self._result_label("#9b59b6")
        self.wt_pickup = self._result_label("#e67e22")
        self.wt_slackoff = self._result_label("#1abc9c")

        res_grid.addWidget(QLabel("String Wt (Air):"), 0, 0)
        res_grid.addWidget(self.wt_air, 0, 1)
        res_grid.addWidget(QLabel("String Wt (Mud):"), 0, 2)
        res_grid.addWidget(self.wt_mud, 0, 3)
        res_grid.addWidget(QLabel("Hook Load:"), 1, 0)
        res_grid.addWidget(self.wt_hl, 1, 1)
        res_grid.addWidget(QLabel("Buoyancy Factor:"), 1, 2)
        res_grid.addWidget(self.wt_buoy, 1, 3)
        res_grid.addWidget(QLabel("Pick-Up Wt:"), 2, 0)
        res_grid.addWidget(self.wt_pickup, 2, 1)
        res_grid.addWidget(QLabel("Slack-Off Wt:"), 2, 2)
        res_grid.addWidget(self.wt_slackoff, 2, 3)
        self.wt_td = self._result_label("#8e44ad")
        res_grid.addWidget(QLabel("T&D screening:"), 3, 0)
        res_grid.addWidget(self.wt_td, 3, 1, 1, 3)

        layout.addWidget(g_res)
        layout.addWidget(self._wt_build_sensitivity_group())
        layout.addStretch()
        return tab

    def _wt_build_sensitivity_group(self):
        """M318: friction-factor sensitivity on the last successful T&D run (declared factors, observations)."""
        from core import torque_drag_sensitivity as tds

        group = QGroupBox("Friction-factor sensitivity (SCREENING)")
        grid = QGridLayout(group)
        self.wt_ff_list = QLineEdit()
        self.wt_ff_list.setObjectName("wt_ff_list")
        self.wt_ff_list.setPlaceholderText("declare factors, e.g. 0.15 0.25 0.35 (no default)")
        self.wt_ff_observed = {}
        grid.addWidget(QLabel("Friction factors:"), 0, 0)
        grid.addWidget(self.wt_ff_list, 0, 1, 1, 3)
        for col, (curve, (_key, unit)) in enumerate(tds.CURVES.items()):
            edit = QLineEdit()
            edit.setObjectName(f"wt_ff_observed_{curve}")
            edit.setPlaceholderText(f"observed {curve} ({unit}), optional")
            self.wt_ff_observed[curve] = edit
            grid.addWidget(edit, 1, col)
        self.wt_ff_run_btn = QPushButton("Run sensitivity")
        self.wt_ff_run_btn.setObjectName("wt_ff_run_btn")
        self.wt_ff_run_btn.clicked.connect(self._wt_ff_run_clicked)
        self.wt_ff_save_btn = QPushButton("Save sensitivity case")
        self.wt_ff_save_btn.setObjectName("wt_ff_save_btn")
        self.wt_ff_save_btn.setEnabled(False)
        self.wt_ff_save_btn.clicked.connect(self._wt_ff_save_clicked)
        grid.addWidget(self.wt_ff_run_btn, 2, 0)
        grid.addWidget(self.wt_ff_save_btn, 2, 1)
        self.wt_ff_result = QLabel("Run torque and drag on a pinned survey, declare friction factors, then run.")
        self.wt_ff_result.setObjectName("wt_ff_result")
        self.wt_ff_result.setWordWrap(True)
        self.wt_ff_result.setTextInteractionFlags(Qt.TextSelectableByMouse)
        grid.addWidget(self.wt_ff_result, 3, 0, 1, 4)
        self._wt_ff_last = None
        return group

    def _wt_ff_observations(self):
        from core import ddr_value_states as vs

        observed, problems = {}, []
        for curve, edit in self.wt_ff_observed.items():
            text = edit.text().strip()
            if not text:
                observed[curve] = None
                continue
            try:
                value, state = vs.parse_authored(text)       # D86 rules: commas refused, never another number
            except vs.ValueStateError as exc:
                problems.append(f"{curve}: {exc}")
                value, state = None, None
            if state is not None and value is None:
                problems.append(f"{curve}: {state} is not an observation")
            observed[curve] = value
        return observed, problems

    def run_ff_sensitivity(self):
        from core import torque_drag_sensitivity as tds

        self._wt_ff_last = None
        self.wt_ff_save_btn.setEnabled(False)
        try:
            result = tds.sweep(getattr(self, "_wt_last_td_run", None), tds.parse_factors(self.wt_ff_list.text()))
        except tds.SensitivityError as exc:
            self.wt_ff_result.setText(f"NOT RUN: {exc}")
            return None
        observed, problems = self._wt_ff_observations()
        lines = tds.table_lines(result)
        for curve, value in observed.items():
            if value is not None:
                where = tds.locate(result, curve, value)
                lines.append(f"Observed {curve}: {where['status']} – {where['reason']}")
        lines += [f"Observation refused – {p}" for p in problems]
        self.wt_ff_result.setText("\n".join(lines))
        self._wt_ff_last = (result, observed)
        self.wt_ff_save_btn.setEnabled(any(r["status"] == "OK" for r in result["rows"]))
        return result

    def _wt_ff_run_clicked(self, _checked=False):
        self.run_ff_sensitivity()

    def save_ff_sensitivity(self):
        from core import torque_drag_sensitivity as tds
        from core.authorization import AuthorizationError

        if self._wt_ff_last is None or getattr(self, "db", None) is None:
            return None
        result, observed = self._wt_ff_last
        try:
            case = tds.save_case(self.db, result, observed, well_id=getattr(self, "current_well_id", None))
        except (ValueError, AuthorizationError) as exc:
            self.wt_ff_result.setText(self.wt_ff_result.text() + f"\nNot saved: {exc}")
            return None
        self.wt_ff_save_btn.setEnabled(False)
        self.wt_ff_result.setText(self.wt_ff_result.text() + f"\nSaved as calculation case #{case['id']}.")
        return case

    def _wt_ff_save_clicked(self, _checked=False):
        self.save_ff_sensitivity()

    # ========== Weight Methods ==========

    def _drill_pipe_reference_repo(self):
        """Lazily build the persisted drill-pipe reference repository.

        Returns ``None`` when no database is available (e.g. isolated tabs), so
        the component dialog degrades to manual entry + built-in presets.
        """
        if getattr(self, "db", None) is None:
            return None
        repo = getattr(self, "_dp_ref_repo", None)
        if repo is None:
            try:
                from core.repositories.drill_pipe_reference_repository import (
                    DrillPipeReferenceRepository,
                )
                repo = DrillPipeReferenceRepository(self.db)
            except Exception as exc:
                logger.warning("Drill-pipe reference repository unavailable: %s", type(exc).__name__)
                repo = None
            self._dp_ref_repo = repo
        return repo

    def _wt_add_pipe(self):
        from dialogs.engineering_dialogs import AddPipeDialog
        dlg = AddPipeDialog(self, reference_repo=self._drill_pipe_reference_repo())
        if dlg.exec():
            data = dlg.get_result()
            if data:
                self.wt_pipes.append(data)
                self._wt_refresh_table()

    def _wt_import_reference_catalog(self):
        """Import a vendor drill-pipe workbook into the persisted catalog.

        The whole batch is imported through the canonical, transaction-safe
        pipeline (``import_workbook`` → ``DrillPipeSpec.from_vendor_row`` →
        ``DrillPipeReferenceRepository.import_specs``). The user is shown ONE
        summary dialog for the entire import — never a per-row prompt — that
        distinguishes NEW / UNCHANGED / ENRICHED / CONFLICT / INVALID so a bad
        or conflicting row can never silently overwrite trusted data.
        """
        repo = self._drill_pipe_reference_repo()
        if repo is None:
            QMessageBox.warning(
                self, "No Catalog",
                "No database is available, so the reference catalog cannot be "
                "imported into. Manual entry and built-in presets still work.",
            )
            return

        path, _ = QFileDialog.getOpenFileName(
            self, "Select vendor drill-pipe workbook", "",
            "Excel workbooks (*.xlsx *.xlsm)",
        )
        if not path:
            return

        from core.engineering.drill_pipe_import import (
            import_workbook,
            DrillPipeImportError,
        )

        # Let the user pick the sheet when the workbook has more than one, so we
        # never guess wrong on a multi-tab vendor file. Single-sheet files skip
        # the prompt entirely.
        sheet = None
        try:
            from openpyxl import load_workbook
            wb = load_workbook(path, read_only=True)
            names = wb.sheetnames
            wb.close()
            if len(names) > 1:
                preferred = "Aa" if "Aa" in names else names[0]
                sheet, ok = QInputDialog.getItem(
                    self, "Select sheet", "Worksheet:", names,
                    names.index(preferred), False,
                )
                if not ok:
                    return
        except Exception as exc:
            logger.warning("Worksheet list unavailable, using the active sheet: %s", type(exc).__name__)
            sheet = None  # fall back to the active sheet

        try:
            result = import_workbook(repo, path, sheet=sheet)
        except DrillPipeImportError as exc:
            QMessageBox.critical(self, "Import failed", str(exc))
            return
        except Exception as exc:  # unexpected — never crash the tab
            QMessageBox.critical(self, "Import failed", f"Unexpected error:\n{exc}")
            return

        d = result.as_dict()
        parse = d["parse"]
        lines = [
            f"Workbook: {parse['source']}  (sheet '{parse['sheet']}')",
            f"Data rows read: {parse['data_rows']}  |  blank rows skipped: {d['blank_rows']}",
            "",
            f"✅ New specs added:      {d['inserted']}",
            f"➖ Already present:       {d['unchanged']}",
            f"➕ Enriched (filled in):  {d['enriched']}",
            f"⚠️ Conflicts (skipped):   {d['conflicting']}",
            f"⛔ Invalid rows (skipped): {d['invalid']}",
        ]
        if d["conflicting"] or d["invalid"]:
            lines.append("")
            lines.append(
                "Conflicting and invalid rows were NOT written — existing "
                "catalog values are untouched. Review the workbook to resolve."
            )
        QMessageBox.information(self, "Reference catalog import", "\n".join(lines))

        # Best-effort: refresh the sibling Reference-Tables catalog view so newly
        # imported specs appear immediately, without coupling the tabs tightly.
        if d["inserted"] or d["enriched"]:
            self._refresh_reference_catalog_view()

    def _refresh_reference_catalog_view(self):
        """Ask a sibling Reference-Tables tab to reload its catalog, if present.

        Loosely coupled and never fatal: if the main window or the reference tab
        is absent (e.g. W13 used in isolation), this is a no-op.
        """
        try:
            win = self.window()
            ref_tab = getattr(win, "reference_tab", None)
            reload_fn = getattr(ref_tab, "_dp_catalog_reload", None)
            if callable(reload_fn):
                reload_fn()
        except Exception as exc:
            logger.warning("Drill-pipe catalogue reload in the Reference tab failed: %s", type(exc).__name__)

    def _wt_edit_pipe(self):
        row = self.wt_pipe_table.currentRow()
        if 0 <= row < len(self.wt_pipes):
            from dialogs.engineering_dialogs import AddPipeDialog
            dlg = AddPipeDialog(self, edit_data=self.wt_pipes[row],
                                reference_repo=self._drill_pipe_reference_repo())
            if dlg.exec():
                data = dlg.get_result()
                if data:
                    self.wt_pipes[row] = data
                    self._wt_refresh_table()

    def _wt_rem_pipe(self):
        row = self.wt_pipe_table.currentRow()
        if 0 <= row < len(self.wt_pipes):
            self.wt_pipes.pop(row)
            self._wt_refresh_table()

    def _wt_refresh_table(self):
        from core.engineering.engines.torque_drag import TorqueDragEngine

        self.wt_pipe_table.setRowCount(0)
        for p in self.wt_pipes:
            row = self.wt_pipe_table.rowCount()
            self.wt_pipe_table.insertRow(row)
            wt_ppf = p.get('weight', 0)
            weight_result = TorqueDragEngine.component_air_weight(
                p.get('length'),
                wt_ppf,
            )
            total_text = (
                f"{weight_result.value:,.0f}"
                if weight_result.success
                else "--"
            )

            self.wt_pipe_table.setItem(row, 0, QTableWidgetItem(p.get('type', '')))
            self.wt_pipe_table.setItem(row, 1, QTableWidgetItem(f"{p.get('od', 0):.3f}\""))
            self.wt_pipe_table.setItem(row, 2, QTableWidgetItem(f"{p.get('id', 0):.3f}\""))
            self.wt_pipe_table.setItem(row, 3, QTableWidgetItem(f"{p.get('length', 0):.1f}"))
            self.wt_pipe_table.setItem(row, 4, QTableWidgetItem(f"{wt_ppf:.1f}"))
            ti = QTableWidgetItem(total_text)
            ti.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.wt_pipe_table.setItem(row, 5, ti)

    def _wt_calculate(self):
        from core import w13_weight

        result = w13_weight.weight_card(self._wt_values())     # M127: the same call as the case contract
        if not result.success:
            message = f"❌ {result.error}"
            for label in (
                self.wt_air,
                self.wt_mud,
                self.wt_hl,
                self.wt_buoy,
                self.wt_pickup,
                self.wt_slackoff,
            ):
                label.setText(message)
            self.wt_td.setText(message)
            return

        values = result.values
        self.wt_air.setText(
            f"{values['axial_air_weight_klbf']:.1f} Klbs "
            f"({values['total_air_weight_lbs']:,.0f} lbs)"
        )
        self.wt_mud.setText(f"{values['buoyed_weight_klbf']:.1f} Klbs")
        self.wt_hl.setText(f"{values['hook_load_lbs'] / 1000.0:.1f} Klbs")
        self.wt_buoy.setText(f"{values['buoyancy_factor']:.4f}")
        self.wt_pickup.setText(
            f"{values['pickup_lbs'] / 1000.0:.1f} Klbs (w/ friction)"
        )
        self.wt_slackoff.setText(
            f"{values['slackoff_lbs'] / 1000.0:.1f} Klbs (w/ friction)"
        )

        self._wt_run_td(values["mud_density_ppg"])

    def _wt_values(self) -> dict:
        """M127: the Weight page inputs exactly as the contract reads them (shared by page and case)."""
        return {"pipes": self.wt_pipes, "mw": self.wt_mw.value(), "inclination": self.wt_inc.value(),
                "tds": self.wt_tds.value(), "friction": self.wt_friction.value(),
                "hole_id": self.wt_hole.value(), "wob": self.wt_wob.value(), "survey": self.wt_survey_pin}

    @property
    def wt_survey_pin(self):
        """M127: the survey revision pinned for torque and drag (identity + stations + hash) or None."""
        import copy

        return copy.deepcopy(getattr(self, "_wt_survey_pin", None))

    @wt_survey_pin.setter
    def wt_survey_pin(self, value):
        import copy

        self._wt_survey_pin = copy.deepcopy(value) if isinstance(value, dict) else None
        self._wt_last_td_run = None

    def _wt_show_survey_pin(self, note: str = "") -> None:
        from core import w13_weight

        if hasattr(self, "wt_survey_label"):
            self.wt_survey_label.setText((note + " " if note else "") + w13_weight.pin_label(self.wt_survey_pin))

    def _wt_reload_survey_revisions(self) -> None:
        """M127: list the survey revisions of the selected well (the pin stays unless it is another well's)."""
        from core import survey_revisions as sr

        if not hasattr(self, "wt_survey_combo"):
            return
        well = getattr(self, "current_well_id", None)
        pin = self.wt_survey_pin
        if pin is not None and pin.get("well_id") != well:
            self.wt_survey_pin = None
            pin = None
        revisions = []
        if getattr(self, "db", None) is not None and well:
            try:
                revisions = sr.list_revisions(self.db, well)
            except Exception:   # silent-ok: an unreadable survey store lists no revision; T&D stays NOT ASSESSED
                logger.exception("Could not list survey revisions for torque and drag")
                revisions = []
        combo = self.wt_survey_combo
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("— none: torque and drag NOT ASSESSED —", None)
        for rev in revisions:
            scope = f"wellbore #{rev['wellbore_id']}" if rev.get("wellbore_id") is not None else "well-level"
            combo.addItem(f"Rev {rev['revision']} — {rev['source_type']} — {rev['station_count']} stations — "
                          f"{scope} — datum {rev['depth_datum'] or 'unknown'} — azimuth "
                          f"{rev['azimuth_reference'] or 'unknown'} — {rev['integrity']}", rev["id"])
        index = combo.findData(pin.get("revision_id")) if pin is not None else 0
        combo.setCurrentIndex(max(index, 0))
        combo.blockSignals(False)
        self._wt_show_survey_pin()

    def _wt_select_survey(self, index: int) -> None:
        """M127: pin the chosen revision after its integrity, well and wellbore checks (else nothing)."""
        from core import survey_revisions as sr
        from core import w13_weight

        revision_id = self.wt_survey_combo.itemData(index)
        if revision_id is None:
            self.wt_survey_pin = None
            self._wt_show_survey_pin()
            return
        try:
            pin = w13_weight.pin_from_revision(sr.get_revision(self.db, revision_id),
                                               well_id=getattr(self, "current_well_id", None),
                                               wellbore_id=getattr(self, "current_wellbore_id", None))
        except w13_weight.SurveyPinError as exc:
            self.wt_survey_pin = None
            self.wt_survey_combo.blockSignals(True)
            self.wt_survey_combo.setCurrentIndex(0)
            self.wt_survey_combo.blockSignals(False)
            self._wt_show_survey_pin(f"Not pinned: {exc}")
            return
        self.wt_survey_pin = pin
        self._wt_show_survey_pin()

    def _wt_survey_pin_restored(self) -> None:
        """M127: a reopened case brought its own pin; show it (the combo only follows when listed)."""
        pin = self.wt_survey_pin
        if hasattr(self, "wt_survey_combo"):
            index = self.wt_survey_combo.findData(pin.get("revision_id")) if pin is not None else 0
            self.wt_survey_combo.blockSignals(True)
            self.wt_survey_combo.setCurrentIndex(max(index, 0))
            self.wt_survey_combo.blockSignals(False)
        self._wt_show_survey_pin("Restored from the case:" if pin is not None else "")

    def _wt_run_td(self, mud_density_ppg):
        """M127: soft-string T&D on the pinned survey revision only (never the Multi-Survey table)."""
        from core import w13_weight
        from core.engineering.engines.torque_drag import TorqueDragEngine

        self._wt_last_td_run = None
        if not self.wt_pipes:
            self.wt_td.setText("--")
            return
        pin = self.wt_survey_pin
        if pin is None:
            self.wt_td.setText("NOT ASSESSED: select a survey revision of this well under 'Survey revision' "
                               "(the Multi-Survey table is not used)")
            return
        well, wellbore = getattr(self, "current_well_id", None), getattr(self, "current_wellbore_id", None)
        if pin.get("well_id") != well:
            self.wt_td.setText("NOT ASSESSED: the pinned survey revision belongs to another well")
            return
        if pin.get("wellbore_id") is not None and wellbore is not None and pin["wellbore_id"] != wellbore:
            self.wt_td.setText(f"NOT ASSESSED: the pinned survey revision belongs to wellbore #{pin['wellbore_id']}, "
                               f"not the selected wellbore #{wellbore}")
            return
        values = self._wt_values()
        try:
            r = w13_weight.torque_drag(values, mud_density_ppg)
        except w13_weight.SurveyPinError as exc:
            self.wt_td.setText(f"NOT ASSESSED: {exc}")
            return
        if not r.success:
            self.wt_td.setText(f"❌ {r.error}")
            return
        # Cache the exact inputs + result of this successful T&D run so it can be
        # persisted verbatim (the snapshot is built from these, not re-read from
        # widgets, so a later widget edit cannot alter a saved run).
        self._wt_last_td_run = {
            "survey": w13_weight.pin_stations(pin),
            "survey_source": {key: pin.get(key) for key in w13_weight.PIN_KEYS},
            "components": w13_weight.engine_components(self.wt_pipes),
            "mud_density_ppg": mud_density_ppg,
            "friction_factor": values["friction"],
            "wob_klbf": values["wob"],
            "wellbore_id_in": values["hole_id"] or None,
            "result_values": r.values,
            "method": TorqueDragEngine.METHOD,
        }
        v = r.values
        buck = "buckling" if v.get("buckling", {}).get("any") else "no buckling flag"
        np = v.get("neutral_point_md_m")
        np_s = f"{np:.0f} m" if np is not None else "n/a"
        self.wt_td.setText(
            f"PU {v['hookload_pickup']:.1f} / SO {v['hookload_slackoff']:.1f} / "
            f"ROT {v['hookload_rotating']:.1f} klbf | "
            f"TQ {v['surface_torque_rotating_ft_lbf']:.0f} ft-lbf | "
            f"stretch {v.get('stretch_rotating_in')} in | "
            f"twist {v.get('twist_rotating_deg')}° | NP {np_s} | {buck}  [SCREENING] "
            f"survey rev {pin.get('revision')}"
        )

    def _torque_drag_repo(self):
        """Lazily build the T&D calculation-history repository (or None)."""
        if getattr(self, "db", None) is None:
            return None
        repo = getattr(self, "_td_calc_repo", None)
        if repo is None:
            try:
                from core.repositories.torque_drag_repository import (
                    TorqueDragCalculationRepository,
                )
                repo = TorqueDragCalculationRepository(self.db)
            except Exception:
                logger.exception("Could not build T&D calculation repository")
                repo = None
            self._td_calc_repo = repo
        return repo

    def _wt_save_calculation(self):
        """Persist the last successful T&D run as a reproducible history record.

        Uses the cached inputs+result from the most recent successful
        ``_wt_run_td`` (never re-read from widgets), so what is saved is exactly
        what was computed. One dialog, no per-row prompts; DB internals are not
        surfaced to the user.
        """
        run = getattr(self, "_wt_last_td_run", None)
        if not run:
            QMessageBox.information(
                self, "Save Calculation",
                "Run a Torque & Drag calculation first (Calculate Hook Load with "
                "a directional survey and drill string).")
            return
        repo = self._torque_drag_repo()
        if repo is None:
            QMessageBox.warning(
                self, "Save Calculation",
                "No database is available, so calculations cannot be saved.")
            return
        try:
            calc_id = repo.save_run(
                survey=run["survey"],
                components=run["components"],
                mud_density_ppg=run["mud_density_ppg"],
                friction_factor=run["friction_factor"],
                wob_klbf=run["wob_klbf"],
                wellbore_id_in=run["wellbore_id_in"],
                result_values=run["result_values"],
                method=run["method"],
                label="Torque & Drag",
                survey_source=run.get("survey_source"),
                well_id=getattr(self, "current_well_id", None),
            )
        except Exception as exc:
            logger.exception("Failed to save T&D calculation")
            QMessageBox.critical(self, "Save Calculation",
                                 f"Could not save calculation:\n{exc}")
            return
        refs = run["result_values"]
        QMessageBox.information(
            self, "Calculation saved",
            f"Saved Torque & Drag run #{calc_id}.\n"
            f"Pickup {refs.get('hookload_pickup')} klbf | "
            f"buoyed {refs.get('total_buoyed_weight')} klbf.\n"
            f"{self._save_attribution_line()}"
            "Inputs and reference traceability were stored for reproducibility.")

    def _wt_open_history(self):
        """Open the read-only Torque & Drag calculation-history browser."""
        repo = self._torque_drag_repo()
        if repo is None:
            QMessageBox.warning(
                self, "Calculation History",
                "No database is available, so calculation history cannot be "
                "opened.")
            return
        try:
            from dialogs.torque_drag_history_dialog import TorqueDragHistoryDialog
            from core.engineering.engines.torque_drag import TorqueDragEngine
            dlg = TorqueDragHistoryDialog(
                repo, current_method=TorqueDragEngine.METHOD, parent=self,
                well_id=self.current_well_id,
                well_label=self._current_well_label_text() or None)
            dlg.exec()
        except Exception as exc:
            logger.exception("Failed to open T&D calculation history")
            QMessageBox.critical(self, "Calculation History",
                                 f"Could not open history:\n{exc}")

    def _create_stuck_tab(self) -> QWidget:
        tab, container, layout = self._make_scroll_tab()

        # Free Point
        g1 = QGroupBox("Free Point (Differential Sticking)")
        f1 = QFormLayout(g1)
        self.stk_stretch_in = self._make_wc_spin(5000, 2, " in")
        self.stk_wt = self._make_wc_spin(500, 2, " lb/ft")
        self.stk_pull = self._make_wc_spin(2000000, 0, " lbs")
        f1.addRow("Measured Stretch:", self.stk_stretch_in)
        f1.addRow("Pipe Weight:", self.stk_wt)
        f1.addRow("Pull Force:", self.stk_pull)
        self.stk_free_point = QLabel("NOT ASSESSED — enter measured inputs")
        self.stk_free_point.setStyleSheet("font-weight: bold; color: #e74c3c; padding: 5px; border: 1px solid #e74c3c; border-radius: 3px;")
        f1.addRow(self.stk_free_point)
        for w in [self.stk_stretch_in, self.stk_wt, self.stk_pull]:
            w.valueChanged.connect(self._update_stuck)
        layout.addWidget(g1)

        # String Stretch
        g2 = QGroupBox("String Stretch")
        f2 = QFormLayout(g2)
        self.stk_len_m = self._make_wc_spin(20000, 0, " m")
        self.stk_mw_pcf = self._make_wc_spin(200, 1, " pcf")
        f2.addRow("String Length:", self.stk_len_m)
        f2.addRow("Mud Weight:", self.stk_mw_pcf)
        self.stk_stretch = QLabel("NOT ASSESSED — enter measured inputs")
        self.stk_stretch.setStyleSheet("font-weight: bold; color: #f39c12; padding: 5px; border: 1px solid #f39c12; border-radius: 3px;")
        f2.addRow(self.stk_stretch)
        for w in [self.stk_len_m, self.stk_mw_pcf]:
            w.valueChanged.connect(self._update_stuck)
        layout.addWidget(g2)

        # Adjusted Weight
        g3 = QGroupBox("Adjusted Pipe Weight")
        f3 = QFormLayout(g3)
        self.stk_pipe_od = self._make_wc_spin(30, 3, " in")
        self.stk_pipe_id = self._make_wc_spin(30, 3, " in")
        f3.addRow("Pipe OD:", self.stk_pipe_od)
        f3.addRow("Pipe ID:", self.stk_pipe_id)
        self.stk_adj_wt = QLabel("NOT ASSESSED — enter pipe dimensions")
        self.stk_adj_wt.setStyleSheet("font-weight: bold; color: #2ecc71; padding: 5px; border: 1px solid #2ecc71; border-radius: 3px;")
        f3.addRow(self.stk_adj_wt)
        for w in [self.stk_pipe_od, self.stk_pipe_id]:
            w.valueChanged.connect(self._update_stuck)
        layout.addWidget(g3)

        layout.addStretch()
        return tab
        
    def _create_mud_tab(self) -> QWidget:
        """تب Mud - حرفه‌ای"""
        tab, container, layout = self._make_scroll_tab()

        inner_tabs = QTabWidget()
        layout.addWidget(inner_tabs)

        # ===== Weight Up / Dilution / Mix =====
        wdm_tab = QWidget()
        wdm_layout = QVBoxLayout(wdm_tab)

        g1 = QGroupBox("⬆️ Weight Up (Barite Addition)")
        f1 = QFormLayout(g1)
        self.mud_wu_cur = self._make_dspin(80, 0, 200, 1, " pcf")
        self.mud_wu_tar = self._make_dspin(90, 0, 200, 1, " pcf")
        self.mud_wu_vol = self._make_dspin(500, 0, 10000, 0, " bbl")
        self.mud_wu_additive = QComboBox()
        from core.calculator_contracts import WEIGHT_UP_ADDITIVES   # M107 (D26): one list for screen and contract
        self.mud_wu_additive.addItems([name for name, _density in WEIGHT_UP_ADDITIVES])
        f1.addRow("Current MW:", self.mud_wu_cur)
        f1.addRow("Target MW:", self.mud_wu_tar)
        f1.addRow("System Volume:", self.mud_wu_vol)
        f1.addRow("Additive:", self.mud_wu_additive)
        b1 = QPushButton("🔄 Calculate")
        b1.setStyleSheet("background: #27ae60; color: white; padding: 6px; border-radius: 3px; border: none;")
        b1.clicked.connect(self._mud_wu)
        f1.addRow(b1)
        self.mud_wu_res = self._result_label("#27ae60")
        f1.addRow(self.mud_wu_res)
        wdm_layout.addWidget(g1)

        g2 = QGroupBox("⬇️ Dilution (Water Addition)")
        f2 = QFormLayout(g2)
        self.mud_dil_cur = self._make_dspin(90, 0, 200, 1, " pcf")
        self.mud_dil_tar = self._make_dspin(80, 0, 200, 1, " pcf")
        self.mud_dil_vol = self._make_dspin(500, 0, 10000, 0, " bbl")
        # Dilutant density is an engineering input, not an implicit water
        # constant. Zero is an intentional required-input state.
        self.mud_dilant_mw = self._make_dspin(0, 0, 200, 1, " pcf")
        f2.addRow("Current MW:", self.mud_dil_cur)
        f2.addRow("Target MW:", self.mud_dil_tar)
        f2.addRow("System Volume:", self.mud_dil_vol)
        f2.addRow("Dilutant MW (required):", self.mud_dilant_mw)
        b2 = QPushButton("🔄 Calculate")
        b2.setStyleSheet("background: #3498db; color: white; padding: 6px; border-radius: 3px; border: none;")
        b2.clicked.connect(self._mud_dil)
        f2.addRow(b2)
        self.mud_dil_res = self._result_label("#3498db")
        f2.addRow(self.mud_dil_res)
        wdm_layout.addWidget(g2)

        g3 = QGroupBox("🔄 Mud Mixing")
        f3 = QFormLayout(g3)
        self.mud_m1_mw = self._make_dspin(80, 0, 200, 1, " pcf")
        self.mud_m1_vol = self._make_dspin(300, 0, 10000, 0, " bbl")
        self.mud_m2_mw = self._make_dspin(100, 0, 200, 1, " pcf")
        self.mud_m2_vol = self._make_dspin(200, 0, 10000, 0, " bbl")
        f3.addRow("Mud 1 MW:", self.mud_m1_mw)
        f3.addRow("Mud 1 Vol:", self.mud_m1_vol)
        f3.addRow("Mud 2 MW:", self.mud_m2_mw)
        f3.addRow("Mud 2 Vol:", self.mud_m2_vol)
        b3 = QPushButton("🔄 Mix")
        b3.setStyleSheet("background: #9b59b6; color: white; padding: 6px; border-radius: 3px; border: none;")
        b3.clicked.connect(self._mud_mix)
        f3.addRow(b3)
        self.mud_mix_res = self._result_label("#9b59b6")
        f3.addRow(self.mud_mix_res)
        wdm_layout.addWidget(g3)

        wdm_layout.addStretch()
        inner_tabs.addTab(wdm_tab, "⬆️⬇️ Weight/Dilution/Mix")

        # ===== Mud Volume Balance (persistent calculation #6) =====
        bal_tab = QWidget()
        bal_layout = QVBoxLayout(bal_tab)
        gb = QGroupBox("⚖️ Mud Volume Balance")
        fb = QFormLayout(gb)
        self.mud_bal_active = self._make_dspin(800, 0, 100000, 1, " bbl")
        self.mud_bal_add = self._make_dspin(0, 0, 100000, 1, " bbl")
        self.mud_bal_loss = self._make_dspin(0, 0, 100000, 1, " bbl")
        self.mud_bal_tin = self._make_dspin(0, 0, 100000, 1, " bbl")
        self.mud_bal_tout = self._make_dspin(0, 0, 100000, 1, " bbl")
        self.mud_bal_ret = self._make_dspin(0, 0, 100000, 1, " bbl")
        self.mud_bal_dil = self._make_dspin(0, 0, 100000, 1, " bbl")
        self.mud_bal_dump = self._make_dspin(0, 0, 100000, 1, " bbl")
        fb.addRow("Active volume:", self.mud_bal_active)
        fb.addRow("Additions:", self.mud_bal_add)
        fb.addRow("Losses:", self.mud_bal_loss)
        fb.addRow("Transfers in:", self.mud_bal_tin)
        fb.addRow("Transfers out:", self.mud_bal_tout)
        fb.addRow("Returns:", self.mud_bal_ret)
        fb.addRow("Dilution (water):", self.mud_bal_dil)
        fb.addRow("Dumped:", self.mud_bal_dump)
        bb = QPushButton("🔄 Calculate Volume Balance")
        bb.setStyleSheet("background: #16a085; color: white; font-weight: bold; padding: 8px; border-radius: 4px; border: none;")
        bb.clicked.connect(self._mud_balance)
        fb.addRow(bb)
        bal_save = QPushButton("💾 Save Calculation")
        bal_save.setToolTip(
            "Persist this mud volume balance run as a reproducible historical "
            "record (inputs snapshot + full result).")
        bal_save.clicked.connect(self._mud_bal_save_calculation)
        fb.addRow(bal_save)
        bal_hist = QPushButton("📜 Calculation History")
        bal_hist.setToolTip(
            "Browse, inspect and verify previously saved mud volume balance runs.")
        bal_hist.clicked.connect(self._mud_bal_open_history)
        fb.addRow(bal_hist)
        self.mud_bal_res = QTextEdit()
        self.mud_bal_res.setReadOnly(True)
        self.mud_bal_res.setMinimumHeight(140)
        fb.addRow(self.mud_bal_res)
        bal_layout.addWidget(gb)
        bal_layout.addStretch()
        inner_tabs.addTab(bal_tab, "⚖️ Volume Balance")

        # ===== Rheology =====
        rh_tab = QWidget()
        rh_layout = QVBoxLayout(rh_tab)

        g4 = QGroupBox("🧪 Rheology Calculator")
        f4 = QFormLayout(g4)
        self.rh_t600 = self._make_dspin(45, 0, 500, 0)
        self.rh_t300 = self._make_dspin(25, 0, 500, 0)
        self.rh_t200 = self._make_dspin(18, 0, 500, 0)
        self.rh_t100 = self._make_dspin(12, 0, 500, 0)
        self.rh_t6 = self._make_dspin(4, 0, 100, 0)
        self.rh_t3 = self._make_dspin(3, 0, 100, 0)
        self.rh_gel10s = self._make_dspin(5, 0, 100, 0)
        self.rh_gel10m = self._make_dspin(12, 0, 100, 0)
        self.rh_mw = self._make_dspin(90, 0, 200, 1, " pcf")

        f4.addRow("θ600:", self.rh_t600)
        f4.addRow("θ300:", self.rh_t300)
        f4.addRow("θ200:", self.rh_t200)
        f4.addRow("θ100:", self.rh_t100)
        f4.addRow("θ6:", self.rh_t6)
        f4.addRow("θ3:", self.rh_t3)
        f4.addRow("Gel 10s:", self.rh_gel10s)
        f4.addRow("Gel 10m:", self.rh_gel10m)
        f4.addRow("MW:", self.rh_mw)

        rh_calc = QPushButton("🔄 Calculate Rheology")
        rh_calc.setStyleSheet("background: #e67e22; color: white; font-weight: bold; padding: 8px; border-radius: 4px; border: none;")
        rh_calc.clicked.connect(self._mud_rheo)
        f4.addRow(rh_calc)

        self.rh_result = QTextEdit()
        self.rh_result.setReadOnly(True)
        self.rh_result.setMinimumHeight(250)
        self.rh_result.setStyleSheet("font-family: Consolas; font-size: 11px; background: #1e1e2e; color: #ecf0f1;")
        f4.addRow(self.rh_result)

        rh_layout.addWidget(g4)
        rh_layout.addStretch()
        inner_tabs.addTab(rh_tab, "🧪 Rheology")

        # ===== OWR =====
        owr_tab = QWidget()
        owr_layout = QVBoxLayout(owr_tab)

        g5 = QGroupBox("🛢️ Oil/Water Ratio & Solids")
        f5 = QFormLayout(g5)
        self.mud_oil = self._make_dspin(70, 0, 100, 1, " %")
        self.mud_water = self._make_dspin(30, 0, 100, 1, " %")
        f5.addRow("Oil %:", self.mud_oil)
        f5.addRow("Water %:", self.mud_water)
        self.mud_owr_res = self._result_label("#e67e22")
        f5.addRow("OWR:", self.mud_owr_res)
        self.mud_oil.valueChanged.connect(self._mud_owr)
        self.mud_water.valueChanged.connect(self._mud_owr)

        owr_layout.addWidget(g5)
        owr_layout.addStretch()
        inner_tabs.addTab(owr_tab, "🛢️ OWR")

        # ===== Mud Lab (MBT / LSRYP / Excess Lime / Slug) =====
        ml_tab = QWidget()
        ml_layout = QVBoxLayout(ml_tab)

        g6 = QGroupBox("🧪 MBT — Bentonite Equivalent (API RP 13B-1)")
        f6 = QFormLayout(g6)
        self.ml_mb_ml = self._make_dspin(5, 0, 50, 1, " mL")
        self.ml_sample_ml = self._make_dspin(2, 0.5, 10, 1, " mL")
        f6.addRow("Methylene blue used:", self.ml_mb_ml)
        f6.addRow("Mud sample volume:", self.ml_sample_ml)
        b6 = QPushButton("🔄 MBT = 5 × V_MB / V_sample")
        b6.setStyleSheet("background: #16a085; color: white; font-weight: bold; padding: 6px; border-radius: 4px; border: none;")
        b6.clicked.connect(self._mud_lab)
        f6.addRow(b6)
        self.ml_mbt_res = self._result_label("#16a085")
        f6.addRow("Bentonite equiv:", self.ml_mbt_res)
        ml_layout.addWidget(g6)

        g7 = QGroupBox("📉 LSRYP (Low-Shear-Rate Yield Point)")
        f7 = QFormLayout(g7)
        self.ml_th3 = self._make_dspin(6, 0, 100, 1, "")
        self.ml_th6 = self._make_dspin(4, 0, 100, 1, "")
        f7.addRow("θ3 reading:", self.ml_th3)
        f7.addRow("θ6 reading:", self.ml_th6)
        self.ml_lsryp_res = self._result_label("#8e44ad")
        f7.addRow("LSRYP = 2·θ3 − θ6:", self.ml_lsryp_res)
        self.ml_th3.valueChanged.connect(self._mud_lab_lsryp)
        self.ml_th6.valueChanged.connect(self._mud_lab_lsryp)
        ml_layout.addWidget(g7)

        g8 = QGroupBox("🕯️ Excess Lime (OBM/SBM, from POM)")
        f8 = QFormLayout(g8)
        self.ml_pom = self._make_dspin(2.5, 0, 20, 2, " mL")
        f8.addRow("POM (mL 0.1N H₂SO₄):", self.ml_pom)
        self.ml_lime_res = self._result_label("#d35400")
        f8.addRow("Excess lime = 1.295·POM:", self.ml_lime_res)
        self.ml_pom.valueChanged.connect(self._mud_lab_lime)
        ml_layout.addWidget(g8)

        g9 = QGroupBox("🧱 Weighted Slug — Dry Pipe Length")
        f9 = QFormLayout(g9)
        self.ml_slug_vol = self._make_dspin(20, 0, 200, 0, " bbl")
        self.ml_slug_mw = self._make_dspin(12.5, 8, 25, 1, " ppg")
        self.ml_mud_mw = self._make_dspin(10, 8, 25, 1, " ppg")
        self.ml_pipe_cap = self._make_dspin(0.01776, 0.005, 0.1, 5, " bbl/ft")
        f9.addRow("Slug volume:", self.ml_slug_vol)
        f9.addRow("Slug MW:", self.ml_slug_mw)
        f9.addRow("Mud MW:", self.ml_mud_mw)
        f9.addRow("Pipe capacity:", self.ml_pipe_cap)
        b9 = QPushButton("🔄 Slug Dry Length")
        b9.setStyleSheet("background: #2980b9; color: white; font-weight: bold; padding: 6px; border-radius: 4px; border: none;")
        b9.clicked.connect(self._mud_lab_slug)
        f9.addRow(b9)
        self.ml_slug_res = self._result_label("#2980b9")
        f9.addRow("Dry pipe:", self.ml_slug_res)
        ml_layout.addWidget(g9)

        g10 = QGroupBox("🦠 Corrosion Rate (Weight-Loss Coupon, API RP 13B-1)")
        f10 = QFormLayout(g10)
        self.ml_cr_w = self._make_dspin(100, 0, 10000, 1, " mg")
        self.ml_cr_a = self._make_dspin(3.0, 0.1, 100, 2, " in²")
        self.ml_cr_t = self._make_dspin(168, 1, 10000, 0, " hr")
        self.ml_cr_d = self._make_dspin(7.86, 2, 20, 2, " g/cm³")
        f10.addRow("Coupon weight loss:", self.ml_cr_w)
        f10.addRow("Coupon area:", self.ml_cr_a)
        f10.addRow("Exposure time:", self.ml_cr_t)
        f10.addRow("Coupon density:", self.ml_cr_d)
        b10 = QPushButton("🔄 mpy = 534·W/(A·T·D)")
        b10.setStyleSheet("background: #c0392b; color: white; font-weight: bold; padding: 6px; border-radius: 4px; border: none;")
        b10.clicked.connect(self._mud_lab_corrosion)
        f10.addRow(b10)
        self.ml_cr_res = self._result_label("#c0392b")
        f10.addRow("Corrosion rate:", self.ml_cr_res)
        ml_layout.addWidget(g10)

        ml_layout.addStretch()
        inner_tabs.addTab(ml_tab, "🧪 Mud Lab")

        return tab

    # ========== Mud Methods ==========

    def _mud_wu(self):
        from core.calculator_contracts import additive_density_pcf
        density = additive_density_pcf(self.mud_wu_additive.currentText())   # unknown entry: None, never a default

        r = self.engine.calc_mud_weight_increase(
            self.mud_wu_cur.value(), self.mud_wu_tar.value(),
            self.mud_wu_vol.value(), density
        )
        if "error" in r:
            self.mud_wu_res.setText(f"❌ {r['error']}")
        else:
            self.mud_wu_res.setText(
                f"Additive: {r['sacks_barite']:.0f} sacks (100 lb)\n"
                f"Volume Increase: {r['volume_increase_bbl']:.1f} bbl\n"
                f"Final Volume: {r['final_volume_bbl']:.1f} bbl"
            )

    def _mud_dil(self):
        dilutant_mw = self.mud_dilant_mw.value()
        r = self.engine.calc_mud_dilution(
            self.mud_dil_cur.value(), self.mud_dil_tar.value(), self.mud_dil_vol.value(),
            dilutant_mw if dilutant_mw > 0 else None,
        )
        if "error" in r:
            self.mud_dil_res.setText(f"❌ {r['error']}")
        else:
            self.mud_dil_res.setText(
                f"Water Required: {r['water_required_bbl']:.1f} bbl\n"
                f"Final Volume: {r['final_volume_bbl']:.1f} bbl"
            )

    def _mud_mix(self):
        r = self.engine.calc_mud_mixing(
            self.mud_m1_mw.value(), self.mud_m1_vol.value(),
            self.mud_m2_mw.value(), self.mud_m2_vol.value()
        )
        if "error" in r:
            self.mud_mix_res.setText(f"❌ {r['error']}")
        else:
            ppg = r['final_mw_pcf'] / 7.48
            self.mud_mix_res.setText(
                f"Final MW: {r['final_mw_pcf']:.1f} pcf ({ppg:.2f} ppg)\n"
                f"Total Volume: {r['total_volume_bbl']:.1f} bbl"
            )

    # ========== Mud Volume Balance (persistent calculation #6) ==========

    def _mud_balance(self):
        """Compute a mud volume balance and cache the exact run for saving."""
        from core.engineering.engines.mud_volume import MudVolumeEngine
        inputs = dict(
            active_volume_bbl=self.mud_bal_active.value(),
            additions_bbl=self.mud_bal_add.value(),
            losses_bbl=self.mud_bal_loss.value(),
            transfers_in_bbl=self.mud_bal_tin.value(),
            transfers_out_bbl=self.mud_bal_tout.value(),
            returns_bbl=self.mud_bal_ret.value(),
            dilution_bbl=self.mud_bal_dil.value(),
            dumped_bbl=self.mud_bal_dump.value(),
        )
        r = MudVolumeEngine.balance(**inputs)
        if not r.success:
            self.mud_bal_res.setText(f"❌ {r.error}")
            self._mud_bal_last_run = None
            return
        # Cache the exact inputs + result of this successful run so it can be
        # persisted verbatim (the snapshot is built from these, not re-read from
        # widgets, so a later widget edit cannot alter a saved run).
        self._mud_bal_last_run = {
            "inputs": inputs,
            "result_values": r.values,
            "method": MudVolumeEngine.METHOD,
        }
        v = r.values
        warn = ("\n⚠️ " + "; ".join(r.warnings)) if r.warnings else ""
        self.mud_bal_res.setText(
            "MUD VOLUME BALANCE\n"
            f"Final volume: {v['final_volume_bbl']:.1f} bbl\n"
            f"Net change:   {v['net_change_bbl']:+.1f} bbl\n"
            "final = active + additions + transfers_in + returns + dilution "
            "− losses − transfers_out − dumped" + warn)

    def _mud_volume_repo(self):
        """Lazily build the mud volume calculation-history repository (or None)."""
        if getattr(self, "db", None) is None:
            return None
        repo = getattr(self, "_mud_bal_calc_repo", None)
        if repo is None:
            try:
                from core.repositories.mud_volume_repository import (
                    MudVolumeCalculationRepository,
                )
                repo = MudVolumeCalculationRepository(self.db)
            except Exception:
                logger.exception("Could not build mud volume calculation repository")
                repo = None
            self._mud_bal_calc_repo = repo
        return repo

    def _mud_bal_save_calculation(self):
        """Persist the last successful mud volume balance run."""
        run = getattr(self, "_mud_bal_last_run", None)
        if not run:
            QMessageBox.information(
                self, "Save Calculation",
                "Run a Mud Volume Balance calculation first (Calculate Volume "
                "Balance).")
            return
        repo = self._mud_volume_repo()
        if repo is None:
            QMessageBox.warning(
                self, "Save Calculation",
                "No database is available, so calculations cannot be saved.")
            return
        try:
            calc_id = repo.save_run(
                inputs=run["inputs"],
                result_values=run["result_values"],
                method=run["method"],
                label="Mud Volume Balance",
                well_id=getattr(self, "current_well_id", None),
            )
        except Exception as exc:
            logger.exception("Failed to save mud volume calculation")
            QMessageBox.critical(self, "Save Calculation",
                                 f"Could not save calculation:\n{exc}")
            return
        v = run["result_values"]
        QMessageBox.information(
            self, "Calculation saved",
            f"Saved Mud Volume Balance run #{calc_id}.\n"
            f"Final {v.get('final_volume_bbl')} bbl "
            f"(net {v.get('net_change_bbl'):+} bbl).\n"
            f"{self._save_attribution_line()}"
            "Inputs and full result were stored for reproducibility.")

    def _mud_bal_open_history(self):
        """Open the read-only mud volume calculation-history browser."""
        repo = self._mud_volume_repo()
        if repo is None:
            QMessageBox.warning(
                self, "Calculation History",
                "No database is available, so calculation history cannot be "
                "opened.")
            return
        try:
            from dialogs.mud_volume_history_dialog import MudVolumeHistoryDialog
            from core.engineering.engines.mud_volume import MudVolumeEngine
            dlg = MudVolumeHistoryDialog(
                repo, current_method=MudVolumeEngine.METHOD, parent=self,
                well_id=self.current_well_id,
                well_label=self._current_well_label_text() or None)
            dlg.exec()
        except Exception as exc:
            logger.exception("Failed to open mud volume calculation history")
            QMessageBox.critical(self, "Calculation History",
                                 f"Could not open history:\n{exc}")

    def _mud_rheo(self):
        """Read Fann readings, call the canonical rheology engine, and render results."""
        from core.hydraulics_engine import MudProperties

        t600 = self.rh_t600.value()
        t300 = self.rh_t300.value()
        t200 = self.rh_t200.value()
        t100 = self.rh_t100.value()
        t6 = self.rh_t6.value()
        t3 = self.rh_t3.value()
        gel10s = self.rh_gel10s.value()
        gel10m = self.rh_gel10m.value()
        mw_pcf = self.rh_mw.value()
        mw_ppg = MudProperties(mw_pcf=mw_pcf).mw_ppg

        try:
            rheology = MudProperties.calculate_fann_rheology(
                theta600=t600, theta300=t300, theta3=t3, theta6=t6
            )
        except (TypeError, ValueError) as exc:
            self.rh_result.setText(f"Not assessed: {exc}")
            return

        pv = rheology["pv_cp"]
        yp = rheology["yp_lbf100ft2"]
        n = rheology["power_law_n"]
        k = rheology["power_law_k_cp_s_nminus1"]
        tau_y = rheology["hb_yield_estimate_lbf100ft2"]
        effective_indicator = rheology["screening_effective_viscosity_indicator_cp"]
        pv_yp_ratio = pv / yp if yp > 0 else None
        gel_ratio = gel10m / gel10s if gel10s > 0 else None
        k_text = f"{k:.6g} cP·s^(n−1)" if k is not None else "not assessed"
        tau_text = f"{tau_y:.1f} lbf/100ft²" if tau_y is not None else "not assessed (need θ3 and θ6)"
        ratio_text = f"{pv_yp_ratio:.2f}" if pv_yp_ratio is not None else "not assessed (YP is zero)"
        gel_text = f"{gel_ratio:.2f}" if gel_ratio is not None else "not assessed (10s gel is zero)"

        text = f"""╔═══════════════════════════════════════════╗
    ║          RHEOLOGY ANALYSIS                ║
    ╠═══════════════════════════════════════════╣
    ║ Mud Weight: {mw_pcf:.1f} pcf ({mw_ppg:.3f} ppg)
    ╠═══════════════════════════════════════════╣
    ║ FANN READINGS:
    ║   θ600: {t600}  │  θ300: {t300}
    ║   θ200: {t200}  │  θ100: {t100}
    ║   θ6:   {t6}    │  θ3:   {t3}
    ║   Gel 10s: {gel10s}  │  Gel 10m: {gel10m}
    ╠═══════════════════════════════════════════╣
    ║ BINGHAM PLASTIC MODEL (derived):
    ║   PV:  {pv:.1f} cP
    ║   YP:  {yp:.1f} lbf/100ft²
    ║   PV/YP Ratio: {ratio_text}
    ╠═══════════════════════════════════════════╣
    ║ POWER LAW (screening convention):
    ║   n (dimensionless): {n:.4f}
    ║   K: {k_text} [510 θ300 / 511^n]
    ╠═══════════════════════════════════════════╣
    ║ HERSCHEL-BULKLEY SCREENING ESTIMATE:
    ║   τ₀ estimate: {tau_text}
    ╠═══════════════════════════════════════════╣
    ║ PV + 5YP indicator: {effective_indicator:.1f} cP (heuristic only)
    ║ Gel 10m/10s: {gel_text}
    ╠═══════════════════════════════════════════╣
    ║ Scope: SCREENING; not a full HB solution or standards certification.
    ╚═══════════════════════════════════════════╝"""
        self.rh_result.setText(text)

    def _mud_lab(self):
        """MBT bentonite equivalent — canonical MudEngineering.mbt_bentonite_equiv."""
        from core.engineering.extended import MudEngineering
        try:
            res = MudEngineering.mbt_bentonite_equiv(
                self.ml_mb_ml.value(), self.ml_sample_ml.value())
            self.ml_mbt_res.setText(
                f"{res['mbt_lb_per_bbl']:.1f} lb/bbl bentonite equiv")
        except Exception as ex:
            self.ml_mbt_res.setText(f"⚠️ {ex}")

    def _mud_lab_lsryp(self):
        from core.engineering.extended import MudEngineering
        res = MudEngineering.lsryp(self.ml_th3.value(), self.ml_th6.value())
        warn = f" — ⚠️ {res['warning']}" if res.get("warning") else ""
        self.ml_lsryp_res.setText(
            f"{res['lsryp_lb_per_100ft2']:.2f} lb/100ft²{warn}")

    def _mud_lab_lime(self):
        from core.engineering.extended import MudEngineering
        try:
            res = MudEngineering.excess_lime_obm(self.ml_pom.value())
            self.ml_lime_res.setText(
                f"{res['excess_lime_lb_per_bbl']:.2f} lb/bbl")
        except Exception as ex:
            self.ml_lime_res.setText(f"⚠️ {ex}")

    def _mud_lab_corrosion(self):
        from core.engineering.extended import MudEngineering
        try:
            res = MudEngineering.corrosion_rate(
                self.ml_cr_w.value(), self.ml_cr_a.value(),
                self.ml_cr_t.value(), self.ml_cr_d.value())
            self.ml_cr_res.setText(
                f"{res['corrosion_rate_mpy']:.2f} mpy  "
                f"({res['corrosion_rate_lb_ft2_yr']:.4f} lb/ft²/yr) — "
                f"{res['severity']}")
        except Exception as ex:
            self.ml_cr_res.setText(f"⚠️ {ex}")

    def _mud_lab_slug(self):
        from core.engineering.extended import MudEngineering
        try:
            res = MudEngineering.slug_dry_length(
                self.ml_slug_vol.value(), self.ml_slug_mw.value(),
                self.ml_mud_mw.value(), self.ml_pipe_cap.value())
            self.ml_slug_res.setText(
                f"{res['dry_pipe_length_ft']:.0f} ft dry pipe "
                f"(ΔP gain {res['hydrostatic_gain_psi']:.0f} psi)")
        except Exception as ex:
            self.ml_slug_res.setText(f"⚠️ {ex}")

    def _mud_owr(self):
        r = self.engine.calc_oil_water_ratio(self.mud_oil.value(), self.mud_water.value())
        if "error" not in r:
            self.mud_owr_res.setText(f"OWR = {r['OWR']}")
            
    # ==================== Casing/Cement Tab ====================
    def _create_casing_cement_tab(self) -> QWidget:
        """تب CSG/CMT - حرفه‌ای با دیالوگ"""
        tab, container, layout = self._make_scroll_tab()

        inner_tabs = QTabWidget()
        layout.addWidget(inner_tabs)

        # ===== Casing Strength =====
        cs_tab = QWidget()
        cs_layout = QVBoxLayout(cs_tab)

        g1 = QGroupBox("💪 Casing Strength (select a preset or enter values)")
        g1_lay = QVBoxLayout(g1)

        select_btn = QPushButton("📋 Select Casing Preset")
        select_btn.setToolTip(
            "Fill OD / ID / weight from a built-in casing preset table. "
            "The presets are convenience values, not an authoritative catalog; "
            "the strength engine computes ratings from the entered geometry and "
            "yield."
        )
        select_btn.setStyleSheet("background: #3498db; color: white; font-weight: bold; padding: 8px; border-radius: 4px; border: none;")
        select_btn.clicked.connect(self._csg_select_from_db)
        g1_lay.addWidget(select_btn)

        # M89: inputs from the selected well's latest architecture revision, with the origin of each value
        arch_row = QHBoxLayout()
        self.csg_arch_string = QComboBox()
        self.csg_arch_string.setProperty("w13_selector", True)   # M127: the provenance origin records the string
        self.csg_arch_string.setToolTip("Casing, liner and tubing strings of the latest architecture revision "
                                        "of the selected well.")
        self.csg_arch_btn = QPushButton("🏗 Load from architecture")
        self.csg_arch_btn.setToolTip("Fill OD / ID / weight from the well architecture revision and derive the "
                                     "wall; the yield strength is never inferred from the grade.")
        self.csg_arch_btn.clicked.connect(self._csg_arch_clicked)
        arch_row.addWidget(QLabel("Architecture string:"))
        arch_row.addWidget(self.csg_arch_string, 1)
        arch_row.addWidget(self.csg_arch_btn)
        self.csg_lib_btn = QPushButton("📚 Library…")          # M188: tubular reference library item
        self.csg_lib_btn.setToolTip("Fill OD / ID / wall / weight from a PUBLISHED tubular library item (stored as "
                                    "an immutable snapshot); the yield strength is never taken from the library or "
                                    "inferred from the grade.")
        self.csg_lib_btn.clicked.connect(self._csg_lib_clicked)
        arch_row.addWidget(self.csg_lib_btn)
        g1_lay.addLayout(arch_row)
        self.csg_source_label = QLabel(self._CSG_MANUAL_SOURCE)
        self.csg_source_label.setWordWrap(True)
        g1_lay.addWidget(self.csg_source_label)
        self._csg_origin = None

        csg_box = QWidget()                     # M127: own container so the case capture reads the labels
        csg_form = QFormLayout(csg_box)
        csg_form.setContentsMargins(0, 0, 0, 0)
        self.csg_od = self._make_dspin(9.625, 0, 50, 3, " in")
        self.csg_wt_ppf = self._make_dspin(47, 0, 500, 1, " ppf")
        self.csg_id_calc = self._make_dspin(8.681, 0, 50, 3, " in")
        self.csg_yield = self._make_dspin(80000, 0, 200000, 0, " psi")
        self.csg_wall = self._make_dspin(0.472, 0, 2, 3, " in")

        csg_form.addRow("OD:", self.csg_od)
        csg_form.addRow("Weight:", self.csg_wt_ppf)
        csg_form.addRow("ID:", self.csg_id_calc)
        csg_form.addRow("Yield Strength:", self.csg_yield)
        csg_form.addRow("Wall Thickness:", self.csg_wall)
        self.csg_axial = self._make_dspin(0, -2e6, 2e6, 0, " lbf")
        self.csg_pi = self._make_dspin(0, 0, 20000, 0, " psi")
        self.csg_pe = self._make_dspin(0, 0, 20000, 0, " psi")
        self.csg_conn_burst = self._make_dspin(0, 0, 20000, 0, " psi")
        self.csg_conn_coll = self._make_dspin(0, 0, 20000, 0, " psi")
        self.csg_conn_tens = self._make_dspin(0, 0, 2e6, 0, " lbf")
        csg_form.addRow("Axial tension (opt):", self.csg_axial)
        csg_form.addRow("Internal P (opt):", self.csg_pi)
        csg_form.addRow("External P (opt):", self.csg_pe)
        csg_form.addRow("Connection burst (0=omit):", self.csg_conn_burst)
        csg_form.addRow("Connection collapse (0=omit):", self.csg_conn_coll)
        csg_form.addRow("Connection tension (0=omit):", self.csg_conn_tens)

        calc_csg = QPushButton("🔄 Calculate Casing Strength")
        calc_csg.setStyleSheet("background: #e74c3c; color: white; font-weight: bold; padding: 8px; border-radius: 4px; border: none;")
        calc_csg.clicked.connect(self._csg_calc_strength)
        csg_form.addRow(calc_csg)

        self.csg_axial_loads_btn = QPushButton("📐 Axial loads & wear…")
        self.csg_axial_loads_btn.setObjectName("csg_axial_loads_btn")
        self.csg_axial_loads_btn.setToolTip("M371: bending, temperature and ballooning load components and "
                                            "wear-reduced pipe-body ratings (SCREENING; declared inputs only)")
        self.csg_axial_loads_btn.clicked.connect(self._csg_axial_loads_dialog)
        csg_form.addRow(self.csg_axial_loads_btn)

        save_csg = QPushButton("💾 Save Calculation")
        save_csg.setToolTip(
            "Persist this casing-strength run as a reproducible historical "
            "record (inputs snapshot + full result)."
        )
        save_csg.clicked.connect(self._csg_save_calculation)
        csg_form.addRow(save_csg)

        history_csg = QPushButton("📜 Calculation History")
        history_csg.setToolTip(
            "Browse, inspect and verify previously saved casing-strength runs."
        )
        history_csg.clicked.connect(self._csg_open_history)
        csg_form.addRow(history_csg)

        g1_lay.addWidget(csg_box)

        self.csg_burst_res = self._result_label("#e74c3c")
        self.csg_collapse_res = self._result_label("#f39c12")
        self.csg_tensile_res = self._result_label("#3498db")
        self.csg_combined_res = self._result_label("#8e44ad")
        self.csg_vme_res = self._result_label("#16a085")
        g1_lay.addWidget(QLabel("Burst Pressure:"))
        g1_lay.addWidget(self.csg_burst_res)
        g1_lay.addWidget(QLabel("Collapse Pressure:"))
        g1_lay.addWidget(self.csg_collapse_res)
        g1_lay.addWidget(QLabel("Tensile Strength:"))
        g1_lay.addWidget(self.csg_tensile_res)
        g1_lay.addWidget(QLabel("Combined collapse (fyax + Pi):"))
        g1_lay.addWidget(self.csg_combined_res)
        g1_lay.addWidget(QLabel("VME / SF:"))
        g1_lay.addWidget(self.csg_vme_res)

        cs_layout.addWidget(g1)
        cs_layout.addStretch()
        inner_tabs.addTab(cs_tab, "💪 Casing Strength")

        # ===== Cement Volume =====
        cv_tab = QWidget()
        cv_layout = QVBoxLayout(cv_tab)

        g2 = QGroupBox("🧱 Cement Volume Calculator")
        f2 = QFormLayout(g2)
        self.cmt_hole = self._make_dspin(12.25, 0, 50, 3, " in")
        self.cmt_csg = self._make_dspin(9.625, 0, 50, 3, " in")
        self.cmt_len = self._make_dspin(3000, 0, 60000, 0, " ft")
        self.cmt_excess = self._make_dspin(50, 0, 200, 0, " %")
        self.cmt_csg_id = self._make_dspin(8.681, 0, 50, 3, " in")
        self.cmt_shoe_track = self._make_dspin(60, 0, 200, 0, " ft")

        f2.addRow("Hole Size:", self.cmt_hole)
        f2.addRow("Casing OD:", self.cmt_csg)
        f2.addRow("Cement Length:", self.cmt_len)
        f2.addRow("Excess %:", self.cmt_excess)
        f2.addRow("Casing ID:", self.cmt_csg_id)
        f2.addRow("Shoe Track:", self.cmt_shoe_track)
        self.cmt_yield = self._make_dspin(0, 0, 5, 3, " ft³/sk")
        self.cmt_dens = self._make_dspin(0, 0, 25, 2, " ppg")
        self.cmt_spacer_len = self._make_dspin(0, 0, 5000, 0, " ft")
        self.cmt_spacer_mw = self._make_dspin(0, 0, 25, 2, " ppg")
        self.cmt_lead_len = self._make_dspin(0, 0, 20000, 0, " ft")
        self.cmt_lead_mw = self._make_dspin(0, 0, 25, 2, " ppg")
        self.cmt_tail_len = self._make_dspin(0, 0, 20000, 0, " ft")
        self.cmt_tail_mw = self._make_dspin(0, 0, 25, 2, " ppg")
        self.cmt_shoe_tvd = self._make_dspin(0, 0, 60000, 0, " ft")
        self.cmt_pump = self._make_dspin(0, 0, 50, 2, " bbl/min")
        self.cmt_pore = self._make_dspin(0, 0, 25, 2, " ppg")
        f2.addRow("Slurry yield (0=omit sacks):", self.cmt_yield)
        f2.addRow("Slurry density:", self.cmt_dens)
        f2.addRow("Spacer length:", self.cmt_spacer_len)
        f2.addRow("Spacer MW:", self.cmt_spacer_mw)
        f2.addRow("Lead length:", self.cmt_lead_len)
        f2.addRow("Lead MW:", self.cmt_lead_mw)
        f2.addRow("Tail length:", self.cmt_tail_len)
        f2.addRow("Tail MW:", self.cmt_tail_mw)
        f2.addRow("Shoe TVD (hydrostatic):", self.cmt_shoe_tvd)
        f2.addRow("Pump rate:", self.cmt_pump)
        f2.addRow("Pore EMW:", self.cmt_pore)

        cmt_calc = QPushButton("🔄 Calculate Cement Volumes")
        cmt_calc.setStyleSheet("background: #e67e22; color: white; font-weight: bold; padding: 8px; border-radius: 4px; border: none;")
        cmt_calc.clicked.connect(self._csg_calc_cement)
        f2.addRow(cmt_calc)

        cmt_save = QPushButton("💾 Save Calculation")
        cmt_save.setToolTip(
            "Persist this cement job-volume run as a reproducible historical "
            "record (inputs snapshot + full result)."
        )
        cmt_save.clicked.connect(self._cmt_save_calculation)
        f2.addRow(cmt_save)

        cmt_history = QPushButton("📜 Calculation History")
        cmt_history.setToolTip(
            "Browse, inspect and verify previously saved cement job-volume runs."
        )
        cmt_history.clicked.connect(self._cmt_open_history)
        f2.addRow(cmt_history)

        self.cmt_result = QTextEdit()
        self.cmt_result.setReadOnly(True)
        self.cmt_result.setMinimumHeight(200)
        self.cmt_result.setStyleSheet("font-family: Consolas; font-size: 11px; background: #1e1e2e; color: #ecf0f1;")
        f2.addRow(self.cmt_result)

        cv_layout.addWidget(g2)
        cv_layout.addStretch()
        inner_tabs.addTab(cv_tab, "🧱 Cement Volume")
        inner_tabs.addTab(self._create_balanced_plug_tab(), "🧯 Balanced Plug")

        # ===== Buoyancy =====
        bf_tab = QWidget()
        bf_layout = QVBoxLayout(bf_tab)

        g3 = QGroupBox("🌊 Buoyancy & Landing Load")
        f3 = QFormLayout(g3)
        self.bf_mw = self._make_wc_spin(200, 1, " pcf")
        self.bf_csg_wt = self._make_wc_spin(500, 1, " ppf")
        self.bf_csg_len = self._make_wc_spin(60000, 0, " ft")
        self.bf_friction = self._make_wc_spin(0.5, 3)
        f3.addRow("Mud Weight:", self.bf_mw)
        f3.addRow("Casing Weight:", self.bf_csg_wt)
        f3.addRow("Casing Length:", self.bf_csg_len)
        f3.addRow("Friction Factor:", self.bf_friction)

        bf_calc = QPushButton("🔄 Calculate")
        bf_calc.clicked.connect(self._csg_calc_landing)
        f3.addRow(bf_calc)

        self.bf_result = self._result_label("#1abc9c")
        self.bf_result.setText("NOT ASSESSED — enter casing and fluid measurements")
        f3.addRow("Results:", self.bf_result)

        bf_layout.addWidget(g3)
        bf_layout.addStretch()
        inner_tabs.addTab(bf_tab, "🌊 Buoyancy")

        return tab

    # ========== Casing/Cement Methods ==========

    _CSG_FIELDS = (("od_in", "csg_od", "OD"), ("id_in", "csg_id_calc", "ID"), ("wall_in", "csg_wall", "wall"),
                   ("weight_ppf", "csg_wt_ppf", "weight"), ("yield_psi", "csg_yield", "yield strength"))
    _CSG_REQUIRED = ("od_in", "id_in", "wall_in", "yield_psi")
    _CSG_MANUAL_SOURCE = "Source: values entered in this calculator (user)."

    def _csg_values(self) -> dict:
        return {key: getattr(self, attr).value() for key, attr, _label in self._CSG_FIELDS}

    def _csg_reset_origin(self) -> None:
        """M89: another well (or none) - an architecture origin no longer applies."""
        if getattr(self, "_csg_origin", None) is not None:
            self._csg_origin = None
            self._csg_last_run = None
        if hasattr(self, "csg_arch_string"):
            self.csg_arch_string.clear()
            self.csg_source_label.setText(self._CSG_MANUAL_SOURCE)

    def load_casing_from_architecture(self, string_name: Optional[str] = None) -> Optional[dict]:
        """M89: fill the casing inputs from the well's latest architecture revision (hash-checked)."""
        from core import well_architecture as wa

        well = getattr(self, "current_well_id", None)
        if getattr(self, "db", None) is None or not well:
            self.csg_source_label.setText("Select a well with a frozen architecture revision first.")
            return None
        try:
            revisions = wa.list_revisions(self.db, well)
            rev = wa.get_revision(self.db, revisions[0]["id"]) if revisions else None
        except (LookupError, wa.ArchitectureError) as exc:
            self.csg_source_label.setText(f"Architecture not loaded: {exc}")
            return None
        if rev is None:
            self.csg_source_label.setText("The selected well has no architecture revision "
                                          "(freeze one on W3b › Architecture).")
            return None
        names = [c["name"] for c in rev["components"] if c.get("kind") in wa.STRINGS and c.get("name")]
        wanted = string_name or self.csg_arch_string.currentText()
        self.csg_arch_string.blockSignals(True)
        self.csg_arch_string.clear()
        self.csg_arch_string.addItems(names)
        if wanted in names:
            self.csg_arch_string.setCurrentIndex(names.index(wanted))
        self.csg_arch_string.blockSignals(False)
        name = self.csg_arch_string.currentText()
        if not name:
            self.csg_source_label.setText(f"Architecture rev {rev['revision']} has no casing, liner or tubing string.")
            return None
        data = wa.casing_inputs(rev["components"], name)
        for key, attr, _label in self._CSG_FIELDS:
            value = data["values"][key]
            getattr(self, attr).setValue(value if value is not None else 0.0)   # 0 shown, recorded as unknown
        self._csg_origin = {
            "kind": "architecture", "well_id": well, "wellbore_id": rev.get("wellbore_id"),
            "architecture_revision_id": rev["id"], "architecture_revision": rev["revision"],
            "components_sha256": rev["components_sha256"], "string": name, "grade": data["values"]["grade"],
            "version": data["version"], "loaded": self._csg_values(), "provenance": dict(data["provenance"])}
        if data.get("tubular_reference"):          # M188: the library snapshot pinned by the architecture revision
            self._csg_origin["tubular_reference"] = data["tubular_reference"]
        self._csg_last_run = None
        unknown = [label for key, _attr, label in self._CSG_FIELDS if data["provenance"][key] == "unknown"]
        self.csg_source_label.setText(
            f"Source: architecture rev {rev['revision']}, {name}"
            + (f" (grade {data['values']['grade']})" if data["values"]["grade"] else "")
            + ". OD / ID / weight from the revision, wall derived as (OD - ID) / 2."
            + (f" Unknown: {', '.join(unknown)} - enter the value(s); they are recorded as user-entered."
               if unknown else ""))
        return self._csg_origin

    def load_casing_from_library(self, snapshot) -> Optional[dict]:
        """M188: fill the casing inputs from a tubular library snapshot; unavailable values stay unknown."""
        from core.engineering import reference_binding as rb

        try:
            binding = rb.make_binding(snapshot, rb.CASING_STRENGTH_FIELDS)
        except rb.BindingError as exc:
            self.csg_source_label.setText(f"Library item NOT USED — {exc}")
            return None
        values = rb.bound_values(binding)
        provenance = {}
        for key, attr, _label in self._CSG_FIELDS:
            if key in values:
                getattr(self, attr).setValue(float(values[key]))
                provenance[key] = "reference"
            elif key == "wall_in" and values.get("od_in") is not None and values.get("id_in") is not None \
                    and values["od_in"] > values["id_in"]:
                getattr(self, attr).setValue((values["od_in"] - values["id_in"]) / 2.0)
                provenance[key] = "derived"
            else:                                       # yield is never in the library; others may be unavailable
                getattr(self, attr).setValue(0.0)       # 0 shown, recorded as unknown
                provenance[key] = "unknown"
        snap = binding["snapshot"]
        self._csg_origin = {"kind": "reference", "well_id": None, "tubular_reference": binding,
                            "grade": snap["spec"].get("grade"), "loaded": self._csg_values(),
                            "provenance": provenance}
        self._csg_last_run = None
        unknown = [label for key, _attr, label in self._CSG_FIELDS if provenance[key] == "unknown"]
        self.csg_source_label.setText(
            f"Source: tubular library {snap['set_name']} v{snap['set_version']}, {snap['spec'].get('designation')}"
            + (f" (grade {snap['spec']['grade']})" if snap["spec"].get("grade") else "")
            + (". Wall derived as (OD - ID) / 2." if provenance["wall_in"] == "derived" else ".")
            + f" Unknown: {', '.join(unknown)} - enter the value(s); they are recorded as user-entered.")
        return self._csg_origin

    def _csg_lib_clicked(self, _checked=False):
        from dialogs.tubular_reference_dialog import TubularReferenceDialog

        if getattr(self, "db", None) is None:
            self.csg_source_label.setText("No database is open; the tubular library is unavailable.")
            return
        dialog = TubularReferenceDialog(self.db, self, component_type="CASING")
        try:
            if dialog.exec() and dialog.selected_snapshot:
                self.load_casing_from_library(dialog.selected_snapshot)
        finally:
            dialog.deleteLater()

    def csg_provenance(self) -> dict:
        """Origin of each casing input now: architecture / derived / preset / reference / user / unknown."""
        origin = getattr(self, "_csg_origin", None)
        if origin is not None and origin.get("well_id") not in (None, getattr(self, "current_well_id", None)):
            self._csg_reset_origin()
            origin = None
        current = self._csg_values()
        if origin is None:
            return {key: "user" for key in current}
        return {key: origin["provenance"][key] if abs(value - origin["loaded"][key]) <= 1e-12 else "user"
                for key, value in current.items()}

    @property
    def csg_case_provenance(self) -> dict:
        """M127: what a Casing Strength case records - the origin (architecture pin) and each field's origin."""
        origin = {k: v for k, v in (getattr(self, "_csg_origin", None) or {"kind": "user"}).items() if k != "loaded"}
        return {"origin": origin, "fields": self.csg_provenance()}

    @csg_case_provenance.setter
    def csg_case_provenance(self, value) -> None:
        self._csg_case_restored = value if isinstance(value, dict) else None

    def _csg_case_provenance_restored(self) -> None:
        """M127: a reopened case restores its origin; values typed later become \"user\" as on a fresh load."""
        restored = getattr(self, "_csg_case_restored", None) or {}
        origin, fields = dict(restored.get("origin") or {}), dict(restored.get("fields") or {})
        self._csg_last_run = None
        if origin.get("kind") not in ("architecture", "preset", "reference") or not fields or \
                origin.get("well_id") not in (None, getattr(self, "current_well_id", None)):
            self._csg_origin = None
            self.csg_source_label.setText(self._CSG_MANUAL_SOURCE)
            return
        self._csg_origin = {**origin, "loaded": self._csg_values(), "provenance": fields}
        if origin.get("kind") == "architecture":
            where = f"architecture rev {origin.get('architecture_revision')}, {origin.get('string')}"
        elif origin.get("kind") == "reference":
            snap = (origin.get("tubular_reference") or {}).get("snapshot") or {}
            where = (f"tubular library {snap.get('set_name')} v{snap.get('set_version')}, "
                     f"{(snap.get('spec') or {}).get('designation')}")
        else:
            from core.engineering import value_provenance as vp
            where = f"built-in preset table — {vp.PRESET_LABEL}"
        self.csg_source_label.setText(f"Source (restored case): {where}.")

    def _csg_arch_clicked(self, _checked=False):
        self.load_casing_from_architecture()

    def _csg_select_from_db(self):
        from dialogs.engineering_dialogs import AddCasingDialog
        dlg = AddCasingDialog(self)
        if dlg.exec():
            data = dlg.get_result()
            if data:
                self.csg_od.setValue(data.get('od', 0))
                self.csg_id_calc.setValue(data.get('id', 0))
                self.csg_wt_ppf.setValue(data.get('weight', 0))
                od = data.get('od', 0)
                id_ = data.get('id', 0)
                if od > 0 and id_ > 0:
                    self.csg_wall.setValue((od - id_) / 2)
                if data.get('burst'):
                    self.csg_burst_res.setText(f"{data['burst']:.0f} psi (preset ref)")
                if data.get('collapse'):
                    self.csg_collapse_res.setText(f"{data['collapse']:.0f} psi (preset ref)")
                provenance = {key: "preset" for key in ("od_in", "id_in", "wall_in", "weight_ppf")}
                provenance["yield_psi"] = "user"
                # M206: the case records which unverified table and entry the values came from (registry version).
                from core.engineering import value_provenance as vp
                self._csg_origin = {"kind": "preset", "well_id": None, "loaded": self._csg_values(),
                                    "provenance": provenance, "label": vp.PRESET_LABEL,
                                    "legacy_preset": data.get("legacy_preset")}
                self.csg_source_label.setText(f"Source: built-in preset table — {vp.PRESET_LABEL} (not manufacturer "
                                              "data, not a catalog); yield strength entered by the user.")

    # ========== M371 axial loads & wear ==========
    def mse_drilloff_dialog(self):
        """The M372 dialog: bit size from this page (0 = not entered); the page WOB/RPM/torque/ROP become the first
        step only when all four are entered."""
        from dialogs.mse_drilloff_dialog import MseDrillOffDialog

        first = {"wob_klbf": self.bit_wob.value() or None, "rpm": self.bit_rpm.value() or None,
                 "torque_ft_lbf": self.bit_tq.value() or None, "rop_ft_hr": self.bit_rop.value() or None}
        page = {"bit_diameter_in": self.bit_od.value() or None,
                "first_step": first if all(value is not None for value in first.values()) else None}
        return MseDrillOffDialog(page, db=getattr(self, "db", None),
                                 well_id=getattr(self, "current_well_id", None), parent=self)

    def _mse_drilloff_dialog(self, _checked=False):
        self.mse_drilloff_dialog().exec()

    def drilloff_fitted_dialog(self):
        """M423: the page WOB/RPM/ROP become the first step only when all three are entered (0 = not entered)."""
        from dialogs.engineering_service_dialog import drilloff_fitted_dialog

        first = {"wob_klbf": self.bit_wob.value() or None, "rpm": self.bit_rpm.value() or None,
                 "rop_ft_hr": self.bit_rop.value() or None}
        page = {"rows": [first]} if all(value is not None for value in first.values()) else {}
        return drilloff_fitted_dialog(page, db=getattr(self, "db", None),
                                      well_id=getattr(self, "current_well_id", None), parent=self)

    def _drilloff_fitted_dialog(self, _checked=False):
        self.drilloff_fitted_dialog().exec()

    def drilloff_robust_dialog(self):
        """M475: the page WOB/RPM/ROP become the first step only when all three are entered (0 = not entered); the
        WOB basis is never preset - the page WOB is a surface value only if the user says so."""
        from dialogs.engineering_service_dialog import drilloff_robust_dialog

        first = {"wob_klbf": self.bit_wob.value() or None, "rpm": self.bit_rpm.value() or None,
                 "rop_ft_hr": self.bit_rop.value() or None}
        page = {"rows": [first]} if all(value is not None for value in first.values()) else {}
        return drilloff_robust_dialog(page, db=getattr(self, "db", None),
                                      well_id=getattr(self, "current_well_id", None), parent=self)

    def _drilloff_robust_dialog(self, _checked=False):
        self.drilloff_robust_dialog().exec()

    def dull_grade_dialog(self):
        """M427: bit size from this page (0 = not entered); every grade field is typed or chosen by the user."""
        from dialogs.engineering_service_dialog import dull_grade_dialog

        page = {"bit_size_in": self.bit_od.value() or None}
        return dull_grade_dialog(page, db=getattr(self, "db", None),
                                 well_id=getattr(self, "current_well_id", None), parent=self)

    def _dull_grade_dialog(self, _checked=False):
        self.dull_grade_dialog().exec()

    def wc_volumetric_dialog(self):
        """The M373 TRAINING AID dialog: SICP and mud density (pcf) from the kill-sheet page (0 = not entered)."""
        from dialogs.well_control_volumetric_dialog import VolumetricMethodDialog

        page = {"sicp_psi": self.wc_sicp.value() or None, "mud_density_pcf": self.wc_mw.value() or None}
        return VolumetricMethodDialog(page, db=getattr(self, "db", None),
                                      well_id=getattr(self, "current_well_id", None), parent=self)

    def _wc_volumetric_dialog(self, _checked=False):
        self.wc_volumetric_dialog().exec()

    def csg_axial_loads_dialog(self):
        """The M371 dialog on a frozen copy of OD / ID / yield / axial tension from this page (0 = not entered)."""
        from dialogs.casing_axial_loads_dialog import CasingAxialLoadsDialog

        page = {"od_in": self.csg_od.value() or None, "id_in": self.csg_id_calc.value() or None,
                "yield_psi": self.csg_yield.value() or None, "base_axial_load_lbf": self.csg_axial.value() or None}
        return CasingAxialLoadsDialog(page, db=getattr(self, "db", None),
                                      well_id=getattr(self, "current_well_id", None), parent=self)

    def _csg_axial_loads_dialog(self, _checked=False):
        self.csg_axial_loads_dialog().exec()

    def _csg_calc_strength(self):
        from core.engineering.engines.casing import CasingEngine
        provenance = self.csg_provenance()
        unknown = [label for key, _attr, label in self._CSG_FIELDS
                   if key in self._CSG_REQUIRED and provenance[key] == "unknown"]
        if unknown:
            origin = self._csg_origin or {}
            self.csg_burst_res.setText(f"Not calculated: {', '.join(unknown)} unknown in architecture rev "
                                       f"{origin.get('architecture_revision')} - enter the value(s).")
            for label in (self.csg_collapse_res, self.csg_tensile_res, self.csg_combined_res, self.csg_vme_res):
                label.setText("")
            self._csg_last_run = None
            return
        axial = self.csg_axial.value() or None
        pi = self.csg_pi.value() or None
        pe = self.csg_pe.value() or None
        inputs = dict(
            od_in=self.csg_od.value(),
            id_in=self.csg_id_calc.value(),
            wall_in=self.csg_wall.value(),
            yield_psi=self.csg_yield.value(),
            internal_pressure_psi=pi,
            external_pressure_psi=pe,
            axial_tension_lbf=axial,
            connection_burst_psi=self.csg_conn_burst.value() or None,
            connection_collapse_psi=self.csg_conn_coll.value() or None,
            connection_tension_lbf=self.csg_conn_tens.value() or None,
        )
        r = CasingEngine.evaluate(**inputs)
        if not r.success:
            self.csg_burst_res.setText(f"❌ {r.error}")
            self.csg_collapse_res.setText("")
            self.csg_tensile_res.setText("")
            self.csg_combined_res.setText("")
            self.csg_vme_res.setText("")
            self._csg_last_run = None
            return
        # Cache the exact inputs + result of this successful run so it can be
        # persisted verbatim (the snapshot is built from these, not re-read from
        # widgets, so a later widget edit cannot alter a saved run).
        origin = {k: v for k, v in (self._csg_origin or {"kind": "user"}).items() if k != "loaded"}
        self._csg_last_run = {
            "inputs": inputs,
            "result_values": r.values,
            "method": CasingEngine.METHOD,
            "source": {**origin, "provenance": provenance},     # M89: origin of every input value
        }
        v = r.values
        self.csg_burst_res.setText(
            f"{v['burst_rating_psi']:,.0f} psi  (govern {v['governing_burst_psi']:,.0f})"
        )
        self.csg_collapse_res.setText(
            f"{v['collapse_rating_psi']:,.0f} psi  [{v.get('regime','')}]"
        )
        self.csg_tensile_res.setText(
            f"{v['pipe_body_yield_lbf']:,.0f} lbs ({v['pipe_body_yield_klbf']:,.0f} Klbs)"
        )
        fy = v.get("fyax_psi")
        comb = v.get("collapse_combined_psi")
        if comb is None:
            self.csg_combined_res.setText("--")
        elif fy is None:
            self.csg_combined_res.setText(
                f"{comb:,.0f} psi  fyax=n/a (no axial load supplied)"
            )
        else:
            self.csg_combined_res.setText(f"{comb:,.0f} psi  fyax={fy:,.0f} psi")
        bits = []
        if v.get("vme_psi") is not None:
            bits.append(f"VME {v['vme_psi']:,.0f} psi (u={v.get('vme_utilization', 0):.3f})")
        if v.get("burst_sf") is not None:
            bits.append(f"burst SF {v['burst_sf']}")
        if v.get("collapse_sf") is not None:
            bits.append(f"collapse SF {v['collapse_sf']}")
        if v.get("tension_sf") is not None:
            bits.append(f"tension SF {v['tension_sf']}")
        warn = "; ".join(r.warnings[:2]) if r.warnings else "PARTIAL pipe-body"
        self.csg_vme_res.setText((" | ".join(bits) + "\n" + warn) if bits else warn)

    def _casing_repo(self):
        """Lazily build the casing calculation-history repository (or None)."""
        if getattr(self, "db", None) is None:
            return None
        repo = getattr(self, "_csg_calc_repo", None)
        if repo is None:
            try:
                from core.repositories.casing_repository import (
                    CasingCalculationRepository,
                )
                repo = CasingCalculationRepository(self.db)
            except Exception:
                logger.exception("Could not build casing calculation repository")
                repo = None
            self._csg_calc_repo = repo
        return repo

    def _csg_save_calculation(self):
        """Persist the last successful casing run as a reproducible record."""
        run = getattr(self, "_csg_last_run", None)
        if not run:
            QMessageBox.information(
                self, "Save Calculation",
                "Run a Casing Strength calculation first (Calculate Casing "
                "Strength).")
            return
        repo = self._casing_repo()
        if repo is None:
            QMessageBox.warning(
                self, "Save Calculation",
                "No database is available, so calculations cannot be saved.")
            return
        source = run.get("source") or {}
        if source.get("kind") == "architecture" and source.get("well_id") != getattr(self, "current_well_id", None):
            QMessageBox.warning(
                self, "Save Calculation",
                "This run used the architecture of another well; recalculate for the selected well.")
            return
        label = "Casing Strength"
        if source.get("kind") == "architecture":
            label = f"Casing Strength - {source['string']} (arch rev {source['architecture_revision']})"
        try:
            calc_id = repo.save_run(
                inputs=run["inputs"],
                result_values=run["result_values"],
                method=run["method"],
                label=label,
                well_id=getattr(self, "current_well_id", None),
                source=source or None,
            )
        except Exception as exc:
            logger.exception("Failed to save casing calculation")
            QMessageBox.critical(self, "Save Calculation",
                                 f"Could not save calculation:\n{exc}")
            return
        v = run["result_values"]
        QMessageBox.information(
            self, "Calculation saved",
            f"Saved Casing Strength run #{calc_id}.\n"
            f"Burst {v.get('burst_rating_psi')} psi | "
            f"collapse {v.get('collapse_rating_psi')} psi.\n"
            f"{self._save_attribution_line()}"
            "Inputs and full result were stored for reproducibility.")

    def _csg_open_history(self):
        """Open the read-only casing calculation-history browser."""
        repo = self._casing_repo()
        if repo is None:
            QMessageBox.warning(
                self, "Calculation History",
                "No database is available, so calculation history cannot be "
                "opened.")
            return
        try:
            from dialogs.casing_history_dialog import CasingHistoryDialog
            from core.engineering.engines.casing import CasingEngine
            dlg = CasingHistoryDialog(
                repo, current_method=CasingEngine.METHOD, parent=self,
                well_id=self.current_well_id,
                well_label=self._current_well_label_text() or None)
            dlg.exec()
        except Exception as exc:
            logger.exception("Failed to open casing calculation history")
            QMessageBox.critical(self, "Calculation History",
                                 f"Could not open history:\n{exc}")

    def _csg_calc_cement(self):
        from core.engineering.engines.cement import CementEngine
        dens = self.cmt_dens.value() or None
        yield_v = self.cmt_yield.value() or None
        spacer_len = self.cmt_spacer_len.value() or None
        spacer_mw = self.cmt_spacer_mw.value() or None
        lead_len = self.cmt_lead_len.value() or None
        lead_mw = self.cmt_lead_mw.value() or None
        tail_len = self.cmt_tail_len.value() or None
        tail_mw = self.cmt_tail_mw.value() or None
        shoe_tvd = self.cmt_shoe_tvd.value() or None
        pump = self.cmt_pump.value() or None
        pore = self.cmt_pore.value() or None
        inputs = dict(
            hole_size_in=self.cmt_hole.value(),
            casing_od_in=self.cmt_csg.value(),
            open_hole_length_ft=self.cmt_len.value(),
            excess_pct=self.cmt_excess.value(),
            casing_id_in=self.cmt_csg_id.value() or None,
            shoe_track_ft=self.cmt_shoe_track.value(),
            slurry_density_ppg=dens,
            yield_ft3_sk=yield_v,
            spacer_length_ft=spacer_len,
            spacer_density_ppg=spacer_mw,
            lead_length_ft=lead_len,
            lead_density_ppg=lead_mw,
            tail_length_ft=tail_len,
            tail_density_ppg=tail_mw,
            tvd_column_ft=shoe_tvd,
            shoe_tvd_ft=shoe_tvd,
            tail_tvd_ft=shoe_tvd if tail_mw else None,
            pump_rate_bbl_min=pump,
            pore_emw_ppg=pore,
        )
        r = CementEngine.job_volumes(**inputs)
        if not r.success:
            self.cmt_result.setText(f"❌ {r.error}")
            self._cmt_last_run = None
            return
        # Cache the exact inputs + result of this successful run so it can be
        # persisted verbatim (the snapshot is built from these, not re-read from
        # widgets, so a later widget edit cannot alter a saved run).
        self._cmt_last_run = {
            "inputs": inputs,
            "result_values": r.values,
            "method": CementEngine.METHOD,
        }
        v = r.values
        sacks = v.get("sacks")
        sacks_s = f"{sacks:.0f}" if sacks is not None else "n/a (need yield)"
        hpsi = v.get("hydrostatic_psi")
        h_s = f"{hpsi:.0f} psi" if hpsi is not None else "n/a"
        pt = v.get("pump_time_min")
        pt_s = f"{pt:.1f} min" if pt is not None else "n/a"
        lead = v.get("lead") or {}
        tail = v.get("tail") or {}
        text = (
            "CEMENT JOB VOLUME / HYDROSTATIC WORKSHEET\n"
            f"Annulus: {v['annular_volume_bbl']:.2f} bbl ({v['annular_volume_cuft']:.1f} cuft)\n"
            f"With {v['excess_pct']}% excess: {v['annular_with_excess_bbl']:.2f} bbl\n"
            f"Shoe track: {v['shoe_track_volume_bbl']:.2f} bbl\n"
            f"Spacer: {v['spacer_volume_bbl']:.2f} bbl\n"
            f"Slurry: {v['slurry_volume_bbl']:.2f} bbl  sacks: {sacks_s}\n"
            f"Displacement: {self._fmt_optional(v.get('displacement_volume_bbl'), '.2f', ' bbl')}\n"
            f"Total pump: {v['total_pump_bbl']:.2f} bbl  time: {pt_s}\n"
            f"Hydrostatic: {h_s}\n"
            f"Lead: {lead.get('slurry_bbl', '--')} bbl  Tail: {tail.get('slurry_bbl', '--')} bbl\n"
            "NOT laboratory cement design (no UCA / thickening time / gas migration)."
        )
        self.cmt_result.setText(text)

    @staticmethod
    def _fmt_optional(value, spec: str, suffix: str = "") -> str:
        """A value or "n/a" - a missing quantity is never shown as zero."""
        return f"{value:{spec}}{suffix}" if isinstance(value, (int, float)) else "n/a"

    def _cement_repo(self):
        """Lazily build the cement calculation-history repository (or None)."""
        if getattr(self, "db", None) is None:
            return None
        repo = getattr(self, "_cmt_calc_repo", None)
        if repo is None:
            try:
                from core.repositories.cement_repository import (
                    CementCalculationRepository,
                )
                repo = CementCalculationRepository(self.db)
            except Exception:
                logger.exception("Could not build cement calculation repository")
                repo = None
            self._cmt_calc_repo = repo
        return repo

    # ========== Balanced plug (canonical: CementEngine.balanced_plug, M52) ==========
    def _create_balanced_plug_tab(self) -> QWidget:
        """Balanced cement plug volumetrics; oilfield units are explicit on every field."""
        tab = QWidget()
        lay = QVBoxLayout(tab)
        box = QGroupBox("🧯 Balanced cement plug (open-ended pipe at the plug bottom)")
        form = QFormLayout(box)
        self.plug_hole = self._make_dspin(8.75, 0, 50, 3, " in")
        self.plug_pipe_od = self._make_dspin(3.5, 0, 30, 3, " in")
        self.plug_pipe_id = self._make_dspin(2.764, 0, 30, 3, " in")
        self.plug_length = self._make_dspin(500, 0, 20000, 1, " ft")
        self.plug_bottom = self._make_dspin(9000, 0, 50000, 1, " ft MD")
        self.plug_excess = self._make_dspin(20, 0, 200, 1, " %")
        self.plug_spacer = self._make_dspin(10, 0, 1000, 2, " bbl")
        self.plug_under = self._make_dspin(0, 0, 100, 2, " bbl")
        self.plug_yield = self._make_dspin(0, 0, 10, 3, " ft³/sk")
        for label, widget in (("Hole size / casing ID:", self.plug_hole), ("Pipe OD:", self.plug_pipe_od),
                              ("Pipe ID:", self.plug_pipe_id), ("Plug length:", self.plug_length),
                              ("Plug bottom (pipe end):", self.plug_bottom), ("Excess:", self.plug_excess),
                              ("Spacer ahead:", self.plug_spacer), ("Under-displacement:", self.plug_under),
                              ("Slurry yield (0 = no sacks):", self.plug_yield)):
            form.addRow(label, widget)
        calc = QPushButton("🔄 Calculate Balanced Plug")
        calc.clicked.connect(self._plug_calculate)
        form.addRow(calc)
        save = QPushButton("💾 Save Calculation")
        save.setToolTip("Store inputs and full result in the cement calculation history (a new record).")
        save.clicked.connect(self._plug_save_calculation)
        form.addRow(save)
        self.plug_result = QTextEdit()
        self.plug_result.setReadOnly(True)
        self.plug_result.setMinimumHeight(220)
        self.plug_result.setLayoutDirection(Qt.LeftToRight)
        form.addRow(self.plug_result)
        lay.addWidget(box)
        lay.addStretch()
        self._plug_last_run = None
        return tab

    def _plug_inputs(self) -> dict:
        yield_value = self.plug_yield.value()
        return {"hole_size_in": self.plug_hole.value(), "pipe_od_in": self.plug_pipe_od.value(),
                "pipe_id_in": self.plug_pipe_id.value(), "plug_length_ft": self.plug_length.value(),
                "plug_bottom_md_ft": self.plug_bottom.value(), "excess_pct": self.plug_excess.value(),
                "spacer_ahead_bbl": self.plug_spacer.value(), "underdisplacement_bbl": self.plug_under.value(),
                "slurry_yield_ft3_sk": yield_value if yield_value > 0 else None}

    def _plug_calculate(self):
        from core.engineering.engines.cement import CementEngine
        inputs = self._plug_inputs()
        result = CementEngine.balanced_plug(**inputs)
        if not result.success:
            self._plug_last_run = None
            self.plug_result.setPlainText(f"NOT CALCULATED: {result.error or result.validation_status}")
            return result
        self._plug_last_run = {"inputs": inputs, "result_values": dict(result.values), "method": result.method}
        v = result.values
        lines = [f"Method: {result.method}   Scope: {result.scope} (static volumetrics, not a placement simulation)",
                 "",
                 f"Slurry volume            {v['slurry_volume_bbl']:.3f} bbl ({v['slurry_volume_ft3']:.2f} ft³)",
                 f"Sacks                    {v['sacks'] if 'sacks' in v else 'n/a (no yield entered)'}",
                 f"Column height, pipe in   {v['column_height_pipe_in_ft']:.2f} ft",
                 f"Top of cement, pipe in   {v['top_pipe_in_md_ft']:.2f} ft MD",
                 f"Top after pull (gauge)   {v['top_after_pull_gauge_md_ft']:.2f} ft MD",
                 f"Spacer behind            {v['spacer_behind_bbl']:.3f} bbl (spacer height {v['spacer_height_ft']:.2f} ft)",
                 f"Displacement             {v['displacement_bbl']:.3f} bbl",
                 "",
                 f"Capacities (bbl/ft): hole {v['hole_capacity_bbl_ft']}, pipe {v['pipe_capacity_bbl_ft']}, "
                 f"annulus {v['annular_capacity_bbl_ft']}",
                 "Formula: " + result.formula,
                 "Assumptions: " + "; ".join(result.assumptions)]
        lines += ["WARNING: " + w for w in result.warnings]
        lines.append("Source: " + result.metadata.get("source", ""))
        self.plug_result.setPlainText("\n".join(lines))
        return result

    def _plug_save_calculation(self):
        run = getattr(self, "_plug_last_run", None)
        if not run:
            QMessageBox.information(self, "Save Calculation", "Calculate the balanced plug first.")
            return None
        repo = self._cement_repo()
        if repo is None:
            QMessageBox.warning(self, "Save Calculation", "No database is available, so calculations cannot be saved.")
            return None
        try:
            calc_id = repo.save_run(inputs=run["inputs"], result_values=run["result_values"], method=run["method"],
                                    label="Balanced Plug", well_id=getattr(self, "current_well_id", None))
        except Exception as exc:
            logger.exception("Failed to save balanced plug calculation")
            QMessageBox.critical(self, "Save Calculation", f"Could not save calculation:\n{exc}")
            return None
        QMessageBox.information(self, "Calculation saved",
                                f"Saved Balanced Plug run #{calc_id}.\n{self._save_attribution_line()}"
                                "Inputs and full result were stored for reproducibility.")
        return calc_id

    def _cmt_save_calculation(self):
        """Persist the last successful cement run as a reproducible record."""
        run = getattr(self, "_cmt_last_run", None)
        if not run:
            QMessageBox.information(
                self, "Save Calculation",
                "Run a Cement Volume calculation first (Calculate Cement "
                "Volumes).")
            return
        repo = self._cement_repo()
        if repo is None:
            QMessageBox.warning(
                self, "Save Calculation",
                "No database is available, so calculations cannot be saved.")
            return
        try:
            calc_id = repo.save_run(
                inputs=run["inputs"],
                result_values=run["result_values"],
                method=run["method"],
                label="Cement Job Volume",
                well_id=getattr(self, "current_well_id", None),
            )
        except Exception as exc:
            logger.exception("Failed to save cement calculation")
            QMessageBox.critical(self, "Save Calculation",
                                 f"Could not save calculation:\n{exc}")
            return
        v = run["result_values"]
        sacks = v.get("sacks")
        sacks_s = f"{sacks:.0f}" if sacks is not None else "n/a"
        QMessageBox.information(
            self, "Calculation saved",
            f"Saved Cement Job Volume run #{calc_id}.\n"
            f"Slurry {v.get('slurry_volume_bbl')} bbl | sacks {sacks_s}.\n"
            f"{self._save_attribution_line()}"
            "Inputs and full result were stored for reproducibility.")

    def _cmt_open_history(self):
        """Open the read-only cement calculation-history browser."""
        repo = self._cement_repo()
        if repo is None:
            QMessageBox.warning(
                self, "Calculation History",
                "No database is available, so calculation history cannot be "
                "opened.")
            return
        try:
            from dialogs.cement_history_dialog import CementHistoryDialog
            from core.engineering.engines.cement import CementEngine
            dlg = CementHistoryDialog(
                repo, current_method=CementEngine.METHOD, parent=self,
                well_id=self.current_well_id,
                well_label=self._current_well_label_text() or None)
            dlg.exec()
        except Exception as exc:
            logger.exception("Failed to open cement calculation history")
            QMessageBox.critical(self, "Calculation History",
                                 f"Could not open history:\n{exc}")

    def _csg_calc_landing(self):
        bf_result = self.engine.calc_buoyancy_factor_result(self._wc_value(self.bf_mw))
        if not bf_result.success:
            self.bf_result.setText(self.engine.format_screening_result(bf_result))
            self.bf_result.setToolTip(self.engine._screening_tooltip(bf_result))
            return

        result = self.engine.calc_casing_landing_load_result(
            self._wc_value(self.bf_csg_wt),
            self._wc_value(self.bf_csg_len),
            bf_result.value,
            self._wc_value(self.bf_friction),
        )
        if not result.success:
            self.bf_result.setText(self.engine.format_screening_result(result))
            self.bf_result.setToolTip(
                self.engine._screening_tooltip(bf_result) + "\n" +
                self.engine._screening_tooltip(result)
            )
            return

        values = result.values
        self.bf_result.setText(
            f"SCREENING — Buoyancy Factor: {bf_result.value:.4f}\n"
            f"Air Weight: {values['total_air_weight_lbs']:,.0f} lbs\n"
            f"Buoyant Weight: {values['buoyed_weight_lbs']:,.0f} lbs\n"
            f"Hook Load: {values['hook_load_lbs']:,.0f} lbs "
            f"({result.value:,.3f} klbf)"
        )
        self.bf_result.setToolTip(
            self.engine._screening_tooltip(bf_result) + "\n" +
            self.engine._screening_tooltip(result)
        )
        
    # ==================== Well Control Tab ====================
    def _create_well_control_tab(self) -> QWidget:
        """تب Well Control - حرفه‌ای"""
        self.wc_pipes = []
        tab, container, layout = self._make_scroll_tab()

        inner_tabs = QTabWidget()
        layout.addWidget(inner_tabs)

        # ===== Kill Sheet =====
        ks_tab = QWidget()
        ks_scroll = QScrollArea()
        ks_scroll.setWidgetResizable(True)
        ks_container = QWidget()
        ks_layout = QVBoxLayout(ks_container)
        # M76: the kill sheet is a TRAINING AID; the label travels with the page, not only with history
        self.wc_training_notice = QLabel(
            "TRAINING AID - not an operational kill sheet. Verify every value against the rig's "
            "approved well-control procedure and a certified well-control calculation.")
        self.wc_training_notice.setWordWrap(True)
        self.wc_training_notice.setStyleSheet("color: #e67e22; font-weight: bold;")
        ks_layout.addWidget(self.wc_training_notice)

        # Well Info
        g_well = QGroupBox("🛢️ Well Information")
        wf = QFormLayout(g_well)
        self.wc_well_type = QComboBox()
        self.wc_well_type.addItems(["Vertical", "Directional", "Horizontal"])
        self.wc_tvd = self._make_wc_spin(20000, 0, " m")
        self.wc_md = self._make_wc_spin(20000, 0, " m")
        self.wc_shoe_tvd = self._make_wc_spin(20000, 0, " m")
        self.wc_shoe_md = self._make_wc_spin(20000, 0, " m")
        self.wc_hole_size = self._make_wc_spin(50, 3, " in")
        self.wc_last_csg = self._make_wc_spin(50, 3, " in OD")
        self.wc_last_csg_id = self._make_wc_spin(50, 3, " in ID")
        wf.addRow("Well Type:", self.wc_well_type)
        wf.addRow("TVD:", self.wc_tvd)
        wf.addRow("MD (Bit Depth):", self.wc_md)
        wf.addRow("Shoe TVD:", self.wc_shoe_tvd)
        wf.addRow("Shoe MD:", self.wc_shoe_md)
        wf.addRow("Hole Size:", self.wc_hole_size)
        wf.addRow("Last CSG OD:", self.wc_last_csg)
        wf.addRow("Last CSG ID:", self.wc_last_csg_id)
        ks_layout.addWidget(g_well)

        # Drill String
        g_ds = QGroupBox("🔩 Drill String")
        ds_lay = QVBoxLayout(g_ds)
        ds_btns = QHBoxLayout()
        add_ds = QPushButton("➕ Add Component")
        add_ds.setStyleSheet("background: #27ae60; color: white; padding: 4px 10px; border-radius: 3px; border: none;")
        add_ds.clicked.connect(self._wc_add_pipe)
        edit_ds = QPushButton("✏️")
        edit_ds.setFixedWidth(30)
        edit_ds.clicked.connect(self._wc_edit_pipe)
        rem_ds = QPushButton("🗑️")
        rem_ds.setFixedWidth(30)
        rem_ds.clicked.connect(self._wc_rem_pipe)
        ds_btns.addWidget(add_ds)
        ds_btns.addWidget(edit_ds)
        ds_btns.addWidget(rem_ds)
        ds_btns.addStretch()
        ds_lay.addLayout(ds_btns)

        self.wc_pipe_table = QTableWidget(0, 6)
        self.wc_pipe_table.setHorizontalHeaderLabels(["Type", "OD", "ID", "Len(m)", "Cap(bbl/m)", "Vol(bbl)"])
        self.wc_pipe_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.wc_pipe_table.setMaximumHeight(140)
        self.wc_pipe_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.wc_pipe_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.wc_pipe_table.doubleClicked.connect(self._wc_edit_pipe)
        ds_lay.addWidget(self.wc_pipe_table)

        self.wc_string_summary = QLabel(
            "String: NOT ASSESSED | Annular: NOT ASSESSED "
            "(drill-string geometry not recorded)"
        )
        self.wc_string_summary.setToolTip(
            "Pipe program order is interpreted surface-to-bit. Confirm the row order before using calculated volumes."
        )
        self.wc_string_summary.setStyleSheet("font-weight: bold; color: #3498db; padding: 3px;")
        ds_lay.addWidget(self.wc_string_summary)
        ks_layout.addWidget(g_ds)

        # Mud & Kick Data
        g_mud = QGroupBox("🧪 Mud & Kick Data")
        mf = QFormLayout(g_mud)
        self.wc_mw = self._make_wc_spin(200, 1, " pcf")
        self.wc_frac = self._make_wc_spin(2, 3, " psi/ft")
        self.wc_sidpp = self._make_wc_spin(10000, 0, " psi")
        self.wc_sicp = self._make_wc_spin(10000, 0, " psi")
        self.wc_pit_gain = self._make_wc_spin(500, 0, " bbl")
        mf.addRow("Current MW:", self.wc_mw)
        mf.addRow("Frac Gradient:", self.wc_frac)
        mf.addRow("SIDPP:", self.wc_sidpp)
        mf.addRow("SICP:", self.wc_sicp)
        mf.addRow("Pit Gain:", self.wc_pit_gain)
        ks_layout.addWidget(g_mud)

        # Pump Data
        g_pump = QGroupBox("💧 Pump & SCR Data")
        pf = QFormLayout(g_pump)
        self.wc_scr1 = self._make_wc_spin(5000, 0, " psi @ SCR")
        self.wc_scr1_spm = self._make_wc_spin(200, 0, " spm")
        self.wc_scr2 = self._make_wc_spin(5000, 0, " psi @ SCR")
        self.wc_scr2_spm = self._make_wc_spin(200, 0, " spm")
        self.wc_pump_output = self._make_wc_spin(1, 5, " bbl/stk")
        pf.addRow("SCR #1 Pressure:", self.wc_scr1)
        pf.addRow("SCR #1 SPM:", self.wc_scr1_spm)
        pf.addRow("SCR #2 Pressure:", self.wc_scr2)
        pf.addRow("SCR #2 SPM:", self.wc_scr2_spm)
        pf.addRow("Pump Output:", self.wc_pump_output)
        ks_layout.addWidget(g_pump)

        # Method
        g_method = QGroupBox("⚙️ Kill Method")
        ml = QHBoxLayout(g_method)
        self.wc_driller = QRadioButton("Driller's Method")
        self.wc_ww = QRadioButton("Wait & Weight")
        self.wc_driller.setChecked(True)
        ml.addWidget(self.wc_driller)
        ml.addWidget(self.wc_ww)
        ks_layout.addWidget(g_method)

        # Calculate
        calc_btn = QPushButton("🛡️ Calculate Complete Kill Sheet")
        calc_btn.setStyleSheet("background: #e74c3c; color: white; font-weight: bold; padding: 12px; border-radius: 5px; border: none; font-size: 14px;")
        calc_btn.clicked.connect(self._wc_calc_kill)
        ks_layout.addWidget(calc_btn)

        # Save / History (calculation #4 persistence)
        wc_persist_row = QHBoxLayout()
        wc_save = QPushButton("💾 Save Calculation")
        wc_save.clicked.connect(self._wc_save_calculation)
        wc_persist_row.addWidget(wc_save)
        wc_history = QPushButton("📜 Calculation History")
        wc_history.clicked.connect(self._wc_open_history)
        wc_persist_row.addWidget(wc_history)
        self.wc_volumetric_btn = QPushButton("🫧 Volumetric method (TRAINING AID)…")
        self.wc_volumetric_btn.setObjectName("wc_volumetric_btn")
        self.wc_volumetric_btn.setToolTip("M373: volumetric-method bleed schedule and gas-migration rate. TRAINING AID "
                                          "- NOT FOR OPERATIONAL WELL CONTROL (P11).")
        self.wc_volumetric_btn.clicked.connect(self._wc_volumetric_dialog)
        wc_persist_row.addWidget(self.wc_volumetric_btn)
        ks_layout.addLayout(wc_persist_row)

        # Results
        self.wc_result = QTextEdit()
        self.wc_result.setReadOnly(True)
        self.wc_result.setMinimumHeight(400)
        self.wc_result.setStyleSheet("font-family: Consolas; font-size: 11px; background: #1e1e2e; color: #ecf0f1;")
        ks_layout.addWidget(self.wc_result)

        for widget in (
            self.wc_tvd, self.wc_md, self.wc_shoe_tvd, self.wc_shoe_md,
            self.wc_hole_size, self.wc_last_csg, self.wc_last_csg_id,
            self.wc_mw, self.wc_frac, self.wc_sidpp, self.wc_sicp,
            self.wc_pit_gain, self.wc_scr1, self.wc_scr1_spm,
            self.wc_scr2, self.wc_scr2_spm, self.wc_pump_output,
        ):
            widget.valueChanged.connect(self._wc_invalidate_kill_result)
        self.wc_well_type.currentTextChanged.connect(self._wc_invalidate_kill_result)
        for widget in (self.wc_md, self.wc_shoe_md, self.wc_hole_size, self.wc_last_csg_id):
            widget.valueChanged.connect(self._wc_geometry_preview_changed)
        self.wc_driller.toggled.connect(self._wc_invalidate_kill_result)
        self.wc_ww.toggled.connect(self._wc_invalidate_kill_result)

        ks_scroll.setWidget(ks_container)
        ks_tab_layout = QVBoxLayout(ks_tab)
        ks_tab_layout.setContentsMargins(0, 0, 0, 0)
        ks_tab_layout.addWidget(ks_scroll)
        inner_tabs.addTab(ks_tab, "🛡️ Kill Sheet")

        # ===== Choke Schedule =====
        cs_tab = QWidget()
        cs_layout = QVBoxLayout(cs_tab)

        # M128 (D43): these are drill-pipe pressures the choke is adjusted to hold - not choke pressures
        g_cs = QGroupBox("📋 Drill-pipe pressure schedule (kill mud to the bit)")
        cs_form = QFormLayout(g_cs)
        cs_note = QLabel("WORKSHEET of the entered values: drill-pipe (standpipe) circulating pressure to hold "
                         "with the choke while kill mud is pumped to the bit, linear from ICP to FCP (Wait and "
                         "Weight); from the bit to surface FCP is held. Not a kill procedure.")
        cs_note.setWordWrap(True)
        cs_form.addRow(cs_note)
        self.cs_icp = self._make_dspin(0, 0, 10000, 0, " psi")          # M128: never seeded
        self.cs_fcp = self._make_dspin(0, 0, 10000, 0, " psi")
        self.cs_strokes = self._make_dspin(0, 0, 100000, 0, " strokes")
        self.cs_pump_output = self._make_dspin(0, 0, 1, 4, " bbl/stk")
        for spin in (self.cs_icp, self.cs_fcp, self.cs_strokes, self.cs_pump_output):
            spin.setSpecialValueText("Not entered")
        self.cs_intervals = QSpinBox()
        self.cs_intervals.setRange(5, 20)
        self.cs_intervals.setValue(10)
        cs_form.addRow("ICP:", self.cs_icp)
        cs_form.addRow("FCP:", self.cs_fcp)
        cs_form.addRow("Strokes to Bit:", self.cs_strokes)
        cs_form.addRow("Intervals:", self.cs_intervals)
        cs_form.addRow("Pump output (volume column):", self.cs_pump_output)

        cs_calc = QPushButton("🔄 Generate Schedule")
        cs_calc.setStyleSheet("background: #3498db; color: white; font-weight: bold; padding: 8px; border-radius: 4px; border: none;")
        cs_calc.clicked.connect(self._wc_calc_choke)
        cs_form.addRow(cs_calc)
        self.cs_result = self._result_label("#2c3e50")
        cs_form.addRow("Schedule:", self.cs_result)
        self.cs_status = QLabel("")            # M128: NOT ASSESSED reasons stay out of the captured result
        self.cs_status.setWordWrap(True)
        self.cs_status.setStyleSheet("color: #c0392b;")
        cs_form.addRow(self.cs_status)
        cs_layout.addWidget(g_cs)

        self.cs_table = QTableWidget(0, 4)
        self.cs_table.setHorizontalHeaderLabels(["Strokes", "Drill-pipe pressure (psi)", "% to bit",
                                                 "Cum. volume (bbl)"])
        self.cs_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.cs_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.cs_table.setAlternatingRowColors(True)
        cs_layout.addWidget(self.cs_table)

        inner_tabs.addTab(cs_tab, "📋 Choke Schedule")

        # ===== Hydrostatic & FP =====
        hp_tab = QWidget()
        hp_layout = QVBoxLayout(hp_tab)

        g_hp = QGroupBox("📊 Hydrostatic & Formation Pressure")
        hp_form = QFormLayout(g_hp)
        self.hp_mw = self._make_dspin(90, 0, 200, 1, " pcf")
        self.hp_tvd = self._make_dspin(3000, 0, 20000, 0, " m")
        self.hp_sidpp = self._make_dspin(0, 0, 10000, 0, " psi")
        hp_form.addRow("Mud Weight:", self.hp_mw)
        hp_form.addRow("TVD:", self.hp_tvd)
        hp_form.addRow("SIDPP:", self.hp_sidpp)

        hp_calc = QPushButton("🔄 Calculate")
        hp_calc.clicked.connect(self._wc_calc_hp)
        hp_form.addRow(hp_calc)

        self.hp_result = QTextEdit()
        self.hp_result.setReadOnly(True)
        self.hp_result.setMaximumHeight(200)
        self.hp_result.setStyleSheet("font-family: Consolas; background: #f8f9fa;")
        hp_form.addRow(self.hp_result)
        hp_layout.addWidget(g_hp)
        hp_layout.addStretch()
        inner_tabs.addTab(hp_tab, "📊 HP & FP")

        # ===== Kick Tolerance =====
        kt_tab = QWidget()
        kt_layout = QVBoxLayout(kt_tab)

        g_kt = QGroupBox("🔄 Kick Tolerance")
        kt_form = QFormLayout(g_kt)
        self.kt_frac = self._make_dspin(13.5, 0, 25, 2, " ppg")
        self.kt_mw = self._make_dspin(10.0, 0, 25, 2, " ppg")
        self.kt_tvd = self._make_dspin(10000, 0, 60000, 0, " ft")
        self.kt_shoe = self._make_dspin(8000, 0, 60000, 0, " ft")
        self.kt_influx_g = self._make_dspin(0.1, 0, 1, 3, " psi/ft")
        self.kt_ann_cap = self._make_dspin(0.0459, 0, 5, 4, " bbl/ft")
        self.kt_form_emw = self._make_dspin(0, 0, 25, 2, " ppg")
        kt_form.addRow("Frac MW:", self.kt_frac)
        kt_form.addRow("Current MW:", self.kt_mw)
        kt_form.addRow("TVD:", self.kt_tvd)
        kt_form.addRow("Shoe TVD:", self.kt_shoe)
        kt_form.addRow("Influx gradient:", self.kt_influx_g)
        kt_form.addRow("Ann. cap DP/OH:", self.kt_ann_cap)
        kt_form.addRow("Formation EMW (0=omit):", self.kt_form_emw)

        kt_calc = QPushButton("🔄 Calculate")
        kt_calc.clicked.connect(self._wc_calc_kt)
        kt_form.addRow(kt_calc)

        self.kt_result = self._result_label("#9b59b6")
        kt_form.addRow("Result:", self.kt_result)

        g_tm = QGroupBox("Trip Margin")
        tm_form = QFormLayout(g_tm)
        self.tm_mw = self._make_dspin(12.0, 0, 25, 2, " ppg")
        self.tm_form = self._make_dspin(11.5, 0, 25, 2, " ppg")
        self.tm_tvd = self._make_dspin(10000, 0, 60000, 0, " ft")
        self.tm_swab = self._make_dspin(0, 0, 5000, 0, " psi")
        tm_form.addRow("Current MW:", self.tm_mw)
        tm_form.addRow("Pore EMW:", self.tm_form)
        tm_form.addRow("TVD:", self.tm_tvd)
        tm_form.addRow("Swab pressure (opt):", self.tm_swab)
        tm_calc = QPushButton("🔄 Calculate Trip Margin")
        tm_calc.clicked.connect(self._wc_calc_trip_margin)
        tm_form.addRow(tm_calc)
        self.tm_result = self._result_label("#16a085")
        tm_form.addRow("Result:", self.tm_result)

        kt_layout.addWidget(g_kt)
        kt_layout.addWidget(g_tm)
        kt_layout.addStretch()
        inner_tabs.addTab(kt_tab, "🔄 Kick Tolerance")

        # ===== Pore Pressure & Fracture Gradient =====
        pp_tab = QWidget()
        pp_layout = QVBoxLayout(pp_tab)

        g_ef = QGroupBox("⛰️ Eaton Fracture Gradient (1969)")
        ef_form = QFormLayout(g_ef)
        self.pp_obg = self._make_dspin(0.95, 0.5, 2.0, 3, " psi/ft")
        self.pp_ppg_grad = self._make_dspin(0.52, 0.2, 1.5, 3, " psi/ft")
        self.pp_nu = self._make_dspin(0.25, 0.1, 0.49, 2, "")
        ef_form.addRow("Overburden gradient:", self.pp_obg)
        ef_form.addRow("Pore pressure gradient:", self.pp_ppg_grad)
        ef_form.addRow("Poisson's ratio:", self.pp_nu)
        ef_calc = QPushButton("🔄 FG = (ν/(1−ν))·(OBG−PPG) + PPG")
        ef_calc.setStyleSheet("background: #8e44ad; color: white; font-weight: bold; padding: 6px; border-radius: 4px; border: none;")
        ef_calc.clicked.connect(self._wc_calc_eaton)
        ef_form.addRow(ef_calc)
        self.pp_eaton_res = self._result_label("#8e44ad")
        ef_form.addRow("Fracture gradient:", self.pp_eaton_res)
        pp_layout.addWidget(g_ef)

        g_if = QGroupBox("💨 Influx Type (SICP / SIDPP / Pit Gain)")
        if_form = QFormLayout(g_if)
        self.pp_sicp = self._make_dspin(300, 0, 10000, 0, " psi")
        self.pp_sidpp = self._make_dspin(200, 0, 10000, 0, " psi")
        self.pp_ann_cap = self._make_dspin(0.0459, 0, 5, 4, " bbl/ft")
        self.pp_gain = self._make_dspin(10, 0, 500, 0, " bbl")
        if_form.addRow("SICP:", self.pp_sicp)
        if_form.addRow("SIDPP:", self.pp_sidpp)
        if_form.addRow("Annular capacity (open hole):", self.pp_ann_cap)
        if_form.addRow("Pit gain:", self.pp_gain)
        if_calc = QPushButton("🔄 Classify Influx")
        if_calc.setStyleSheet("background: #c0392b; color: white; font-weight: bold; padding: 6px; border-radius: 4px; border: none;")
        if_calc.clicked.connect(self._wc_calc_influx_type)
        if_form.addRow(if_calc)
        self.pp_influx_res = self._result_label("#c0392b")
        if_form.addRow("Influx:", self.pp_influx_res)
        pp_layout.addWidget(g_if)

        g_de = QGroupBox("📈 d-Exponent & dc (Pore-Pressure Trend)")
        de_form = QFormLayout(g_de)
        self.pp_rop = self._make_dspin(30, 0, 500, 1, " ft/hr")
        self.pp_rpm = self._make_dspin(80, 0, 300, 0, " rpm")
        self.pp_wob = self._make_dspin(25000, 0, 150000, 0, " lbf")
        self.pp_bit = self._make_dspin(8.5, 3, 26, 2, " in")
        self.pp_mw = self._make_dspin(12.0, 0, 25, 2, " ppg")
        self.pp_mw_n = self._make_dspin(8.6, 0, 25, 2, " ppg")
        de_form.addRow("ROP:", self.pp_rop)
        de_form.addRow("RPM:", self.pp_rpm)
        de_form.addRow("WOB:", self.pp_wob)
        de_form.addRow("Bit size:", self.pp_bit)
        de_form.addRow("Actual MW:", self.pp_mw)
        de_form.addRow("Normal MW:", self.pp_mw_n)
        de_calc = QPushButton("🔄 d = log10(ROP/60·RPM) / log10(12·WOB/1000·D)")
        de_calc.setStyleSheet("background: #2c3e50; color: white; font-weight: bold; padding: 6px; border-radius: 4px; border: none;")
        de_calc.clicked.connect(self._wc_calc_d_exp)
        de_form.addRow(de_calc)
        self.pp_d_res = self._result_label("#2c3e50")
        de_form.addRow("d / dc:", self.pp_d_res)
        pp_layout.addWidget(g_de)

        pp_layout.addStretch()
        inner_tabs.addTab(pp_tab, "📈 Pore Press & FG")

        return tab

    def _wc_add_pipe(self):
        from dialogs.engineering_dialogs import AddPipeDialog
        dlg = AddPipeDialog(self)
        if dlg.exec():
            data = dlg.get_result()
            if data:
                self.wc_pipes.append(data)
                self._wc_refresh_pipe_table()

    def _wc_edit_pipe(self):
        row = self.wc_pipe_table.currentRow()
        if 0 <= row < len(self.wc_pipes):
            from dialogs.engineering_dialogs import AddPipeDialog
            dlg = AddPipeDialog(self, edit_data=self.wc_pipes[row])
            if dlg.exec():
                data = dlg.get_result()
                if data:
                    self.wc_pipes[row] = data
                    self._wc_refresh_pipe_table()

    def _wc_rem_pipe(self):
        row = self.wc_pipe_table.currentRow()
        if 0 <= row < len(self.wc_pipes):
            self.wc_pipes.pop(row)
            self._wc_refresh_pipe_table()

    def _wc_geometry_preview_changed(self, *_args):
        """Refresh the separate volume preview as geometry changes."""
        self._wc_refresh_pipe_table()

    def _wc_invalidate_kill_result(self, *_args):
        """Clear calculated/exportable kill-sheet output after any input edit."""
        self._wc_last_kill_inputs = None
        self._wc_last_kill_result = None
        if hasattr(self, "wc_result"):
            self.wc_result.setText("Not assessed: inputs changed; recalculate the kill sheet.")

    def _wc_refresh_pipe_table(self):
        self._wc_invalidate_kill_result()
        from core.hydraulics_engine import AdvancedHydraulicsEngine as A
        self.wc_pipe_table.setRowCount(0)
        total_string = 0.0
        total_ann = 0.0
        pipe_top_m = 0.0
        csg_id = self._wc_value(self.wc_last_csg_id)
        hole = self._wc_value(self.wc_hole_size)
        shoe_md = self._wc_value(self.wc_shoe_md)
        measured_depth = self._wc_value(self.wc_md)
        program_length = sum(float(p.get("length", 0) or 0) for p in self.wc_pipes)
        program_complete = (
            bool(self.wc_pipes) and measured_depth is not None
            and abs(program_length - measured_depth) <= 0.3048
        )
        ann_known = (
            program_complete and csg_id is not None and hole is not None
            and shoe_md is not None and measured_depth is not None
            and 0 <= shoe_md <= measured_depth
        )
        if not self.wc_pipes:
            self.wc_string_summary.setText(
                "String: NOT ASSESSED | Annular: NOT ASSESSED | Total: NOT ASSESSED "
                "(drill-string geometry not recorded)"
            )
            return

        for p in self.wc_pipes:
            row = self.wc_pipe_table.rowCount()
            self.wc_pipe_table.insertRow(row)
            od = float(p.get("od", 0) or 0)
            id_ = float(p.get("id", 0) or 0)
            length_m = float(p.get("length", 0) or 0)
            capacity_bbl_m = A.calc_pipe_capacity_bbl_ft(id_) * 3.28084 if id_ > 0 else 0.0
            volume_bbl = capacity_bbl_m * length_m
            total_string += volume_bbl

            self.wc_pipe_table.setItem(row, 0, QTableWidgetItem(p.get("type", "")))
            self.wc_pipe_table.setItem(row, 1, QTableWidgetItem(f"{od:.3f}\""))
            self.wc_pipe_table.setItem(row, 2, QTableWidgetItem(f"{id_:.3f}\""))
            self.wc_pipe_table.setItem(row, 3, QTableWidgetItem(f"{length_m:.1f}"))
            self.wc_pipe_table.setItem(row, 4, QTableWidgetItem(f"{capacity_bbl_m:.5f}"))
            vol_item = QTableWidgetItem(f"{volume_bbl:.2f}")
            vol_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.wc_pipe_table.setItem(row, 5, vol_item)

            if ann_known:
                pipe_bottom_m = pipe_top_m + length_m
                cased_length_m = max(0.0, min(pipe_bottom_m, shoe_md) - pipe_top_m)
                open_length_m = max(0.0, pipe_bottom_m - max(pipe_top_m, shoe_md))
                for ann_id, zone_length_m in ((csg_id, cased_length_m), (hole, open_length_m)):
                    if zone_length_m <= 0:
                        continue
                    if ann_id <= od:
                        ann_known = False
                        break
                    total_ann += (
                        A.calc_annular_capacity_bbl_ft(ann_id, od)
                        * 3.28084 * zone_length_m
                    )
            pipe_top_m += length_m

        if program_complete:
            string_text = f"String: {total_string:.2f} bbl"
        else:
            string_text = "String: NOT ASSESSED (pipe program does not match measured depth)"
        if ann_known:
            self.wc_string_summary.setText(
                f"{string_text} | Annular: {total_ann:.2f} bbl | "
                f"Total: {total_string + total_ann:.2f} bbl"
            )
        else:
            self.wc_string_summary.setText(
                f"{string_text} | Annular: NOT ASSESSED "
                "(requires complete pipe program, casing ID, hole size, and shoe MD)"
            )
    
    # ========== Well Control Methods ==========

    def _wc_calc_kill(self):
        # Canonical, Qt-free input boundary + composite computation (mission 7).
        # The handler now ONLY reads widgets and renders text; every unit
        # conversion, volume/stroke/ICP/FCP/schedule computation and engine call
        # lives in core.engineering.well_control_kill_sheet (single owner of unit
        # conversion, deterministic, snapshot-ready). No formula changed.
        from core.engineering.well_control_kill_sheet import (
            build_canonical_kill_sheet_inputs,
            compute_kill_sheet,
        )
        from core.text_utils import fmt_num

        # Invalidate before reading widgets so exceptions cannot leave a stale
        # result eligible for display, export, or persistence.
        self._wc_last_kill_inputs = None
        self._wc_last_kill_result = None
        self.wc_result.setText("Not assessed: calculation pending.")
        method = "Driller's" if self.wc_driller.isChecked() else "Wait & Weight"
        inp = build_canonical_kill_sheet_inputs(
            tvd_m=self._wc_value(self.wc_tvd),
            md_m=self._wc_value(self.wc_md),
            shoe_tvd_m=self._wc_value(self.wc_shoe_tvd),
            shoe_md_m=self._wc_value(self.wc_shoe_md),
            hole_size_in=self._wc_value(self.wc_hole_size),
            casing_id_in=self._wc_value(self.wc_last_csg_id),
            casing_od_in=self._wc_value(self.wc_last_csg),
            mw_pcf=self._wc_value(self.wc_mw),
            frac_gradient_psi_ft=self._wc_value(self.wc_frac),
            sidpp_psi=self._wc_value(self.wc_sidpp),
            sicp_psi=self._wc_value(self.wc_sicp),
            pit_gain_bbl=self._wc_value(self.wc_pit_gain),
            scr1_psi=self._wc_value(self.wc_scr1),
            scr1_spm=self._wc_value(self.wc_scr1_spm),
            scr2_psi=self._wc_value(self.wc_scr2),
            scr2_spm=self._wc_value(self.wc_scr2_spm),
            pump_output_bbl_stk=self._wc_value(self.wc_pump_output),
            method=method,
            well_type=self.wc_well_type.currentText(),
            pipes_m=self.wc_pipes,
        )
        self._wc_last_kill_inputs = inp
        # Invalidate any previous successful result before recomputing. A failed
        # calculation must never leave stale numeric output available to Save.
        self._wc_last_kill_result = None
        res = compute_kill_sheet(inp)
        self._wc_last_kill_result = res
        if not res.success:
            self.wc_result.setText(f"❌ {res.error}")
            return

        # Unpack canonical results for the (unchanged) ASCII rendering below.
        tvd_ft = inp.tvd_ft
        md_ft = inp.md_ft
        shoe_tvd_ft = inp.shoe_tvd_ft
        mw_pcf = res.mw_pcf
        mw_ppg = res.mw_ppg
        sidpp = inp.sidpp_psi
        sicp = inp.sicp_psi
        frac_grad = inp.frac_gradient_psi_ft
        pit_gain = inp.pit_gain_bbl
        scr1 = inp.scr1_psi
        scr1_spm = inp.scr1_spm
        scr2 = inp.scr2_psi
        scr2_spm = inp.scr2_spm
        pump_output = inp.pump_output_bbl_stk
        hole = inp.hole_size_in
        total_string_vol = res.total_string_vol_bbl
        total_ann_vol = res.total_ann_vol_bbl
        string_detail = res.string_detail
        ann_detail = res.ann_detail
        kmw_ppg = res.kill_mw_ppg
        kmw_pcf = res.kill_mw_pcf
        icp = res.icp_psi
        fcp = res.fcp_psi
        maasp = res.maasp_psi
        stk_to_bit = res.stk_to_bit
        stk_annular = res.stk_annular
        stk_total = res.stk_total
        kick_type = res.kick_type
        kick_height = res.kick_height_ft
        kick_note = res.kick_note
        schedule = res.choke_schedule

        def _assessed(value, precision=1):
            return (
                "NOT ASSESSED"
                if value is None else f"{value:.{precision}f}"
            )

        string_vol_text = _assessed(total_string_vol, 2)
        annular_vol_text = _assessed(total_ann_vol, 2)
        well_vol_text = _assessed(res.total_well_vol_bbl, 2)
        strokes_to_bit_text = _assessed(stk_to_bit, 0)
        strokes_annular_text = _assessed(stk_annular, 0)
        strokes_total_text = _assessed(stk_total, 0)
        kick_height_text = (
            f"{kick_height:.0f} ft (estimated)"
            if kick_height is not None and pit_gain > 0
            else "0 ft (no pit gain recorded)"
            if kick_height == 0 and pit_gain == 0
            else "NOT ASSESSED"
        )
        if res.scope != "COMPLETE":
            scope_text = f"{res.scope} — review warnings before operational use"
        else:
            scope_text = "COMPLETE"
        if kick_type == "Gas Kick":
            kick_safety_text = "⚠️ GAS KICK - Monitor gas migration rate"
        elif kick_type == "NOT ASSESSED":
            kick_safety_text = "⚠️ Kick type NOT ASSESSED"
        elif pit_gain == 0:
            kick_safety_text = "NOT ASSESSED — no pit gain recorded"
        else:
            kick_safety_text = f"✅ {kick_type}"

        # Build report
        text = f"""╔═════════════════════════════════════════════════════════╗
    ║                    KILL SHEET                           ║
    ║              {method} Method                       ║
    ║ Scope: {scope_text}
    ╠═════════════════════════════════════════════════════════╣
    ║ WELL DATA:
    ║   Well Type:      {self.wc_well_type.currentText()}
    ║   TVD:            {fmt_num(inp.display.get('tvd_m'), 0)} m ({tvd_ft:.0f} ft)
    ║   MD:             {fmt_num(inp.display.get('md_m'), 0)} m ({md_ft:.0f} ft)
    ║   Shoe TVD:       {fmt_num(inp.display.get('shoe_tvd_m'), 0)} m ({shoe_tvd_ft:.0f} ft)
    ║   Hole Size:      {fmt_num(hole, 3)}"
    ║   Last CSG:       {fmt_num(inp.display.get('casing_od_in'), 3)}" OD / {fmt_num(inp.display.get('casing_id_in'), 3)}" ID
    ╠═════════════════════════════════════════════════════════╣
    ║ DRILL STRING VOLUMES:"""

        for name, length, vol in string_detail:
            text += f"\n║   {name:<25} {length:>8.1f} m → {vol:>8.2f} bbl"

        text += f"""
    ║   {'─' * 50}
    ║   {'TOTAL STRING:':<25} {'':<8} → {string_vol_text:>8} bbl
    ╠═════════════════════════════════════════════════════════╣
    ║ ANNULAR VOLUMES:"""

        for name, length, vol in ann_detail:
            text += f"\n║   {name:<25} {length:>8.1f} m → {vol:>8.2f} bbl"

        text += f"""
    ║   {'─' * 50}
    ║   {'TOTAL ANNULAR:':<25} {'':<8} → {annular_vol_text:>8} bbl
    ║   {'TOTAL WELL:':<25} {'':<8} → {well_vol_text:>8} bbl
    ╠═════════════════════════════════════════════════════════╣
    ║ MUD & KICK DATA:
    ║   Current MW:     {mw_pcf:.1f} pcf ({mw_ppg:.2f} ppg)
    ║   SIDPP:          {sidpp:.0f} psi
    ║   SICP:           {sicp:.0f} psi
    ║   Pit Gain:       {pit_gain:.0f} bbl
    ║   Kick Type:      {kick_type}
    ║   Kick Height:    {kick_height_text}{kick_note}
    ║   Frac Gradient:  {frac_grad:.4f} psi/ft
    ╠═════════════════════════════════════════════════════════╣
    ║ PUMP DATA:
    ║   SCR #1:         {scr1:.0f} psi @ {scr1_spm:.0f} spm
    ║   SCR #2:         {scr2:.0f} psi @ {scr2_spm:.0f} spm
    ║   Pump Output:    {pump_output:.5f} bbl/stk
    ╠═════════════════════════════════════════════════════════╣
    ║ KILL PARAMETERS:
    ║   ┌─────────────────────────────────────────────┐
    ║   │ Kill MW:        {kmw_pcf:.1f} pcf ({kmw_ppg:.2f} ppg)      │
    ║   │ MW Increase:    {kmw_pcf - mw_pcf:.1f} pcf ({kmw_ppg - mw_ppg:.2f} ppg)     │
    ║   │ ICP:            {icp:.0f} psi                          │
    ║   │ FCP:            {fcp:.0f} psi                          │
    ║   │ MAASP:          {maasp:.0f} psi                         │
    ║   └─────────────────────────────────────────────┘
    ╠═════════════════════════════════════════════════════════╣
    ║ STROKES:
    ║   Surface → Bit:       {strokes_to_bit_text} strokes
    ║   Bit → Surface:       {strokes_annular_text} strokes
    ║   Total Circulation:   {strokes_total_text} strokes
    ╠═════════════════════════════════════════════════════════╣"""

        if method == "Driller's":
            text += f"""
    ║ DRILLER'S METHOD PROCEDURE:
    ║ ──────────────────────────
    ║ 1st CIRCULATION (circulate kick out):
    ║   • Use CURRENT mud weight: {mw_ppg:.2f} ppg
    ║   • Hold SIDPP constant at: {sidpp:.0f} psi
    ║   • Starting choke pressure: {icp:.0f} psi (ICP)
    ║   • Continue until kick is circulated out
    ║   • Total strokes: {strokes_total_text}
    ║
    ║ 2nd CIRCULATION (circulate kill mud):
    ║   • Weight up mud to: {kmw_ppg:.2f} ppg ({kmw_pcf:.1f} pcf)
    ║   • Start at ICP: {icp:.0f} psi
    ║   • Reduce to FCP: {fcp:.0f} psi over {strokes_to_bit_text} strokes
    ║   • Hold FCP constant for remaining {strokes_annular_text} strokes"""
        else:
            text += f"""
    ║ WAIT & WEIGHT METHOD PROCEDURE:
    ║ ───────────────────────────────
    ║ • Weight up mud to: {kmw_ppg:.2f} ppg BEFORE circulating
    ║ • Start pumping at ICP: {icp:.0f} psi
    ║   • Reduce to FCP: {fcp:.0f} psi over {strokes_to_bit_text} strokes
    ║   • Hold FCP at {fcp:.0f} psi for remaining {strokes_annular_text} strokes
    ║ • Kill in ONE circulation"""

        text += """
    ╠═════════════════════════════════════════════════════════╣
    ║ CHOKE PRESSURE SCHEDULE (Surface → Bit):
    ║ ─────────────────────────────────────────
    ║  Strokes    │  Choke Press (psi)  │  % Complete
    ║ ────────────│─────────────────────│─────────────"""
        if not schedule:
            text += "\n║   NOT ASSESSED — pump-stroke geometry is incomplete."

        for strokes, pressure, pct in schedule:
            marker = " ◄── START" if pct == 0 else " ◄── END (FCP)" if pct == 100 else ""
            text += f"\n║  {strokes:>8}   │  {pressure:>8.0f}            │  {pct:>4}%{marker}"

        if res.warnings:
            text += "\n║ CALCULATION SCOPE / WARNINGS:"
            for warning in res.warnings:
                text += f"\n║   ⚠ {warning}"

        text += f"""
    ╠═════════════════════════════════════════════════════════╣
    ║ SAFETY CHECKS:
    ║   {'✅' if maasp > 500 else '⚠️'} MAASP: {maasp:.0f} psi {'(adequate)' if maasp > 500 else '(LOW - CAUTION!)'}
    ║   {kick_safety_text}
    ║   {'⚠️ Directional well - TVD ≠ MD' if self.wc_well_type.currentText() != 'Vertical' else '✅ Vertical well'}
    ║   {'⚠️ Pit gain > 20 bbl - large kick!' if pit_gain > 20 else '✅ Pit gain acceptable'}
    ╠═════════════════════════════════════════════════════════╣
    ║ NOTES:
    ║   • Record all pressures and volumes during kill
    ║   • Monitor pit levels continuously
    ║   • Do NOT exceed MAASP of {maasp:.0f} psi
    ║   • If gas migration observed, use Volumetric Method
    ╚═════════════════════════════════════════════════════════╝"""

        self.wc_result.setText(text)

    # ---- Well Control Kill Sheet persistence (calculation #4) ----------
    def _wc_kill_sheet_repo(self):
        """Lazily build the kill-sheet calculation-history repository (or None)."""
        if getattr(self, "db", None) is None:
            return None
        repo = getattr(self, "_wc_calc_repo", None)
        if repo is None:
            try:
                from core.repositories.well_control_kill_sheet_repository import (
                    WellControlKillSheetRepository,
                )
                repo = WellControlKillSheetRepository(self.db)
            except Exception:
                logger.exception("Could not build kill-sheet calculation repository")
                repo = None
            self._wc_calc_repo = repo
        return repo

    def _wc_save_calculation(self):
        """Persist the last successful kill-sheet run as a reproducible record."""
        inp = getattr(self, "_wc_last_kill_inputs", None)
        res = getattr(self, "_wc_last_kill_result", None)
        if inp is None or res is None or not getattr(res, "success", False):
            QMessageBox.information(
                self, "Save Calculation",
                "Run a successful kill sheet first (Calculate Complete Kill "
                "Sheet).")
            return
        repo = self._wc_kill_sheet_repo()
        if repo is None:
            QMessageBox.warning(
                self, "Save Calculation",
                "No database is available, so calculations cannot be saved.")
            return
        try:
            from core.engineering.well_control_kill_sheet_persistence import (
                build_snapshot,
            )
            from core.engineering.engines.well_control import WellControlEngine
            snapshot = build_snapshot(
                inputs=inp, method=WellControlEngine.METHOD, result=res
            )
            calc_id = repo.save_run(
                snapshot=snapshot,
                result=res.values,
                method=WellControlEngine.METHOD,
                label="Well Control Kill Sheet",
                well_id=getattr(self, "current_well_id", None),
            )
        except Exception as exc:
            logger.exception("Failed to save kill-sheet calculation")
            QMessageBox.critical(self, "Save Calculation",
                                 f"Could not save calculation:\n{exc}")
            return
        stroke_summary = (
            f"{res.stk_total:.0f} strokes"
            if res.stk_total is not None else "strokes NOT ASSESSED"
        )
        QMessageBox.information(
            self, "Calculation saved",
            f"Saved Well Control Kill Sheet run #{calc_id}.\n"
            f"Scope: {res.scope}. Kill MW {res.kill_mw_ppg:.2f} ppg | "
            f"MAASP {res.maasp_psi:.0f} psi | {stroke_summary}.\n"
            f"{self._save_attribution_line()}"
            "Inputs, result, scope, assumptions, and warnings were stored for reproducibility.")

    def _wc_open_history(self):
        """Open the read-only kill-sheet calculation-history browser."""
        repo = self._wc_kill_sheet_repo()
        if repo is None:
            QMessageBox.warning(
                self, "Calculation History",
                "No database is available, so calculation history cannot be "
                "opened.")
            return
        try:
            from dialogs.well_control_kill_sheet_history_dialog import (
                WellControlKillSheetHistoryDialog,
            )
            from core.engineering.engines.well_control import WellControlEngine
            dlg = WellControlKillSheetHistoryDialog(
                repo, current_method=WellControlEngine.METHOD, parent=self,
                well_id=self.current_well_id,
                well_label=self._current_well_label_text() or None)
            dlg.exec()
        except Exception as exc:
            logger.exception("Failed to open kill-sheet calculation history")
            QMessageBox.critical(self, "Calculation History",
                                 f"Could not open history:\n{exc}")

    def _wc_calc_choke(self):
        """M128: the drill-pipe pressure schedule of core.dp_schedule (the case contract runs the same call)."""
        from core import dp_schedule

        self.cs_table.setRowCount(0)
        self.cs_rows = []
        self.cs_result.setText("")
        self.cs_status.setText("")
        try:
            out = dp_schedule.schedule(self.cs_icp.value(), self.cs_fcp.value(), self.cs_strokes.value(),
                                       self.cs_intervals.value(), self.cs_pump_output.value() or None)
        except ValueError as exc:
            self.cs_status.setText(f"NOT ASSESSED: {exc}")
            return
        self.cs_rows = out["rows"]
        last = len(out["rows"]) - 1
        for row in out["rows"]:
            r = self.cs_table.rowCount()
            self.cs_table.insertRow(r)
            volume = row["cum_volume_bbl"]
            cells = (f"{row['strokes']:.0f}", f"{row['dp_psi']:.0f}", f"{row['percent_to_bit']:.0f}%",
                     "—" if volume is None else f"{volume:.1f}")
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c in (1, 3):
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if row["step"] in (0, last):
                    item.setBackground(QColor("#fadbd8" if row["step"] == 0 else "#d5f5e3"))
                self.cs_table.setItem(r, c, item)
        res = out["results"]
        self.cs_result.setText(
            f"ICP {res['initial_dp_psi']:.0f} → FCP {res['final_dp_psi']:.0f} psi over "
            f"{self.cs_strokes.value():.0f} strokes; {res['pressure_step_psi']:.1f} psi per "
            f"{res['strokes_per_step']:.0f}-stroke step ({res['psi_per_100_strokes']:.2f} psi / 100 strokes)"
            + ("" if res["kill_mud_to_bit_bbl"] is None else f"; {res['kill_mud_to_bit_bbl']:.1f} bbl to the bit")
            + "  [WORKSHEET]")

    def _wc_calc_eaton(self):
        from core.engineering.engines.well_control import WellControlEngine
        r = WellControlEngine.eaton_fracture_gradient(
            self.pp_obg.value(), self.pp_ppg_grad.value(), self.pp_nu.value())
        if r.success:
            fg = r.values["fracture_gradient_psi_ft"]
            self.pp_eaton_res.setText(
                f"{fg:.4f} psi/ft  ≡  {fg / 0.052:.2f} ppg EMW")
        else:
            self.pp_eaton_res.setText(f"⚠️ {r.error}")

    def _wc_calc_influx_type(self):
        from core.engineering.engines.well_control import WellControlEngine
        r = WellControlEngine.influx_type(
            self.pp_sicp.value(), self.pp_sidpp.value(),
            self.pp_ann_cap.value(), self.pp_gain.value())
        if r.success:
            v = r.values
            self.pp_influx_res.setText(
                f"{v['influx_type'].title()} — gradient {v['influx_gradient_psi_ft']:.3f} psi/ft, "
                f"height {v['influx_height_ft']:.0f} ft")
        else:
            self.pp_influx_res.setText(f"⚠️ {r.error}")

    def _wc_calc_d_exp(self):
        from core.engineering.engines.bit_performance import BitPerformanceEngine
        r = BitPerformanceEngine.d_exponent_corrected(
            self.pp_rop.value(), self.pp_rpm.value(), self.pp_wob.value(),
            self.pp_bit.value(), mw_ppg=self.pp_mw.value(),
            normal_mw_ppg=self.pp_mw_n.value())
        if r.success:
            v = r.values
            self.pp_d_res.setText(
                f"d = {v['d_exponent']:.4f}   dc = {v['d_exponent_corrected']:.4f}"
                + ("  ⚠️ decreasing trend → abnormal pressure" if v["d_exponent_corrected"] < 1.0 else ""))
        else:
            self.pp_d_res.setText(f"⚠️ {r.error}")

    def _wc_calc_hp(self):
        mw_pcf = self.hp_mw.value()
        tvd_ft = self.hp_tvd.value() * 3.28084
        sidpp = self.hp_sidpp.value()
        r = self.engine.calc_formation_pressure(mw_pcf, tvd_ft, sidpp)
        if "error" in r:
            self.hp_result.setText(f"⚠️ {r['error']}")
            return

        text = f"Hydrostatic Pressure: {r['hydrostatic_psi']:.0f} psi\n"
        text += f"Formation Pressure:   {r['formation_pressure_psi']:.0f} psi\n"
        text += f"Pressure Gradient:    {r['pressure_gradient_psi_ft']:.4f} psi/ft\n"
        text += f"Equivalent MW:        {r['equivalent_mw_ppg']:.2f} ppg ({r['equivalent_mw_pcf']:.1f} pcf)"
        self.hp_result.setText(text)

    def _wc_calc_kt(self):
        form = self.kt_form_emw.value() or None
        r = self.engine.calc_kick_tolerance(
            self.kt_frac.value(), self.kt_mw.value(),
            self.kt_tvd.value(), self.kt_shoe.value(), None,
            influx_gradient_psi_ft=self.kt_influx_g.value(),
            annular_capacity_bbl_ft=self.kt_ann_cap.value() or None,
            formation_emw_ppg=form,
        )
        if "error" in r:
            self.kt_result.setText(f"❌ {r['error']}")
            return
        kt = r.get("kick_tolerance_bbl")
        self.kt_result.setText(
            f"MAASP: {r.get('maasp_psi', 0):.0f} psi\n"
            f"Kick intensity: {r.get('kick_intensity_ppg')}\n"
            f"Max height: {r.get('max_kick_height_ft', 0):.1f} ft\n"
            f"Kick tolerance: {kt if kt is not None else 'n/a (need capacity)'} bbl"
        )

    def _wc_calc_trip_margin(self):
        from core.engineering.engines.well_control import WellControlEngine
        swab = self.tm_swab.value() or None
        r = WellControlEngine.trip_margin(
            mw_ppg=self.tm_mw.value(),
            formation_emw_ppg=self.tm_form.value(),
            tvd_ft=self.tm_tvd.value(),
            swab_pressure_psi=swab,
        )
        if not r.success:
            self.tm_result.setText(f"❌ {r.error}")
            return
        v = r.values
        extra = ""
        if v.get("adequate") is False:
            extra = "\n⚠️ below required"
        self.tm_result.setText(
            f"Trip margin: {v['trip_margin_ppg']:.3f} ppg\n"
            f"({v.get('trip_margin_psi') or 0:.0f} psi){extra}"
        )
        
   # ==================== Directional Tab ====================

    def _create_directional_tab(self) -> QWidget:
        """تب Directional - حرفه‌ای با دیالوگ سروی"""
        self.dd_surveys = []

        tab, container, layout = self._make_scroll_tab()

        inner_tabs = QTabWidget()
        layout.addWidget(inner_tabs)

        # ===== Multi-Survey =====
        sv_tab = QWidget()
        sv_layout = QVBoxLayout(sv_tab)

        g1 = QGroupBox("📐 Survey Points (Minimum Curvature)")
        g1_lay = QVBoxLayout(g1)
        sv_btns = QHBoxLayout()

        add_sv = QPushButton("➕ Add Survey Point")
        add_sv.setStyleSheet("background: #27ae60; color: white; padding: 4px 10px; border-radius: 3px; border: none;")
        add_sv.clicked.connect(self._dd_add_survey)
        edit_sv = QPushButton("✏️ Edit")
        edit_sv.clicked.connect(self._dd_edit_survey)
        rem_sv = QPushButton("🗑️")
        rem_sv.setFixedWidth(30)
        rem_sv.clicked.connect(self._dd_rem_survey)
        clear_sv = QPushButton("🧹 Clear")
        clear_sv.clicked.connect(self._dd_clear_surveys)

        sv_btns.addWidget(add_sv)
        sv_btns.addWidget(edit_sv)
        sv_btns.addWidget(rem_sv)
        sv_btns.addWidget(clear_sv)
        sv_btns.addStretch()
        g1_lay.addLayout(sv_btns)

        self.dd_table = QTableWidget(0, 8)
        self.dd_table.setHorizontalHeaderLabels([
            "#", "MD (m)", "Inc (°)", "Azi (°)", "TVD (m)", "North (m)", "East (m)", "DLS (°/30m)"
        ])
        self.dd_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.dd_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.dd_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.dd_table.doubleClicked.connect(self._dd_edit_survey)
        g1_lay.addWidget(self.dd_table)

        # Summary
        self.dd_summary = QLabel("")
        self.dd_summary.setStyleSheet("font-weight: bold; color: #2c3e50; padding: 5px; background: #ecf0f1; border-radius: 3px;")
        g1_lay.addWidget(self.dd_summary)

        sv_layout.addWidget(g1)

        # M129: the table is a draft; other pages use a survey only as an immutable, verified survey revision
        self.dd_draft_well = None
        self.dd_loaded_revision = None
        self.dd_dirty = False
        g_rev = QGroupBox("🗂️ Survey revision (immutable, verified)")
        rev_form = QFormLayout(g_rev)
        self.dd_source_label = QLabel("")
        self.dd_source_label.setWordWrap(True)
        rev_form.addRow(self.dd_source_label)
        self.dd_azimuth_ref = QComboBox()
        self.dd_azimuth_ref.addItem("Not declared", "")
        for reference in ("true", "grid", "magnetic"):
            self.dd_azimuth_ref.addItem(f"{reference} north", reference)
        self.dd_depth_datum = QLineEdit()
        self.dd_depth_datum.setPlaceholderText("Not declared (for example RKB or MSL)")
        rev_form.addRow("Azimuth reference:", self.dd_azimuth_ref)
        rev_form.addRow("Depth datum:", self.dd_depth_datum)
        save_rev = QPushButton("💾 Save as survey revision")
        save_rev.clicked.connect(self._dd_save_revision)
        rev_form.addRow(save_rev)
        load_row = QHBoxLayout()
        self.dd_rev_combo = QComboBox()
        load_rev = QPushButton("📂 Load into the table")
        load_rev.clicked.connect(self._dd_load_revision)
        load_row.addWidget(self.dd_rev_combo, 1)
        load_row.addWidget(load_rev)
        rev_form.addRow("Revision:", load_row)
        sv_layout.addWidget(g_rev)
        sv_layout.addStretch()
        inner_tabs.addTab(sv_tab, "📐 Multi-Survey")
        self._dd_show_source()

        # ===== Build/Turn Rate =====
        br_tab = QWidget()
        br_layout = QVBoxLayout(br_tab)

        g2 = QGroupBox("📈 Build & Turn Rate Calculator")
        f2 = QFormLayout(g2)
        self.dd_init_inc = self._make_dspin(5, 0, 180, 2, " °")
        self.dd_final_inc = self._make_dspin(30, 0, 180, 2, " °")
        self.dd_init_azi = self._make_dspin(45, 0, 360, 1, " °")
        self.dd_final_azi = self._make_dspin(45, 0, 360, 1, " °")
        self.dd_interval = self._make_dspin(300, 0, 20000, 0, " m")

        f2.addRow("Initial Inc:", self.dd_init_inc)
        f2.addRow("Final Inc:", self.dd_final_inc)
        f2.addRow("Initial Azi:", self.dd_init_azi)
        f2.addRow("Final Azi:", self.dd_final_azi)
        f2.addRow("MD Interval:", self.dd_interval)

        calc_br = QPushButton("🔄 Calculate")
        calc_br.clicked.connect(self._dd_calc_rates)
        f2.addRow(calc_br)

        self.dd_rates = self._result_label("#9b59b6")
        f2.addRow("Results:", self.dd_rates)

        br_layout.addWidget(g2)
        br_layout.addStretch()
        inner_tabs.addTab(br_tab, "📈 Build/Turn Rate")

        # ===== Anti-Collision (screening) =====
        inner_tabs.addTab(self._create_anti_collision_tab(), "🚧 Anti-Collision")

        return tab

    # ========== Anti-Collision (M129: core.trajectory_compare on survey revisions) ==========

    def _create_anti_collision_tab(self) -> QWidget:
        """Well-to-well centre-to-centre SCREENING between survey revisions of two wells (M129, D45).

        The page is the trajectory comparison panel (``core.trajectory_compare``, also in the Trajectory
        viewer) locked to offset-well mode: the reference is a survey revision of the selected well, the offset
        a survey revision of another well. The wellhead CRS confirmation, both azimuth references and both
        depth datums are checked; anything undeclared or mismatched is NOT ASSESSED. No separation factor (no
        uncertainty model). Runs are saved as trajectory comparison records (re-run in History), not W13 cases.
        """
        from tabs.trajectory_compare_panel import TrajectoryComparePanel

        tab, container, layout = self._make_scroll_tab()
        self.ac_panel = TrajectoryComparePanel(self.db)
        self.ac_panel.mode_combo.setCurrentIndex(self.ac_panel.mode_combo.findData("offset"))
        self.ac_panel.mode_combo.setEnabled(False)
        self.ac_panel.mode_combo.setToolTip("Anti-Collision compares two wells; plan vs actual is in the "
                                            "Trajectory viewer.")
        layout.addWidget(self.ac_panel)
        return tab

    # ========== Directional Methods ==========

    def _dd_add_survey(self):
        """اضافه کردن نقطه سروی با دیالوگ"""
        from dialogs.engineering_dialogs import AddSurveyDialog

        # آخرین نقطه رو به عنوان prev بفرست
        prev = None
        if self.dd_surveys:
            prev = self.dd_surveys[-1]

        dlg = AddSurveyDialog(self, prev_survey=prev)
        if dlg.exec():
            data = dlg.get_result()
            if data:
                self.dd_surveys.append(data)
                self._dd_refresh_table()
                self._dd_touch()

    def _dd_edit_survey(self):
        row = self.dd_table.currentRow()
        if 0 <= row < len(self.dd_surveys):
            from dialogs.engineering_dialogs import AddSurveyDialog
            prev = self.dd_surveys[row - 1] if row > 0 else None
            dlg = AddSurveyDialog(self, edit_data=self.dd_surveys[row], prev_survey=prev)
            if dlg.exec():
                data = dlg.get_result()
                if data:
                    self.dd_surveys[row] = data
                    # Recalculate all subsequent points
                    self._dd_recalculate_from(row)
                    self._dd_refresh_table()
                    self._dd_touch()

    def _dd_rem_survey(self):
        row = self.dd_table.currentRow()
        if 0 <= row < len(self.dd_surveys):
            self.dd_surveys.pop(row)
            if row > 0:
                self._dd_recalculate_from(row)
            self._dd_refresh_table()
            self._dd_touch()

    def _dd_clear_surveys(self):
        self.dd_surveys.clear()
        self._dd_refresh_table()
        self._dd_touch()

    # ========== M129: Multi-Survey draft <-> survey revisions ==========

    def _dd_touch(self):
        """An edit makes the table an unsaved draft of the well it was started for (never of another well)."""
        if not self.dd_surveys:
            self.dd_draft_well, self.dd_loaded_revision = None, None
        elif self.dd_draft_well is None:
            self.dd_draft_well = getattr(self, "current_well_id", None)
        self.dd_dirty = bool(self.dd_surveys)
        self._dd_show_source()

    def _dd_show_source(self):
        label = getattr(self, "dd_source_label", None)
        if label is None:
            return
        well = getattr(self, "current_well_id", None)
        revision = self.dd_loaded_revision
        if not self.dd_surveys:
            text = "Empty. Stations typed here are used by no other page until they are saved as a survey revision."
        elif self.dd_draft_well is not None and self.dd_draft_well != well:
            text = (f"UNSAVED DRAFT entered for well #{self.dd_draft_well}, not the selected well: it cannot be "
                    f"saved here. Clear it to start a survey for this well.")
        elif revision is not None and not self.dd_dirty:
            text = (f"Survey revision {revision['revision']} loaded, unchanged ({revision['azimuth_reference']} "
                    f"north, {revision['depth_datum']}).")
        elif revision is not None:
            text = (f"UNSAVED DRAFT edited from survey revision {revision['revision']}: saving creates a new "
                    f"revision (replace); the original is never changed.")
        else:
            text = "UNSAVED DRAFT: used by no other page until it is saved as a survey revision."
        label.setText(text)

    def _dd_reload_revisions(self):
        combo = getattr(self, "dd_rev_combo", None)
        if combo is None:
            return
        from core import survey_revisions as sr

        combo.clear()
        well = getattr(self, "current_well_id", None)
        if well and self.db is not None:
            try:
                for rev in sr.list_revisions(self.db, well):
                    combo.addItem(f"Revision {rev['revision']}: {rev['station_count']} stations, "
                                  f"{rev['azimuth_reference']} north, {rev['depth_datum']}, stations "
                                  f"{rev['integrity']}", rev["id"])
            except Exception as exc:  # a read error is shown as a state; logged, never an empty list
                logger.warning("Survey revisions could not be read: %s", type(exc).__name__)
                combo.clear()
                combo.addItem("(survey revisions could not be read)", None)
        if combo.count() == 0:
            combo.addItem("No survey revision for the selected well", None)
        self._dd_show_source()

    def _dd_load_revision(self):
        """Copy a verified survey revision of the selected well into the table (the revision is unchanged)."""
        from core import survey_revisions as sr

        revision_id = self.dd_rev_combo.currentData()
        well = getattr(self, "current_well_id", None)
        if revision_id is None or not well:
            return False
        revision = sr.get_revision(self.db, revision_id)
        if revision is None or revision["well_id"] != well:
            self.dd_source_label.setText("Not loaded: that survey revision is not available for the selected well.")
            return False
        try:
            sr.verify_for_use(revision, "loading into the Multi-Survey table")
        except sr.SurveyRevisionError as exc:
            self.dd_source_label.setText(f"Not loaded: {exc}")
            return False
        self.dd_surveys = [{"md": s["md"], "inc": s["inc"], "azi": s["azi"]} for s in revision["stations"]]
        self._dd_recalculate_from(0)
        self._dd_refresh_table()
        self.dd_loaded_revision = {k: revision[k] for k in ("id", "revision", "azimuth_reference", "depth_datum",
                                                             "stations_sha256")}
        self.dd_draft_well, self.dd_dirty = well, False
        self.dd_azimuth_ref.setCurrentIndex(max(self.dd_azimuth_ref.findData(revision["azimuth_reference"]), 0))
        self.dd_depth_datum.setText(revision["depth_datum"])
        self._dd_show_source()
        return True

    def _dd_save_revision(self):
        """Save the table as a NEW survey revision of the selected well (declared references, never assumed)."""
        from core import survey_revisions as sr
        from core.permissions import permissions
        from core.selection_manager import SelectionManager

        well = getattr(self, "current_well_id", None)

        def refuse(reason):
            self.dd_source_label.setText(f"Not saved: {reason}")
            return None

        if not well or self.db is None:
            return refuse("select a well first.")
        if self.dd_draft_well not in (None, well):
            return refuse(f"this draft was entered for well #{self.dd_draft_well}; clear it first.")
        if len(self.dd_surveys) < 2:
            return refuse("enter at least two stations.")
        loaded = self.dd_loaded_revision
        if loaded is not None and not self.dd_dirty:
            return refuse(f"the table is survey revision {loaded['revision']} unchanged; nothing to save.")
        mode, parent = ("replace", loaded["id"]) if loaded is not None else ("initial", None)
        rows = [{"md": s.get("md"), "inc": s.get("inc"), "azi": s.get("azi")} for s in self.dd_surveys]
        try:
            saved = sr.save_revision(
                self.db, well, rows, mode=mode, parent_id=parent,
                wellbore_id=SelectionManager().wellbore_for(well, db=self.db), source_unit="m",
                azimuth_reference=self.dd_azimuth_ref.currentData() or "",
                depth_datum=self.dd_depth_datum.text().strip(), source_type="manual",
                source_ref="W13 Multi-Survey", user_id=getattr(permissions, "user_id", None))
        except sr.SurveyRevisionError as exc:
            return refuse(str(exc))
        except PermissionError:
            return refuse("your role may not write survey revisions.")
        self.dd_loaded_revision = {k: saved[k] for k in ("id", "revision", "azimuth_reference", "depth_datum",
                                                          "stations_sha256")}
        self.dd_draft_well, self.dd_dirty = well, False
        self._dd_reload_revisions()
        self._wt_reload_survey_revisions()
        panel = getattr(self, "ac_panel", None)
        if panel is not None:
            panel.refresh_actual_sources()
            panel._refresh_offset_revisions()
        self.dd_source_label.setText(f"Saved as survey revision {saved['revision']} ({mode}; "
                                     f"{saved['azimuth_reference']} north, {saved['depth_datum']}); it is "
                                     f"immutable and can now be used by Weight / T&D and Anti-Collision.")
        return saved

    def _dd_recalculate_from(self, start_row):
        """Recompute the whole survey with canonical Minimum Curvature."""
        from core.engineering.core import TrajectoryEngine
        surveys = [
            {"md": s.get("md"), "inc": s.get("inc"), "azi": s.get("azi")}
            for s in self.dd_surveys
        ]
        if not surveys:
            return
        try:
            pts = TrajectoryEngine.calculate(surveys)
        except Exception as exc:
            logger.warning("Directional-design trajectory not computed: %s", type(exc).__name__)
            return
        for i, p in enumerate(pts):
            if i < len(self.dd_surveys):
                self.dd_surveys[i]["tvd"] = p.tvd
                self.dd_surveys[i]["north"] = p.north
                self.dd_surveys[i]["east"] = p.east
                self.dd_surveys[i]["dls"] = p.dls

    def _dd_refresh_table(self):
        self.dd_table.setRowCount(0)
        for i, s in enumerate(self.dd_surveys):
            row = self.dd_table.rowCount()
            self.dd_table.insertRow(row)

            self.dd_table.setItem(row, 0, QTableWidgetItem(str(i + 1)))
            self.dd_table.setItem(row, 1, QTableWidgetItem(f"{s.get('md', 0):.2f}"))
            self.dd_table.setItem(row, 2, QTableWidgetItem(f"{s.get('inc', 0):.2f}"))
            self.dd_table.setItem(row, 3, QTableWidgetItem(f"{s.get('azi', 0):.2f}"))

            for col, key in [(4, 'tvd'), (5, 'north'), (6, 'east'), (7, 'dls')]:
                val = s.get(key, 0)
                item = QTableWidgetItem(f"{val:.2f}")
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                item.setBackground(QColor(220, 255, 220))
                self.dd_table.setItem(row, col, item)

        # Summary
        if self.dd_surveys:
            last = self.dd_surveys[-1]
            n = last.get('north', 0)
            e = last.get('east', 0)
            hd = math.sqrt(n**2 + e**2)
            self.dd_summary.setText(
                f"📌 Final: TVD={last.get('tvd', 0):.1f}m | "
                f"North={n:.1f}m | East={e:.1f}m | "
                f"HD={hd:.1f}m | Points: {len(self.dd_surveys)}"
            )
        else:
            self.dd_summary.setText("")

    def _dd_calc_rates(self):
        from core.well_plan_designer import dogleg_deg

        interval = self.dd_interval.value()
        if interval <= 0:      # M87: never a fake 0 deg/30 m
            self.dd_rates.setText("Not assessed: the MD interval must be greater than zero.")
            return
        inc1, inc2 = self.dd_init_inc.value(), self.dd_final_inc.value()
        azi1, azi2 = self.dd_init_azi.value(), self.dd_final_azi.value()
        br = self.engine.calc_build_rate(inc1, inc2, interval)
        tr = self.engine.calc_turn_rate(azi1, azi2, interval)
        # M87: dogleg severity from the minimum-curvature dogleg angle; the former
        # sqrt(BR^2 + TR^2) ignored the sin(inclination) weighting of the turn.
        dls = dogleg_deg(inc1, azi1, inc2, azi2) * 30.0 / interval
        self.dd_rates.setText(
            f"Build Rate: {br:.2f} °/30m\n"
            f"Turn Rate: {tr:.2f} °/30m\n"
            f"Dogleg severity: {dls:.2f} °/30m"
        )
        
    # ==================== Fishing Tab ====================
    def _create_fishing_tab(self) -> QWidget:
        tab, container, layout = self._make_scroll_tab()

        g1 = QGroupBox("🎣 Overshot / Grapple Sizing")
        f1 = QFormLayout(g1)
        self.fish_od = self._make_dspin(5.0, 0, 30, 3, " in")
        self.fish_os_id = self._make_dspin(5.3, 0, 30, 3, " in")
        f1.addRow("Fish OD:", self.fish_od)
        f1.addRow("Overshot Catch ID:", self.fish_os_id)
        self.fish_result = QLabel("Clearance = -- in")
        self.fish_result.setStyleSheet("font-weight: bold; color: #e67e22; padding: 5px; border: 1px solid #e67e22; border-radius: 3px;")
        f1.addRow(self.fish_result)
        self.fish_od.valueChanged.connect(self._calc_fish_sizing)
        self.fish_os_id.valueChanged.connect(self._calc_fish_sizing)
        layout.addWidget(g1)

        g2 = QGroupBox("⚡ Jar Operating Range")
        f2 = QFormLayout(g2)
        self.jar_string_wt = self._make_dspin(200000, 0, 2000000, 0, " lbs")
        self.jar_bf = self._make_dspin(0.85, 0, 1, 3)
        self.jar_overpull = self._make_dspin(50000, 0, 500000, 0, " lbs")
        f2.addRow("String Weight:", self.jar_string_wt)
        f2.addRow("Buoyancy Factor:", self.jar_bf)
        f2.addRow("Overpull:", self.jar_overpull)
        calc_jar_btn = QPushButton("🔄 Calculate")
        calc_jar_btn.clicked.connect(self._calc_jar_range)
        f2.addRow(calc_jar_btn)
        self.jar_result = QLabel("Jar Setting = -- lbs")
        self.jar_result.setStyleSheet("font-weight: bold; color: #2ecc71; padding: 5px; border: 1px solid #2ecc71; border-radius: 3px;")
        f2.addRow(self.jar_result)
        layout.addWidget(g2)

        g3 = QGroupBox("🔧 Back-off Depth")
        f3 = QFormLayout(g3)
        self.bo_stretch = self._make_wc_spin(100, 2, " in")
        self.bo_pipe_wt = self._make_wc_spin(500, 1, " ppf")
        f3.addRow("Measured Stretch:", self.bo_stretch)
        f3.addRow("Pipe Weight:", self.bo_pipe_wt)
        self.bo_result = QLabel("NOT ASSESSED — enter measured inputs")
        self.bo_result.setStyleSheet("font-weight: bold; color: #e74c3c; padding: 5px; border: 1px solid #e74c3c; border-radius: 3px;")
        f3.addRow(self.bo_result)
        self.bo_stretch.valueChanged.connect(self._calc_backoff)
        self.bo_pipe_wt.valueChanged.connect(self._calc_backoff)
        layout.addWidget(g3)

        layout.addStretch()
        return tab
        
    # ==================== Calculation Slots ====================

    def _make_dspin(self, val, min_v=0, max_v=100000, dec=1, suffix="") -> QDoubleSpinBox:
        """ساخت سریع QDoubleSpinBox"""
        sp = QDoubleSpinBox()
        sp.setRange(min_v, max_v)
        sp.setDecimals(dec)
        sp.setValue(val)
        if suffix:
            sp.setSuffix(suffix)
        return sp

    def _make_wc_spin(self, max_v, dec, suffix="") -> QDoubleSpinBox:
        """Optional measurement input that can express "not recorded".

        ``QDoubleSpinBox`` has no NULL, so the minimum value renders an explicit
        marker and reads back as ``None`` (the same idiom the daily report uses
        for its depth readings). Do not preload plausible operational values:
        an untouched default would otherwise be submitted as a measured fact.
        """
        sp = self._make_dspin(-1, -1, max_v, dec, suffix)
        sp.setSpecialValueText("Not recorded")
        return sp

    @staticmethod
    def _wc_value(spin):
        """Read a kill-sheet input; the sentinel reads back as ``None``."""
        if spin.specialValueText() and spin.value() <= spin.minimum():
            return None
        return spin.value()

    def _update_stuck(self):
        fp = self.engine.calc_free_point_result(
            self._wc_value(self.stk_stretch_in),
            self._wc_value(self.stk_wt),
            self._wc_value(self.stk_pull),
        )
        self.stk_free_point.setText(self.engine.format_screening_result(fp, 1))
        self.stk_free_point.setToolTip(self.engine._screening_tooltip(fp))

        stretch = self.engine.calc_string_stretch_result(
            self._wc_value(self.stk_len_m),
            self._wc_value(self.stk_mw_pcf),
        )
        self.stk_stretch.setText(self.engine.format_screening_result(stretch, 2))
        self.stk_stretch.setToolTip(self.engine._screening_tooltip(stretch))

        adj_wt = self.engine.calc_adjusted_weight_result(
            self._wc_value(self.stk_pipe_od), self._wc_value(self.stk_pipe_id)
        )
        self.stk_adj_wt.setText(self.engine.format_screening_result(adj_wt, 2))
        self.stk_adj_wt.setToolTip(self.engine._screening_tooltip(adj_wt))

    def _browse_drillpipe_file(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, "Open DrillPipe Database", "", "Excel Files (*.xlsx *.xls)"
        )
        if filename:
            try:
                self._drill_pipe_df = pd.read_excel(filename, engine="openpyxl")
                QMessageBox.information(self, "Success", f"Loaded {len(self._drill_pipe_df)} rows")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to load: {str(e)}")


    def _calc_fish_sizing(self):
        result = self.engine.calc_fish_neck_ot(self.fish_od.value(), self.fish_os_id.value())
        status = "✅ OK" if result['compatible'] else "❌ Check sizing"
        self.fish_result.setText(
            f"Clearance = {result['clearance_in']:.3f} in | {status}"
        )

    def _calc_jar_range(self):
        result = self.engine.calc_jar_operating_range(
            self.jar_string_wt.value(), self.jar_bf.value(), self.jar_overpull.value()
        )
        self.jar_result.setText(
            f"Buoyant Wt = {result['buoyant_weight_lbs']:,.0f} lbs\n"
            f"Upward Force = {result['upward_force_lbs']:,.0f} lbs\n"
            f"Recommended Jar = {result['recommended_jar_setting_lbs']:,.0f} lbs"
        )

    def _calc_backoff(self):
        result = self.engine.calc_backoff_depth_result(
            self._wc_value(self.bo_stretch), self._wc_value(self.bo_pipe_wt)
        )
        self.bo_result.setText(self.engine.format_screening_result(result, 1))
        self.bo_result.setToolTip(self.engine._screening_tooltip(result))
        
    # ==================== DrillTabBase Overrides ====================
    def on_well_changed(self, well_id, well_data):
        self.current_well_id = well_id
        self.current_well_data = well_data or {}
        self._update_well_context_label()
        origin = getattr(self, "_csg_origin", None)
        if origin is not None and origin.get("well_id") not in (None, well_id):
            self._csg_reset_origin()
        self._wt_reload_survey_revisions()       # M127: a pin of another well is dropped
        self._dd_reload_revisions()              # M129: a draft of another well cannot be saved here
        panel = getattr(self, "ac_panel", None)
        if panel is not None:
            panel.set_well(well_id)

    def cleanup(self):
        """M129: wait for a running anti-collision comparison (never terminated)."""
        panel = getattr(self, "ac_panel", None)
        if panel is not None:
            panel.cleanup()
        super().cleanup()

    def on_selection_cleared(self):
        """M83: the selected record no longer exists; show the empty state."""
        self.current_well_data = {}
        self._update_well_context_label()
        if (getattr(self, "_csg_origin", None) or {}).get("kind") == "architecture":
            self._csg_reset_origin()

    def _current_well_label_text(self) -> str:
        """Human-readable name for the well saved calculations attribute to."""
        data = getattr(self, "current_well_data", None) or {}
        name = data.get("name") if isinstance(data, dict) else None
        if self.current_well_id and name:
            return f"{name} (#{self.current_well_id})"
        if self.current_well_id:
            return f"Well #{self.current_well_id}"
        return ""

    def _save_attribution_line(self) -> str:
        """One line naming the well a saved run was attributed to.

        Makes the persisted well context explicit at save time so a run is
        never silently attributed to the wrong well (or to none).
        """
        if self.current_well_id:
            return f"Attributed to well: {self._current_well_label_text()}.\n"
        return (
            "Not attributed to any well (no well was selected).\n"
        )

    def _update_well_context_label(self):
        """Keep the well-context banner in sync with the active selection."""
        label = getattr(self, "well_context_label", None)
        if label is None:
            return
        if self.current_well_id:
            label.setText(
                f"\U0001f6e2\ufe0f Saving calculations to: {self._current_well_label_text()}"
            )
            label.setStyleSheet(
                "QLabel { font-size: 12px; font-weight: bold; padding: 4px 8px;"
                " border-radius: 4px; color: #ecf0f1; background: #2d6a4f; }"
            )
        else:
            label.setText(
                "\u26a0\ufe0f No well selected \u2014 calculations can be run but "
                "saved runs will not be attributed to any well."
            )
            label.setStyleSheet(
                "QLabel { font-size: 12px; font-weight: bold; padding: 4px 8px;"
                " border-radius: 4px; color: #4a3b00; background: #f0d264; }"
            )
        from core.ui_scale import apply_font_scale
        apply_font_scale(label)             # U-1: the banner is restyled on every well change

    def save_data(self) -> bool:
        return True

    def refresh(self):
        try:
            if hasattr(self, 'v_od') and hasattr(self, 'v_id'):
                self._vol_update_quick()
        except Exception as exc:
            logger.warning("Quick volume refresh failed: %s", type(exc).__name__)
        
        try:
            if hasattr(self, 'v_hole') and hasattr(self, 'v_pipe_od'):
                self._vol_update_annular()
        except Exception as exc:
            logger.warning("Annular volume refresh failed: %s", type(exc).__name__)
        

    def _make_scroll_tab(self):
        """Create a tab with scroll area and vertical layout"""
        tab = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setSpacing(10)
        layout.setContentsMargins(8, 8, 8, 8)

        scroll.setWidget(container)

        tab_layout = QVBoxLayout(tab)
        tab_layout.setContentsMargins(0, 0, 0, 0)
        tab_layout.addWidget(scroll)

        return tab, container, layout

    def _create_dp_table_tab(self) -> QWidget:
        """تب جدول Drill Pipe از فایل Excel"""
        tab = QWidget()
        layout = QVBoxLayout(tab)

        header = QLabel(
            "📋 Drill Pipe Vendor Sheet Viewer (read-only \u2014 not the calculation catalog)"
        )
        header.setStyleSheet("font-weight: bold; color: #ecf0f1; padding: 5px;")
        header.setToolTip(
            "Read-only preview of an external DrillPipe.xlsx vendor sheet. "
            "This is NOT the calculation reference catalog and is not used by any "
            "calculation; select pipes for calculations via a component's Quick Select."
        )
        layout.addWidget(header)

        if self._drill_pipe_df is not None:
            table = QTableView()
            model = PandasTableModel(self._drill_pipe_df)
            table.setModel(model)
            table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
            layout.addWidget(table)
        else:
            msg = QLabel(
                "Optional vendor DrillPipe reference is unavailable.\n\n"
                "Set DRILLMASTER_DRILLPIPE_PATH, place DrillPipe.xlsx in the application data directory, "
                "or use Browse below. Expected vendor sheet: Aa.\n"
                "Only vendor-reference lookup is unavailable; independent calculations remain usable."
            )
            msg.setAlignment(Qt.AlignCenter)
            msg.setStyleSheet("color: #c9a65a; font-size: 13px; padding: 30px;")
            layout.addWidget(msg)

            load_btn = QPushButton("📂 Browse for DrillPipe.xlsx")
            load_btn.clicked.connect(self._browse_drillpipe_file)
            layout.addWidget(load_btn, alignment=Qt.AlignCenter)

        return tab
    
# ==================== Pandas Table Model ====================
class PandasTableModel(QAbstractTableModel):
    """مدل جدول برای نمایش DataFrame"""

    def __init__(self, data: pd.DataFrame):
        super().__init__()
        self._data = data

    def rowCount(self, parent=None):
        return self._data.shape[0]

    def columnCount(self, parent=None):
        return self._data.shape[1]

    def data(self, index, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and index.isValid():
            return str(self._data.iloc[index.row(), index.column()])
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole:
            if orientation == Qt.Horizontal:
                return str(self._data.columns[section])
            elif orientation == Qt.Vertical:
                return str(self._data.index[section])
        return None
