"""Preset + custom theme switcher for Streamlit (light themes + custom builder)."""
import streamlit as st

SOFT_SLATE_THEME = {
    "primary": "#BDE4E8",
    "background": "#FFFFFF",
    "secondary_bg": "#DBDBDB",
    "text": "#000000",
    "muted_text": "#333333",
    "border": "#4A4A4A",
    "input_bg": "#A6A6A6",
    "table_header_bg": "#225EA8",
    "success_bg": "#86B390",
    "success_text": "#0B1F10",
    "warning_bg": "#A85D64",
    "warning_text": "#1A0507",
    "info_bg": "#F5ECEF",
    "info_text": "#1F1216",
}

THEME_PRESETS = {
    "Soft Slate (Default)": dict(SOFT_SLATE_THEME),
    "Navy Financial": {
        "primary": "#1E4D8C",
        "background": "#FFFFFF",
        "secondary_bg": "#EEF2F7",
        "text": "#111827",
        "muted_text": "#4B5563",
        "border": "#CBD5E1",
        "input_bg": "#FFFFFF",
        "table_header_bg": "#E2E8F0",
        "success_bg": "#E6F4EA",
        "success_text": "#137333",
        "warning_bg": "#FFF4E5",
        "warning_text": "#9A5B00",
        "info_bg": "#E8F0FE",
        "info_text": "#1A56DB",
    },
    "Sage Warm": {
        "primary": "#2F6F4E",
        "background": "#FAF8F3",
        "secondary_bg": "#EFECE4",
        "text": "#1F2937",
        "muted_text": "#5B6472",
        "border": "#CFC9BC",
        "input_bg": "#FFFFFF",
        "table_header_bg": "#E5E0D5",
        "success_bg": "#E8F5E9",
        "success_text": "#1B5E20",
        "warning_bg": "#FFF4D6",
        "warning_text": "#8A5A00",
        "info_bg": "#E3F2FD",
        "info_text": "#1565C0",
    },
}

DEFAULT_THEME_NAME = "Soft Slate (Default)"


def render_swatch_row(palette: dict):
    swatches = [
        palette["primary"],
        palette["background"],
        palette["secondary_bg"],
        palette["text"],
        palette["border"],
        palette["success_bg"],
    ]
    boxes = "".join(
        f'<span style="display:inline-block;width:16px;height:16px;border-radius:3px;'
        f'background:{c};border:1px solid #888;margin-right:4px;"></span>'
        for c in swatches
    )
    st.markdown(f'<div style="margin-top:2px;margin-bottom:6px;">{boxes}</div>', unsafe_allow_html=True)


def get_active_palette() -> dict:
    theme_name = st.session_state.get("theme_name", DEFAULT_THEME_NAME)
    if theme_name == "Custom":
        return st.session_state.get("custom_theme", SOFT_SLATE_THEME)
    return THEME_PRESETS.get(theme_name, THEME_PRESETS[DEFAULT_THEME_NAME])


