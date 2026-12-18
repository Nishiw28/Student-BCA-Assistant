"""
Intelligent Query Router and Intent Classifier for NCSC BCA AI Assistant.
Classifies queries into:
  - casual: greetings, thanks, farewells, wellbeing, bot identity
  - clarify: ambiguous location/state-dependent current queries (e.g., "Who is the CM?")
  - uploaded_doc: queries targeting user-uploaded/selected documents
  - college_rag: NCSC college, VNSGU, BCA syllabus/notes/subject codes
  - web_search: time-sensitive, current affairs, officeholders, weather, news, latest tech
  - general_ai: stable academic/programming/conceptual/comparison/diagram/notes questions
  - hybrid_college_web: college queries that also benefit from external verification
Also detects expected response format (definition, comparison, adv_disadv, process,
architecture, detailed_notes, short_note, numerical, diagram_requested, pdf_requested).
"""

import re


COLLEGE_COURSE_CODES = {
    "101", "102", "103", "202", "203", "204", "205",
    "403", "404", "405", "501", "502", "503", "504", "505", "506",
    "601", "601-01", "601-02", "601-03", "602", "603",
}

COLLEGE_KEYWORDS = (
    "ncsc", "narmada college", "vnsgu", "gcas", "bharuch", "zadeshwar",
    "kaushal patel", "shreya jain", "swapnil roy", "isha shah", "chetan parmar",
    "library timing", "library timings", "library hours", "library card",
    "college library", "college facility", "college facilities", "college event",
    "college events", "courses offered", "college course", "college courses",
    "college faculty", "bca faculty", "faculty", "faculties", "principal", "college fee", "admission process",
    "bca sem", "sem 1", "sem 2", "sem 3", "sem 4", "sem 5", "sem 6",
    "sem-1", "sem-2", "sem-3", "sem-4", "sem-5", "sem-6",
    "semester 1", "semester 2", "semester 3", "semester 4", "semester 5", "semester 6",
    "syllabus", "syallbus", "sylabbus", "sylabus", "aimdd", "flos", "bnta",
    "cppm", "aiopd", "anndl", "bks", "dpa", "dra",
)

UPLOADED_DOC_TRIGGERS = (
    "uploaded document", "uploaded file", "uploaded pdf", "uploaded doc", "uploaded notes",
    "attached document", "attached file", "attached pdf", "attached doc", "attached notes",
    "this pdf", "this document", "this doc", "this file", "this ppt", "this pptx", "these notes", "these documents",
    "the pdf", "the doc", "the ppt", "the attached", "the uploaded", "attachment", "my doc", "my ppt",
    "from my notes", "from my file", "from my pdf", "from my doc", "from my ppt", "from this file",
    "from this pdf", "from this doc", "from this ppt", "from this document", "summarize this", "summarise this",
    "explain this pdf", "explain this document", "explain this doc", "explain this ppt", "explain this", "read this",
    "read it", "main points", "key points", "isme kya", "isma", "issme", "ish doc", "iss doc", "ish pdf", "iss pdf", "ish ppt", "iss ppt",
    "ish file", "iss file", "ma kya", "me kya", "kiska form", "kiske bare", "make notes from this", "notes from this",
    "in the document", "in this pdf", "in this doc", "mentioned in the document", "given in these notes",
)

WEB_TIME_SENSITIVE_TRIGGERS = (
    "prime minister", "pm of", "pm india", "chief minister", "cm of",
    "president of", "governor of", "vice president", "current minister",
    "finance minister", "education minister", "home minister", "foreign minister",
    "latest", "recent", "current", "today", "today's", "todays", "now",
    "weather", "temperature", "forecast", "news", "headline", "headlines",
    "price", "cost of", "stock", "ranking", "rankings", "statistics",
    "latest version", "current version", "release date", "who is currently",
    "right now", "trending", "2026", "2027", "narendra modi", "bhupendra patel",
    "abhi", "aaj", "live", "stock market", "share price", "highest earning", "top gainer",
    "nifty", "sensex", "gold rate", "silver rate", "bitcoin", "crypto", "cricket", "score",
    "match", "ipl", "election", "who won",
    "geeksforgeeks", "geeks for geeks", "javatpoint", "w3schools", "tutorialspoint",
)

AMBIGUOUS_CM_PATTERNS = (
    r"^\s*who\s+is\s+(?:the\s+)?(?:current\s+)?(?:cm|chief\s+minister)\s*\??\s*$",
    r"^\s*(?:current\s+)?(?:cm|chief\s+minister)\s+name\s*\??\s*$",
)


