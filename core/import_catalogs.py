"""Qt-free reusable catalogs for drilling-report import and entry paths.

This module owns the legacy activity-code labels, canonical display labels,
NPT contractor hints, and resolver that were previously embedded in the
Smart Template dialog. The dialog can be retired without pulling Qt into core.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from core.combo_identity import ComboCatalog

MAIN_CODE_MAP = {
    "1": "Rig Up/ Tear Down / Move",
    "2": "Drilling",
    "3": "Reaming",
    "4": "Coring",
    "5": "Circulate & Condition",
    "6": "Trips",
    "7": "Service/ Maintain Rig",
    "8": "Repair Rig",
    "9": "Replacing Drill Line",
    "10": "Deviation Survey",
    "11": "Logging",
    "12": "Run Casing/ Liner",
    "13": "Cementing",
    "14": "Wait on Cement",
    "15": "Rig Up/Down BOP",
    "16": "Drill Stem Test",
    "17": "Fishing",
    "18": "Specialized Directional Work",
    "19": "Operation Status (Waiting)",
    "20": "Safety",
    "21": "Perforating",
    "22": "Completion/XMT",
    "23": "Treating",
    "24": "Swabbing",
    "25": "Surface Testing",
    "26": "Well Control",
    "27": "Other",
}

SUB_CODE_MAP = {
    # 1 - Rig Up/Down/Move
    "1.1": "Rig Moving/Positioning",
    "1.2": "Rig Up",
    "1.3": "Rig Down",
    "1.4": "Rig Up/Down Completion Equipment",
    "1.5": "Rig Up/Down Testing Equipment",
    "1.6": "Skid Rig",
    # 2 - Drilling
    "2.1": "Vertical Drilling",
    "2.2": "Directional Drilling (Rotating)",
    "2.3": "Directional Drilling (Sliding)",
    "2.4": "Drill Out Plug/Cement",
    "2.5": "Milling/Under-reaming While Drilling",
    # 3 - Reaming
    "3.1": "Reaming / Back Reaming",
    "3.2": "Coring Reaming",
    "3.3": "Hole Opening / Under-reaming",
    "3.4": "Drill Out Cement/ Shoe track",
    "3.5": "Wash Down",
    # 4 - Coring
    "4.1": "Conventional Coring",
    "4.2": "Orientation Coring",
    "4.3": "Sponge Coring",
    # 5 - Circulate
    "5.1": "Hole displacement",
    "5.2": "Circulate/ Condition Mud",
    "5.3": "Circulate for Sampling",
    "5.4": "Break Circulation",
    "5.5": "Lost Circulation Treatment",
    # 6 - Trips
    "6.1": "Trip In (Dry)",
    "6.2": "Trip Out (Dry)",
    "6.3": "Trip In (Wet)",
    "6.4": "Trip Out (Wet)",
    "6.5": "Run in Hole",
    "6.6": "Pull Out Of Hole",
    "6.7": "Pick Up/Lay Down BHA",
    "6.8": "Wiper/ Condition Trip",
    "6.9": "Short Trip",
    "6.10": "Handle Tubulars",
    # 7 - Service/Maintain
    "7.1": "Service Equipment",
    "7.2": "Maintain Equipment",
    "7.3": "Service Mud System",
    "7.4": "Slip & Cut Drill Line",
    # 8 - Repair
    "8.1": "Repair Rig Equipment",
    "8.2": "Repair Downhole Equipment",
    "8.3": "Repair Surface Equipment",
    # 9 - Drill Line
    "9.1": "Replace/Slip Drill Line",
    # 10 - Survey
    "10.1": "MWD Survey",
    "10.2": "Gyro Survey",
    "10.3": "Single Shot Survey",
    "10.4": "Multi Shot Survey",
    # 11 - Logging
    "11.1": "Run in Hole Logging Tools",
    "11.2": "Wire line logging",
    "11.3": "Logging While Drilling",
    "11.4": "Pull Out Logging Tools",
    "11.5": "Mud Logging",
    # 12 - Casing/Liner
    "12.1": "CSG Prep/Handling",
    "12.2": "CSG Running",
    "12.3": "Run Liner Hanger",
    "12.4": "CSG Accessories",
    "12.5": "Liner Running",
    "12.6": "Run Tieback",
    # 13 - Cementing
    "13.1": "Casing/ Liner Cementing",
    "13.2": "Plug Cementing",
    "13.3": "Squeeze CMT",
    "13.4": "Wait on Cement (WOC)",
    "13.5": "Cement Evaluation",
    # 14 - WOC
    "14.1": "Wait on Cement",
    # 15 - BOP
    "15.1": "Rig Up BOP",
    "15.2": "Test BOP",
    "15.3": "Rig Down BOP",
    "15.4": "BOP Maintenance",
    # 16 - DST
    "16.1": "Run DST Tools",
    "16.2": "Drill Stem Test",
    "16.3": "Pull DST Tools",
    # 17 - Fishing
    "17.1": "Fishing Job",
    "17.2": "Jar/Work String",
    "17.3": "Work on Stuck",
    "17.4": "Milling (Fish)",
    "17.5": "Sidetrack Preparation",
    # 18 - Directional
    "18.1": "Run Motor/RSS",
    "18.2": "MWD/LWD Operations",
    "18.3": "Orientation",
    "18.4": "Jar Operations",
    # 19 - Waiting
    "19.1": "Waiting on Client",
    "19.2": "Waiting on Equipment",
    "19.3": "Waiting on Material",
    "19.4": "Waiting on Third Party",
    "19.5": "Waiting on Weather",
    "19.6": "Waiting on Orders",
    "19.7": "Waiting on Daylight",
    "19.8": "Waiting on Rig Repair",
    # 20 - Safety
    "20.1": "Pre Job Safety Meeting (PJSM)",
    "20.2": "Safety Drill",
    "20.3": "H2S Drill",
    "20.4": "Fire Drill",
    "20.5": "Man Overboard Drill",
    # 21 - Perforating
    "21.1": "Run Perforating Guns",
    "21.2": "Perforate",
    "21.3": "Pull Perforating Guns",
    # 22 - Completion
    "22.1": "Run Completion String",
    "22.2": "Set Packer",
    "22.3": "Install XMT",
    "22.4": "Gravel Pack",
    "22.5": "Run Screens",
    # 23 - Treating
    "23.1": "Acidize",
    "23.2": "Fracture",
    "23.3": "Chemical Treatment",
    # 24 - Swabbing
    "24.1": "Swab Well",
    # 25 - Surface Testing
    "25.1": "Flow Well to Test",
    "25.2": "Well Testing",
    "25.3": "Shut In Well",
    # 26 - Well Control
    "26.1": "Shut In Well (Kick)",
    "26.2": "Kill Well",
    "26.3": "FIT/ LOT",
    "26.4": "Flow Check",
    "26.5": "Strip/Snub",
    # 27 - Other
    "27.1": "Other Operations",
    "27.2": "Rig Inspection",
    "27.3": "Government Inspection",
}

MAIN_CODE_REVERSE = {v.lower(): k for k, v in MAIN_CODE_MAP.items()}

SUB_CODE_REVERSE = {v.lower(): k for k, v in SUB_CODE_MAP.items()}

_DEFAULT_MAIN_CODE_MAP = dict(MAIN_CODE_MAP)

_DEFAULT_SUB_CODE_MAP = dict(SUB_CODE_MAP)

NPT_CONTRACTOR_MAP = {
    "rr": "Rig Contractor",
    "rr-pump": "Rig Contractor",
    "rr-draw": "Rig Contractor",
    "rr-rotary": "Rig Contractor",
    "rr-elec": "Rig Contractor",
    "rr-hyd": "Rig Contractor",
    "rr-mast": "Rig Contractor",
    "rr-bop": "Rig Contractor",
    "rr-pipe": "Rig Contractor",
    "f-mwd": "Directional Company",
    "f-motor": "Directional Company",
    "f-rss": "Directional Company",
    "f-lwd": "Directional Company",
    "f-mud": "Mud Company",
    "f-cement": "Cementing Company",
    "f-wireline": "Wireline Company",
    "f-logging": "Logging Company",
    "f-casing": "Casing Company",
    "f-bit": "Bit Supplier",
    "f-screen": "Screen Supplier",
    "f-packer": "Completion Company",
    "f-tool": "Tool Company",
    "w-weather": "Weather",
    "w-client": "Client",
    "w-material": "Logistics",
    "w-fuel": "Logistics",
    "w-water": "Logistics",
    "w-service": "Service Company",
    "w-order": "Client",
    "w-daylight": "Operations",
    "w-rig": "Rig Contractor",
    "t-stuck": "Operations",
    "t-kick": "Operations",
    "t-loss": "Operations",
    "t-hole": "Operations",
    "t-twist": "Operations",
    "t-wellbore": "Operations",
}

FIELD_LABELS = {
    "well_info.name": "Well Name",
    "well_info.field_name": "Field Name",
    "well_info.well_type": "Well Type",
    "well_info.well_shape": "Well Shape",
    "well_info.client": "Client",
    "well_info.client_rep": "Client Rep",
    "well_info.operator": "Operator",
    "well_info.rig_name": "Rig Name",
    "well_info.drilling_contractor": "Drilling Contractor",
    "well_info.gle_msl": "GLE-MSL (m)",
    "well_info.rte_msl": "RTE-MSL (m)",
    "well_info.gle_rte": "GLE-RTE (m)",
    "well_info.target_depth": "Target Depth (m)",
    "well_info.water_depth": "Water Depth (m)",
    "well_info.latitude": "Latitude",
    "well_info.longitude": "Longitude",
    "well_info.northing": "Northing",
    "well_info.easting": "Easting",
    "well_info.formation": "Formation",
    "well_info.kop1": "KOP (m)",
    "well_info.rig_heading": "Rig Heading (°)",
    "well_info.lta_day": "LTA (Day)",
    "well_info.actual_rig_days": "Actual Rig Days",
    "well_info.section_name": "Hole Section",
    "well_info.spud_date": "Spud Date",
    "well_info.report_date": "Report Date",
    "well_info.start_hole_date": "Hole Section Start",
    "well_info.operation_manager": "Operation Manager",
    "well_info.superintendent": "Superintendent",
    "well_info.supervisor_day": "Supervisor (Day)",
    "well_info.supervisor_night": "Supervisor (Night)",
    "well_info.geologist1": "Geologist",
    "well_info.tool_pusher_day": "Tool Pusher",
    "daily_report.report_number": "Report Number",
    "daily_report.report_date": "Report Date",
    "daily_report.depth_0000": "Depth @ 00:00",
    "daily_report.depth_0600": "Depth @ 06:00",
    "daily_report.depth_2400": "Depth @ 24:00",
    "daily_report.rig_day": "Rig Day",
    "daily_report.summary": "Summary",
    "daily_report.forecast": "Forecast",
    "mud_report.mud_type": "Mud Type",
    "mud_report.mw": "Mud Weight (pcf)",
    "mud_report.pv": "PV (cp)",
    "mud_report.yp": "YP",
    "mud_report.funnel_vis": "Funnel Viscosity",
    "mud_report.gel_10s": "Gel 10s",
    "mud_report.gel_10m": "Gel 10m",
    "mud_report.fl": "Fluid Loss",
    "mud_report.ph": "pH",
    "mud_report.chloride": "Chloride",
    "mud_report.temperature": "Temperature",
    "mud_report.solid_percent": "Solids %",
    "mud_report.oil_percent": "Oil/Water %",
    "mud_report.cake_thickness": "Filter Cake",
    "mud_report.volume_hole": "Vol in Hole",
    "mud_report.loss_surface": "Loss Surface",
    "mud_report.loss_downhole": "Loss Downhole",
    "drilling_params.bit_no": "Bit No",
    "drilling_params.bit_size": "Bit Size (in)",
    "drilling_params.bit_type": "Bit Type",
    "drilling_params.avg_rop": "Avg ROP",
    "drilling_params.depth_in": "Depth In",
    "drilling_params.depth_out": "Depth Out",
    "drilling_params.wob_max": "WOB Max",
    "drilling_params.rpm_max": "RPM Max",
    "drilling_params.torque_max": "Torque Max",
    "drilling_params.pump_pressure_max": "SPP Max",
    "drilling_params.hours_on_bottom": "Hours on Bottom",
    "drilling_params.tfa": "TFA (in²)",
}

class CodeResolver:
    """Resolve codes using the current workbook catalog, with safe defaults."""

    @classmethod
    def configure_catalog(cls, main_map, sub_map):
        MAIN_CODE_MAP.clear()
        MAIN_CODE_MAP.update(_DEFAULT_MAIN_CODE_MAP)
        SUB_CODE_MAP.clear()
        SUB_CODE_MAP.update(_DEFAULT_SUB_CODE_MAP)
        if main_map:
            MAIN_CODE_MAP.update(main_map)
        if sub_map:
            SUB_CODE_MAP.update(sub_map)
        MAIN_CODE_REVERSE.clear()
        MAIN_CODE_REVERSE.update({v.lower(): k for k, v in MAIN_CODE_MAP.items()})
        SUB_CODE_REVERSE.clear()
        SUB_CODE_REVERSE.update({v.lower(): k for k, v in SUB_CODE_MAP.items()})

    @staticmethod
    def _clean_code(value):
        """Normalize Excel numeric/text codes without losing decimals."""
        if value is None:
            return ""
        text = str(value).strip().replace("–", "-").replace("—", "-")
        # Excel commonly turns integer codes into 2.0; only remove a
        # trailing numeric .0, never a meaningful composite such as 2.1.
        text = re.sub(r"(?<=\d)\.0+(?=\s*$)", "", text)
        return text

    @staticmethod
    def _main_number(value):
        text = CodeResolver._clean_code(value)
        # Accept 2.1, 2-Drilling, 2 / Drilling and "2 - Drilling".
        match = re.search(r"^\s*(\d+)", text)
        return match.group(1) if match else ""

    @staticmethod
    def _composite_number(value):
        text = CodeResolver._clean_code(value)
        match = re.search(r"^\s*(\d+)\s*[./-]\s*(\d+)", text)
        return f"{match.group(1)}.{match.group(2)}" if match else ""

    @staticmethod
    def resolve_main_code(raw_code) -> str:
        if raw_code is None:
            return ""
        shared = ComboCatalog(MAIN_CODE_MAP, SUB_CODE_MAP).resolve_main(raw_code)
        if shared.accepted:
            return shared.identity
        code_str = CodeResolver._clean_code(raw_code)
        composite = CodeResolver._composite_number(code_str)
        clean = CodeResolver._main_number(composite or code_str)

        # already has name
        if " - " in code_str and len(code_str) > 5:
            return code_str

        # try direct lookup
        if clean in MAIN_CODE_MAP:
            return f"{clean} - {MAIN_CODE_MAP[clean]}"

        # try as int
        try:
            int_code = str(int(float(clean)))
            if int_code in MAIN_CODE_MAP:
                return f"{int_code} - {MAIN_CODE_MAP[int_code]}"
        except (ValueError, TypeError):  # silent-ok: not a numeric code; try the text forms
            pass

        # try reverse lookup (name -> code)
        lower = code_str.lower().strip()
        if lower in MAIN_CODE_REVERSE:
            code_num = MAIN_CODE_REVERSE[lower]
            return f"{code_num} - {MAIN_CODE_MAP[code_num]}"

        # fuzzy match on name
        best_match, best_ratio = None, 0.0
        for name, code_num in MAIN_CODE_REVERSE.items():
            ratio = SequenceMatcher(None, lower, name).ratio()
            if ratio > best_ratio and ratio > 0.7:
                best_ratio = ratio
                best_match = code_num
        if best_match:
            return f"{best_match} - {MAIN_CODE_MAP[best_match]}"

        return code_str

    @staticmethod
    def resolve_sub_code(raw_sub, raw_main="") -> str:
        shared = ComboCatalog(MAIN_CODE_MAP, SUB_CODE_MAP).resolve_sub(raw_sub, raw_main)
        if shared.accepted:
            return shared.identity
        # A surprising number of DDR sheets put the composite code (2.3) in
        # either the main or sub column. Prefer the explicit composite.
        composite_from_sub = CodeResolver._composite_number(raw_sub)
        composite_from_main = CodeResolver._composite_number(raw_main)
        composite = composite_from_sub or composite_from_main
        if composite and composite in SUB_CODE_MAP:
            return f"{composite} - {SUB_CODE_MAP[composite]}"
        if raw_sub is None or str(raw_sub).strip() == "":
            return ""
        sub_str = CodeResolver._clean_code(raw_sub)
        clean_sub = sub_str

        # already has name
        if len(sub_str) > 8 and any(
            c.isalpha() for c in sub_str
        ):
            return sub_str

        # get main code number
        main_num = ""
        if raw_main:
            main_str = str(raw_main).strip()
            try:
                main_num = str(int(float(
                    main_str.split("-")[0].split(" ")[0]
                    .replace(".0", "").strip()
                )))
            except (ValueError, TypeError):  # silent-ok: not a numeric main code
                pass

        # try sub code number
        try:
            sub_num = str(int(float(clean_sub)))
        except (ValueError, TypeError):
            sub_num = clean_sub

        # composite key: main.sub
        if main_num:
            composite = f"{main_num}.{sub_num}"
            if composite in SUB_CODE_MAP:
                return f"{composite} - {SUB_CODE_MAP[composite]}"

        # try direct lookup
        if clean_sub in SUB_CODE_MAP:
            return f"{clean_sub} - {SUB_CODE_MAP[clean_sub]}"

        # try all composites with this sub number
        for key, name in SUB_CODE_MAP.items():
            if key.endswith(f".{sub_num}"):
                if main_num and key.startswith(f"{main_num}."):
                    return f"{key} - {name}"

        # fuzzy on name
        lower = sub_str.lower().strip()
        if lower in SUB_CODE_REVERSE:
            code = SUB_CODE_REVERSE[lower]
            return f"{code} - {SUB_CODE_MAP[code]}"

        best_match, best_ratio = None, 0.0
        for name, code in SUB_CODE_REVERSE.items():
            ratio = SequenceMatcher(None, lower, name).ratio()
            if ratio > best_ratio and ratio > 0.7:
                best_ratio = ratio
                best_match = code
        if best_match:
            return f"{best_match} - {SUB_CODE_MAP[best_match]}"

        return sub_str

    @staticmethod
    def guess_contractor(npt_code: str) -> str:
        if not npt_code:
            return ""
        code_lower = npt_code.lower().strip()

        # exact match
        if code_lower in NPT_CONTRACTOR_MAP:
            return NPT_CONTRACTOR_MAP[code_lower]

        # prefix match
        for prefix, contractor in NPT_CONTRACTOR_MAP.items():
            if code_lower.startswith(prefix):
                return contractor

        # category guess
        if code_lower.startswith("rr"):
            return "Rig Contractor"
        if code_lower.startswith("f-"):
            return "Service Company"
        if code_lower.startswith("w-"):
            return "Operations"
        if code_lower.startswith("t-"):
            return "Operations"

        return ""
