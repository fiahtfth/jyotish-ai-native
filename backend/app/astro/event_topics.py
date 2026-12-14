"""Versioned application hypotheses for distinct observable milestones.

Only the primary house drives the transit pair. Secondary houses affect period
links. Keep the broad topic catalogue unchanged for the overview.
"""
VERSION = "core-2026-12-15.2"

# base topic, primary and secondary houses, English and Hindi labels
VARIANTS = {
    "job_offer": ("career", [6, 7, 11, 10], "Job offer", "नौकरी का प्रस्ताव"),
    "first_job": ("career", [6, 2, 10, 11], "First job", "पहली नौकरी"),
    "government_job": ("career", [10, 6, 11], "Government appointment", "सरकारी नियुक्ति"),
    "teaching_role": ("career", [10, 5, 9, 6], "Teaching role", "शिक्षण की भूमिका"),
    "leadership_role": ("career", [10, 5, 11], "Leadership role", "नेतृत्व की भूमिका"),
    "engagement": ("relationship", [7, 2, 5, 11], "Engagement", "सगाई"),
    "meet_partner": ("relationship", [5, 7, 11], "Meeting a partner", "जीवनसाथी से मुलाक़ात"),
    "exam_pass": ("education", [6, 5, 11, 9], "Exam success", "परीक्षा में सफलता"),
    "exam_result": ("education", [3, 5, 9], "Exam results", "परीक्षा का परिणाम"),
    "admission": ("education", [9, 4, 11], "Admission offer", "प्रवेश का प्रस्ताव"),
    "education_start": ("education", [4, 9, 5], "Starting studies", "पढ़ाई की शुरुआत"),
    "graduation": ("education", [9, 5, 11, 2], "Degree completion", "डिग्री पूरी होना"),
    "foreign_travel": ("foreign", [9, 3, 12], "Foreign travel", "विदेश यात्रा"),
    "foreign_settlement": ("foreign", [12, 4, 9], "Settling abroad", "विदेश में बसना"),
    "relocation": ("property", [4, 3, 12], "Moving home", "घर बदलना"),
    "vehicle_purchase": ("property", [4, 2, 11], "Vehicle purchase", "वाहन खरीदना"),
    "debt_cleared": ("wealth", [6, 2, 11], "Debt repayment", "कर्ज़ चुकाना"),
}


def variant(catalog, event):
    base, houses, en, hi = VARIANTS[event]
    t = {**catalog[base], "houses": houses, "label": {"en": en, "hi": hi}}
    if event in ("government_job", "leadership_role"):
        t["karakas"] = ["Sun", "Saturn" if event == "government_job" else "Jupiter"]
    if event == "teaching_role":
        t["karakas"] = ["Jupiter", "Mercury"]
    if event == "vehicle_purchase":
        t.update(varga="D16", karakas=["Venus"])
    return t
