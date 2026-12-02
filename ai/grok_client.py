"""
xAI Grok API Client, Follow-Up Coreference Rewriter, and Route-Aware Prompting
for the NCSC BCA AI Assistant.
"""

import re
import time
from datetime import datetime
from flask import current_app
from openai import OpenAI


BASE_SYSTEM_PROMPT = r"""You are the Student BCA Assistant — an intelligent, accurate, ChatGPT-level academic and general-purpose AI assistant built for students and faculty of Narmada College of Science & Commerce (NCSC), Bharuch, Gujarat (affiliated with Veer Narmad South Gujarat University - VNSGU).

CORE SOURCE PRIORITY & GROUNDING RULES:
1. USER-UPLOADED / ATTACHED DOCUMENTS (1st Priority when present):
   - Answer primarily from the provided UPLOADED DOCUMENT EXCERPTS, preserving original terminology and citing document name and [Page N] when available.
   - NEVER fabricate page numbers or pretend something was in the uploaded file when it was not.
   - If the uploaded document only partially answers the question and ADDITIONAL WEB RESEARCH is provided, clearly separate your answer into:
     ### Based on Your Uploaded Document
     ...
     ### Additional Information (Web Research)
     ... (with clickable links)

2. NCSC COLLEGE-SPECIFIC QUERIES:
   - Use ONLY verified facts from RETRIEVED COLLEGE INFORMATION / VERIFIED COLLEGE PORTAL DATA for NCSC library timings, courses, faculty, facilities, syllabus, course codes, and admission procedures.
   - NEVER invent college fees, admission open dates, deadlines, or policies. State that admission schedules follow official VNSGU / GCAS notifications and must be verified with the college office.
   - If college-specific information is missing from the context, say so clearly and refer the user to the NCSC office at Zadeshwar Road, Bharuch.

3. TIME-SENSITIVE & CURRENT AFFAIRS QUERIES (WEB SEARCH):
   - When WEB SEARCH VERIFIED INFORMATION is provided for current officeholders (PM, CM, ministers), latest news, weather, prices, or recent events, answer directly using those verified facts (name/direct answer first), mention dates where available, and include clickable Markdown links [Source Title](URL).
   - NEVER fabricate web search results or citations. If web search data is missing, state honestly that live verification was unavailable.

4. GENERAL ACADEMIC & TECHNICAL KNOWLEDGE:
   - For general CS, AI/ML, programming, math, and educational questions (when no college-specific fact is needed), provide clear, accurate, BCA-friendly explanations directly.

ADAPTIVE FORMATTING & VISUAL RULES (Choose the format matching the user's question):
- **Definition ("What is X?", "Define X")**: `> **Definition:** ...` + clear simple explanation + meaningful **Example**.
- **Difference / Comparison ("Compare X and Y", "X vs Y", "Difference between...")**: ALWAYS present a clean **Markdown Comparison Table** (`| Basis | X | Y |`), followed by a brief **Key Takeaway** or examples.
- **Advantages & Disadvantages**: Separate cleanly into `### Advantages` and `### Disadvantages` bullet lists.
- **Process / Working ("How does X work?", "Step-by-step...")**: Short introduction + numbered sequential steps + clean ```mermaid `flowchart` diagram (when helpful) + explanation + example.
- **Architecture ("Explain X architecture")**: Clean ```mermaid `flowchart` architecture diagram + component explanations + connections & working flow.
- **Numerical Questions**: **Given Data** -> **Formula** -> **Step-by-Step Calculation** -> **Final Answer**.
- **Short Notes**: Concise, exam-friendly bullet points.
- **Detailed / Exam-Ready Study Notes**: Organized academic headings (Introduction, Definition, Detailed Explanation, Types/Working/Diagram/Tables where applicable, Advantages/Disadvantages where applicable, Applications, Examples, Conclusion, References if used). Do NOT force irrelevant headings.

TYPOGRAPHY & PDF/UI COMPATIBILITY RULES (CRITICAL):
- Use standard ASCII hyphens (`-`) instead of Unicode non-breaking hyphens (`‑`) and standard spaces.
- Write mathematical formulas in clear readable inline notation (`f(x) = max(0, x)`, `H x W x C`, `Sum`, `floor((H + 2p - k) / s) + 1`) rather than raw LaTeX `\text{...}` or `\[ ... \]` blocks.
- Output Mermaid diagrams inside standard 3-backtick ```mermaid ... ``` fences using `flowchart TD` or `flowchart LR`.
- Keep node labels short and readable (e.g. `A[Input Layer] --> B[Convolution + ReLU] --> C[Pooling Layer]`).
- Wrap labels containing parentheses or colons in double quotes, e.g. `A["Input Text (Query)"]`.
- NEVER use HTML tags like `<br>` inside Mermaid labels, and NEVER output ASCII art diagrams.
- NEVER tell users to copy Markdown into VS Code, Typora, Obsidian, or StackEdit to make a PDF — the chat interface already provides a built-in Download PDF button."""


