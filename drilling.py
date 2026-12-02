"""PetroNexa Streamlit drilling engineering UI."""
import os
from datetime import datetime, timezone
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from cementing_engine import PrimaryCementingInput, CementingEngine
from pdf_generator import generate_pdf_payload
from export_suite import generate_excel_workbook, generate_pptx_deck
from mud_parser import parse_mud_report
from gradients import PressureGradientProfile
from benchmarks import compare_cementing_results
from physics import DrillingHydraulicsEngine, WellSegment, DiagnosticEngine


def validate_hydraulics_inputs(
    total_depth: float,
    tvd: float,
    flow_rate: float,
    surface_mw: float,
    pv: float,
    yp: float,
    segments_df: pd.DataFrame,
) -> list:
    errors = []

    if total_depth <= 0:
        errors.append("Total Depth (MD) must be greater than zero.")
    if tvd <= 0:
        errors.append("True Vertical Depth (TVD) must be greater than zero.")
    if tvd > total_depth:
        errors.append("TVD cannot exceed Total Depth (MD).")
    if flow_rate <= 0:
        errors.append("Flow rate must be greater than zero.")
    if surface_mw <= 0:
        errors.append("Surface Mud Weight must be greater than zero.")
    if pv < 0:
        errors.append("Plastic Viscosity cannot be negative.")
    if yp < 0:
        errors.append("Yield Point cannot be negative.")

    required_columns = ["Length (ft)", "Pipe OD (in)", "Pipe ID (in)", "Hole ID (in)", "Mud Weight (ppg)"]
    missing = [col for col in required_columns if col not in segments_df.columns]
    if missing:
        errors.extend([f"Missing drill string column: {col}" for col in missing])
        return errors

    if segments_df.empty:
        errors.append("At least one drill-string segment is required.")
        return errors

    for idx, row in segments_df.iterrows():
        seg_num = idx + 1
        try:
            length = float(row["Length (ft)"])
            p_od = float(row["Pipe OD (in)"])
            p_id = float(row["Pipe ID (in)"])
            h_id = float(row["Hole ID (in)"])
            m_wt = float(row["Mud Weight (ppg)"])
        except (TypeError, ValueError):
            errors.append(f"Segment {seg_num}: all geometry and mud-property values must be numeric.")
            continue

        if not np.isfinite([length, p_od, p_id, h_id, m_wt]).all():
            errors.append(f"Segment {seg_num}: values must be finite numbers.")
            continue

        if length <= 0:
            errors.append(f"Segment {seg_num}: Length must be greater than zero.")
        if p_id <= 0:
            errors.append(f"Segment {seg_num}: Pipe ID must be greater than zero.")
        if p_od <= p_id:
            errors.append(f"Segment {seg_num}: Pipe OD ({p_od:.3f} in) must be greater than Pipe ID ({p_id:.3f} in).")
        if h_id <= p_od:
            errors.append(f"Segment {seg_num}: Hole ID ({h_id:.3f} in) must be greater than Pipe OD ({p_od:.3f} in).")
        if m_wt <= 0:
            errors.append(f"Segment {seg_num}: Mud Weight must be greater than zero.")

    return errors


def evaluate_drilling_safety(results: dict, target_depth: float, gradient_df: pd.DataFrame):
    """Evaluates ECD relative to pore and fracture pressures dynamically using DiagnosticEngine."""
    gdf = gradient_df.copy().apply(pd.to_numeric, errors="coerce").dropna()
    pore_limit = 9.0
    frac_limit = 15.0
    gradient_source = "Default Screening Limits (9.0 / 15.0 ppg)"
    gradient_error = None
    is_fallback = True

    if not gdf.empty:
        try:
            profile = PressureGradientProfile(
                depths=gdf["Depth (ft)"].tolist(),
                pore_pressures=gdf["Pore Pressure (ppg)"].tolist(),
                frac_gradients=gdf["Fracture Gradient (ppg)"].tolist(),
            )
            safe_win = profile.get_safe_window(target_depth)
            frac_limit = safe_win["fracture"]
            pore_limit = safe_win["pore"]
            gradient_source = "Configured Pressure-Gradient Profile"
            is_fallback = False
        except Exception as exc:
            gradient_error = str(exc)

    diag_engine = DiagnosticEngine()
    diag_res = diag_engine.analyze_telemetry(
        physics_metrics=results,
        pore_limit=pore_limit,
        frac_limit=frac_limit,
        baseline_esd_ppg=results.get("surface_mud_weight_ppg"),
    )

    diag_res.update({
        "gradient_source": gradient_source,
        "gradient_error": gradient_error,
        "is_fallback": is_fallback,
    })
    return diag_res


