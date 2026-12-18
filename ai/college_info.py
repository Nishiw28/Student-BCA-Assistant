"""
Verified institutional knowledge extracted directly from the NCSC portal templates
(about.html, principal.html, library.html, courses.html, facilities.html, faculty.html, admissions.html, bca.html).
Used ONLY when the user asks NCSC college-specific questions.
"""

COLLEGE_FACTS = {
    "overview": {
        "title": "Narmada College of Science & Commerce (NCSC) Overview",
        "keywords": ["ncsc", "narmada college", "college overview", "about college", "about ncsc", "bharuch", "vnsgu", "principal", "kaushal patel", "nesrs", "motto", "website"],
        "source_name": "NCSC Official Portal (About & Principal)",
        "source_url": "/about",
        "content": (
            "Narmada College of Science & Commerce (NCSC) is located at Zadeshwar Road, Bharuch, Gujarat, India. "
            "It is managed by the Narmada Education & Scientific Research Society (NESRS) and affiliated with "
            "Veer Narmad South Gujarat University (VNSGU), Surat. "
            "The Principal of NCSC is Dr. Kaushal Patel. "
            "The college motto is 'विज्ञानं यज्ञं तनुते' (Science Expands the Yajna of Knowledge). "
            "Official college website: https://new.narmadacollege.ac.in/."
        ),
    },
    "library": {
        "title": "NCSC College Library Timings & Rules",
        "keywords": ["library", "timing", "timings", "hours", "borrow", "borrowing", "book", "books", "library card", "loan", "fine", "return", "open", "close"],
        "source_name": "NCSC College Library Guide",
        "source_url": "/facilities/library",
        "content": (
            "NCSC College Library Details:\n"
            "- Working Hours (Approximate): ~11:00 AM – 5:00 PM (Monday to Saturday).\n"
            "- Lunch Break (Approximate): ~1:00 PM – 1:30 PM.\n"
            "- Important Note: Timings are approximate and subject to change during exams or holidays; students should verify at the library counter.\n"
            "- Borrowing Rules: Books are issued for a loan period of 14 days. Overdue returns incur a daily late fine as per library policy. Renewals depend on availability and no pending holds.\n"
            "- Library Card: Every enrolled student is eligible for a non-transferable Student Library Card after admission confirmation; carry your library card and college ID when issuing or returning books.\n"
            "- Book Requests: Students and faculty can submit textbook or reference book recommendations to the librarian or college office."
        ),
    },
    "courses": {
        "title": "Courses & Academic Programs Offered at NCSC",
        "keywords": ["course", "courses", "program", "programs", "degree", "degrees", "offered", "bca", "bsc", "b.sc", "bcom", "b.com", "bba", "mba", "msc", "m.sc", "eligibility", "duration", "stream"],
        "source_name": "NCSC Courses & Departments",
        "source_url": "/courses",
        "content": (
            "Narmada College of Science & Commerce (NCSC) offers 6 degree programs affiliated with Veer Narmad South Gujarat University (VNSGU):\n"
            "1. BCA (Bachelor of Computer Applications) — Undergraduate | 3 Years (6 Semesters) | Eligibility: 12th Pass (Science or Commerce with English).\n"
            "2. B.Sc. CS (B.Sc. Computer Science) — Undergraduate | 3 Years (6 Semesters) | Eligibility: 12th Pass (Science stream).\n"
            "3. B.Com (Bachelor of Commerce) — Undergraduate | 3 Years (6 Semesters) | Eligibility: 12th Pass (Commerce / Equivalent).\n"
            "4. BBA (Bachelor of Business Administration) — Undergraduate | 3 Years (6 Semesters) | Eligibility: 12th Pass (Any stream).\n"
            "5. MBA (Master of Business Administration) — Postgraduate | 2 Years (4 Semesters) | Eligibility: Graduation in any discipline (per VNSGU/GCAS norms).\n"
            "6. M.Sc. (Master of Science) — Postgraduate | 2 Years (4 Semesters) | Eligibility: B.Sc. in relevant discipline (per VNSGU norms)."
        ),
    },
    "facilities": {
        "title": "NCSC Campus Facilities",
        "keywords": ["facility", "facilities", "lab", "labs", "laboratory", "laboratories", "computer lab", "conference hall", "sports", "ground", "stage", "cultural", "campus", "infrastructure"],
        "source_name": "NCSC Campus Facilities",
        "source_url": "/facilities",
        "content": (
            "Campus Facilities at NCSC Bharuch:\n"
            "1. 2 Computer Laboratories: Equipped with desktop systems and software tools for BCA, B.Sc. Computer Science, and IT practicals.\n"
            "2. College Library: Curriculum textbooks, reference books, and quiet reading space (~11:00 AM – 5:00 PM Mon–Sat).\n"
            "3. Conference Hall: Hosts academic seminars, guest lectures, student presentations, and departmental workshops with audio-visual support.\n"
            "4. Sports Ground: Open campus ground for outdoor sports, annual athletics, and NSS activities.\n"
            "5. Stage & Cultural Space: Dedicated venue for Annual Function, Teachers Day, Navratri, and student cultural showcases."
        ),
    },
    "faculty": {
        "title": "Department of Computer Science & BCA Faculty at NCSC",
        "keywords": ["faculty", "faculties", "teacher", "teachers", "professor", "professors", "staff", "lecturer", "lecturers", "shreya", "swapnil", "isha", "chetan", "hod", "mentor"],
        "source_name": "NCSC BCA & CS Faculty Directory",
        "source_url": "/faculty",
        "content": (
            "Highlighted Department of Computer Science & BCA Faculty Members at NCSC:\n"
            "- Ms. Shreya Jain — Assistant Professor (Contractual) | B.E. (CSE), M.E. (CTA), PhD (Pursuing), SET\n"
            "- Mr. Swapnil N. Roy — Teaching Assistant | BCA, M.Sc. IT, Ph.D. (Pursuing)\n"
            "- Ms. Isha A. Shah — Assistant Professor | M.C.A., SET, PhD (Pursuing)\n"
            "- Mr. Chetan B. Parmar — Assistant Professor | M.C.A., UGC NET, SET, PhD (Pursuing)\n"
            "Note: NCSC also has faculty across Science, Commerce, and Management departments; check the college office or official portal for other departments."
        ),
    },
    "principal": {
        "title": "From the Principal's Desk — NCSC Bharuch",
        "keywords": ["principal", "kaushal patel", "dr. kaushal", "head of college", "principal desk", "principal message"],
        "source_name": "NCSC Principal's Desk",
        "source_url": "/principal",
        "content": (
            "Principal of Narmada College of Science & Commerce (NCSC), Bharuch:\n"
            "- Name: Dr. Kaushal Patel (Principal, NCSC, Zadeshwar Road, Bharuch).\n"
            "- Affiliation & Trust: Managed by Narmada Education & Scientific Research Society (NESRS) and affiliated with Veer Narmad South Gujarat University (VNSGU), Surat.\n"
            "- Message & Vision: Guided by the motto 'विज्ञानं यज्ञं तनुते' (Science Expands the Yajna of Knowledge), NCSC focuses on holistic student development combining classroom learning, computer laboratories, library resources, cultural & NSS activities, and value-based education.\n"
            "- Official Portal: https://new.narmadacollege.ac.in/"
        ),
    },
    "admissions": {
        "title": "NCSC Admission Process (GCAS & VNSGU)",
        "keywords": ["admission", "admissions", "gcas", "apply", "allotment", "merit", "document verification", "documents required", "join", "enrollment"],
        "source_name": "NCSC Admissions Guide",
        "source_url": "/admissions",
        "content": (
            "Admission Process at NCSC (via Gujarat Common Admission System - GCAS & VNSGU guidelines):\n"
            "Note: Admission dates and status depend on official VNSGU / GCAS notifications and must be verified with the college office.\n"
            "Step-by-Step Process:\n"
            "1. Apply online through the GCAS portal and select NCSC and your preferred course.\n"
            "2. Track merit rounds on GCAS and wait for seat allotment / offer letter.\n"
            "3. Accept the seat allotment on the GCAS portal within the deadline.\n"
            "4. Visit the NCSC campus office with original documents and photocopies.\n"
            "5. Complete document verification at the college.\n"
            "6. Pay the prescribed college/university fees as instructed.\n"
            "7. Join the official class/college WhatsApp group for timetable updates.\n"
            "Required Documents Checklist: GCAS Application Form, GCAS Offer/Allotment Letter, 10th (SSC) Marksheet & Passing Certificate, 12th (HSC) Marksheet & Passing Certificate, School Leaving / Transfer Certificate (LC/TC), Aadhaar Card (Original & Photocopy), Passport-size Photographs, and Caste/Income Certificates if applicable."
        ),
    },
}