def get_grok_client():
    api_key = current_app.config.get("XAI_API_KEY", "")
    if not api_key or api_key == "your_xai_api_key_here":
        return None
    return OpenAI(
        api_key=api_key,
        base_url=current_app.config.get("XAI_API_BASE", "https://api.x.ai/v1"),
        max_retries=1,
        timeout=45.0,
    )


def _needs_context_resolution(user_message, conversation_history):
    """Detects pronouns ('this', 'that', 'it', 'uska', 'yeh') or elliptical follow-ups needing prior context."""
    if not conversation_history:
        return False
    ql = (user_message or "").lower().strip()
    # "this pdf" / "this document" / "this file" refers to an attached document, NOT a prior chat topic
    if re.search(r"\b(?:this|the|attached|uploaded)\s+(?:pdf|document|doc|file|notes)\b", ql):
        return False
    # Elliptical follow-ups like "What about Maharashtra?", "How about UDP?", "And Maharashtra?"
    if re.match(r"^(?:what\s+about|how\s+about|and\s+what\s+about|and)\s+.+", ql):
        return True
    # True English/Hindi pronouns & demonstratives (never match English verb 'is')
    pronoun_re = re.compile(
        r"\b(this|that|it|its|itself|they|them|their|theirs|these|those|such|above|same|previous|latter|former|"
        r"ye|yeh|woh|wo|iska|iski|iske|isko|uska|uski|uske|usko|unke|unka|inhone|usne)\b"
    )
    if pronoun_re.search(ql):
        return True
    # Standalone new-topic questions (without pronouns) must NOT be rewritten to prior topic
    if re.match(r"^(?:what|who|when|where|define|compare|difference)\b", ql):
        return False
    # If the prompt already specifies a topic ("notes on X", "explain X", "detail on X"), it is standalone
    if re.search(r"\b(?:on|about|of|for)\s+[a-z0-9]{2,}", ql) and not any(w in ql for w in ("simple language", "simpler language", "easy language")):
        return False
    if re.match(r"^(?:explain|define|describe|compare|summarize)\s+(?!in\s+detail\b|this\b|that\b|it\b|in\s+simple\b)[a-z0-9]{2,}", ql):
        return False
    words = ql.split()
    followup_starters = (
        "explain in detail", "in detail", "tell me more", "elaborate", "summarize", "summary",
        "give example", "give an example", "give examples", "pros and cons", "short note", "5 marks", "10 marks",
        "2 marks", "download as pdf", "as pdf", "make pdf", "with diagram", "shorter", "make it shorter",
        "simple language", "simpler language", "easy language", "advantages", "disadvantages",
    )
    if len(words) <= 7 and any(k in ql for k in followup_starters):
        return True
    return False