def render_drilling_sidebar():
    """Render drilling-specific sidebar controls and return their values."""
    with st.sidebar:
        st.markdown("### 🛠️ Drilling Engineering Controls")

        with st.expander("Project Details", expanded=False):
            project_name = st.text_input("Project / Well Name", value="Wilcox Deep Target")
            rig_name = st.text_input("Rig Name", value="Rig-05 Executive")

        with st.expander("Well Geometry", expanded=True):
            total_depth = st.number_input("Total Depth / MD (ft)", value=10000.0, step=500.0)
            tvd = st.number_input("True Vertical Depth – TVD (ft)", value=10000.0, step=500.0)
            flow_rate = st.number_input("Flow Rate (GPM)", value=550.0, step=25.0)

        with st.expander("Mud Properties", expanded=True):
            default_mw = st.session_state.auto_mw if st.session_state.auto_mw is not None else 12.5
            surface_mw = st.number_input("Surface Mud Weight (ppg)", value=default_mw, step=0.1)
            default_pv = st.session_state.auto_pv if st.session_state.auto_pv is not None else 22.0
            default_yp = st.session_state.auto_yp if st.session_state.auto_yp is not None else 16.0
            pv = st.number_input("Plastic Viscosity (cP)", value=default_pv, step=1.0)
            yp = st.number_input("Yield Point (lb/100ft²)", value=default_yp, step=1.0)

        st.divider()
        st.markdown('<div class="sidebar-heading"><i class="fas fa-file-upload"></i> Mud Report Upload</div>', unsafe_allow_html=True)
        uploaded_file = st.file_uploader("CSV or Excel", type=["csv", "xlsx"], key="mud_uploader")
        if uploaded_file is not None and not st.session_state.parsed:
            try:
                filename_lower = uploaded_file.name.lower()
                file_type = "csv" if filename_lower.endswith(".csv") else "excel"
                data = parse_mud_report(uploaded_file.read(), file_type)
                st.session_state.auto_pv = data["pv_cp"]
                st.session_state.auto_yp = data["yp"]
                st.session_state.auto_mw = data["mw_ppg"]
                st.session_state.parsed = True
                st.sidebar.success(f"Parsed · PV={data['pv_cp']:.1f} · YP={data['yp']:.1f} · MW={data['mw_ppg']:.2f} ppg")
            except Exception as e:
                st.sidebar.error(f"Parse error: {e}")
        if uploaded_file is None and st.session_state.parsed:
            st.session_state.parsed = False

        st.divider()
        st.markdown('<div class="sidebar-heading"><i class="fas fa-chart-line"></i> Pore / Fracture Gradients</div>', unsafe_allow_html=True)
        grad_df = st.data_editor(st.session_state.gradient_df, num_rows="dynamic", key="gradient_editor")
        st.session_state.gradient_df = grad_df

        st.divider()
        if st.button("Log Out", use_container_width=True):
            st.session_state.authenticated = False
            st.session_state.user_info = None
            st.rerun()

    return {
        "project_name": project_name,
        "rig_name": rig_name,
        "total_depth": total_depth,
        "tvd": tvd,
        "flow_rate": flow_rate,
        "surface_mw": surface_mw,
        "pv": pv,
        "yp": yp,
    }