def retrieve_college_portal_facts(query):
    """
    Matches verified NCSC college portal information when the query is about
    Narmada College / NCSC (library, courses, facilities, faculty, admissions, overview).
    Returns: (context_text, sources_list)
    """
    ql = (query or "").lower()
    if not ql.strip():
        return "", []

    # Check explicit college topic cues
    scored = []
    for key, info in COLLEGE_FACTS.items():
        hits = sum(1 for kw in info["keywords"] if kw in ql)
        if key == "library" and "library" in ql:
            hits += 4
        if key == "courses" and any(w in ql for w in ("course", "courses", "degree", "programs offered")):
            hits += 4
        if key == "facilities" and any(w in ql for w in ("facility", "facilities", "lab", "labs", "conference hall", "sports")):
            hits += 4
        if key == "faculty" and any(w in ql for w in ("faculty", "faculties", "professor", "professors", "teacher", "teachers", "staff")):
            hits += 4
        if key == "principal" and any(w in ql for w in ("principal", "kaushal patel", "head of college")):
            hits += 4
        if key == "admissions" and any(w in ql for w in ("admission", "gcas", "documents required")):
            hits += 4
        if hits >= 2 or (hits >= 1 and any(c in ql for c in ("ncsc", "narmada", "college", "vnsgu", "bharuch"))):
            scored.append((hits, info))

    if not scored:
        return "", []

    scored.sort(key=lambda x: x[0], reverse=True)
    top = [info for _, info in scored[:2]]
    context_text = "\n\n".join(f"[{item['title']}]\n{item['content']}" for item in top)
    sources = [
        {
            "name": item["source_name"],
            "source": item["source_name"],
            "url": item["source_url"],
            "score": 0.99,
        }
        for item in top
    ]
    return context_text, sources
