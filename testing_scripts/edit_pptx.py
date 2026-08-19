"""Edit MISSION 2030.pptx with Proxara Shield content, preserving formatting."""
from pptx import Presentation
from copy import deepcopy

SRC = 'MISSION 2030.pptx'
DST = 'MISSION 2030.pptx'

p = Presentation(SRC)


def set_text(shape, new_text):
    """Replace text in a shape's text_frame while preserving the formatting
    of the first run in each paragraph."""
    if not shape.has_text_frame:
        return
    tf = shape.text_frame
    lines = new_text.split('\n')
    # Ensure enough paragraphs
    while len(tf.paragraphs) < len(lines):
        tf.add_paragraph()
    for i, line in enumerate(lines):
        para = tf.paragraphs[i]
        # Keep first run's formatting; clear other runs
        if para.runs:
            first_run = para.runs[0]
            first_run.text = line
            # Remove additional runs
            for r in para.runs[1:]:
                r._r.getparent().remove(r._r)
        else:
            run = para.add_run()
            run.text = line
    # Remove extra paragraphs beyond what we need
    for extra in tf.paragraphs[len(lines):]:
        extra._p.getparent().remove(extra._p)


# ============== EDITS ==============

# ---------- Slide 1: MISSION 2030 timeline ----------
s1 = p.slides[0]
edits_s1 = {
    8:  '2030',
    9:  'Global privacy leader: 50M+ users, IPO-ready, expand into a full mobile privacy suite.',
    12: '2029',
    13: 'Scale to 15M users.\nInternational expansion across\nSouth-East Asia & Middle East.',
    16: '2028',
    17: '5M users. Launch Proxara Vault & Proxara ID — full multi-product portfolio.',
    20: '2027',
    21: 'Cross 1M active users.\nLaunch Shield Premium tier.\nPartnerships with major banks & UPI apps.',
    24: '2026',
    25: 'Launch Proxara Shield MVP on Play Store, reach 100K downloads, build the brand.',
    26: 'PROXARA SHIELD — MISSION 2030',
}
for idx, txt in edits_s1.items():
    set_text(s1.shapes[idx], txt)

# ---------- Slide 2: MY TARGETS ----------
s2 = p.slides[1]
set_text(s2.shapes[0], 'MY TARGETS')

# ---------- Slide 3: Top 5 Targets by Dec 2026 ----------
s3 = p.slides[2]
set_text(s3.shapes[0], 'The Top 05 Targets I will achieve on or before 31st Dec 2026 for Proxara Shield')
# The 01..05 markers stay; add target descriptions if text frames exist
# (Slide 3 only had numeric markers; content text usually lives in nearby shapes,
#  but they were empty in the dump. We'll leave numbering and let the user fill
#  via the next slides where text frames exist.)

# ---------- Slide 5: A.L.P.E.N. activities ----------
s5 = p.slides[4]
# Letters & headings already correct (A/L/P/E/N). Leave as-is.

# ---------- Slide 6: MY ACTIVITIES intro ----------
s6 = p.slides[5]
set_text(s6.shapes[0], 'MY ACTIVITIES')
set_text(s6.shapes[1],
         'List all activities required to build & grow Proxara Shield — '
         'product, marketing, compliance, funding and partnerships.\n'
         'Duplicate the next slide to add more activities.')

# ---------- Slide 7: 5-year plan (5 targets per year) ----------
s7 = p.slides[6]
# Year labels (50-54) already 2025-2026, 2027, 2028, 2029, 2030 — update first one
set_text(s7.shapes[50], '2026')
set_text(s7.shapes[51], '2027')
set_text(s7.shapes[52], '2028')
set_text(s7.shapes[53], '2029')
set_text(s7.shapes[54], '2030')
set_text(s7.shapes[55], 'Proxara Shield — Top 05 Action Targets per Year (2026-2030)')

# Text shapes with content: 5,7,9,11,13,15,18,20,22,24,26,28,30,32,34
# 25 slots = 5 years x 5 targets. Order by columns top-to-bottom.
year_targets = [
    # 2026
    ['Launch Shield MVP on Play Store',
     'Reach 100K active users',
     'Achieve 4.5★ rating',
     'Close ₹50L seed funding',
     'Sign 3 UPI/bank partnerships'],
    # 2027
    ['Cross 1M active users',
     'Launch Shield Premium (paid tier)',
     '₹2 Cr ARR',
     'Hire core team (15 people)',
     'iOS companion app beta'],
    # 2028
    ['5M active users',
     'Launch Proxara Vault (2nd product)',
     '₹10 Cr ARR',
     'Series A funding raised',
     'B2B / enterprise plan launch'],
    # 2029
    ['15M users — pan-India leader',
     'Expand to SE Asia & Middle East',
     'Launch Proxara ID',
     '₹40 Cr ARR',
     'Series B funding'],
    # 2030
    ['50M+ users globally',
     'Full mobile-privacy product suite',
     '₹150 Cr ARR',
     'IPO-ready / strategic exit',
     'Recognized privacy-tech brand'],
]
text_slots = [5, 7, 9, 11, 13, 15, 18, 20, 22, 24, 26, 28, 30, 32, 34]
# Map: column index -> 5 shape indices for that year
# From the dump pattern, slot layout per column wasn't strictly sequential.
# We'll just fill 25 visible text shapes flat in encountered order with all 25 targets.
flat = [t for year in year_targets for t in year]
# Build a list of all empty/sample text shapes in slide 7 in document order
fill_shapes = []
for sh in s7.shapes:
    if sh.has_text_frame:
        t = sh.text_frame.text.strip().lower()
        if t.startswith('insert your desired text') or t.startswith('this is a sample text'):
            fill_shapes.append(sh)
