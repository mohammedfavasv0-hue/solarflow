"""Every colour of SolarFlow lives here, in two palettes: light and night.

The app reads the palette that is switched on. The Word and PDF proposal never uses
these colours, so it looks the same in both modes.

After changing a light colour, run this once, then close the app and start it again:
    .venv\\Scripts\\python.exe colors.py
That rewrites .streamlit/config.toml, the file Streamlit starts with.
"""

import json
from pathlib import Path
from types import SimpleNamespace

LIGHT = {
    "BASE": "light",
    # main colour
    "PRIMARY": "#1B7F34",
    "PRIMARY_HOVER": "#15692B",
    "ON_PRIMARY": "#FFFFFF",
    "ACCENT": "#1B7F34",       # green words: links and the chosen tab
    # left panel
    "PANEL": "#12261B",
    "PANEL_TEXT": "#D5E3DA",
    "PANEL_MUTED": "#A9BDB0",
    "PANEL_HOVER": "#1E3A2A",
    "SUN": "#F5B82E",
    # page
    "PAGE": "#F4F6F5",
    "CARD": "#FFFFFF",
    "BORDER": "#E1E7E3",
    "TEXT": "#1F2937",
    "TEXT_SECOND": "#6B7280",
    "TABLE_HEAD": "#F8FAF9",
    "ZEBRA": "#F7F8F9",
    "INPUT_BACK": "#FFFFFF",
    "INPUT_BORDER": "#C9D3CD",
    "LATE_ROW": "#FDF3F3",
    # badges: (background, text)
    "TONES": {
        "grey": ("#EDEFF1", "#444C56"),
        "blue": ("#E1EDFB", "#17549B"),
        "violet": ("#EEE8FB", "#53359E"),
        "amber": ("#FBEFD2", "#7F4A00"),
        "green": ("#DAF2E1", "#11602A"),
        "red": ("#FBE1E1", "#9B2222"),
    },
}

NIGHT = {
    **LIGHT,
    "BASE": "dark",
    "ACCENT": "#8BE0A3",
    "PANEL": "#0A140F",
    "PANEL_HOVER": "#16241C",
    "PAGE": "#0F1A14",
    "CARD": "#16241C",
    "BORDER": "#263A2E",
    "TEXT": "#E6EFE9",
    "TEXT_SECOND": "#9DB1A5",
    "TABLE_HEAD": "#1A2A21",
    "ZEBRA": "#122019",
    "INPUT_BACK": "#101C16",
    "INPUT_BORDER": "#35493C",
    "LATE_ROW": "#2A1717",
    "TONES": {
        "grey": ("#2A3430", "#C9D3CD"),
        "blue": ("#16304F", "#9CC3F5"),
        "violet": ("#2B2250", "#C9B8F5"),
        "amber": ("#3F3010", "#F3CB6B"),
        "green": ("#123D1F", "#8BE0A3"),
        "red": ("#4A1B1B", "#F5A3A3"),
    },
}

PALETTES = {"light": LIGHT, "night": NIGHT}

FONT = ("Inter:https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700"
        "&display=swap")


def palette(mode):
    """The colours of one mode, used as colours.PAGE, colours.TONES and so on."""
    colours = PALETTES.get(mode, LIGHT)
    tones = colours["TONES"]
    return SimpleNamespace(
        **colours,
        RED_TEXT=tones["red"][1],
        GREEN_TEXT=tones["green"][1],
        AMBER_BACK=tones["amber"][0],
        AMBER_TEXT=tones["amber"][1],
    )


def theme_options(mode):
    """The same colours, in the names Streamlit uses for its own boxes and tables."""
    c = palette(mode)
    options = {
        "theme.base": c.BASE,
        "theme.primaryColor": c.PRIMARY,
        "theme.backgroundColor": c.PAGE,
        "theme.secondaryBackgroundColor": c.INPUT_BACK,
        "theme.textColor": c.TEXT,
        "theme.linkColor": c.ACCENT,
        "theme.borderColor": c.BORDER,
        "theme.dataframeBorderColor": c.BORDER,
        "theme.dataframeHeaderBackgroundColor": c.TABLE_HEAD,
        "theme.sidebar.backgroundColor": c.PANEL,
        "theme.sidebar.secondaryBackgroundColor": c.PANEL_HOVER,
        "theme.sidebar.textColor": c.PANEL_TEXT,
        "theme.sidebar.linkColor": c.PANEL_TEXT,
        "theme.sidebar.borderColor": c.PANEL_HOVER,
        "theme.sidebar.primaryColor": c.PRIMARY,
    }
    # the coloured message boxes (saved, warning, problem) use the badge colours
    for name, tone in [("red", "red"), ("yellow", "amber"), ("orange", "amber"),
                       ("green", "green"), ("blue", "blue")]:
        options[f"theme.{name}BackgroundColor"] = c.TONES[tone][0]
        options[f"theme.{name}TextColor"] = c.TONES[tone][1]
    return options


def config_text():
    fixed = {
        "theme.showWidgetBorder": True,
        "theme.font": FONT,
        "theme.baseFontSize": 14,
        "theme.baseRadius": "8px",
        "theme.buttonRadius": "8px",
        "theme.headingFontSizes": ["28px", "18px", "18px"],
        "theme.headingFontWeights": [700, 600, 600],
    }
    sections = {"client": ['toolbarMode = "minimal"'], "theme": [], "theme.sidebar": []}
    for key, value in {**theme_options("light"), **fixed}.items():
        section, name = key.rsplit(".", 1)
        sections[section].append(f"{name} = {json.dumps(value)}")
    text = "# Made from colors.py. Change colours there, then run: python colors.py\n"
    for section, lines in sections.items():
        text += f"\n[{section}]\n" + "\n".join(lines) + "\n"
    return text


if __name__ == "__main__":
    folder = Path(__file__).parent / ".streamlit"
    folder.mkdir(exist_ok=True)
    (folder / "config.toml").write_text(config_text(), encoding="utf-8")
    print("Wrote .streamlit/config.toml")