def detect_response_format(query):
    """Detects the optimal academic formatting mode and user requests (table, diagram, notes, PDF)."""
    ql = (query or "").lower().strip()
    is_comparison = any(
        w in ql
        for w in ("difference between", "differences between", "compare ", "comparison", " vs ", " vs.", "versus", "distinguish between")
    )
    is_adv_disadv = any(
        w in ql
        for w in ("advantage", "advantages", "disadvantage", "disadvantages", "pros and cons", "merits and demerits", "limitations of")
    )
    is_architecture = any(
        w in ql for w in ("architecture", "system design", "components of", "structure of cnn", "neural network structure")
    )
    is_process = any(
        w in ql for w in ("how does ", "how do ", "working of", "step by step", "step-by-step", "workflow", "pipeline", "process of", "lifecycle")
    )
    is_numerical = bool(
        re.search(r"\b(calculate|compute|solve|find the value|given data|formula|numerical)\b", ql)
        and re.search(r"\d", ql)
    )
    is_two_lines = bool(re.search(r"\b(?:in\s+)?(?:2|two|1|one|3|three)\s+(?:lines?|sentences?)\b", ql))
    is_transform_followup = any(
        w in ql for w in ("make it shorter", "shorter", "simple language", "simpler language", "easy language", "simplify this", "simplify it")
    )
    is_short_note = any(w in ql for w in ("short note", "short notes", "brief note", "in short", "2 mark", "2 marks"))
    is_five_marks = any(w in ql for w in ("5 mark", "5 marks", "5-mark", "five mark"))
    is_notes = any(
        w in ql
        for w in (
            "make notes", "prepare notes", "create notes", "generate notes", "detailed notes",
            "exam-ready notes", "exam ready notes", "study notes", "study material",
            "notes on", "notes for", "make short notes", "banakar", "banao",
        )
    )
    is_detailed = (is_notes or any(
        w in ql for w in ("in detail", "detailed", "10 mark", "10 marks", "elaborate", "comprehensive")
    ) or is_five_marks) and not is_two_lines and not is_transform_followup
    is_definition = bool(re.match(r"^(what is|what are|define|meaning of)\b", ql)) and not is_comparison and not is_detailed and not is_two_lines
    wants_diagram = any(w in ql for w in ("diagram", "flowchart", "flow chart", "visual", "architecture")) or is_architecture or is_process
    wants_pdf = any(w in ql for w in ("download as pdf", "generate a pdf", "generate pdf", "as pdf", "in pdf", "pdf format", "export pdf", "download pdf"))

    if is_two_lines:
        target_length = "two_lines"
    elif is_short_note or is_transform_followup:
        target_length = "short"
    elif is_five_marks:
        target_length = "five_marks"
    elif is_detailed:
        target_length = "detailed"
    else:
        target_length = "auto"

    if is_comparison:
        primary_format = "comparison"
    elif is_adv_disadv and not is_detailed:
        primary_format = "adv_disadv"
    elif is_numerical:
        primary_format = "numerical"
    elif is_architecture:
        primary_format = "architecture"
    elif is_process and not is_notes:
        primary_format = "process"
    elif is_short_note:
        primary_format = "short_note"
    elif is_notes or is_detailed:
        primary_format = "detailed_notes"
    elif is_definition:
        primary_format = "definition"
    else:
        primary_format = "general"

    return {
        "primary_format": primary_format,
        "target_length": target_length,
        "is_two_lines": is_two_lines,
        "is_transform_followup": is_transform_followup,
        "is_five_marks": is_five_marks,
        "is_comparison": is_comparison,
        "is_adv_disadv": is_adv_disadv,
        "is_architecture": is_architecture,
        "is_process": is_process,
        "is_numerical": is_numerical,
        "is_short_note": is_short_note,
        "is_notes": is_notes,
        "is_detailed": is_detailed,
        "is_definition": is_definition,
        "wants_diagram": wants_diagram,
        "wants_pdf": wants_pdf,
    }


def extract_page_reference(query):
    """Extracts an explicit page number request such as 'explain page 5' or 'p. 3'."""
    m = re.search(r"\b(?:page|pg|p\.)\s*(?:no\.?\s*)?(\d{1,4})\b", (query or "").lower())
    return int(m.group(1)) if m else None


