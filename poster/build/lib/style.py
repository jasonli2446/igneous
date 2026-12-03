"""The poster's one visual system. Every figure imports its colours, type sizes and strokes from here, so a colour
means the same thing in every figure. Sizes are points at print size (72 pt = 1 in). The page is 60 x 40 in, read at
1-3 m, printed on uncoated bond (which prints duller and darker than a screen)."""

# --- paper and neutrals -------------------------------------------------------------------------------------------
PAPER = "#FBFAF6"        # page background (figures are transparent unless they need a tint)
INK = "#15171A"          # text, primary marks
INK2 = "#3D434B"         # secondary text
MUTED = "#6B7280"        # captions, axis labels, dataset tags
FAINT = "#A1A7AE"        # context marks, gridlines that must be seen
RULE = "#DAD6CD"         # hairline rules, light gridlines
TINT = "#F1EEE7"         # quiet panel/callout backgrounds

# --- how a link is known (provenance) ------------------------------------------------------------------------------
READ = "#59606A"         # a link read straight from a record (stated): neutral, dark grey
INFERRED = "#C2410C"     # a link a rule inferred: THE accent. Also "what this claim is about".
INFERRED_TINT = "#F8E1D6"
YOURS = "#2F6B4F"        # your word ("right", your fact): moss, as in the app
WRONG = "#9B1C1C"        # rejected by you; refused; a miss (always with a dash or a cross, never colour alone)
AI = "#4A5BA8"           # judged by an AI model (indigo); use with a label

# --- kinds of record (record types), Okabe-Ito based, colour-blind safe ------------------------------------------
EMAIL = "#0072B2"
CHAT = "#009E73"
CALENDAR = "#E69F00"
FILES = "#CC79A7"
AI_CHATS = "#56B4E9"
TASKS = "#D9C21A"        # Okabe-Ito yellow darkened so it reads on paper; outline small marks with INK2
# evidence-only types: show that a chapter happened, never make one
MAPS = "#B5AFA3"
ACTIVITY = "#C9C3B7"
BROWSING = "#D9D4C9"
CONTACTS = "#8E949C"
PROFILE = "#7A6F9B"      # LinkedIn / profile records

RECORD_TYPE = {          # stored source value -> (label, colour)
    "email": ("email", EMAIL), "gmail": ("email", EMAIL),
    "takeout_chat": ("chat", CHAT), "imessage": ("chat", CHAT),
    "gcal": ("calendar", CALENDAR), "takeout_meet": ("calendar", CALENDAR),
    "fs": ("files", FILES), "drive": ("files", FILES), "notes": ("files", FILES),
    "ai_chats": ("AI chats", AI_CHATS),
    "takeout_tasks": ("tasks", TASKS),
    "takeout_maps": ("Maps", MAPS), "takeout_activity": ("searches", ACTIVITY), "takeout_chrome": ("browsing", BROWSING),
    "vcard": ("contacts", CONTACTS), "gcontacts": ("contacts", CONTACTS), "maccontacts": ("contacts", CONTACTS),
    "linkedin": ("LinkedIn", PROFILE), "github": ("code", "#5C6670"),
}

# --- type (families must match the font files in ../fonts) ------------------------------------------------------
SANS, DISPLAY, MONO = "Inter", "Inter Display", "JetBrains Mono"
TITLE = 150              # the poster title
HEADLINE = 64            # the claim under the title
HEAD = 58                # panel assertion headings
BODY = 32                # running text
CALLOUT = 30             # callout phrase (bold) and its line
LABEL = 26               # labels inside figures (never below 24)
SMALL = 24               # tick labels, secondary labels: the floor for anything a visitor must read
TAG = 22                 # dataset tags and conditions (read by judges up close)
BIGNUM = 110             # a big result number

# --- strokes (pt) ------------------------------------------------------------------------------------------------
HAIR = 1.2
THIN = 2.0
STROKE = 3.0
BOLD = 5.0
