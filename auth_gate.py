"""
Auth Gate — Deal Catcher AI Agent
Renders the full Authentication UI (Sign In / Sign Up / Forgot Password / Reset Password).
Manages persistent sessions via streamlit-cookies-controller.

Usage in app.py (add BEFORE any other UI code):
────────────────────────────────────────────────
    from auth_gate import require_auth, render_signout_button
    if not require_auth():
        st.stop()
    # ... rest of app.py ...
────────────────────────────────────────────────
"""
from __future__ import annotations

import streamlit as st
from streamlit_cookies_controller import CookieController

from src.auth_db import init_db
from src.auth_service import AuthService

# ── AuthService: shared across all users, no UI → safe to cache ─────────────
@st.cache_resource
def _get_auth() -> AuthService:
    engine = init_db()
    return AuthService(engine=engine)


# ── CookieController: renders a hidden component on every rerun → NEVER cache
# Store in st.session_state so it is constructed once per user session and
# reused on every subsequent rerun without triggering CachedWidgetWarning.
def _get_cookies() -> CookieController:
    if "dc_cookie_controller" not in st.session_state:
        st.session_state["dc_cookie_controller"] = CookieController()
    return st.session_state["dc_cookie_controller"]


# ── CSS (injected once, matches the app's dark theme) ───────────────────────
_AUTH_CSS = """
<style>
/* ── Auth card ── */
.auth-card {
    max-width: 420px;
    margin: 3rem auto 0;
    background: #0c1219;
    border: 1px solid rgba(255,255,255,0.07);
    border-radius: 16px;
    padding: 2.4rem 2rem 2rem;
    box-shadow: 0 24px 64px rgba(0,0,0,0.5),
                0 0 0 1px rgba(0,212,160,0.05);
}

/* ── Auth hero ── */
.auth-hero {
    text-align: center;
    margin-bottom: 1.8rem;
}
.auth-logo {
    font-size: 2rem;
    color: #00d4aa;
    display: block;
    margin-bottom: 0.5rem;
    letter-spacing: -0.02em;
}
.auth-title {
    font-size: 1.45rem;
    font-weight: 800;
    letter-spacing: -0.03em;
    background: linear-gradient(130deg, #ffffff 30%, #00d4aa 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    background-clip: text;
    line-height: 1.1;
}
.auth-sub {
    font-size: 0.78rem;
    color: #4e5f72;
    margin-top: 0.35rem;
    letter-spacing: 0.01em;
}

/* ── Divider between tabs and form ── */
.auth-divider {
    border: none;
    border-top: 1px solid rgba(255,255,255,0.055);
    margin: 0 0 1.4rem;
}

/* ── Auth-specific tab strip ── */
.auth-tabs .stTabs [data-baseweb="tab-list"] {
    gap: 0;
    border-bottom: 1px solid rgba(255,255,255,0.07);
}
.auth-tabs .stTabs [data-baseweb="tab"] {
    font-size: 0.72rem;
    padding: 0.65rem 1.2rem;
}

/* ── Subtle field note ── */
.auth-note {
    font-size: 0.72rem;
    color: #4e5f72;
    text-align: center;
    margin-top: 0.6rem;
}
.auth-note a {
    color: #00d4aa;
    text-decoration: none;
    font-weight: 600;
}
.auth-note a:hover { text-decoration: underline; }

/* ── Session pill (top-right of main app) ── */
.session-pill {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    background: rgba(0,212,160,0.07);
    border: 1px solid rgba(0,212,160,0.16);
    border-radius: 20px;
    padding: 0.22rem 0.75rem;
    font-size: 0.7rem;
    font-weight: 600;
    color: #00d4aa;
    letter-spacing: 0.04em;
}

/* ── Reset form standalone ── */
.reset-card {
    max-width: 420px;
    margin: 4rem auto 0;
    background: #0c1219;
    border: 1px solid rgba(245,158,11,0.2);
    border-radius: 16px;
    padding: 2.4rem 2rem 2rem;
}
.reset-title {
    font-size: 1.2rem;
    font-weight: 800;
    color: #fff;
    margin-bottom: 0.4rem;
}
.reset-sub {
    font-size: 0.8rem;
    color: #4e5f72;
    margin-bottom: 1.4rem;
}
</style>
"""