for sh, val in zip(fill_shapes, flat):
    set_text(sh, val)

# ---------- Slide 8: MY WEEK intro ----------
s8 = p.slides[7]
set_text(s8.shapes[0], 'MY WEEK')
set_text(s8.shapes[1],
         'List the Proxara Shield activities you will execute each day of the week.\n'
         'Duplicate the next slide to add more weeks.')

# ---------- Slide 9: Weekly Planner ----------
s9 = p.slides[8]
set_text(s9.shapes[0], 'Weekly Planner')
set_text(s9.shapes[5], 'Focus: Proxara Shield product, marketing & growth tasks for the week.')

weekly = {
    23: 'Sprint planning • Review backlog • Code: SMS permission scanner',
    24: 'Dev: Risk-scoring engine • Unit tests',
    25: 'AI prompt tuning for app-risk explainer • QA',
    26: 'Marketing: shoot 2 reels • Schedule posts',
    27: 'Partnership outreach • Investor updates',
    28: 'Community: respond to user reviews • Bug triage',
    32: 'Weekly review • Metrics • Plan next sprint',
}
for idx, txt in weekly.items():
    set_text(s9.shapes[idx], txt)

# ---------- Slide 10: MY NEXT 06 MONTHS ----------
s10 = p.slides[9]
set_text(s10.shapes[0], 'MY NEXT 06 MONTHS')
set_text(s10.shapes[1],
         'Mark the Proxara Shield activities you must complete each month '
         'over the next 6 months (Jun 2026 – Dec 2026).')

# ---------- Slides 11-17: Monthly titles updated to 2026 ----------
months = [
    (10, 'JUNE 2026'),
    (11, 'JULY 2026'),
    (12, 'AUGUST 2026'),
    (13, 'SEPTEMBER 2026'),
    (14, 'OCTOBER 2026'),
    (15, 'NOVEMBER 2026'),
    (16, 'DECEMBER 2026'),
]
for sidx, title in months:
    set_text(p.slides[sidx].shapes[0], title)

# ---------- Slide 18: MY DAY intro ----------
s18 = p.slides[17]
set_text(s18.shapes[0], 'MY DAY')
set_text(s18.shapes[1],
         'Mark the daily activities required to build Proxara Shield — '
         'product, growth, learning and outreach.')

# ---------- Slide 19/20: MY DAY headers ----------
set_text(p.slides[18].shapes[1], 'MY DAY')
set_text(p.slides[19].shapes[1], 'MY DAY (for additional activities)')

# ---------- Slide 21: Activity reference lists (replace with Proxara-specific) ----------
s21 = p.slides[20]
col1 = ('Define Proxara Brand\n'
        'Shield App Development\n'
        'UX / UI Designing\n'
        'Permission-Scan Engine\n'
        'AI Risk-Explainer Model\n'
        'Play Store Listing & ASO\n'
        'Promo Video Production\n'
        'Market Research (UPI users)\n'
        'Roadmap & Timeline Mapping\n'
        'Logo & Brand Identity\n'
        'Statutory Filings (India)\n'
        'Privacy Policy & Terms\n'
        'Launch Marketing Campaigns\n'
        'User Onboarding Flow\n'
        'Cloud / Infra Setup')
col2 = ('Competitor Analysis\n'
        'Hiring Core Team\n'
        'Investor Pitch Deck\n'
        'Security Audits\n'
        'GST & ROC Filings\n'
        'Record Management\n'
        'Accounts Management\n'
        'Cash-Flow Management\n'
        'Budgeting\n'
        'Vision, Mission & Values\n'
        'KPI Dashboard\n'
        'Analyze Market Potential\n'
        'Business Plan Update\n'
        'Digital Presence (web/social)\n'
        'Setup Office / Remote Ops')
col3 = ('Analyze Market Potential\n'
        'Business Plan Update\n'
        'Digital Presence Establishment\n'
        'Setup Office / Remote Ops\n'
        'Design & Distribute Promos\n'
        'Rollout Ads (Meta / Google)\n'
        'Continuous Product Updates\n'
        'App Version Releases\n'
        'Networking (founders, banks)\n'
        'Weekly Goal Review\n'
        'Contact / CRM Management\n'
        'Learning Android Security\n'
        'Outreach & Follow Ups\n'
        'Partner / Investor Meetings\n'
        'Social Media Promotions')
set_text(s21.shapes[0], col1)
set_text(s21.shapes[1], col2)
set_text(s21.shapes[2], col3)

# ---------- Save ----------
p.save(DST)
print('Saved:', DST)
print('Slides:', len(p.slides))