def get_css(palette: dict) -> str:
    t = palette
    return f"""
    <style>
    :root {{
        color-scheme: light;
    }}
    .stApp, [data-testid="stAppViewContainer"] {{
        background-color: {t['background']} !important;
        color: {t['text']} !important;
    }}
    .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp p, .stApp span, .stApp label,
    .stApp div[data-testid="stMarkdownContainer"] {{
        color: {t['text']};
    }}
    .stApp .stCaption, .stApp [data-testid="stCaptionContainer"] {{
        color: {t['muted_text']} !important;
    }}
    section[data-testid="stSidebar"] {{
        background-color: {t['secondary_bg']} !important;
        border-right: 1px solid {t['border']};
    }}
    section[data-testid="stSidebar"] * {{
        color: {t['text']} !important;
    }}
    div[data-testid="stMetric"] {{
        background-color: {t['secondary_bg']} !important;
        border: 1px solid {t['border']};
        border-radius: 8px;
        padding: 12px;
    }}
    div[data-testid="stMetricValue"], div[data-testid="stMetricLabel"] {{
        color: {t['text']} !important;
    }}
    div[data-testid="stExpander"] {{
        background-color: {t['secondary_bg']} !important;
        border: 1px solid {t['border']};
        border-radius: 8px;
    }}
    div[data-testid="stExpander"] summary, div[data-testid="stExpander"] * {{
        color: {t['text']} !important;
    }}
    .stTabs [data-baseweb="tab-list"] button {{
        color: {t['muted_text']} !important;
    }}
    .stTabs [aria-selected="true"] {{
        color: {t['text']} !important;
        border-bottom-color: {t['primary']} !important;
    }}
    .stButton > button[kind="primary"] {{
        background-color: {t['primary']} !important;
        color: {t['text']} !important;
        border: 1px solid {t['border']} !important;
    }}
    .stButton > button:not([kind="primary"]) {{
        background-color: {t['input_bg']} !important;
        color: {t['text']} !important;
        border: 1px solid {t['border']} !important;
    }}
    div[data-baseweb="select"] > div,
    div[data-baseweb="input"] > div,
    input, textarea,
    div[data-baseweb="base-input"] {{
        background-color: {t['input_bg']} !important;
        color: {t['text']} !important;
        border-color: {t['border']} !important;
    }}
    div[data-baseweb="select"] span,
    div[data-baseweb="select"] svg {{
        color: {t['text']} !important;
        fill: {t['text']} !important;
    }}
    div[data-baseweb="popover"] > div,
    div[data-baseweb="menu"],
    ul[role="listbox"] {{
        background-color: {t['input_bg']} !important;
        color: {t['text']} !important;
    }}
    ul[role="listbox"] li,
    div[data-baseweb="menu"] li {{
        color: {t['text']} !important;
    }}
    div[data-testid="stDataFrame"] {{
        background-color: {t['background']} !important;
        border: 1px solid {t['border']};
    }}
    .stDataFrame thead tr th {{
        background-color: {t['table_header_bg']} !important;
        color: #FFFFFF !important;
    }}
    .stDataFrame tbody tr td {{
        background-color: {t['input_bg']} !important;
        color: {t['text']} !important;
    }}
    div[data-testid="stAlert"] {{
        border-radius: 8px;
        border: 1px solid {t['border']} !important;
    }}
    div[data-testid="stAlert"] > div {{
        background-color: transparent !important;
    }}
    div[data-testid="stAlertContentSuccess"] {{
        background-color: {t['success_bg']} !important;
        color: {t['success_text']} !important;
    }}
    div[data-testid="stAlertContentWarning"] {{
        background-color: {t['warning_bg']} !important;
        color: {t['warning_text']} !important;
    }}
    div[data-testid="stAlertContentInfo"] {{
        background-color: {t['info_bg']} !important;
        color: {t['info_text']} !important;
    }}
    div[data-testid="stPopover"] button {{
        background-color: {t['secondary_bg']} !important;
        color: {t['text']} !important;
        border: 1px solid {t['border']} !important;
    }}
    </style>
    """


def inject_theme():
    palette = get_active_palette()
    st.markdown(get_css(palette), unsafe_allow_html=True)


def render_theme_switcher():
    if "theme_name" not in st.session_state:
        st.session_state["theme_name"] = DEFAULT_THEME_NAME
    if "custom_theme" not in st.session_state:
        st.session_state["custom_theme"] = dict(SOFT_SLATE_THEME)

    _, right_col = st.columns([8, 2])
    with right_col:
        with st.popover(f"Theme: {st.session_state['theme_name']}", use_container_width=True):
            st.caption("Preset themes")
            for name, palette in THEME_PRESETS.items():
                if st.button(name, key=f"theme_btn_{name}", use_container_width=True):
                    st.session_state["theme_name"] = name
                    st.rerun()
                render_swatch_row(palette)

            st.divider()
            st.caption("Custom theme")
            if st.button("Use Custom Theme", key="theme_btn_Custom", use_container_width=True):
                st.session_state["theme_name"] = "Custom"
                st.rerun()

            custom = dict(st.session_state.get("custom_theme", SOFT_SLATE_THEME))
            with st.expander("Customize colors", expanded=(st.session_state["theme_name"] == "Custom")):
                c1, c2 = st.columns(2)
                custom["primary"] = c1.color_picker("Primary / Accent", custom["primary"])
                custom["background"] = c2.color_picker("Background", custom["background"])
                custom["secondary_bg"] = c1.color_picker("Cards / Sidebar", custom["secondary_bg"])
                custom["text"] = c2.color_picker("Text", custom["text"])
                custom["border"] = c1.color_picker("Borders", custom["border"])
                custom["input_bg"] = c2.color_picker("Inputs / Tables", custom["input_bg"])
                custom["success_bg"] = c1.color_picker("Success Banner BG", custom["success_bg"])
                custom["warning_bg"] = c2.color_picker("Warning Banner BG", custom["warning_bg"])
                custom["info_bg"] = c1.color_picker("Info Banner BG", custom["info_bg"])
                custom["table_header_bg"] = c2.color_picker("Table Header BG", custom["table_header_bg"])

                def readable_text(hex_bg):
                    h = hex_bg.lstrip("#")
                    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
                    return "#111827" if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else "#F8FAFC"

                custom["success_text"] = readable_text(custom["success_bg"])
                custom["warning_text"] = readable_text(custom["warning_bg"])
                custom["info_text"] = readable_text(custom["info_bg"])
                custom["muted_text"] = custom["text"]

                st.session_state["custom_theme"] = custom
                if st.button("Apply Custom Colors", key="apply_custom_theme", type="primary", use_container_width=True):
                    st.session_state["theme_name"] = "Custom"
                    st.rerun()
                render_swatch_row(custom)

    inject_theme()