COOKIE_NAME = "dc_session_token"


# ── Core auth check ──────────────────────────────────────────────────────────

def require_auth() -> bool:
    """
    Main auth gate. Call this at the top of app.py.
    Returns True if the user is authenticated (app should continue rendering).
    Returns False after rendering the auth UI (caller should st.stop()).
    """
    st.markdown(_AUTH_CSS, unsafe_allow_html=True)

    auth    = _get_auth()
    cookies = _get_cookies()

    # ── 1. Check for password-reset deep link ──
    params = st.query_params
    reset_token = params.get("reset_token")
    if reset_token:
        _render_reset_form(reset_token, auth)
        return False

    # ── 2. Already authenticated via session_state (current browser tab) ──
    if st.session_state.get("authenticated"):
        return True

    # ── 3. Check persistent cookie ──
    token = cookies.get(COOKIE_NAME)
    if token:
        user = auth.verify_session(str(token))
        if user:
            st.session_state["authenticated"] = True
            st.session_state["user_email"]    = user.email
            st.session_state["session_token"] = str(token)
            return True

    # ── 4. Show auth forms ──
    _render_auth_page(auth, cookies)
    return False


def render_signout_button(label: str = "Sign out") -> None:
    """
    Renders a minimal sign-out button.
    Place this in your top-right area alongside the user pill.
    """
    auth    = _get_auth()
    cookies = _get_cookies()

    email = st.session_state.get("user_email", "")
    st.markdown(
        f'<span class="session-pill">◈ {email}</span>',
        unsafe_allow_html=True,
    )
    if st.button(label, key="__signout_btn__"):
        token = st.session_state.get("session_token", "")
        if token:
            auth.sign_out(token)
        cookies.remove(COOKIE_NAME)
        for key in ("authenticated", "user_email", "session_token"):
            st.session_state.pop(key, None)
        st.rerun()


# ── Auth page renderer ────────────────────────────────────────────────────────

