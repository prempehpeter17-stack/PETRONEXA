"""
PetroNexa Executive Export Suite:
Generates styled multi-sheet Excel (.xlsx) workbooks and PowerPoint (.pptx) decks.
"""
import io
from datetime import datetime, timezone
from typing import Dict, Any, Optional

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.chart import BarChart, Reference

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE

from pdf_generator import _generate_ecd_profile_chart


def generate_excel_workbook(
    project_meta: Dict[str, Any],
    physics_results: Optional[Dict[str, Any]] = None,
    diagnostic_results: Optional[Dict[str, Any]] = None,
    cementing_results: Optional[Dict[str, Any]] = None,
    reservoir_results: Optional[Dict[str, Any]] = None,
) -> io.BytesIO:
    """Builds a multi-sheet styled Excel workbook with formulas and embedded charts."""
    wb = Workbook()
    ws_exec = wb.active
    ws_exec.title = "Executive Summary"

    navy_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    blue_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    zebra_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
    title_font = Font(name="Calibri", size=16, bold=True, color="FFFFFF")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    bold_font = Font(name="Calibri", size=11, bold=True, color="0F172A")
    reg_font = Font(name="Calibri", size=11, color="1E293B")
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    ws_exec.merge_cells("A1:E1")
    ws_exec["A1"] = f"PETRONEXA ENGINEERING REPORT — {project_meta.get('name', 'Well Project').upper()}"
    ws_exec["A1"].fill = navy_fill
    ws_exec["A1"].font = title_font
    ws_exec["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws_exec.row_dimensions[1].height = 32

    meta_rows = [
        ("Rig / Asset", project_meta.get("rig_name", "N/A"), "Engineer", project_meta.get("engineer", "Engineer")),
        ("Company / Institution", project_meta.get("company", "N/A"), "Generated (UTC)", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")),
    ]
    for idx, (k1, v1, k2, v2) in enumerate(meta_rows, start=3):
        ws_exec[f"A{idx}"] = k1
        ws_exec[f"B{idx}"] = v1
        ws_exec[f"D{idx}"] = k2
        ws_exec[f"E{idx}"] = v2
        ws_exec[f"A{idx}"].font = bold_font
        ws_exec[f"D{idx}"].font = bold_font

    if diagnostic_results:
        ws_exec["A6"] = "Safety Status"
        ws_exec["B6"] = diagnostic_results.get("severity", "GREEN")
        ws_exec["A6"].font = bold_font
        ws_exec["B6"].font = bold_font
        ws_exec["A7"] = "Diagnosis"
        ws_exec["B7"] = diagnostic_results.get("detailed_diagnosis", "")
        ws_exec["A7"].font = bold_font

    if physics_results:
        ws_hyd = wb.create_sheet("Drilling Hydraulics")
        ws_hyd.append(["Metric", "Value", "Unit"])
        for cell in ws_hyd[1]:
            cell.fill = blue_fill
            cell.font = header_font

        hyd_kpis = [
            ("Total Measured Depth (MD)", physics_results.get("total_depth_ft", 0), "ft"),
            ("True Vertical Depth (TVD)", physics_results.get("true_vertical_depth_ft", 0), "ft"),
            ("Surface Mud Weight", physics_results.get("surface_mud_weight_ppg", 0), "ppg"),
            ("Equivalent Circulating Density (ECD)", physics_results.get("ecd_ppg", 0), "ppg"),
            ("Hydrostatic Pressure", physics_results.get("hydrostatic_pressure_psi", 0), "psi"),
            ("Annular Friction Pressure Loss", physics_results.get("total_annular_dp_psi", 0), "psi"),
            ("Internal Pipe Friction Loss", physics_results.get("total_pipe_dp_psi", 0), "psi"),
            ("Bottom Hole Pressure (BHP)", physics_results.get("bottom_hole_pressure_psi", 0), "psi"),
            ("Standpipe Pressure (SPP)", physics_results.get("standpipe_pressure_psi", 0), "psi"),
        ]
        for r_idx, (m, val, unit) in enumerate(hyd_kpis, start=2):
            ws_hyd.append([m, val, unit])
            for c in range(1, 4):
                cell = ws_hyd.cell(row=r_idx, column=c)
                cell.border = thin_border
                cell.font = reg_font
                if r_idx % 2 == 0:
                    cell.fill = zebra_fill

        ws_seg = wb.create_sheet("Segment Breakdown")
        headers = ["Segment Name", "Top MD (ft)", "Bottom MD (ft)", "Length (ft)", "Annular Vel (ft/min)", "Pipe dP (psi)", "Annular dP (psi)"]
        ws_seg.append(headers)
        for cell in ws_seg[1]:
            cell.fill = blue_fill
            cell.font = header_font

        segs = physics_results.get("segment_breakdown", [])
        for s in segs:
            ws_seg.append([
                s.get("segment_name"),
                s.get("top_depth_ft"),
                s.get("bottom_depth_ft"),
                s.get("length_ft"),
                s.get("annular_velocity_ft_min"),
                s.get("pipe_dp_psi", 0),
                s.get("annular_dp_psi"),
            ])
        if segs:
            total_row = len(segs) + 2
            ws_seg[f"A{total_row}"] = "TOTAL"
            ws_seg[f"A{total_row}"].font = bold_font
            ws_seg[f"D{total_row}"] = f"=SUM(D2:D{total_row-1})"
            ws_seg[f"F{total_row}"] = f"=SUM(F2:F{total_row-1})"
            ws_seg[f"G{total_row}"] = f"=SUM(G2:G{total_row-1})"

            chart = BarChart()
            chart.title = "Annular Pressure Loss by Drill String Segment (psi)"
            chart.y_axis.title = "Pressure Loss (psi)"
            chart.x_axis.title = "Segment"
            data = Reference(ws_seg, min_col=7, min_row=1, max_row=len(segs) + 1)
            cats = Reference(ws_seg, min_col=1, min_row=2, max_row=len(segs) + 1)
            chart.add_data(data, titles_from_data=True)
            chart.set_categories(cats)
            chart.legend = None
            ws_seg.add_chart(chart, "A10")

    if cementing_results:
        ws_cem = wb.create_sheet("Cementing Design")
        ws_cem.append(["Parameter", "Value", "Unit"])
        for cell in ws_cem[1]:
            cell.fill = blue_fill
            cell.font = header_font
        cem_rows = [
            ("Lead Slurry Volume", cementing_results.get("lead_slurry_volume_bbl", 0), "bbl"),
            ("Tail Slurry Volume", cementing_results.get("tail_slurry_volume_bbl", 0), "bbl"),
            ("Lead Cement Sacks", cementing_results.get("lead_cement_sacks", 0), "sacks"),
            ("Tail Cement Sacks", cementing_results.get("tail_cement_sacks", 0), "sacks"),
            ("Spacer Volume", cementing_results.get("spacer_volume_bbl", 0), "bbl"),
            ("Displacement Volume", cementing_results.get("displacement_volume_bbl", 0), "bbl"),
            ("Differential Hydrostatic", cementing_results.get("differential_hydrostatic_psi", 0), "psi"),
            ("Plug Bumping Pressure", cementing_results.get("recommended_plug_bumping_pressure_psi", 0), "psi"),
        ]
        for row in cem_rows:
            ws_cem.append(list(row))

    if reservoir_results:
        ws_res = wb.create_sheet("Reservoir Analysis")
        ws_res.append(["Calculation Module", reservoir_results.get("module", "Reservoir"), ""])
        ws_res.append(["Parameter", "Value"])
        for cell in ws_res[2]:
            cell.fill = blue_fill
            cell.font = header_font
        for k, v in reservoir_results.get("data", {}).items():
            ws_res.append([k.replace("_", " ").title(), v])

    for sheet in wb.worksheets:
        for col in sheet.columns:
            max_len = max((len(str(cell.value or "")) for cell in col), default=12)
            sheet.column_dimensions[get_column_letter(col[0].column)].width = min(max_len + 5, 42)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def generate_pptx_deck(
    project_meta: Dict[str, Any],
    physics_results: Optional[Dict[str, Any]] = None,
    diagnostic_results: Optional[Dict[str, Any]] = None,
    cementing_results: Optional[Dict[str, Any]] = None,
    reservoir_results: Optional[Dict[str, Any]] = None,
) -> io.BytesIO:
    """Generates a modern dark-navy & gold executive PowerPoint presentation."""
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    NAVY = RGBColor(15, 23, 42)
    SLATE = RGBColor(30, 41, 59)
    CYAN = RGBColor(14, 165, 233)
    GOLD = RGBColor(250, 204, 21)
    WHITE = RGBColor(248, 250, 252)
    LIGHT_BG = RGBColor(248, 250, 252)

    s1 = prs.slides.add_slide(blank_layout)
    bg = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
    bg.fill.solid()
    bg.fill.fore_color.rgb = NAVY
    bg.line.fill.background()

    accent = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(1.8), Inches(0.12), Inches(3.6))
    accent.fill.solid()
    accent.fill.fore_color.rgb = GOLD
    accent.line.fill.background()

    tb = s1.shapes.add_textbox(Inches(1.2), Inches(1.8), Inches(10.8), Inches(4.0))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = "PETRONEXA ENGINEERING BRIEFING"
    p.font.size = Pt(16)
    p.font.bold = True
    p.font.color.rgb = CYAN

    p2 = tf.add_paragraph()
    p2.text = project_meta.get("name", "Well & Reservoir Technical Review")
    p2.font.size = Pt(40)
    p2.font.bold = True
    p2.font.color.rgb = WHITE
    p2.space_before = Pt(10)

    p3 = tf.add_paragraph()
    p3.text = (
        f"Rig / Asset: {project_meta.get('rig_name', 'N/A')}   |   "
        f"Prepared by: {project_meta.get('engineer', 'Engineer')}   |   "
        f"{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    )
    p3.font.size = Pt(16)
    p3.font.color.rgb = GOLD
    p3.space_before = Pt(24)

    if physics_results and diagnostic_results:
        s2 = prs.slides.add_slide(blank_layout)
        bg2 = s2.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
        bg2.fill.solid()
        bg2.fill.fore_color.rgb = LIGHT_BG
        bg2.line.fill.background()

        hdr = s2.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.95))
        hdr.fill.solid()
        hdr.fill.fore_color.rgb = NAVY
        hdr.line.fill.background()
        htb = s2.shapes.add_textbox(Inches(0.6), Inches(0.22), Inches(12), Inches(0.5))
        hp = htb.text_frame.paragraphs[0]
        hp.text = "DRILLING HYDRAULICS & PRESSURE WINDOW DIAGNOSTICS"
        hp.font.size = Pt(22)
        hp.font.bold = True
        hp.font.color.rgb = GOLD

        kpis = [
            ("Dynamic ECD", f"{physics_results.get('ecd_ppg', 0):.2f} ppg"),
            ("Bottom Hole Pressure", f"{physics_results.get('bottom_hole_pressure_psi', 0):,.1f} psi"),
            ("Annular Friction Loss", f"{physics_results.get('total_annular_dp_psi', 0):,.1f} psi"),
            ("Standpipe Pressure", f"{physics_results.get('standpipe_pressure_psi', 0):,.1f} psi"),
        ]
        for idx, (label, val) in enumerate(kpis):
            top = Inches(1.25 + idx * 1.35)
            card = s2.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.6), top, Inches(5.4), Inches(1.15))
            card.fill.solid()
            card.fill.fore_color.rgb = RGBColor(255, 255, 255)
            card.line.color.rgb = CYAN
            ctb = s2.shapes.add_textbox(Inches(0.8), top + Inches(0.15), Inches(5.0), Inches(0.9))
            cp1 = ctb.text_frame.paragraphs[0]
            cp1.text = label.upper()
            cp1.font.size = Pt(11)
            cp1.font.bold = True
            cp1.font.color.rgb = SLATE
            cp2 = ctb.text_frame.add_paragraph()
            cp2.text = val
            cp2.font.size = Pt(24)
            cp2.font.bold = True
            cp2.font.color.rgb = NAVY

        chart_buf = _generate_ecd_profile_chart(physics_results, diagnostic_results)
        s2.shapes.add_picture(chart_buf, Inches(6.4), Inches(1.25), width=Inches(6.3))

    if cementing_results or reservoir_results:
        s3 = prs.slides.add_slide(blank_layout)
        bg3 = s3.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
        bg3.fill.solid()
        bg3.fill.fore_color.rgb = LIGHT_BG
        bg3.line.fill.background()

        hdr3 = s3.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.95))
        hdr3.fill.solid()
        hdr3.fill.fore_color.rgb = NAVY
        hdr3.line.fill.background()
        htb3 = s3.shapes.add_textbox(Inches(0.6), Inches(0.22), Inches(12), Inches(0.5))
        hp3 = htb3.text_frame.paragraphs[0]
        hp3.text = "WELL COMPLETION, CEMENTING & RESERVOIR PERFORMANCE"
        hp3.font.size = Pt(22)
        hp3.font.bold = True
        hp3.font.color.rgb = CYAN

        body = s3.shapes.add_textbox(Inches(0.8), Inches(1.3), Inches(11.6), Inches(5.6))
        btf = body.text_frame
        btf.word_wrap = True
        if cementing_results:
            p = btf.paragraphs[0]
            p.text = "Primary Cementing Job Summary"
            p.font.size = Pt(20)
            p.font.bold = True
            p.font.color.rgb = NAVY
            for line in [
                f"• Lead Slurry Volume: {cementing_results.get('lead_slurry_volume_bbl', 0):.2f} bbl ({cementing_results.get('lead_cement_sacks', 0)} sacks)",
                f"• Tail Slurry Volume: {cementing_results.get('tail_slurry_volume_bbl', 0):.2f} bbl ({cementing_results.get('tail_cement_sacks', 0)} sacks)",
                f"• Spacer / Displacement: {cementing_results.get('spacer_volume_bbl', 0):.2f} bbl / {cementing_results.get('displacement_volume_bbl', 0):.2f} bbl",
                f"• Recommended Plug Bumping Pressure: {cementing_results.get('recommended_plug_bumping_pressure_psi', 0):,.1f} psi",
            ]:
                lp = btf.add_paragraph()
                lp.text = line
                lp.font.size = Pt(16)
                lp.font.color.rgb = SLATE
                lp.space_before = Pt(6)

        if reservoir_results:
            rp = btf.add_paragraph()
            rp.text = f"Reservoir Engineering — {reservoir_results.get('module', 'Analysis')}"
            rp.font.size = Pt(20)
            rp.font.bold = True
            rp.font.color.rgb = NAVY
            rp.space_before = Pt(20)
            for k, v in list(reservoir_results.get("data", {}).items())[:6]:
                lp = btf.add_paragraph()
                val_str = f"{v:,.3f}" if isinstance(v, float) else str(v)
                lp.text = f"• {k.replace('_', ' ').title()}: {val_str}"
                lp.font.size = Pt(16)
                lp.font.color.rgb = SLATE
                lp.space_before = Pt(4)

    buf = io.BytesIO()
    prs.save(buf)
    buf.seek(0)
    return buf
