import os
import html
import base64
import asyncio
import concurrent.futures
import pandas as pd
import streamlit as st
from sqlalchemy import select, or_
from sqlalchemy.exc import IntegrityError

from database import init_db, AsyncSessionLocal, UserModel
from auth import get_password_hash, verify_password
from security import validate_password_strength, check_rate_limit, record_failed_login, clear_failed_logins
from ui.drilling import render_drilling_sidebar, render_drilling_workspace
from ui.reservoir import render_reservoir_workspace

PAGE_ICON = "logo.png" if os.path.exists("logo.png") else "⛽"

st.set_page_config(
    page_title="PetroNexa — Petroleum Engineering Platform",
    page_icon=PAGE_ICON,
    layout="wide",
    initial_sidebar_state="expanded",
)


def run_async_task(coro_fn, *args, **kwargs):
    def worker():
        return asyncio.run(coro_fn(*args, **kwargs))

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(worker)
        return future.result()


@st.cache_resource
def bootstrap_database():
    run_async_task(init_db)
    return True


bootstrap_database()


def get_base64_image(file_path: str) -> str:
    if not os.path.exists(file_path):
        return ""
    try:
        with open(file_path, "rb") as f:
            return base64.b64encode(f.read()).decode("utf-8")
    except (OSError, IOError):
        return ""


logo_base64 = get_base64_image("logo.png")

surface_mw_init = 12.5
default_segments_df = pd.DataFrame([
    {"Segment Name": "Surface Drill Pipe", "Length (ft)": 7000.0, "Pipe OD (in)": 5.0, "Pipe ID (in)": 4.276, "Hole ID (in)": 12.25, "Mud Weight (ppg)": surface_mw_init},
    {"Segment Name": "Heavy Weight Pipe", "Length (ft)": 2000.0, "Pipe OD (in)": 5.0, "Pipe ID (in)": 3.000, "Hole ID (in)": 8.50, "Mud Weight (ppg)": surface_mw_init},
    {"Segment Name": "Drill Collars / BHA", "Length (ft)": 1000.0, "Pipe OD (in)": 6.75, "Pipe ID (in)": 2.250, "Hole ID (in)": 8.50, "Mud Weight (ppg)": surface_mw_init},
])

defaults = {
    "authenticated": False,
    "user_info": None,
    "auto_pv": None,
    "auto_yp": None,
    "auto_mw": None,
    "parsed": False,
    "latest_results": None,
    "latest_diagnostics": None,
    "sim_metadata": None,
    "cementing_results": None,
    "cementing_params": None,
    "latest_reservoir": None,
    "segments_df": default_segments_df,
    "gradient_df": pd.DataFrame({
        "Depth (ft)": [5000.0, 10000.0],
        "Pore Pressure (ppg)": [9.0, 9.5],
        "Fracture Gradient (ppg)": [14.0, 15.5],
    }),
}
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v

st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');
@import url('https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.0/css/all.min.css');

* { font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif; }