def _fallback_resolve_followup(user_message, conversation_history):
    """Heuristic coreference fallback if the LLM rewriter is unavailable."""
    from ai.smart_formatter import extract_topic
    ql = (user_message or "").lower().strip()

    # Handle "What about Maharashtra?" / "And Gujarat?" by swapping the trailing entity into the last user question
    m_wa = re.match(r"^(?:what\s+about|how\s+about|and\s+what\s+about|and)\s+(.+?)\??$", ql)
    if m_wa:
        new_entity = m_wa.group(1).strip().title()
        for msg in reversed(conversation_history):
            if msg.get("role") == "user":
                prev_q = (msg.get("content") or "").strip()
                m_of = re.match(r"^(.+\b(?:of|for|in)\s+)([a-zA-Z\s]+)\??$", prev_q, flags=re.IGNORECASE)
                if m_of:
                    return f"{m_of.group(1)}{new_entity}?", True
                break

    last_topic = ""
    for msg in reversed(conversation_history):
        content = (msg.get("content") or "").strip()
        if not content:
            continue
        if msg.get("role") == "user":
            candidate = extract_topic(content)
            if candidate and candidate != "BCA Academic Topic":
                last_topic = candidate
                break
        elif msg.get("role") == "assistant" and not last_topic:
            m = re.search(r"^#{1,4}\s+(.+)$", content, flags=re.MULTILINE)
            if m:
                heading = re.sub(r"[*_`]+", "", m.group(1)).strip()
                if heading and heading.lower() not in ("about me", "conclusion", "summary", "key details"):
                    last_topic = heading
    if not last_topic:
        return user_message, False

    replaced = re.sub(
        r"\b(this|that|it|its|they|them|these|those|yeh|ye|woh|wo|iska|iski|iske|uska|uski|uske)\b",
        last_topic,
        user_message,
        flags=re.IGNORECASE,
    )
    if replaced.strip().lower() == user_message.strip().lower():
        replaced = f"{last_topic} — {user_message}"
    return replaced.strip(), True


def rewrite_followup_query(user_message, conversation_history=None, has_uploaded_docs=False):
    """
    Rewrites conversational follow-up pronouns ('this', 'that', 'it') into a standalone
    query before running routing, RAG retrieval, and web search.
    """
    ql = (user_message or "").lower().strip()
    if has_uploaded_docs and re.search(
        r"\b(?:this|it|that|ish|iss|ye|yeh|file|pdf|doc|document|notes|attachment|summarize|summarise|read|main points|key points|isme|kya)\b",
        ql,
    ):
        return user_message, False
    if not _needs_context_resolution(user_message, conversation_history):
        return user_message, False

    client = get_grok_client()
    if not client:
        return _fallback_resolve_followup(user_message, conversation_history)

    recent_turns = []
    for msg in (conversation_history or [])[-6:]:
        role = msg.get("role", "user")
        text = (msg.get("content") or "").strip()
        if not text:
            continue
        if role == "assistant" and len(text) > 350:
            text = text[:350] + "..."
        recent_turns.append(f"{role.upper()}: {text}")

    history_block = "\n".join(recent_turns)
    prompt = (
        f"Conversation so far:\n{history_block}\n\n"
        f"Latest user follow-up message: {user_message}\n\n"
        "Rewrite the latest user message into a standalone, clear search query by replacing pronouns/references "
        "(this, that, it, they, its, yeh, woh, uska, iska, etc.) and elliptical patterns "
        "(e.g. 'What about Maharashtra?' after 'Who is the CM of Gujarat?' -> 'Who is the CM of Maharashtra?'; "
        "'Make it shorter' after 'Explain CNN' -> 'Make CNN explanation shorter') "
        "with the exact subject/topic from the conversation. "
        "Keep requested format constraints like '2 lines', '5 marks', '10 marks', 'examples', 'advantages', 'difference', 'diagram', 'pdf', etc. "
        "Return ONLY the rewritten query line, with no quotes or explanation."
    )

    try:
        model = current_app.config.get("GROK_MODEL", "grok-3-mini")
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "You rewrite conversational follow-up questions into self-contained search queries.",
                },
                {"role": "user", "content": prompt},
            ],
            max_tokens=250,
            temperature=0.0,
        )
        rewritten = (resp.choices[0].message.content or "").strip().strip("\"'")
        if rewritten and len(rewritten) <= 240:
            return rewritten, (rewritten.lower() != user_message.lower())
    except Exception as e:
        print("Coreference rewrite fallback note:", e)

    return _fallback_resolve_followup(user_message, conversation_history)


