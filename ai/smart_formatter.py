"""
Intelligent Structured Response & Study-Notes Formatter for NCSC BCA AI Assistant.
Acts as the primary structured synthesis engine whenever the Grok LLM API is
unavailable or uncredited, and also provides topic/keyword extraction helpers.
"""

import re


STOPWORDS = {
    "what", "wht", "wat", "who", "whom", "whose", "when", "where", "why", "which",
    "is", "are", "was", "were", "am", "be", "been", "being", "the", "a", "an",
    "in", "on", "at", "of", "to", "for", "from", "by", "and", "or",
    "explain", "define", "definition", "give", "write", "make", "prepare", "create",
    "generate", "draw", "short", "note", "notes", "detail", "detailed", "brief",
    "summary", "summarize", "summarise", "overview", "marks", "mark", "five", "ten", "two",
    "compare", "difference", "differences", "between", "vs", "versus", "with", "without",
    "advantages", "disadvantages", "advantage", "disadvantage", "pros", "cons",
    "merit", "demerit", "limitations", "types", "kinds", "categories", "step", "steps",
    "how", "does", "do", "did", "working", "tell", "about", "abt", "me", "can", "you",
    "please", "plz", "pls", "answer", "question", "bca", "ncsc", "meaning",
    "example", "examples", "suggest", "suggestion", "suggestions", "recommend",
    "field", "my", "your", "our", "list", "best", "this", "that", "it", "its",
    "itself", "they", "them", "their", "these", "those", "such", "same", "above",
    "previous", "diagram", "diagrams", "flowchart", "table", "format", "download",
    "as", "pdf", "txt", "file", "document", "documents", "uploaded", "attached",
    "exam", "ready", "exam-ready", "including", "include", "page", "pg",
    "explanation", "application", "applications", "then", "also", "using", "based",
    "yeh", "ye", "woh", "wo", "iska", "iski", "iske", "uska", "uski", "uske",
    "ki", "ke", "ka", "ko", "se", "seh", "banakar", "banao", "bnakar", "doh", "do",
    "dedo", "extract", "karke", "karka", "chahiye", "mujhe", "batao", "syllabus",
    "syallbus", "dena", "par", "dono", "text",
}


