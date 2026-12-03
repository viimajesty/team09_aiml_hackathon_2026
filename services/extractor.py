import re
DATE_PATTERNS=[
 r"\b\d{4}-\d{2}-\d{2}\b",
 r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b",
 r"\b\d{1,2}\s+[A-Za-z]+\s+\d{4}\b",
 r"\b[A-Za-z]+\s+\d{4}\b",
]
def unique(items): return list(dict.fromkeys(x.strip(" .,:;") for x in items if x.strip(" .,:;")))
def extract_metadata(text):
    dates=[]
    for p in DATE_PATTERNS: dates += re.findall(p,text,re.I)
    rolls=re.findall(r"\b(?:SYN-)?(?:BT|MT|PHD|MBA)[A-Z0-9-]*\d{2,4}\b|\b\d{2}[A-Z]{2,5}\d{2,4}\b",text,re.I)
    refs=[]
    for p in [r"\b(?:Document\s+)?reference\s*[:#]?\s*([A-Z0-9/-]{4,})",
              r"\b(?:Grant|Project|Case|Application|Letter)\s+reference\s*[:#]?\s*([A-Z0-9/-]{3,})"]:
        refs += re.findall(p,text,re.I)
    amounts=re.findall(r"(?:₹|Rs\.?|INR)\s*[\d,]+(?:\.\d{1,2})?",text,re.I)
    names=[]
    for p in [r"(?:Faculty|Student|Supervisor|Principal investigator|Recipient|Inventors?)\s*[:\-]\s*([A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,3})"]:
        names += re.findall(p,text,re.I)
    return {"dates":unique(dates),"roll_numbers":unique(rolls),"reference_numbers":unique(refs),
            "amounts":unique(amounts),"names":unique(names),"needs_review":len(text.strip())<60}