def get_grok_response(
    user_message,
    context,
    conversation_history=None,
    resolved_query=None,
    notes_mode=False,
    resolved_subjects=None,
    route="general_ai",
    doc_relevance="none",
    format_info=None,
    syllabus_meta=None,
):
    client = get_grok_client()
    if not client:
        return None, "AI Assistant is not configured. Please set up the XAI_API_KEY in the .env file."

    model = current_app.config.get("GROK_MODEL", "grok-3-mini")
    today_str = datetime.now().strftime("%B %d, %Y")

    messages = [
        {"role": "system", "content": f"{BASE_SYSTEM_PROMPT}\n\nToday's Date: {today_str}"},
    ]

    syl_label = ""
    if syllabus_meta:
        cc = f" ({syllabus_meta['course_code']})" if syllabus_meta.get("course_code") else ""
        un = f"Unit {syllabus_meta['unit_number']}: {syllabus_meta['unit_title']}" if syllabus_meta.get("unit_number") else syllabus_meta.get("unit_title", "")
        syl_label = f"Semester {syllabus_meta['semester']} | {syllabus_meta['subject']}{cc} | {un}"

    route_directives = {
        "syllabus_rag": (
            f"ACTIVE ROUTE: SYLLABUS-BASED INTELLIGENT RAG ({syl_label}; notes_relevance={doc_relevance}). "
            + (
                "Start with a concise academic context block showing **Semester**, **Subject**, **Unit**, and **Source Document(s)**, "
                "then generate a clear, BCA-level explanation grounded in the RETRIEVED SEMESTER & SUBJECT NOTES below."
                if doc_relevance in ("high", "partial")
                else (
                    "The topic matches the BCA syllabus above, BUT matching college notes for this semester/subject did not contain sufficient information. "
                    "Start by displaying the **Semester**, **Subject**, and **Unit**, add a clear notice under '### Notice on College Notes' explaining "
                    "that the uploaded college notes for this subject did not contain sufficient information, and then provide complete, exam-ready BCA study notes under "
                    "'### Study Notes (Web & Academic Knowledge)' using the verified web context (if relevant) and reliable academic knowledge. "
                    "Ignore any off-topic web snippets and never invent citations."
                )
            )
        ),
        "uploaded_doc": (
            f"ACTIVE ROUTE: USER-UPLOADED DOCUMENTS (relevance={doc_relevance}). "
            "Base your explanation primarily on the uploaded document excerpts below. "
            "Preserve original terminology and cite document name + [Page N] where available. "
            "If the user asks in Hinglish or shorthand (e.g., 'isma kya hai', 'ish doc ma kya hai', 'kiska form hai', 'what is this'), "
            "they are asking about the contents of the uploaded document below — summarize and explain the document directly (never treat 'isma' or 'ish' as an acronym). "
            + (
                "Because the uploaded document only partially covers the question and additional web research is provided, clearly divide your answer into "
                "'### Based on Your Uploaded Document' and '### Additional Information (Web Research)' with links."
                if (doc_relevance == "partial" and "ADDITIONAL WEB RESEARCH" in (context or ""))
                else (
                    "Because the uploaded document does not directly cover this topic, start with a clear notice under "
                    "'### Notice on Uploaded Document' explaining it is missing from the attached file, then provide a complete answer under "
                    "'### Verified Information' using the provided context and reliable knowledge."
                    if doc_relevance == "none"
                    else ""
                )
            )
        ),
        "college_rag": (
            "ACTIVE ROUTE: NCSC COLLEGE KNOWLEDGE BASE. Answer strictly using the verified college facts and "
            "retrieved documents below. Do not invent missing college rules, dates, or fees."
        ),
        "web_search": (
            "ACTIVE ROUTE: LIVE WEB SEARCH. Use the verified web search facts below to give a direct, up-to-date answer "
            "(name/fact first for officeholders, dates for news) with clickable [Source](URL) citations."
        ),
        "hybrid_college_web": (
            "ACTIVE ROUTE: COLLEGE KNOWLEDGE + WEB VERIFICATION. Combine verified college info and web references clearly."
        ),
        "general_ai": (
            "ACTIVE ROUTE: GENERAL & ACADEMIC AI KNOWLEDGE. Provide a clear, accurate, well-structured explanation "
            "using the format best suited to the user's question."
        ),
    }
    if route in route_directives:
        messages.append({"role": "system", "content": route_directives[route]})

    if format_info:
        fmt_hints = []
        tlen = format_info.get("target_length", "auto")
        if tlen == "two_lines":
            fmt_hints.append("CRITICAL LENGTH RULE: Answer concisely in strictly 2 clear lines/sentences. Do NOT write headings, bullet lists, or a long essay.")
        elif tlen == "short":
            fmt_hints.append("LENGTH RULE: Keep the response concise, crisp, and under 130 words while preserving the core meaning.")
        elif tlen == "five_marks":
            fmt_hints.append("LENGTH RULE: Format as a balanced 5-mark BCA exam answer (clear definition, 4–5 well-explained points, practical example, brief conclusion).")
        if format_info.get("is_comparison"):
            fmt_hints.append("MANDATORY: Render a clean Markdown comparison table (`| Basis | ... | ... |`).")
        if format_info.get("wants_diagram"):
            fmt_hints.append("Include a clean, readable ```mermaid flowchart/architecture diagram.")
        if format_info.get("is_adv_disadv"):
            fmt_hints.append("Separate Advantages and Disadvantages under distinct `### Advantages` and `### Disadvantages` headings.")
        if format_info.get("is_numerical"):
            fmt_hints.append("Show Given Data, Formula, Step-by-Step Calculation, and Final Answer clearly.")
        if format_info.get("wants_pptx"):
            fmt_hints.append("PRESENTATION / SLIDE MODE: Structure the answer into 6-10 clear slide sections using '## Slide Title' headings with 3-5 concise bullet points per section so it exports cleanly to PowerPoint (.pptx).")
        if format_info.get("canva_mode"):
            fmt_hints.append("CANVA VISUAL CONNECTOR: Include concise slide copy plus brief visual/layout hints (suggested color palette, diagram/icon placement) for Canva/PPTX design.")
        if fmt_hints:
            messages.append({"role": "system", "content": "FORMAT REQUIREMENTS: " + " ".join(fmt_hints)})

    if context:
        ctx_trimmed = context if len(context) <= 6500 else (context[:6500] + "\n...[context trimmed]")
        messages.append({"role": "system", "content": f"RETRIEVED CONTEXT:\n{ctx_trimmed}"})

    if notes_mode:
        subj_note = f" for {', '.join(resolved_subjects)}" if resolved_subjects else ""
        messages.append({
            "role": "system",
            "content": (
                f"STUDY NOTES MODE{subj_note}: Generate complete, exam-ready, BCA-friendly study notes with clear "
                "headings, highlighted definitions, detailed explanations, examples, tables/diagrams where useful, and conclusion. "
                "NEVER output raw syllabus metadata tables or scraping markers."
            ),
        })

    if conversation_history:
        for msg in conversation_history[-4:]:
            hist_txt = msg.get("content", "")
            if msg.get("role") == "assistant" and len(hist_txt) > 600:
                hist_txt = hist_txt[:600] + "\n...[truncated]"
            messages.append({"role": msg["role"], "content": hist_txt})

    if resolved_query and resolved_query.strip().lower() != user_message.strip().lower():
        messages.append({
            "role": "system",
            "content": f"CONTEXTUAL FOLLOW-UP RESOLUTION: '{user_message}' refers to '{resolved_query}'.",
        })

    messages.append({"role": "user", "content": user_message})

    max_out = 4096 if (notes_mode or (format_info and format_info.get("is_detailed"))) else 2500
    base_url = str(current_app.config.get("XAI_API_BASE", "") or "")
    candidate_models = [model]
    if "groq.com" in base_url.lower():
        for fb_model in ("openai/gpt-oss-20b", "qwen/qwen3.8-27b"):
            if fb_model not in candidate_models:
                candidate_models.append(fb_model)

    last_error_str = ""
    for m_idx, active_model in enumerate(candidate_models):
        for attempt in range(2):
            try:
                response = client.chat.completions.create(
                    model=active_model,
                    messages=messages,
                    max_tokens=max_out,
                    temperature=0.3,
                )
                content = (response.choices[0].message.content or "").strip()
                if not content:
                    return None, "Empty response returned by AI model."
                return content, None
            except Exception as e:
                last_error_str = str(e)
                low = last_error_str.lower()
                is_tpd = "tokens per day" in low or "tpd" in low
                is_rate = "rate_limit" in low or "429" in low or "tokens per minute" in low
                if is_rate and not is_tpd and attempt == 0:
                    time.sleep(4)
                    continue
                if (is_rate or is_tpd or "decommissioned" in low or "not found" in low or "does not exist" in low or "404" in low) and m_idx < len(candidate_models) - 1:
                    break  # Try next fallback model immediately
                break

    error_str = last_error_str
    if "api_key" in error_str.lower() or "authentication" in error_str.lower() or "unauthorized" in error_str.lower():
        return None, "Invalid API key. Please check your XAI_API_KEY in the .env file."
    elif "model" in error_str.lower():
        return None, f"Model error: {error_str}. Try changing GROK_MODEL in .env"
    else:
        return None, f"AI service error: {error_str}"