def extract_topic(user_query):
    """Extracts a clean human-readable topic title from the user's question."""
    from ai.rag import extract_subject_intent
    intent = extract_subject_intent(user_query)
    if intent.get("resolved_subjects"):
        base_subj = " & ".join(intent["resolved_subjects"])
        if intent.get("requested_unit"):
            return f"{base_subj} (Unit {intent['requested_unit']} Notes)"
        if intent.get("is_notes_request"):
            return f"{base_subj} Study Notes"
        return base_subj

    cleaned = re.sub(r"\b\d+\s*marks?\b", " ", user_query or "", flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(?:page|pg|p\.)\s*(?:no\.?\s*)?\d+\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(?:and\s+)?download\s+(?:as\s+)?pdf\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bin\s+table\s+format\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[?!.,]+", " ", cleaned).strip()
    words = cleaned.split()
    topic_words = [w for w in words if w.lower() not in STOPWORDS]
    if not topic_words:
        m_pg = re.search(r"\b(?:page|pg|p\.)\s*(?:no\.?\s*)?(\d+)\b", user_query or "", flags=re.IGNORECASE)
        return f"Document Page {m_pg.group(1)}" if m_pg else "BCA Academic Topic"
    topic = " ".join(topic_words)
    acronyms = {
        "ai": "AI", "ml": "ML", "dl": "DL", "rag": "RAG", "llm": "LLM",
        "api": "API", "nlp": "NLP", "gan": "GAN", "cnn": "CNN", "rnn": "RNN",
        "ann": "ANN", "bca": "BCA", "dbms": "DBMS", "sql": "SQL", "nosql": "NoSQL",
        "html": "HTML", "css": "CSS", "js": "JS", "os": "Operating System (OS)",
        "tcp": "TCP", "udp": "UDP", "ip": "IP", "http": "HTTP",
        "aimdd": "AIMDD", "flos": "FLOS (Linux & Unix)", "bnta": "BNTA (Network Technology)",
        "wd": "Web Development (WD)", "fml": "FML", "bks": "BKS",
        "cppm": "CPPM", "dpa": "DPA", "dra": "DRA", "aiopd": "AIOPD",
        "anndl": "ANN & Deep Learning", "iot": "IoT", "aiot": "AIoT",
        "oop": "OOP", "vnsgu": "VNSGU", "pm": "Prime Minister", "cm": "Chief Minister",
    }
    formatted = []
    for w in topic.split():
        lw = w.lower()
        if lw in acronyms:
            formatted.append(acronyms[lw])
        elif w.isupper() and len(w) <= 6:
            formatted.append(w)
        else:
            formatted.append(w.capitalize())
    return " ".join(formatted)


def get_query_keywords(user_query):
    """Extracts lowercase significant keywords from the query, expanding subject short forms."""
    short_expansions = {
        "ml": ["machine", "learning"],
        "ai": ["artificial", "intelligence"],
        "cnn": ["convolutional", "neural", "network", "convolution", "pooling"],
        "ann": ["artificial", "neural", "network", "perceptron", "neuron"],
        "rag": ["retrieval", "augmented", "generation", "retriever", "vector", "llm"],
        "os": ["operating", "system", "process"],
        "aimdd": ["apriori", "mining", "growth", "aimdd"],
        "wd": ["web", "html", "javascript", "css"],
        "flos": ["linux", "unix", "shell", "command"],
        "bnta": ["network", "osi", "topology", "ip"],
        "aiot": ["iot", "sensors", "smart"],
        "dl": ["deep", "learning", "neural"],
        "dbms": ["database", "sql", "table"],
        "bks": ["bharatiya", "knowledge"],
        "cppm": ["programming", "algorithm"],
        "dra": ["sql", "retrieval", "index"],
        "dpa": ["data", "processing", "analysis"],
    }
    words = [re.sub(r"[^a-z0-9]", "", w.lower()) for w in (user_query or "").split()]
    base = [w for w in words if len(w) > 1 and w not in STOPWORDS]
    expanded = list(base)
    for w in base:
        if w in short_expansions:
            for e in short_expansions[w]:
                if e not in expanded:
                    expanded.append(e)
    return expanded


def clean_document_text(text):
    """Cleans PDF/Word/Web extraction artifacts, emojis, teacher watermarks, and MCQ noise."""
    if not text:
        return ""
    text = re.sub(r"[\ud800-\udfff]", "", text)
    text = re.sub(r"[\U00010000-\U0010ffff\u2600-\u27bf\u2b50\u2705\u2728]", " ", text)
    text = text.replace("¶", " ")
    text = re.sub(r"\bPAGE_ITEM:\s*", "", text)
    text = re.sub(r"\[Document:[^\]]+\]", " ", text)
    text = re.sub(r"\[Page\s+\d+\]", " ", text)
    text = re.sub(r"TOPIC_TITLE:\s*[^\n]+", " ", text)
    text = re.sub(r"\b(?:OVERVIEW|INCUMBENT_HOLDER|RECENT_VERIFICATION)\s*:\s*", " ", text)
    text = re.sub(r"\bSECTION\s*\[[^\]]+\]\s*:\s*", " ", text)
    text = re.sub(r"\[(?:\d+|citation needed|edit)\]", "", text, flags=re.IGNORECASE)
    text = re.sub(r"NOTES?\s+BY\s+(?:DR\.?|MR\.?|MS\.?|PROF\.?)[^\n.]*", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"Jump2Learn\s+Publication\s*®?\s*(?:\[[^\]]*\])?", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\[www\.[^\]]+\]", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"Multiple\s+Choice\s+Questions\s*\(?MCQs?\)?\s*(?:with\s+Answers)?", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"Short\s+Answer\s+Questions\s*(?:\(with\s+Answers\))?", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"Long\s+Answer\s+Questions\s*(?:\(with\s+Answers\))?", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\bAnswer\s*:\s*(?=[A-D]\b|[A-D]\s|\d+\.)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\b[A-D]\.\s+[^.?]{1,60}(?=\s+[B-D]\.)", " ", text)
    text = re.sub(r"([a-z]{2,})-\s+([a-z]{2,})", r"\1\2", text)
    text = re.sub(r"[•◦▪\uf0b7\uf0a7\uf0d8\uf0fc]", ". ", text)
    text = re.sub(r"\|+", ". ", text)
    text = re.sub(r"\s+o\s+(?=[A-Z])", ". ", text)
    text = re.sub(r"\b\d+(?:\.\d+)+\s+", ". ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _parse_wiki_sections(raw_context):
    """Extracts TOPIC_TITLE, OVERVIEW, and SECTION [Name] blocks from Wikipedia context."""
    title = ""
    overview = ""
    sections = []
    if not raw_context:
        return title, overview, sections
    for block in re.split(r"\n\s*\n", raw_context):
        b = block.strip()
        if b.startswith("TOPIC_TITLE:"):
            title = b[len("TOPIC_TITLE:"):].strip()
        elif b.startswith("OVERVIEW:"):
            overview = b[len("OVERVIEW:"):].strip()
        elif b.startswith("SECTION ["):
            m = re.match(r"^SECTION \[([^\]]+)\]:\s*(.+)$", b, flags=re.DOTALL)
            if m:
                sections.append((m.group(1).strip(), m.group(2).strip()))
    return title, overview, sections


def extract_ranked_sentences(user_query, context, max_sentences=18):
    """Splits cleaned context into coherent standalone statements ranked by relevance."""
    cleaned = clean_document_text(context)
    if not cleaned:
        return []

    raw_parts = re.split(r"(?<=[.!?])\s+", cleaned)
    keywords = get_query_keywords(user_query)
    phrase = " ".join(keywords) if len(keywords) >= 2 else ""
    wants_syllabus_meta = any(w in (user_query or "").lower() for w in ["syllabus", "credit", "hours", "course code", "outcome", "pso", "semester"])
    wants_types = any(w in (user_query or "").lower() for w in ["types of", "kinds of", "classification", "categories"])

    seen_fingerprints = set()
    candidates = []

    syllabus_noise = (
        "minimum weeks per semester", "course code", "course category", "teaching per week",
        "mapping between course outcome", "pso1", "pso2", "co1", "co2", "program specific outcome",
        "implementation year:", "review / revision", "will be bear by the student",
    )

    for s in raw_parts:
        s = s.strip(" .:-")
        s = re.sub(r"^\d+\.\s*", "", s).strip()
        s = re.sub(r"^Answer\s*:\s*", "", s, flags=re.IGNORECASE).strip()
        s = re.sub(r"^(?:TOPIC_TITLE|OVERVIEW|SECTION\s*\[[^\]]+\]|RECENT_VERIFICATION)\s*:\s*", "", s, flags=re.IGNORECASE).strip()

        if len(s) < 28 or len(s) > 380:
            continue
        if s.endswith("?"):
            continue
        if re.match(r"^(http|www\.|ISBN|Copyright|All rights|Unit-\d+\s*:?$|Conclusion\b)", s, re.IGNORECASE):
            continue
        if re.search(r"\b[A-D]\.\s+\w+.*\b[B-D]\.\s+", s):
            continue
        if s.isupper() and len(s) > 15:
            continue

        s_lower = s.lower()
        if not wants_syllabus_meta and any(noise in s_lower for noise in syllabus_noise):
            continue

        fingerprint = re.sub(r"[^a-z0-9]", "", s_lower)[:50]
        if not fingerprint or fingerprint in seen_fingerprints:
            continue
        seen_fingerprints.add(fingerprint)

        score = 0.0
        for kw in keywords:
            if re.search(rf"\b{re.escape(kw)}\b", s_lower):
                score += 3.5
            elif kw in s_lower:
                score += 1.5
        if phrase and phrase in s_lower:
            score += 6.0
        if any(p in s_lower for p in [" is a ", " is an ", " is the ", " refers to ", " means ", " defined as ", " simulation of ", " branch of ", " subset of ", " type of "]):
            score += 2.5
        if wants_types and any(t in s_lower for t in ["supervised", "unsupervised", "reinforcement", "narrow ai", "general ai", "type of", "types of", "categor"]):
            score += 4.0
        if s[0].islower():
            score -= 2.5

        candidates.append((score, s))

    candidates.sort(key=lambda x: x[0], reverse=True)
    return [s for _, s in candidates[:max_sentences]]


def _extract_comparison_targets(user_query):
    """Extracts two concepts being compared in queries like 'Difference between AI and ML'."""
    q = re.sub(r"[?!.,]+", "", user_query or "").strip()
    q = re.sub(r"\b(?:and\s+)?download\s+(?:as\s+)?pdf\b", "", q, flags=re.IGNORECASE).strip()
    q = re.sub(r"\bin\s+table\s+format\b", "", q, flags=re.IGNORECASE).strip()
    patterns = [
        r"(?:difference|differences|compare|comparison|distinguish)\s+(?:between\s+)?(.+?)\s+(?:and|vs\.?|versus)\s+(.+)",
        r"(.+?)\s+(?:vs\.?|versus)\s+(.+)",
    ]
    for pat in patterns:
        m = re.search(pat, q, re.IGNORECASE)
        if m:
            left = m.group(1).strip()
            right = re.sub(
                r"\s+(?:in\s+detail|in\s+bca|for\s+\d+\s+marks?|with\s+example.*|in\s+table.*)$",
                "",
                m.group(2).strip(),
                flags=re.IGNORECASE,
            ).strip()
            if left and right:
                return left, right
    return None, None


def _bold_lead(sentence):
    m = re.match(r"^([A-Za-z0-9\s/()&-]{3,40}?)\s*(?::|-|–)\s+(.+)$", sentence)
    if m:
        return f"**{m.group(1).strip()}:** {m.group(2).strip()}"
    return sentence


def _detect_code_snippet(context):
    code_markers = ["def ", "import ", "public class ", "public static void main", "#include", "SELECT ", "<!DOCTYPE", "<html"]
    for marker in code_markers:
        if marker in (context or ""):
            idx = context.find(marker)
            snippet = context[idx:idx + 600]
            lines = [line.rstrip() for line in snippet.splitlines() if line.strip()]
            if len(lines) >= 3:
                lang = (
                    "python" if marker in ("def ", "import ")
                    else ("java" if "public " in marker
                          else ("sql" if "SELECT " in marker
                                else ("c" if "#include" in marker else "html")))
                )
                return lang, "\n".join(lines[:14])
    return None, None


def _safe_mermaid_label(txt):
    s = re.sub(r'["\[\]\{\}\<\>`]+', "", (txt or "").strip())
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > 36:
        s = s[:33].rsplit(" ", 1)[0] + "..."
    return f'"{s}"' if any(c in s for c in ("(", ")", ":", "/", "&")) else s


def _build_mermaid_diagram(topic, context, sections, format_info):
    """
    Constructs a clean, valid Mermaid flowchart derived from the actual domain/topic
    and retrieved sections or process steps.
    """
    tl = (topic or "").lower()
    cl = (context or "").lower()

    nodes = []
    direction = "TD" if format_info.get("is_process") else "LR"

    # Check retrieved content / domain components to extract authentic workflow nodes
    if "agentic" in tl or ("agent" in tl and ("perception" in cl or "tool" in cl or "reasoning" in cl or "autonomous" in cl)):
        nodes = [
            "Goal / User Task",
            "Perception & Context",
            "LLM Reasoning & Planning",
            "Tool / API Execution",
            "Memory & Observation",
            "Verified Final Output",
        ]
        direction = "TD"
    elif "convolutional" in cl or re.search(r"\bcnn\b", tl):
        nodes = [
            "Input Image",
            "Convolution Layer (Feature Maps)",
            "ReLU Activation",
            "Pooling Layer (Downsampling)",
            "Flatten & Fully Connected",
            "Output Classification",
        ]
        direction = "LR"
    elif "retrieval" in cl and "augmented" in cl and "generation" in cl or re.search(r"\brag\b", tl):
        nodes = [
            "User Query",
            "Query Embedding / Expansion",
            "Vector DB Retrieval (Top-K)",
            "Context + Prompt Assembly",
            "LLM Grounded Generation",
            "Answer + Citations",
        ]
        direction = "LR"
    elif "neural network" in cl or "ann" in tl.split():
        nodes = [
            "Input Layer (Features)",
            "Weighted Sum + Bias",
            "Hidden Layers (Activation)",
            "Output Layer (Prediction)",
            "Loss & Backpropagation",
        ]
        direction = "LR"
    elif "machine learning" in tl:
        nodes = [
            "Raw Dataset Collection",
            "Data Cleaning & Preprocessing",
            "Feature Engineering",
            "Model Training",
            "Evaluation & Testing",
            "Prediction / Deployment",
        ]
        direction = "LR"
    elif sections and len(sections) >= 3:
        # Derive nodes cleanly from actual retrieved Wikipedia / document section headings
        nodes = [topic[:30]] + [sec_title for sec_title, _ in sections[:4]]
        direction = "TD"
    else:
        # Generic 5-stage process / architecture from sentences
        nodes = [
            f"Input ({topic[:22]})",
            "Preprocessing / Parsing",
            "Core Processing / Logic",
            "Validation & Output",
        ]
        direction = "LR"

    lines = [f"flowchart {direction}"]
    ids = [f"N{i+1}" for i in range(len(nodes))]
    for nid, lbl in zip(ids, nodes):
        lines.append(f"    {nid}[{_safe_mermaid_label(lbl)}]")
    for i in range(len(ids) - 1):
        lines.append(f"    {ids[i]} --> {ids[i+1]}")
    return "```mermaid\n" + "\n".join(lines) + "\n```"


def _format_weather_response(web_context, web_citations):
    m = re.search(
        r"WEATHER_DATA:\s*Location=([^;]+);\s*Condition=([^;]+);\s*Temperature=([^;]+);\s*"
        r"Humidity=([^;]+);\s*Wind=([^;]+);\s*Observed=([^.]+)\.(.*)",
        web_context,
        flags=re.DOTALL,
    )
    if not m:
        return None
    loc, cond, temp, hum, wind, obs, note = [g.strip() for g in m.groups()]
    parts = [
        f"## Today's Weather — {loc}",
        "| Parameter | Current Reading |",
        "| :--- | :--- |",
        f"| **Condition** | {cond} |",
        f"| **Temperature** | {temp} |",
        f"| **Humidity** | {hum} |",
        f"| **Wind Speed** | {wind} |",
        f"| **Observed Time** | {obs} |",
    ]
    if note:
        parts.append(f"> {note}")
    if web_citations:
        links = ", ".join(f"[{c['title']}]({c['url']})" for c in web_citations if c.get("url"))
        if links:
            parts.append(f"**Source:** {links}")
    return "\n\n".join(parts)


def _format_news_response(user_query, web_context, web_citations):
    items = []
    for line in web_context.splitlines():
        if line.startswith("NEWS_ITEM:"):
            body = line[len("NEWS_ITEM:"):].strip()
            segs = [s.strip() for s in body.split("|")]
            headline = segs[0] if segs else ""
            src_name = segs[1].replace("Source:", "").strip() if len(segs) > 1 else "News"
            pub = segs[2].replace("Published:", "").strip() if len(segs) > 2 else "Recent"
            items.append((headline, src_name, pub))
    if not items:
        return None

    topic = extract_topic(user_query)
    clean_topic = re.sub(r"^Latest\s+", "", topic, flags=re.IGNORECASE).strip() or topic
    parts = [f"## Latest {clean_topic} Updates", "Here are the most recent verified headlines retrieved via live news search:"]
    list_lines = []
    for idx, (hl, src, pub) in enumerate(items[:5], 1):
        url = web_citations[idx - 1]["url"] if idx - 1 < len(web_citations) else ""
        if url:
            list_lines.append(f"{idx}. **[{hl}]({url})** — *{src}* ({pub})")
        else:
            list_lines.append(f"{idx}. **{hl}** — *{src}* ({pub})")
    parts.append("\n".join(list_lines))
    return "\n\n".join(parts)


def _format_web_factual_response(user_query, web_context, web_citations):
    """Formats current-affairs / officeholder / factual web search queries cleanly."""
    if "WEATHER_DATA:" in web_context:
        w = _format_weather_response(web_context, web_citations or [])
        if w:
            return w
    if "NEWS_ITEM:" in web_context and "RECENT_VERIFICATION:" not in web_context:
        n = _format_news_response(user_query, web_context, web_citations or [])
        if n:
            return n

    title, overview, sections = _parse_wiki_sections(web_context)
    incumbent_line = ""
    m_inc = re.search(r"INCUMBENT_HOLDER:\s*(.+)", web_context or "")
    if m_inc:
        incumbent_line = m_inc.group(1).strip()

    # Also grab DuckDuckGo lead text before TOPIC_TITLE if present
    ddg_lead = ""
    if "TOPIC_TITLE:" in web_context:
        pre = web_context.split("TOPIC_TITLE:", 1)[0].strip()
        if pre:
            ddg_lead = clean_document_text(pre)
    elif web_context and not web_context.startswith(("TOPIC_TITLE:", "WEATHER_DATA:", "NEWS_ITEM:", "INCUMBENT_HOLDER:")):
        ddg_lead = clean_document_text(web_context.split("RECENT_VERIFICATION:", 1)[0])

    # Extract any officeholder names from RECENT_VERIFICATION if query asks "Who is PM / CM"
    ql = (user_query or "").lower()
    news_lines = []
    if "RECENT_VERIFICATION:" in web_context:
        rv = web_context.split("RECENT_VERIFICATION:", 1)[1]
        for ln in rv.splitlines():
            if ln.startswith("NEWS_ITEM:"):
                news_lines.append(ln[len("NEWS_ITEM:"):].split("|")[0].strip())

    lead_text = ddg_lead or overview
    sents = re.split(r"(?<=[.!?])\s+", lead_text) if lead_text else []
    sents = [re.sub(r"^(?:TOPIC_TITLE|OVERVIEW|INCUMBENT_HOLDER)\s*:\s*", "", s).strip() for s in sents if len(s.strip()) > 20]
    if incumbent_line:
        sents = [incumbent_line] + [s for s in sents if s != incumbent_line]

    # Prefer sentences mentioning current/incumbent/since when asking "Who is PM/CM"
    if any(k in ql for k in ("prime minister", "pm ", "chief minister", "cm ")) and not incumbent_line:
        incumbent_sents = [
            s for s in sents
            if any(k in s.lower() for k in ("incumbent", "current", "since ", "serving", "office"))
        ]
        for _, sec_b in sections:
            for s in re.split(r"(?<=[.!?])\s+", sec_b):
                if any(k in s.lower() for k in ("incumbent", "current prime minister", "current chief minister", "since 2014", "since 2021")):
                    if s.strip() not in incumbent_sents:
                        incumbent_sents.append(s.strip())
        if incumbent_sents:
            sents = incumbent_sents + [s for s in sents if s not in incumbent_sents]

    heading = title or extract_topic(user_query)
    parts = [f"## {heading}"]
    if sents:
        parts.append(sents[0])
        if len(sents) > 1:
            parts.append("### Key Details")
            parts.append("\n".join(f"- {s}" for s in sents[1:4]))
    elif news_lines:
        parts.append("### Verified Recent References")
        parts.append("\n".join(f"- {nl}" for nl in news_lines[:3]))

    if web_citations:
        src_links = "\n".join(
            f"- [{c['title']}]({c['url']}) ({c.get('source', 'Web')})"
            for c in web_citations[:4] if c.get("url")
        )
        if src_links:
            parts.append(f"### Verified Sources\n{src_links}")
    return "\n\n".join(parts)


def _format_college_portal_response(user_query, context, sources):
    """Formats verified NCSC college portal data cleanly (library, courses, facilities, faculty, admissions)."""
    blocks = re.findall(r"\[([^\]]+)\]\n([\s\S]*?)(?=\n\[[^\]]+\]\n|\Z)", context)
    if not blocks:
        return None
    parts = []
    for title, body in blocks:
        parts.append(f"## {title}")
        if "offers 6 degree programs" in body:
            parts.append("Narmada College of Science & Commerce (NCSC), affiliated with **VNSGU, Surat**, offers the following degree programs:")
            rows = ["| Program | Level | Duration | Eligibility |", "| :--- | :--- | :--- | :--- |"]
            for ln in body.splitlines():
                m = re.match(r"^\d+\.\s*(.+?)\s*—\s*(.+?)\s*\|\s*(.+?)\s*\|\s*Eligibility:\s*(.+)$", ln.strip())
                if m:
                    rows.append(f"| **{m.group(1)}** | {m.group(2)} | {m.group(3)} | {m.group(4)} |")
            if len(rows) > 2:
                parts.append("\n".join(rows))
            else:
                parts.append(body)
        else:
            parts.append(body.strip())
    if sources:
        doc_names = ", ".join(s.get("name", "NCSC Portal") for s in sources[:3])
        parts.append(f"---\n*Verified Source: **{doc_names}***")
    return "\n\n".join(parts)


def _build_comparison_table(left, right, context, user_query):
    """Builds a structured multi-row Markdown Comparison Table from retrieved context."""
    left_title = left.strip().upper() if len(left.strip()) <= 4 else left.strip().title()
    right_title = right.strip().upper() if len(right.strip()) <= 4 else right.strip().title()

    left_block = ""
    right_block = ""
    if "LEFT_TOPIC:" in context and "RIGHT_TOPIC:" in context:
        m = re.search(r"LEFT_TOPIC:\s*([\s\S]*?)RIGHT_TOPIC:\s*([\s\S]*)", context)
        if m:
            left_block, right_block = m.group(1).strip(), m.group(2).strip()

    def _extract_attr_sents(block, term):
        if block:
            _, ov, secs = _parse_wiki_sections(block)
            raw = ov + " " + " ".join(sb for _, sb in secs[:3])
            txt = clean_document_text(raw) if raw.strip() else clean_document_text(block)
            sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", txt) if 25 <= len(s.strip()) <= 260]
            return sents
        return []

    l_sents = _extract_attr_sents(left_block, left)
    r_sents = _extract_attr_sents(right_block, right)

    if not l_sents or not r_sents:
        all_sents = extract_ranked_sentences(user_query, context, max_sentences=16)
        l_pat = re.compile(rf"\b{re.escape(left.lower())}\b", re.IGNORECASE)
        r_pat = re.compile(rf"\b{re.escape(right.lower())}\b", re.IGNORECASE)
        if not l_sents:
            l_sents = [s for s in all_sents if l_pat.search(s)] or all_sents[:4]
        if not r_sents:
            r_sents = [s for s in all_sents if r_pat.search(s) and s not in l_sents] or all_sents[4:8]

    def _pick(sents, cues, used):
        for s in sents:
            if s not in used and any(c in s.lower() for c in cues):
                used.add(s)
                return s
        for s in sents:
            if s not in used:
                used.add(s)
                return s
        return ""

    def _trim(s):
        s = re.sub(r"^(?:TOPIC_TITLE|OVERVIEW|SECTION\s*\[[^\]]+\])\s*:\s*", "", s or "").strip()
        return (s[:175].rsplit(" ", 1)[0] + "...") if len(s) > 180 else s

    used_l, used_r = set(), set()
    dimensions = [
        ("Meaning / Definition", (" is the ", " is a ", " is an ", " refers to ", " subset ", " class of ", " branch ", " field ")),
        ("Core Approach / Working", ("learn", "layer", "convolut", "train", "data", "algorithm", "weight", "neuron", "reason")),
        ("Architecture / Structure", ("layer", "network", "node", "rule", "model", "filter", "pooling", "system")),
        ("Key Applications", ("used", "appli", "image", "speech", "predict", "vision", "classification", "recommend")),
    ]

    rows = [f"| Basis | {left_title} | {right_title} |", "| :--- | :--- | :--- |"]
    for idx, (label, cues) in enumerate(dimensions):
        if idx == 0:
            lc = _trim(l_sents[0]) if l_sents else ""
            rc = _trim(r_sents[0]) if r_sents else ""
            if l_sents:
                used_l.add(l_sents[0])
            if r_sents:
                used_r.add(r_sents[0])
        else:
            lc = _trim(_pick(l_sents, cues, used_l))
            rc = _trim(_pick(r_sents, cues, used_r))
        if lc or rc:
            rows.append(f"| **{label}** | {lc or 'General computing concept'} | {rc or 'General computing concept'} |")

    parts = [f"## Comparison: {left_title} vs {right_title}"]
    if l_sents and r_sents:
        parts.append(f"**{left_title}** and **{right_title}** are related computing concepts with distinct scope, structure, and applications:")
    parts.append("\n".join(rows))

    if l_sents or r_sents:
        takeaways = []
        if l_sents:
            takeaways.append(f"- **{left_title}:** {l_sents[0]}")
        if r_sents:
            takeaways.append(f"- **{right_title}:** {r_sents[0]}")
        parts.append("### Key Summary\n" + "\n".join(takeaways))
    return "\n\n".join(parts)


def _format_from_context_block(user_query, context, format_info, topic, allow_diagram=True):
    """Formats a single coherent context block (uploaded doc OR Wikipedia/KB) using the target academic format."""
    title_w, overview_w, sections_w = _parse_wiki_sections(context)
    if title_w and len(topic.split()) <= 3:
        topic = title_w

    sentences = extract_ranked_sentences(user_query, context, max_sentences=20)
    if not sentences and overview_w:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", overview_w) if len(s.strip()) > 25]
    if not sentences:
        raw = clean_document_text(context)
        sentences = [raw[:320].strip()] if raw else []

    fmt = format_info.get("primary_format", "general")
    tlen = format_info.get("target_length", "auto")
    wants_diagram = format_info.get("wants_diagram", False) and allow_diagram

    if tlen == "two_lines":
        concise = " ".join(sentences[:2]).strip()
        if not concise and overview_w:
            concise = " ".join(re.split(r"(?<=[.!?])\s+", overview_w)[:2]).strip()
        return concise or f"{topic} is a key computing concept."

    parts = []

    # Definition format
    if fmt == "definition":
        def_sent = next(
            (s for s in sentences if any(k in s.lower() for k in (" is a ", " is an ", " is the ", " refers to ", " subset of ", " field of ", " branch of "))),
            sentences[0] if sentences else "",
        )
        parts.append(f"## {topic}")
        if def_sent:
            parts.append(f"> **Definition:** {def_sent}")
        rem = [s for s in sentences if s != def_sent]
        ex = [s for s in rem if any(k in s.lower() for k in ("example", "such as", "including", "application", "used in"))][:2]
        exp = [s for s in rem if s not in ex][:3]
        if exp:
            parts.append("### Explanation\n" + "\n".join(f"- {_bold_lead(s)}" for s in exp))
        if ex:
            parts.append("### Example\n" + "\n".join(f"- {s}" for s in ex))

    # Advantages & Disadvantages format
    elif fmt == "adv_disadv":
        parts.append(f"## Advantages and Disadvantages of {topic}")
        if sentences:
            parts.append(sentences[0])
        adv_cues = ("advantage", "benefit", "efficien", "autonom", "improv", "automat", "accura", "scalab", "faster", "adapt", "reduc")
        dis_cues = ("disadvantage", "limit", "challenge", "risk", "error", "cost", "complex", "hallucinat", "privacy", "bias", "lack", "hard", "difficult", "security")
        advs = [s for s in sentences if any(c in s.lower() for c in adv_cues)][:5]
        diss = [s for s in sentences if any(c in s.lower() for c in dis_cues) and s not in advs][:5]
        if not advs and len(sentences) > 1:
            advs = sentences[1:4]
        parts.append("### Advantages\n" + ("\n".join(f"- {_bold_lead(s)}" for s in advs) if advs else "- Improves task automation, accuracy, and efficiency across workflows."))
        parts.append("### Disadvantages\n" + ("\n".join(f"- {_bold_lead(s)}" for s in diss) if diss else "- Requires careful monitoring, reliable data, and validation to prevent errors or misuse."))

    # Architecture or Process/Working format
    elif fmt in ("architecture", "process"):
        parts.append(f"## {topic}" + (" — Architecture & Working" if fmt == "architecture" else " — Step-by-Step Working"))
        if sentences:
            parts.append(f"### Introduction\n{sentences[0]}")
        if wants_diagram or fmt in ("architecture", "process"):
            parts.append("### Visual Diagram\n" + _build_mermaid_diagram(topic, context, sections_w, format_info))
        if sections_w:
            parts.append("### Key Components & Stages")
            sec_lines = []
            for idx, (sec_name, sec_body) in enumerate(sections_w[:5], 1):
                first_two = ". ".join(re.split(r"(?<=[.!?])\s+", sec_body)[:2]).strip()
                sec_lines.append(f"{idx}. **{sec_name}:** {first_two}")
            parts.append("\n".join(sec_lines))
        elif len(sentences) > 1:
            parts.append("### Step-by-Step Working\n" + "\n".join(f"{idx}. {_bold_lead(s)}" for idx, s in enumerate(sentences[1:7], 1)))
        ex = [s for s in sentences if any(k in s.lower() for k in ("example", "such as", "application", "used in"))][:2]
        if ex:
            parts.append("### Example\n" + "\n".join(f"- {s}" for s in ex))

    # Short notes format
    elif fmt == "short_note":
        parts.append(f"## Short Notes: {topic}")
        if sentences:
            parts.append(f"> **Definition:** {sentences[0]}")
        if len(sentences) > 1:
            parts.append("### Key Points\n" + "\n".join(f"- {_bold_lead(s)}" for s in sentences[1:6]))

    # Detailed / Exam-Ready Study Notes format
    elif fmt == "detailed_notes":
        parts.append(f"## {topic} — Study Notes")
        def_sent = next(
            (s for s in sentences if any(k in s.lower() for k in (" is a ", " is an ", " refers to ", " defined as ", " subset of ", " field of "))),
            sentences[0] if sentences else "",
        )
        parts.append("### Introduction & Definition")
        if def_sent:
            parts.append(f"> **Definition:** {def_sent}")
        rem = [s for s in sentences if s != def_sent]
        if rem:
            parts.append(rem[0])

        if wants_diagram:
            parts.append("### Architecture / Workflow Diagram\n" + _build_mermaid_diagram(topic, context, sections_w, format_info))

        if sections_w:
            for sec_name, sec_body in sections_w[:5]:
                sec_sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", sec_body) if len(s.strip()) > 20][:4]
                if sec_sents:
                    parts.append(f"### {sec_name}\n" + "\n".join(f"- {_bold_lead(s)}" for s in sec_sents))
        elif len(rem) > 1:
            parts.append("### Detailed Explanation\n" + "\n".join(f"{idx}. {_bold_lead(s)}" for idx, s in enumerate(rem[1:7], 1)))

        adv_cues = ("advantage", "benefit", "improv", "efficien", "autonom", "accura")
        dis_cues = ("disadvantage", "limit", "challenge", "risk", "cost", "error", "bias")
        advs = [s for s in sentences if any(c in s.lower() for c in adv_cues)][:4]
        diss = [s for s in sentences if any(c in s.lower() for c in dis_cues) and s not in advs][:4]
        if advs:
            parts.append("### Advantages\n" + "\n".join(f"- {s}" for s in advs))
        if diss:
            parts.append("### Disadvantages / Limitations\n" + "\n".join(f"- {s}" for s in diss))

        exs = [s for s in sentences if any(k in s.lower() for k in ("example", "such as", "application", "used in", "real-world"))][:3]
        if exs:
            parts.append("### Applications & Examples\n" + "\n".join(f"- {s}" for s in exs))

        parts.append(f"### Conclusion\n**{topic}** is an important foundational topic in modern computing and BCA studies, combining theoretical concepts with practical real-world applications.")

    # General academic question
    else:
        parts.append(f"## {topic}")
        if sentences:
            parts.append(sentences[0])
        if wants_diagram:
            parts.append("### Visual Diagram\n" + _build_mermaid_diagram(topic, context, sections_w, format_info))
        if len(sentences) > 1:
            parts.append("### Key Points\n" + "\n".join(f"- {_bold_lead(s)}" for s in sentences[1:6]))

    lang, code = _detect_code_snippet(context)
    if code and any(w in (user_query or "").lower() for w in ("program", "code", "syntax", "sql query")):
        parts.append(f"### Code Reference\n```{lang}\n{code}\n```")

    return "\n\n".join(parts)


def format_structured_rag_response(
    user_query,
    context,
    sources,
    route="general_ai",
    doc_context="",
    web_context="",
    doc_relevance="none",
    format_info=None,
    web_citations=None,
    syllabus_meta=None,
):
    """
    Synthesizes retrieved context into clean, topic-aware ChatGPT-style Markdown
    matching the active route (syllabus_rag, uploaded_doc, college_rag, web_search, general_ai).
    """
    from ai.query_router import detect_response_format
    format_info = format_info or detect_response_format(user_query)
    topic = extract_topic(user_query)

    # 0. Syllabus-Based Intelligent RAG route
    if route == "syllabus_rag" and syllabus_meta:
        sem_lbl = f"Semester {syllabus_meta['semester']}"
        subj_lbl = syllabus_meta["subject"]
        unit_lbl = f"Unit {syllabus_meta['unit_number']}: {syllabus_meta['unit_title']}" if syllabus_meta.get("unit_number") else syllabus_meta.get("unit_title", "")
        meta_banner = f"> **Academic Context:** {sem_lbl} | **{subj_lbl}** | {unit_lbl}"
        if doc_context and doc_relevance in ("high", "partial"):
            doc_names = ", ".join(s.get("name", "College Notes") for s in (sources or []) if not str(s.get("url", "")).startswith("http")) or "College Notes"
            body = _format_from_context_block(user_query, doc_context, format_info, topic)
            return f"{meta_banner}\n\n{body}\n\n---\n*Source Document(s): **{doc_names}***"
        if web_context:
            body = _format_from_context_block(user_query, web_context, format_info, topic, allow_diagram=format_info.get("wants_diagram", False))
            links = "\n".join(f"- [{c['title']}]({c['url']})" for c in (web_citations or [])[:3] if c.get("url"))
            out = (
                f"{meta_banner}\n\n"
                f"### Notice on College Notes\n"
                f"The uploaded college notes for **{sem_lbl} - {subj_lbl}** did not contain sufficient details for this topic.\n\n"
                f"### Verified Information (Web Search)\n{re.sub(r'^##\\s+[^\\n]+\\n+', '', body)}"
            )
            if links:
                out += f"\n\n**Web References:**\n{links}"
            return out

    # 1. Verified NCSC College Portal facts
    if route in ("college_rag", "hybrid_college_web") and re.search(r"\[[^\]]*(?:NCSC|Narmada College)[^\]]*\]", context or ""):
        portal_md = _format_college_portal_response(user_query, context, sources or [])
        if portal_md:
            return portal_md

    # 2. Live Web Search route (PM, CM, weather, news, current facts)
    if route == "web_search":
        md = _format_web_factual_response(user_query, web_context or context, web_citations or sources or [])
        if md:
            return md

    # 3. User-uploaded document (with optional partial web-search fallback clearly separated)
    if route == "uploaded_doc" and doc_context:
        doc_names = ", ".join(s.get("name", "Uploaded Document") for s in (sources or []) if not str(s.get("url", "")).startswith("http")) or "Uploaded Document"
        page_nums = sorted(set(re.findall(r"\[Page\s+(\d+)\]", doc_context)), key=lambda x: int(x))
        page_note = f" (Pages: {', '.join(page_nums[:6])})" if page_nums else ""

        if web_context and (doc_relevance == "partial" or any(k in (user_query or "").lower() for k in ("including ", "and also ", "missing", "additional"))):
            doc_body = _format_from_context_block(user_query, doc_context, format_info, topic, allow_diagram=False)
            web_body = _format_from_context_block(user_query, web_context, format_info, topic, allow_diagram=format_info.get("wants_diagram", False))
            parts = [
                f"## {topic}",
                f"### Based on Your Uploaded Document ({doc_names}{page_note})",
                re.sub(r"^##\s+[^\n]+\n+", "", doc_body),
                "### Additional Information (Web Research)",
                re.sub(r"^##\s+[^\n]+\n+", "", web_body),
            ]
            if web_citations:
                links = "\n".join(f"- [{c['title']}]({c['url']})" for c in web_citations[:3] if c.get("url"))
                if links:
                    parts.append(f"**Web References:**\n{links}")
            return "\n\n".join(parts)
        else:
            doc_body = _format_from_context_block(user_query, doc_context, format_info, topic)
            return doc_body + f"\n\n---\n*Source: **{doc_names}**{page_note}*"

    # 4. Comparison questions -> Mandatory Markdown Table
    if format_info.get("is_comparison"):
        left, right = _extract_comparison_targets(user_query)
        if left and right:
            comp_md = _build_comparison_table(left, right, context or web_context, user_query)
            if sources:
                src_names = ", ".join(s.get("name", "Reference") for s in sources[:3])
                comp_md += f"\n\n---\n*Reference source(s): **{src_names}***"
            return comp_md

    # 5. Standard Academic / Study Notes / Concept formatting
    primary_ctx = context or web_context or doc_context
    md = _format_from_context_block(user_query, primary_ctx, format_info, topic)

    if sources:
        doc_names = ", ".join(s.get("name", "Reference") for s in sources[:3] if s.get("name"))
        if doc_names:
            md += f"\n\n---\n*Reference source(s): **{doc_names}***"
    return md