.main-header {
    font-size: 2.35rem;
    font-weight: 800;
    letter-spacing: -0.03em;
    background: linear-gradient(90deg, #0284c7 0%, #6366f1 45%, #ec4899 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    margin: 0;
    line-height: 1.2;
}
.sub-header {
    font-size: 0.96rem;
    font-weight: 600;
    color: #0f766e;
    margin-top: 0.25rem;
    margin-bottom: 1.4rem;
    padding-bottom: 0.7rem;
    border-bottom: 2px solid #e0f2fe;
}
.metric-card {
    background: linear-gradient(135deg, #ffffff 0%, #f0f9ff 100%);
    border: 1px solid #bae6fd;
    border-left: 5px solid #0284c7;
    border-radius: 14px;
    padding: 1.1rem 1.25rem;
    box-shadow: 0 4px 14px rgba(2, 132, 199, 0.08);
    transition: all 0.2s ease;
    height: 100%;
}
.metric-card:hover {
    transform: translateY(-3px);
    box-shadow: 0 8px 22px rgba(99, 102, 241, 0.16);
    border-left-color: #6366f1;
}
.metric-card .label {
    font-size: 0.74rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #0369a1;
    display: flex;
    align-items: center;
    gap: 6px;
    margin-bottom: 0.35rem;
}
.metric-card .value {
    font-size: 1.65rem;
    font-weight: 800;
    background: linear-gradient(90deg, #1e3a8a, #0284c7);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    line-height: 1.2;
}
.sidebar-heading {
    font-size: 0.84rem;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.07em;
    color: #0284c7;
    margin-top: 1.2rem;
    margin-bottom: 0.45rem;
}
.section-title {
    font-size: 1.22rem;
    font-weight: 800;
    background: linear-gradient(90deg, #1d4ed8 0%, #0d9488 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    margin-bottom: 0.35rem;
    display: flex;
    align-items: center;
    gap: 0.5rem;
}
.section-caption { font-size: 0.88rem; font-weight: 500; color: #475569; margin-bottom: 1.15rem; }
.stale-badge {
    background: linear-gradient(90deg, #fef3c7, #ffedd5);
    color: #9a3412;
    padding: 0.4rem 0.75rem;
    border-radius: 8px;
    font-size: 0.8rem;
    font-weight: 700;
    margin-bottom: 0.9rem;
    border: 1px solid #fdba74;
}
.footer { font-size: 0.78rem; font-weight: 600; text-align: center; margin-top: 2.8rem; padding-top: 1.1rem; border-top: 1px solid #e2e8f0; color: #6366f1; }

html.theme-dark .main-header, [data-theme="dark"] .main-header {
    background: linear-gradient(90deg, #38bdf8 0%, #818cf8 50%, #f472b6 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
}
html.theme-dark .sub-header, [data-theme="dark"] .sub-header { color: #34d399 !important; border-bottom-color: #1e293b !important; }
html.theme-dark .metric-card, [data-theme="dark"] .metric-card { background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%) !important; border-color: #334155 !important; border-left-color: #38bdf8 !important; }
html.theme-dark .metric-card .label, [data-theme="dark"] .metric-card .label { color: #7dd3fc !important; }
html.theme-dark .metric-card .value, [data-theme="dark"] .metric-card .value {
    background: linear-gradient(90deg, #facc15, #38bdf8);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
}
html.theme-dark .section-title, [data-theme="dark"] .section-title {
    background: linear-gradient(90deg, #38bdf8 0%, #34d399 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
}
</style>
""",
    unsafe_allow_html=True,
)


async def process_authentication(mode, email_val, password_val, profile=None):
    """Register or authenticate a user with strong password policy and brute-force rate limiting."""
    email_val = email_val.strip().lower()
    profile = profile or {}

    async with AsyncSessionLocal() as session:
        if mode == "Register Account":
            try:
                username_val = (profile.get("username") or "").strip()
                full_name_val = (profile.get("full_name") or "").strip()
                ok_pw, pw_msg = validate_password_strength(password_val)
                if not ok_pw:
                    return False, pw_msg
                if not full_name_val:
                    return False, "Please enter your full name."
                if len(username_val) < 2:
                    return False, "Username must contain at least 2 characters."
                if "@" not in email_val or email_val.startswith("@") or email_val.endswith("@"):
                    return False, "Please enter a valid email address."
                if profile.get("account_type") not in {"student", "professional"}:
                    return False, "Please choose Student or Professional."
                if profile.get("account_type") == "student" and not (profile.get("study_level") and profile.get("programme")):
                    return False, "Please provide your study level and programme."
                if profile.get("account_type") == "professional" and not profile.get("job_title"):
                    return False, "Please select your job title or specialisation."

                existing = await session.execute(
                    select(UserModel).where(
                        or_(UserModel.email == email_val, UserModel.username == username_val)
                    )
                )
                if existing.scalar_one_or_none():
                    return False, "Email or username already registered. Please sign in or choose another."

                new_user = UserModel(
                    username=username_val,
                    email=email_val,
                    hashed_password=get_password_hash(password_val),
                    role="drilling_engineer",
                    company_name=(profile.get("organisation") or "").strip(),
                    full_name=full_name_val,
                    phone_number=(profile.get("phone_number") or "").strip(),
                    country=(profile.get("country") or "").strip(),
                    account_type=profile.get("account_type", "professional"),
                    study_level=(profile.get("study_level") or "").strip(),
                    programme=(profile.get("programme") or "").strip(),
                    job_title=(profile.get("job_title") or "").strip(),
                    sms_opt_in=bool(profile.get("sms_opt_in", False)),
                )
                session.add(new_user)
                await session.commit()
                return True, "Account created successfully. You can now sign in."
            except IntegrityError:
                await session.rollback()
                return False, "Registration failed: email or username already exists."
            except Exception:
                await session.rollback()
                return False, "Registration failed. Please check your details and try again."
        else:
            allowed, retry_after = check_rate_limit(email_val)
            if not allowed:
                return False, f"Too many failed login attempts. Please try again in {retry_after} seconds."
            try:
                result = await session.execute(
                    select(UserModel).where(UserModel.email == email_val)
                )
                user = result.scalar_one_or_none()
                if user and verify_password(password_val, user.hashed_password):
                    clear_failed_logins(email_val)
                    return True, {
                        "id": user.id,
                        "username": user.username,
                        "full_name": getattr(user, "full_name", "") or user.username,
                        "email": user.email,
                        "phone_number": getattr(user, "phone_number", "") or "",
                        "role": user.role,
                        "account_type": getattr(user, "account_type", "professional") or "professional",
                        "company": user.company_name or "",
                        "country": getattr(user, "country", "") or "",
                        "study_level": getattr(user, "study_level", "") or "",
                        "programme": getattr(user, "programme", "") or "",
                        "job_title": getattr(user, "job_title", "") or "",
                    }
                record_failed_login(email_val)
                return False, "Invalid email or password."
            except Exception:
                return False, "Login failed. Please check your details and try again."


if not st.session_state.authenticated:
    logo_html = f'<img src="data:image/png;base64,{logo_base64}" style="height: 4.2rem; margin-bottom: 0.9rem;">' if logo_base64 else ""
    st.markdown(
        f"""
        <div style="text-align:center; padding: 2.5rem 0 1.2rem 0;">
            {logo_html}
            <div class="main-header">PetroNexa</div>
            <div class="sub-header" style="border:none; margin-bottom:0;">
                Petroleum Engineering Intelligence Platform
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    auth_mode = st.radio("Welcome to PetroNexa", ["Login", "Register Account"], horizontal=True)
    account_type = "professional"
    if auth_mode == "Register Account":
        account_type = st.radio(
            "I am registering as",
            ["Tertiary Student", "Working Professional"],
            horizontal=True,
            key="registration_account_type",
        )
        account_type = "student" if account_type == "Tertiary Student" else "professional"

    with st.form("auth_form"):
        email = st.text_input("Email address", placeholder="you@example.com")
        password = st.text_input("Password (min 8 chars, upper, lower & number)", type="password")
        profile = {}
        if auth_mode == "Register Account":
            st.caption("Create your account to unlock Drilling Hydraulics, Cementing, Reservoir Engineering & Executive Exports.")
            profile["full_name"] = st.text_input("Full name", placeholder="Your first and last name")
            profile["username"] = st.text_input("Username", placeholder="Choose a unique username")
            profile["phone_number"] = st.text_input("Mobile number", placeholder="Include country code, e.g. +233...")
            profile["country"] = st.text_input("Country", value="Ghana")
            profile["account_type"] = account_type
            profile["organisation"] = st.text_input(
                "University or institution" if account_type == "student" else "Company name (or Independent)",
                placeholder="Enter your institution or company",
            )
            if account_type == "student":
                profile["study_level"] = st.selectbox(
                    "Level of study",
                    ["Undergraduate", "Postgraduate — Master's", "Doctoral — PhD", "Diploma or other"],
                )
                profile["programme"] = st.text_input("Programme of study", value="Petroleum Engineering")
                profile["job_title"] = ""
            else:
                profile["job_title"] = st.selectbox(
                    "Job title or specialisation",
                    ["Petroleum Engineer", "Drilling Engineer", "Reservoir Engineer", "Production Engineer", "Petrophysicist", "Other engineering role"],
                )
                profile["study_level"] = ""
                profile["programme"] = ""
            profile["sms_opt_in"] = st.checkbox(
                "I agree to receive optional PetroNexa SMS updates and product announcements."
            )

        submit_label = "Sign in" if auth_mode == "Login" else "Create account"
        submit = st.form_submit_button(submit_label, use_container_width=True, type="primary")
        if submit:
            if not email or not password:
                st.error("Please enter both email address and password.")
            elif auth_mode == "Register Account" and (not profile.get("full_name") or not profile.get("username") or not profile.get("organisation")):
                st.error("Please complete your name, username and institution/company fields.")
            elif auth_mode == "Register Account" and not profile.get("phone_number"):
                st.error("Please enter a mobile number.")
            else:
                success, response = run_async_task(
                    process_authentication, auth_mode, email, password, profile
                )
                if auth_mode == "Register Account":
                    if success:
                        st.success(response)
                    else:
                        st.error(response)
                else:
                    if success:
                        st.session_state.authenticated = True
                        st.session_state.user_info = response
                        st.rerun()
                    else:
                        st.error(response)
    st.stop()


h1, h2 = st.columns([1, 11])
with h1:
    if os.path.exists("logo.png"):
        st.image("logo.png", width=68)
    else:
        st.markdown("## ⛽")
with h2:
    user_data = st.session_state.user_info or {"username": "Engineer", "full_name": "Engineer", "company": "", "account_type": "professional"}
    company_display = user_data.get("company") or ("Independent" if user_data.get("account_type") == "professional" else "Student")
    profile_name = html.escape(str(user_data.get("full_name") or user_data.get("username") or "Engineer"))
    account_label = "Tertiary Student" if user_data.get("account_type") == "student" else "Professional"
    company_display = html.escape(str(company_display))
    st.markdown(
        f"""
        <div class="main-header" style="margin-top:0.35rem;">PetroNexa</div>
        <div class="sub-header" style="margin-bottom:0.4rem; padding-bottom:0.5rem;">
            <i class="fas fa-user-circle"></i> {profile_name} ({account_label})
            &nbsp;·&nbsp;
            <i class="fas fa-building"></i> {company_display}
        </div>
        """,
        unsafe_allow_html=True,
    )


with st.sidebar:
    if os.path.exists("logo.png"):
        st.image("logo.png", width=38)
    st.markdown("### PetroNexa Engineering")
    discipline = st.radio(
        "Engineering Discipline",
        ["Drilling Engineering", "Reservoir Engineering"],
        key="engineering_discipline",
    )

if discipline == "Drilling Engineering":
    drilling_controls = render_drilling_sidebar()
    render_drilling_workspace(drilling_controls, user_data)
else:
    with st.sidebar:
        st.markdown('<div class="sidebar-heading">Reservoir Workspace</div>', unsafe_allow_html=True)
        st.caption("Reservoir calculations are isolated from the drilling hydraulics workspace.")
        st.divider()
        if st.button("Log Out", use_container_width=True):
            st.session_state.authenticated = False
            st.session_state.user_info = None
            st.rerun()
    render_reservoir_workspace()

st.markdown('<div class="footer">© 2026 PetroNexa · Petroleum Engineering Intelligence Platform</div>', unsafe_allow_html=True)