def render_drilling_workspace(controls, user_data):
    """Render modernized drilling engineering workspace with PDF, Excel & PowerPoint exports."""
    total_depth = controls["total_depth"]
    tvd = controls["tvd"]
    flow_rate = controls["flow_rate"]
    surface_mw = controls["surface_mw"]
    pv = controls["pv"]
    yp = controls["yp"]
    project_name = controls["project_name"]
    rig_name = controls["rig_name"]

    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "⚡ Hydraulics Matrix",
        "🌐 3D Well Trajectory",
        "🩺 Drilling Diagnostics",
        "🏗️ Cementing Design",
        "📊 Executive Export (PDF / Excel / PPTX)",
    ])

    # ---------- TAB 1: HYDRAULICS MATRIX ----------
    with tab1:
        st.markdown('<div class="section-title"><i class="fas fa-tachometer-alt"></i> Multi-Segment Drill String Geometry</div>', unsafe_allow_html=True)

        edited_segments = st.data_editor(
            st.session_state["segments_df"],
            num_rows="dynamic",
            use_container_width=True,
            key="segment_editor_grid",
        )
        st.session_state["segments_df"] = edited_segments

        total_seg_length = edited_segments["Length (ft)"].sum() if "Length (ft)" in edited_segments.columns else 0.0
        if abs(total_seg_length - total_depth) > 1.0:
            st.warning(f"⚠️ Drill-string segment total ({total_seg_length:,.0f} ft) does not match configured well MD ({total_depth:,.0f} ft).")

        if st.button("Run Hydraulics Simulation", type="primary", use_container_width=True):
            validation_errors = validate_hydraulics_inputs(
                total_depth, tvd, flow_rate, surface_mw, pv, yp, edited_segments
            )

            if validation_errors:
                for err in validation_errors:
                    st.error(err)
            else:
                with st.spinner("Calculating wellbore hydraulics..."):
                    try:
                        engine = DrillingHydraulicsEngine(
                            surface_mud_weight_ppg=surface_mw,
                            flow_rate_gpm=flow_rate,
                            total_depth_ft=total_depth,
                            plastic_viscosity_cp=pv,
                            yield_point_lb_100ft2=yp,
                            true_vertical_depth_ft=tvd,
                        )

                        current_top_ft = 0.0
                        for _, row in edited_segments.iterrows():
                            seg_length = float(row["Length (ft)"])
                            bottom_ft = current_top_ft + seg_length

                            engine.add_segment(
                                WellSegment(
                                    name=str(row["Segment Name"]),
                                    top_depth_ft=current_top_ft,
                                    bottom_depth_ft=bottom_ft,
                                    pipe_od_in=float(row["Pipe OD (in)"]),
                                    pipe_id_in=float(row["Pipe ID (in)"]),
                                    hole_id_in=float(row["Hole ID (in)"]),
                                    mud_weight_ppg=float(row["Mud Weight (ppg)"]),
                                    viscosity_cp=pv,
                                    yield_point_lb_100ft2=yp,
                                )
                            )
                            current_top_ft = bottom_ft

                        results = engine.solve()
                        st.session_state.latest_results = results

                        diag_obj = evaluate_drilling_safety(results, tvd, st.session_state.gradient_df)
                        st.session_state.latest_diagnostics = diag_obj

                        st.session_state.sim_metadata = {
                            "timestamp": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
                            "mw": surface_mw,
                            "flow_rate": flow_rate,
                            "td": total_depth,
                            "tvd": tvd,
                        }
                    except Exception as e:
                        st.error(f"Hydraulics calculation error: {str(e)}")

        if st.session_state.latest_results is not None:
            results = st.session_state.latest_results
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                st.markdown(f'<div class="metric-card"><div class="label">Dynamic ECD</div><div class="value">{results["ecd_ppg"]:.2f} ppg</div></div>', unsafe_allow_html=True)
            with c2:
                st.markdown(f'<div class="metric-card"><div class="label">Bottom Hole Pressure</div><div class="value">{results["bottom_hole_pressure_psi"]:,.1f} psi</div></div>', unsafe_allow_html=True)
            with c3:
                st.markdown(f'<div class="metric-card"><div class="label">Annular Friction Loss</div><div class="value">{results["total_annular_dp_psi"]:,.1f} psi</div></div>', unsafe_allow_html=True)
            with c4:
                st.markdown(f'<div class="metric-card"><div class="label">Standpipe Pressure</div><div class="value">{results["standpipe_pressure_psi"]:,.1f} psi</div></div>', unsafe_allow_html=True)

            st.markdown('<div class="section-title" style="margin-top:1.6rem;"><i class="fas fa-list-ul"></i> Segment Breakdown</div>', unsafe_allow_html=True)
            st.dataframe(pd.DataFrame(results["segment_breakdown"]), use_container_width=True, hide_index=True)

    # ---------- TAB 2: 3D WELL TRAJECTORY ----------
    with tab2:
        st.markdown('<div class="section-title"><i class="fas fa-globe"></i> 3D Directional S-Well Profile</div>', unsafe_allow_html=True)

        tc1, tc2, tc3, tc4, tc5 = st.columns(5)
        with tc1:
            kop_ft = st.number_input("Kick-Off Point (KOP ft)", value=2000.0, step=500.0)
        with tc2:
            max_inc_deg = st.number_input("Max Inclination (deg)", value=45.0, min_value=0.0, max_value=180.0, step=5.0)
        with tc3:
            dop_ft = st.number_input("Drop-Off Point (DOP ft)", value=7000.0, step=500.0)
        with tc4:
            final_inc_deg = st.number_input("Final Inclination (deg)", value=0.0, min_value=0.0, max_value=180.0, step=5.0)
        with tc5:
            azimuth_deg = st.number_input("Azimuth Angle (deg)", value=60.0, min_value=0.0, max_value=360.0, step=10.0)

        traj_errors = []
        if kop_ft <= 0:
            traj_errors.append("Kick-Off Point (KOP) must be greater than zero.")
        if dop_ft <= kop_ft + 500.0:
            traj_errors.append(f"Drop-Off Point ({dop_ft:,.0f} ft) must be at least 500 ft deeper than KOP ({kop_ft:,.0f} ft).")
        if total_depth <= dop_ft + 500.0:
            traj_errors.append(f"Total Depth ({total_depth:,.0f} ft) must be at least 500 ft deeper than DOP ({dop_ft:,.0f} ft).")
        if final_inc_deg > max_inc_deg:
            traj_errors.append("Final inclination cannot exceed maximum inclination.")

        if traj_errors:
            for err in traj_errors:
                st.error(err)
        else:
            build_length = (dop_ft - kop_ft) * 0.4
            build_end = kop_ft + build_length
            drop_end = dop_ft + (total_depth - dop_ft) * 0.6

            md = np.linspace(0, total_depth, 250)
            inc = np.zeros_like(md)
            az = np.radians(np.full_like(md, azimuth_deg))

            for i, depth in enumerate(md):
                if depth <= kop_ft:
                    inc[i] = 0.0
                elif kop_ft < depth <= build_end:
                    frac = (depth - kop_ft) / (build_end - kop_ft)
                    inc[i] = np.radians(max_inc_deg * frac)
                elif build_end < depth <= dop_ft:
                    inc[i] = np.radians(max_inc_deg)
                elif dop_ft < depth <= drop_end:
                    frac = (depth - dop_ft) / (drop_end - dop_ft)
                    current_inc = max_inc_deg - (max_inc_deg - final_inc_deg) * frac
                    inc[i] = np.radians(current_inc)
                else:
                    inc[i] = np.radians(final_inc_deg)

            x, y, z = np.zeros_like(md), np.zeros_like(md), np.zeros_like(md)
            for i in range(1, len(md)):
                dmd = md[i] - md[i - 1]
                avg_inc = (inc[i] + inc[i - 1]) / 2.0
                avg_az = (az[i] + az[i - 1]) / 2.0
                x[i] = x[i - 1] + dmd * np.sin(avg_inc) * np.cos(avg_az)
                y[i] = y[i - 1] + dmd * np.sin(avg_inc) * np.sin(avg_az)
                z[i] = z[i - 1] + dmd * np.cos(avg_inc)

            fig = go.Figure()
            fig.add_trace(go.Scatter3d(
                x=x, y=y, z=z, mode="lines",
                line=dict(color=z, colorscale="Turbo", width=7, showscale=True, colorbar=dict(title="TVD (ft)")),
                name="S-Well Trajectory",
            ))
            fig.update_layout(
                scene=dict(
                    xaxis_title="Easting (ft)", yaxis_title="Northing (ft)", zaxis_title="TVD (ft)",
                    zaxis=dict(autorange="reversed"),
                ),
                margin=dict(l=0, r=0, b=0, t=30), height=600,
            )
            st.plotly_chart(fig, use_container_width=True)

    # ---------- TAB 3: DRILLING DIAGNOSTICS ----------
    with tab3:
        st.markdown('<div class="section-title"><i class="fas fa-microchip"></i> Drilling Diagnostics Engine</div>', unsafe_allow_html=True)

        if st.session_state.latest_diagnostics is not None and st.session_state.sim_metadata is not None:
            meta = st.session_state.sim_metadata
            diag = st.session_state.latest_diagnostics

            st.markdown(
                f'<div class="stale-badge"><i class="fas fa-clock"></i> Active Simulation Timestamp: {meta["timestamp"]} · MW: {meta["mw"]} ppg · Flow: {meta["flow_rate"]} GPM · MD/TVD: {meta["td"]:,.0f}/{meta["tvd"]:,.0f} ft</div>',
                unsafe_allow_html=True,
            )

            st.caption(f"**Gradient Basis**: {diag.get('gradient_source', 'N/A')}")
            if diag.get("is_fallback"):
                st.warning("⚠️ Default screening limits applied (9.0 / 15.0 ppg). Configure custom pore/fracture gradients in the sidebar.")

            severity = diag.get("severity", "GREEN")
            matched_hazard = diag.get("matched_hazard", "None")
            detailed_diagnosis = diag.get("detailed_diagnosis", "")

            if severity == "RED":
                st.error(f"**HAZARD ALERT ({matched_hazard})**: {detailed_diagnosis}")
            elif severity == "YELLOW":
                st.warning(f"**OPERATIONAL WARNING ({matched_hazard})**: {detailed_diagnosis}")
            else:
                st.success(f"**NOMINAL HYDRAULICS PROFILE**: {detailed_diagnosis}")

            st.markdown("**Actionable Recommendations:**")
            for rec in diag.get("actionable_recommendations", []):
                st.write(f"• {rec}")

            if diag.get("flags"):
                for flag in diag["flags"]:
                    st.info(f"🚩 {flag}")
        else:
            st.info("Execute hydraulics simulation in the Hydraulics Matrix tab to render diagnostics.")

    # ---------- TAB 4: CEMENTING DESIGN ----------
    with tab4:
        st.markdown('<div class="section-title"><i class="fas fa-hard-hat"></i> Primary Cementing & Plug Engineering</div>', unsafe_allow_html=True)

        c1, c2 = st.columns(2)
        with c1:
            hole_dia = st.number_input("Hole Diameter (in)", value=8.5, min_value=4.0, step=0.5)
            casing_od = st.number_input("Casing OD (in)", value=7.0, min_value=2.0, step=0.5)
            casing_id = st.number_input("Casing ID (in)", value=6.276, min_value=1.0, step=0.1)
            interval_ft = st.number_input("Cemented Interval (ft)", value=5000.0, step=100.0)
            washout_pct = st.number_input("Washout (%)", value=15.0, min_value=0.0, step=1.0)
            shoe_track = st.number_input("Shoe Track (ft)", value=40.0, min_value=0.0, step=5.0)
        with c2:
            lead_dens = st.number_input("Lead Density (ppg)", value=12.5, min_value=1.0, step=0.1)
            tail_dens = st.number_input("Tail Density (ppg)", value=15.8, min_value=1.0, step=0.1)
            spacer_dens = st.number_input("Spacer Density (ppg)", value=11.0, min_value=1.0, step=0.1)
            disp_dens = st.number_input("Displacement Fluid Density (ppg)", value=10.0, min_value=1.0, step=0.1)
            tail_length = st.number_input("Tail Length (ft)", value=500.0, min_value=1.0, step=50.0)
            bht = st.number_input("Bottom Hole Temp (°F)", value=180.0, min_value=32.0, step=5.0)

        spacer_length = st.number_input("Spacer Annular Length (ft)", value=500.0, min_value=0.0, step=50.0)

        if st.button("Run Cementing Calculation", type="primary", use_container_width=True):
            cement_errors = []
            if casing_od <= casing_id:
                cement_errors.append("Casing OD must be strictly greater than Casing ID.")
            if hole_dia <= casing_od:
                cement_errors.append("Hole Diameter must be strictly greater than Casing OD.")
            if interval_ft <= 0:
                cement_errors.append("Cemented interval length must be greater than zero.")
            if shoe_track >= interval_ft:
                cement_errors.append(f"Shoe track length ({shoe_track:,.0f} ft) must be strictly less than cemented interval ({interval_ft:,.0f} ft).")
            if tail_length > interval_ft:
                cement_errors.append(f"Tail slurry length ({tail_length:,.0f} ft) cannot exceed cemented interval ({interval_ft:,.0f} ft).")

            if cement_errors:
                for err in cement_errors:
                    st.error(err)
            else:
                try:
                    params = PrimaryCementingInput(
                        hole_diameter_in=hole_dia,
                        casing_od_in=casing_od,
                        casing_id_in=casing_id,
                        interval_length_ft=interval_ft,
                        washout_factor_pct=washout_pct,
                        shoe_track_length_ft=shoe_track,
                        lead_slurry_density_ppg=lead_dens,
                        tail_slurry_density_ppg=tail_dens,
                        spacer_density_ppg=spacer_dens,
                        displacement_fluid_density_ppg=disp_dens,
                        tail_slurry_length_ft=tail_length,
                        bht_fahrenheit=bht,
                        spacer_annular_length_ft=spacer_length,
                        true_vertical_depth_ft=tvd,
                    )
                    engine = CementingEngine()
                    result = engine.design_primary_job(params)
                    st.session_state.cementing_results = result
                    st.session_state.cementing_params = {"casing_od": casing_od, "hole_dia": hole_dia, "interval_ft": interval_ft}

                    v1, v2, v3, v4 = st.columns(4)
                    v1.metric("Lead Slurry Volume", f"{result['lead_slurry_volume_bbl']:.2f} bbl", f"{result['lead_cement_sacks']} sacks")
                    v2.metric("Tail Slurry Volume", f"{result['tail_slurry_volume_bbl']:.2f} bbl", f"{result['tail_cement_sacks']} sacks")
                    v3.metric("Spacer Volume", f"{result['spacer_volume_bbl']:.2f} bbl")
                    v4.metric("Displacement Volume", f"{result['displacement_volume_bbl']:.2f} bbl")

                    st.metric("Recommended Plug Bumping Pressure", f"{result['recommended_plug_bumping_pressure_psi']:,.1f} psi")

                    st.markdown('<div class="section-title" style="margin-top:1.4rem;"><i class="fas fa-balance-scale"></i> Industry Cementing Benchmarks</div>', unsafe_allow_html=True)
                    benchmarks = compare_cementing_results(result, casing_od, hole_dia, interval_ft)
                    if "error" in benchmarks:
                        st.info(benchmarks["error"])
                    else:
                        bench_rows = [
                            {
                                "Component": "Lead Slurry (bbl)",
                                "PetroNexa Design": round(benchmarks["lead_slurry"]["software"], 2),
                                "Industry Benchmark": round(benchmarks["lead_slurry"]["industry"], 2),
                                "Deviation (%)": f"{benchmarks['lead_slurry']['deviation_pct']:+.1f}%",
                            },
                            {
                                "Component": "Tail Slurry (bbl)",
                                "PetroNexa Design": round(benchmarks["tail_slurry"]["software"], 2),
                                "Industry Benchmark": round(benchmarks["tail_slurry"]["industry"], 2),
                                "Deviation (%)": f"{benchmarks['tail_slurry']['deviation_pct']:+.1f}%",
                            },
                            {
                                "Component": "Spacer Volume (bbl)",
                                "PetroNexa Design": round(benchmarks["spacer"]["software"], 2),
                                "Industry Benchmark": round(benchmarks["spacer"]["industry"], 2),
                                "Deviation (%)": f"{benchmarks['spacer']['deviation_pct']:+.1f}%",
                            },
                        ]
                        st.dataframe(pd.DataFrame(bench_rows), use_container_width=True, hide_index=True)

                except Exception as e:
                    st.warning("The cementing design could not be completed. Please review the casing, hole, interval, and slurry inputs.")
                    with st.expander("Technical details (for troubleshooting)"):
                        st.code(str(e))

    # ---------- TAB 5: EXECUTIVE EXPORT SUITE ----------
    with tab5:
        st.markdown('<div class="section-title"><i class="fas fa-file-export"></i> Executive Report & Presentation Export Suite</div>', unsafe_allow_html=True)
        st.markdown('<div class="section-caption">Download technical PDF reports, multi-sheet Excel workbooks with embedded charts, or executive PowerPoint presentations.</div>', unsafe_allow_html=True)

        if st.session_state.latest_results is not None and st.session_state.latest_diagnostics is not None:
            project_meta = {
                "name": project_name,
                "rig_name": rig_name,
                "company": user_data.get("company", ""),
                "engineer": user_data.get("full_name") or user_data.get("username", "Engineer"),
            }
            ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

            col_pdf, col_xlsx, col_pptx = st.columns(3)
            with col_pdf:
                pdf_buffer = generate_pdf_payload(
                    project_meta,
                    st.session_state.latest_results,
                    st.session_state.latest_diagnostics,
                    engineer_name=project_meta["engineer"],
                    cementing_results=st.session_state.get("cementing_results"),
                )
                st.download_button(
                    label="📄 Download Technical PDF",
                    data=pdf_buffer,
                    file_name=f"PetroNexa_Report_{ts}.pdf",
                    mime="application/pdf",
                    type="primary",
                    use_container_width=True,
                )

            with col_xlsx:
                xlsx_buffer = generate_excel_workbook(
                    project_meta,
                    physics_results=st.session_state.latest_results,
                    diagnostic_results=st.session_state.latest_diagnostics,
                    cementing_results=st.session_state.get("cementing_results"),
                    reservoir_results=st.session_state.get("latest_reservoir"),
                )
                st.download_button(
                    label="📊 Download Excel Workbook (.xlsx)",
                    data=xlsx_buffer,
                    file_name=f"PetroNexa_Analysis_{ts}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                )

            with col_pptx:
                pptx_buffer = generate_pptx_deck(
                    project_meta,
                    physics_results=st.session_state.latest_results,
                    diagnostic_results=st.session_state.latest_diagnostics,
                    cementing_results=st.session_state.get("cementing_results"),
                    reservoir_results=st.session_state.get("latest_reservoir"),
                )
                st.download_button(
                    label="📽️ Download PowerPoint Deck (.pptx)",
                    data=pptx_buffer,
                    file_name=f"PetroNexa_Briefing_{ts}.pptx",
                    mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                    use_container_width=True,
                )
        else:
            st.warning("Run the Hydraulics Simulation in Tab 1 first to unlock PDF, Excel, and PowerPoint exports.")