def _render_auth_page(auth: AuthService, cookies: CookieController) -> None:
    st.markdown(
        """
        <div class="auth-card">
          <div class="auth-hero">
            <span class="auth-logo">◈</span>
            <div class="auth-title">Deal Catcher M&A</div>
            <div class="auth-sub">Distressed Asset Intelligence · Private Access</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # We render the actual form OUTSIDE the HTML card (Streamlit widgets can't
    # be placed inside raw HTML). The CSS card is purely decorative framing.
    st.markdown("<div class='auth-tabs'>", unsafe_allow_html=True)
    tab_in, tab_up, tab_forgot = st.tabs(["Sign In", "Create Account", "Forgot Password"])
    st.markdown("</div>", unsafe_allow_html=True)

    with tab_in:
        _render_sign_in(auth, cookies)

    with tab_up:
        _render_sign_up(auth, cookies)

    with tab_forgot:
        _render_forgot_password(auth)


# ── Sign-In form ─────────────────────────────────────────────────────────────

def _render_sign_in(auth: AuthService, cookies: CookieController) -> None:
    with st.form("__signin_form__", clear_on_submit=False):
        st.markdown("<hr class='auth-divider'>", unsafe_allow_html=True)
        email    = st.text_input("Email address", placeholder="you@example.com",  key="si_email")
        password = st.text_input("Password",      placeholder="••••••••••••",     key="si_pwd", type="password")
        submitted = st.form_submit_button(
            "Sign In",
            use_container_width=True,
            type="primary",
        )

    if submitted:
        if not email or not password:
            st.error("Please enter your email and password.")
            return

        ok, msg, session = auth.sign_in(email, password)
        if ok and session:
            # Persist to cookie — expires ~10 years from now
            cookies.set(COOKIE_NAME, session.token, max_age=60 * 60 * 24 * 3650)
            st.session_state["authenticated"]  = True
            st.session_state["user_email"]     = session.email
            st.session_state["session_token"]  = session.token
            st.rerun()
        else:
            st.error(msg)


# ── Sign-Up form ─────────────────────────────────────────────────────────────

def _render_sign_up(auth: AuthService, cookies: CookieController) -> None:
    with st.form("__signup_form__", clear_on_submit=False):
        st.markdown("<hr class='auth-divider'>", unsafe_allow_html=True)
        email    = st.text_input("Email address",    placeholder="you@example.com", key="su_email")
        password = st.text_input("Password",         placeholder="Min. 8 characters", key="su_pwd",  type="password")
        confirm  = st.text_input("Confirm password", placeholder="Repeat password",   key="su_conf", type="password")
        submitted = st.form_submit_button(
            "Create Account",
            use_container_width=True,
            type="primary",
        )

    if submitted:
        if not email or not password or not confirm:
            st.error("All fields are required.")
            return
        if password != confirm:
            st.error("Passwords do not match.")
            return

        ok, msg, session = auth.sign_up(email, password)
        if ok and session:
            cookies.set(COOKIE_NAME, session.token, max_age=60 * 60 * 24 * 3650)
            st.session_state["authenticated"]  = True
            st.session_state["user_email"]     = session.email
            st.session_state["session_token"]  = session.token
            st.success(msg)
            st.rerun()
        else:
            st.error(msg)


# ── Forgot-Password form ──────────────────────────────────────────────────────

def _render_forgot_password(auth: AuthService) -> None:
    with st.form("__forgot_form__", clear_on_submit=True):
        st.markdown("<hr class='auth-divider'>", unsafe_allow_html=True)
        st.markdown(
            "<p style='color:#8895a7;font-size:0.82rem;margin-bottom:1rem;'>"
            "Enter the email you signed up with. If it's registered, "
            "you'll receive a password reset link valid for 15 minutes."
            "</p>",
            unsafe_allow_html=True,
        )
        email = st.text_input("Email address", placeholder="you@example.com", key="fp_email")
        submitted = st.form_submit_button(
            "Send Reset Link",
            use_container_width=True,
            type="primary",
        )

    if submitted:
        if not email:
            st.error("Please enter your email address.")
            return
        # Always show the same confirmation — never reveal whether email exists
        auth.request_password_reset(email)
        st.success(
            "If this email is registered, a reset link has been sent. "
            "Please check your inbox (and spam folder)."
        )


# ── Password-Reset form (reached via ?reset_token=...) ───────────────────────

def _render_reset_form(reset_token: str, auth: AuthService) -> None:
    st.markdown(
        """
        <div class="reset-card">
          <div class="reset-title">◈ Set New Password</div>
          <div class="reset-sub">
            Choose a strong password for your Deal Catcher account.<br>
            This link expires 15 minutes after it was requested.
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.form("__reset_form__", clear_on_submit=False):
        new_pwd = st.text_input(
            "New password",
            placeholder="Min. 8 characters",
            type="password",
            key="rp_pwd",
        )
        confirm = st.text_input(
            "Confirm new password",
            placeholder="Repeat new password",
            type="password",
            key="rp_conf",
        )
        submitted = st.form_submit_button(
            "Update Password",
            use_container_width=True,
            type="primary",
        )

    if submitted:
        if not new_pwd or not confirm:
            st.error("Both fields are required.")
            return
        if new_pwd != confirm:
            st.error("Passwords do not match.")
            return

        ok, msg = auth.complete_password_reset(reset_token, new_pwd)
        if ok:
            st.success(msg + " Redirecting to sign-in...")
            # Clear the reset_token query param and reload
            st.query_params.clear()
            st.rerun()
        else:
            st.error(msg)