def _has_state_in_context(query, conversation_history):
    """Checks if an Indian state is mentioned in the query or recent turns."""
    states = (
        "gujarat", "maharashtra", "rajasthan", "delhi", "uttar pradesh", "up", "madhya pradesh",
        "bihar", "karnataka", "tamil nadu", "kerala", "telangana", "andhra pradesh",
        "west bengal", "punjab", "haryana", "odisha", "assam", "goa", "jharkhand",
        "chhattisgarh", "uttarakhand", "himachal", "tripura", "manipur", "meghalaya",
        "mizoram", "nagaland", "sikkim", "arunachal",
    )
    ql = (query or "").lower()
    if any(re.search(rf"\b{re.escape(s)}\b", ql) for s in states):
        return True
    for msg in (conversation_history or [])[-4:]:
        txt = (msg.get("content") or "").lower()
        if any(re.search(rf"\b{re.escape(s)}\b", txt) for s in states):
            return True
    return False


def route_query(query, conversation_history=None, active_uploaded_doc_ids=None):
    """
    Determines the authoritative routing decision before running RAG or Web Search.
    Returns dict with keys:
      route: 'clarify' | 'uploaded_doc' | 'college_rag' | 'web_search' | 'general_ai'
      clarification_message: str | None
      is_college_query: bool
      is_time_sensitive: bool
      uses_uploaded_docs: bool
      target_page: int | None
      format_info: dict
    """
    q = (query or "").strip()
    ql = q.lower()
    format_info = detect_response_format(q)
    target_page = extract_page_reference(q)

    # 1A. Invalid national-level CM framing (e.g., "Who is CM of India?" / "Chief Minister of India")
    if re.search(r"\b(?:cm|chief\s+minister)\s+(?:of|for|in)\s+india\b", ql):
        return {
            "route": "clarify",
            "clarification_message": (
                "India does **not** have a Chief Minister at the national level. "
                "The head of India's central government is the **Prime Minister**.\n\n"
                "A **Chief Minister** is the head of the elected government of an individual Indian state "
                "(or certain Union Territories such as Delhi, Puducherry, and Jammu & Kashmir).\n\n"
                "If you meant the Chief Minister of a particular state, please tell me the state name "
                "(for example: *\"Who is the CM of Gujarat?\"*), or ask *\"Who is the PM of India?\"* for the Prime Minister."
            ),
            "is_college_query": False,
            "is_time_sensitive": False,
            "uses_uploaded_docs": False,
            "target_page": None,
            "format_info": format_info,
        }

    # 1B. Invalid state-level PM framing (e.g., "Who is PM of Gujarat?")
    if re.search(r"\b(?:pm|prime\s+minister)\s+(?:of|for|in)\s+[a-z\s]+\b", ql) and _has_state_in_context(q, None):
        return {
            "route": "clarify",
            "clarification_message": (
                "Indian states do **not** have a Prime Minister — India has one **Prime Minister** at the national level, "
                "while each Indian state has a **Chief Minister**.\n\n"
                "If you want the state's head of government, ask *\"Who is the Chief Minister of <State>?\"* "
                "(for example: *\"Who is the CM of Gujarat?\"*)."
            ),
            "is_college_query": False,
            "is_time_sensitive": False,
            "uses_uploaded_docs": False,
            "target_page": None,
            "format_info": format_info,
        }

    # 1C. Ambiguous Chief Minister query without state context in current query
    if any(re.match(pat, ql) for pat in AMBIGUOUS_CM_PATTERNS) and not _has_state_in_context(q, None):
        return {
            "route": "clarify",
            "clarification_message": (
                "Which state's **Chief Minister** would you like me to check?\n\n"
                "Please specify the state name (for example: *\"Who is the Chief Minister of Gujarat?\"* or *\"Chief Minister of Maharashtra\"*), "
                "and I will verify the current officeholder using web search."
            ),
            "is_college_query": False,
            "is_time_sensitive": True,
            "uses_uploaded_docs": False,
            "target_page": None,
            "format_info": format_info,
        }

    # 2. Detect explicit college / NCSC / VNSGU / BCA curriculum cues first so college queries
    # aren't hijacked by an unrelated attached file in the same conversation
    has_course_code = any(re.search(rf"\b{re.escape(c)}\b", ql) for c in COLLEGE_COURSE_CODES)
    has_college_kw = any(re.search(rf"\b{re.escape(k)}\b", ql) for k in COLLEGE_KEYWORDS)
    has_sem_ref = bool(re.search(r"\bsem(?:ester)?\s*[-:.]?\s*0?[1-6]\b|\b[1-6](?:st|nd|rd|th)?\s*sem(?:ester)?\b", ql))
    is_college_query = has_college_kw or has_course_code or has_sem_ref
    if not is_college_query and any(re.search(rf"\b{re.escape(w)}\b", ql) for w in ("narmada", "ncsc", "vnsgu", "gcas")):
        is_college_query = True

    # 3. Check explicit user-uploaded / attached documents in the conversation
    has_uploaded_docs = bool(active_uploaded_doc_ids)
    explicit_doc_ref = any(t in ql for t in UPLOADED_DOC_TRIGGERS) or target_page is not None
    is_who_person_q = bool(
        re.search(r"\bwho\s+(?:is|was)\s+(?:the\s+)?[a-z]", ql)
        and not any(k in ql for k in ("who should pursue bca", "who is eligible", "who are you"))
    )
    if has_uploaded_docs and (
        explicit_doc_ref
        or (
            not is_college_query
            and not any(w in ql for w in WEB_TIME_SENSITIVE_TRIGGERS)
            and not is_who_person_q
        )
    ):
        # Route to uploaded_doc unless the user explicitly asks a college/syllabus or time-sensitive query without referencing the attachment
        return {
            "route": "uploaded_doc",
            "clarification_message": None,
            "is_college_query": False,
            "is_time_sensitive": False,
            "uses_uploaded_docs": True,
            "target_page": target_page,
            "format_info": format_info,
        }
    if explicit_doc_ref and not has_uploaded_docs:
        return {
            "route": "clarify",
            "clarification_message": (
                "I do not see an uploaded document attached to this chat yet.\n\n"
                "Please click the **Attach File (📎)** button next to the message box to upload your **PDF, DOCX, or TXT** document, "
                "and then ask your question (such as summarizing it, explaining a specific page, or making notes)."
            ),
            "is_college_query": False,
            "is_time_sensitive": False,
            "uses_uploaded_docs": False,
            "target_page": target_page,
            "format_info": format_info,
        }

    # 3. Check time-sensitive / current-affairs / live web triggers FIRST (so "PM of India" or "AI news" never touches college KB)
    is_time_sensitive = any(
        re.search(rf"\b{re.escape(t)}\b", ql) if t.isalnum() else (t in ql)
        for t in WEB_TIME_SENSITIVE_TRIGGERS
    )
    # Also detect "who is <person/role>" or "weather in <city>"
    if re.search(r"\bwho\s+(?:is|was)\s+(?:the\s+)?[a-z]", ql):
        # Exclude obvious CS/college conceptual phrases
        if not any(k in ql for k in ("who should pursue bca", "who is eligible", "who are you")):
            is_time_sensitive = True

    # 4. Check explicit college / NCSC / VNSGU / BCA curriculum cues using strict word boundaries
    has_course_code = any(re.search(rf"\b{re.escape(c)}\b", ql) for c in COLLEGE_COURSE_CODES)
    has_college_kw = any(re.search(rf"\b{re.escape(k)}\b", ql) for k in COLLEGE_KEYWORDS)
    has_sem_ref = bool(re.search(r"\bsem(?:ester)?\s*[-:.]?\s*0?[1-6]\b|\b[1-6](?:st|nd|rd|th)?\s*sem(?:ester)?\b", ql))
    is_college_query = has_college_kw or has_course_code or has_sem_ref

    # Narrow college-only queries using strict word boundaries
    if not is_college_query and any(re.search(rf"\b{re.escape(w)}\b", ql) for w in ("narmada", "ncsc", "vnsgu", "gcas")):
        is_college_query = True

    # Open-ended project topic suggestions should use web/general AI rather than random college syllabus chunks
    is_suggestion = any(
        t in ql for t in ("project topic", "project topics", "project idea", "project ideas", "suggest me", "trending", "career roadmap")
    )

    is_weather = any(w in ql for w in ("weather", "temperature", "forecast"))
    if is_college_query and not is_suggestion and not is_weather:
        if is_time_sensitive and any(w in ql for w in ("event", "news", "latest", "notice", "circular")):
            route = "hybrid_college_web"
        else:
            route = "college_rag"
    elif is_time_sensitive or is_suggestion:
        route = "web_search"
    else:
        route = "general_ai"

    return {
        "route": route,
        "clarification_message": None,
        "is_college_query": is_college_query,
        "is_time_sensitive": is_time_sensitive,
        "uses_uploaded_docs": False,
        "target_page": target_page,
        "format_info": format_info,
    }
