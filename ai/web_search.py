"""
Live Web & Public Knowledge Search Module for NCSC BCA AI Assistant.
Uses legitimate public endpoints:
  1. wttr.in JSON API for real-time weather
  2. Google News RSS for latest news and current developments
  3. DuckDuckGo Instant Answer API + Wikipedia Search/Extracts API for verified facts,
     current officeholders, and academic/technical explanations
  4. DuckDuckGo HTML search fallback (only when HTTP 200 search results are returned)
"""

import html as html_lib
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


USER_AGENT = "NCSC-BCA-AI-Assistant/2.0 (Educational RAG Project; Bharuch)"

NOISE_SECTION_TITLES = {
    "see also", "references", "external links", "further reading", "notes",
    "bibliography", "citations", "sources", "footnotes", "gallery",
}


def clean_target_url(raw_url, fallback_query=""):
    """Decodes DuckDuckGo tracker URLs (/l/?uddg=...) into clean direct URLs."""
    if not raw_url:
        return f"https://duckduckgo.com/?q={urllib.parse.quote_plus(fallback_query)}" if fallback_query else ""

    if "uddg=" in raw_url:
        try:
            parts = raw_url.split("uddg=", 1)[1]
            clean_part = parts.split("&")[0]
            unquoted = urllib.parse.unquote(clean_part)
            if unquoted.startswith(("http://", "https://")):
                return unquoted
        except Exception:
            pass

    if raw_url.startswith("//"):
        raw_url = "https:" + raw_url
    elif raw_url.startswith("/"):
        raw_url = "https://duckduckgo.com" + raw_url

    if "duckduckgo.com/l/?" in raw_url:
        return f"https://duckduckgo.com/?q={urllib.parse.quote_plus(fallback_query)}" if fallback_query else "https://duckduckgo.com"

    return raw_url


def _clean_web_text(text):
    """Strips HTML tags, citation brackets [1][2], scraping markers, and excess whitespace."""
    if not text:
        return ""
    txt = html_lib.unescape(text)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\[(?:\d+|citation needed|edit|note \d+)\]", "", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\bPAGE_ITEM:\s*", "", txt)
    txt = txt.replace("¶", " ")
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _http_get_text(url, timeout=6):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if getattr(resp, "status", 200) != 200:
                    return None
                return resp.read().decode("utf-8", errors="ignore")
        except urllib.error.HTTPError as he:
            if he.code == 429 and attempt == 0:
                time.sleep(1.5)
                continue
            raise


def _extract_weather_city(query):
    """Extracts city name from weather query, defaulting to Bharuch (NCSC campus city)."""
    ql = (query or "").strip()
    m = re.search(r"\b(?:weather|temperature|forecast)\s+(?:in|at|of|for)\s+([a-zA-Z\s]{2,40})", ql, re.IGNORECASE)
    if m:
        city = re.sub(r"\b(today|now|currently|please)\b", "", m.group(1), flags=re.IGNORECASE).strip(" ?.,")
        if city:
            return city, False
    m2 = re.search(r"\b([a-zA-Z]{3,30})\s+weather\b", ql, re.IGNORECASE)
    if m2 and m2.group(1).lower() not in ("todays", "today", "current", "latest", "the"):
        return m2.group(1).strip(), False
    return "Bharuch", True


def _search_open_meteo(city, defaulted=False):
    """Reliable secondary live weather fallback using Open-Meteo Geocoding + Forecast APIs."""
    try:
        geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(city)}&count=1&language=en&format=json"
        geo_raw = _http_get_text(geo_url, timeout=6)
        if not geo_raw:
            return "", []
        geo = (json.loads(geo_raw).get("results") or [])
        if not geo:
            return "", []
        loc = geo[0]
        lat, lon = loc["latitude"], loc["longitude"]
        loc_label = ", ".join(p for p in (loc.get("name"), loc.get("admin1"), loc.get("country")) if p)
        wx_url = (
            f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
            "&current=temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m,weather_code"
        )
        wx_raw = _http_get_text(wx_url, timeout=6)
        if not wx_raw:
            return "", []
        cur = json.loads(wx_raw).get("current") or {}
        wmo_map = {
            0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
            45: "Foggy", 48: "Rime fog", 51: "Light drizzle", 61: "Light rain",
            63: "Moderate rain", 65: "Heavy rain", 80: "Rain showers", 95: "Thunderstorm",
        }
        cond = wmo_map.get(cur.get("weather_code"), "Clear / Fair")
        temp_c = cur.get("temperature_2m", "N/A")
        feels_c = cur.get("apparent_temperature", temp_c)
        humidity = cur.get("relative_humidity_2m", "N/A")
        wind_kmph = cur.get("wind_speed_10m", "N/A")
        obs_time = cur.get("time", "Current")
        note = (
            f"Note: No city was specified, so live weather is shown for **{loc_label}** (NCSC campus region). "
            "You can ask for any specific city, e.g., *\"weather in Surat\"*."
            if defaulted else ""
        )
        summary = (
            f"WEATHER_DATA: Location={loc_label}; Condition={cond}; Temperature={temp_c}°C "
            f"(Feels like {feels_c}°C); Humidity={humidity}%; Wind={wind_kmph} km/h; Observed={obs_time}."
            + (f" {note}" if note else "")
        )
        citations = [{
            "title": f"Live Weather Report — {loc_label}",
            "url": f"https://open-meteo.com/",
            "source": "Open-Meteo Weather API",
        }]
        return summary, citations
    except Exception as e:
        print(f"Open-Meteo fallback warning: {e}")
        return "", []


def search_weather(query):
    """Fetches real-time weather via wttr.in JSON API with Open-Meteo fallback."""
    city, defaulted = _extract_weather_city(query)
    encoded_city = urllib.parse.quote(city)
    url = f"https://wttr.in/{encoded_city}?format=j1"
    try:
        raw = _http_get_text(url, timeout=6)
        if not raw:
            return _search_open_meteo(city, defaulted=defaulted)
        data = json.loads(raw)
        cur = (data.get("current_condition") or [{}])[0]
        area = (data.get("nearest_area") or [{}])[0]
        area_name = ((area.get("areaName") or [{}])[0]).get("value") or city
        region = ((area.get("region") or [{}])[0]).get("value") or ""
        country = ((area.get("country") or [{}])[0]).get("value") or ""
        loc_label = ", ".join(p for p in (area_name, region, country) if p)

        temp_c = cur.get("temp_C", "N/A")
        feels_c = cur.get("FeelsLikeC", "N/A")
        humidity = cur.get("humidity", "N/A")
        wind_kmph = cur.get("windspeedKmph", "N/A")
        desc = ((cur.get("weatherDesc") or [{}])[0]).get("value", "N/A")
        obs_time = cur.get("observation_time", "")

        note = (
            f"Note: No city was specified, so live weather is shown for **{loc_label}** (NCSC campus region). "
            "You can ask for any specific city, e.g., *\"weather in Surat\"*."
            if defaulted else ""
        )
        summary = (
            f"WEATHER_DATA: Location={loc_label}; Condition={desc}; Temperature={temp_c}°C "
            f"(Feels like {feels_c}°C); Humidity={humidity}%; Wind={wind_kmph} km/h; Observed={obs_time} UTC."
            + (f" {note}" if note else "")
        )
        citations = [{
            "title": f"Live Weather Report — {loc_label}",
            "url": f"https://wttr.in/{encoded_city}",
            "source": "wttr.in Weather Service",
        }]
        return summary, citations
    except Exception as e:
        print(f"Weather search warning: {e}")
        return _search_open_meteo(city, defaulted=defaulted)


def search_news_rss(query, max_results=5):
    """Fetches recent news items with dates and URLs using Google News RSS."""
    clean_q = re.sub(r"\b(what is|tell me|give me|show me|latest|recent|today's|todays|current)\b", " ", query, flags=re.IGNORECASE)
    clean_q = re.sub(r"\s+", " ", clean_q).strip() or query.strip()
    if "ai" in query.lower() and "news" in query.lower():
        clean_q = "Artificial Intelligence AI technology"
    encoded = urllib.parse.quote_plus(clean_q)
    rss_url = f"https://news.google.com/rss/search?q={encoded}&hl=en-IN&gl=IN&ceid=IN:en"
    try:
        xml_txt = _http_get_text(rss_url, timeout=7)
        if not xml_txt:
            return "", []
        root = ET.fromstring(xml_txt)
        items = root.findall("./channel/item")
        snippets = []
        citations = []
        for item in items[:max_results]:
            title = _clean_web_text(item.findtext("title") or "")
            link = (item.findtext("link") or "").strip()
            pub_date = (item.findtext("pubDate") or "").strip()
            source_el = item.find("source")
            pub_name = _clean_web_text(source_el.text) if source_el is not None and source_el.text else "Google News"
            if title and link:
                date_short = pub_date[:16] if pub_date else "Recent"
                snippets.append(f"NEWS_ITEM: {title} | Source: {pub_name} | Published: {date_short}")
                citations.append({
                    "title": title[:95],
                    "url": link,
                    "source": f"{pub_name} ({date_short})",
                })
        return "\n".join(snippets), citations
    except Exception as e:
        print(f"News RSS search warning: {e}")
        return "", []


import time

_WIKI_CACHE = {}


def _extract_wiki_incumbent(title):
    """Extracts live | incumbent = ... from Wikipedia section 0 infobox when available."""
    try:
        url = (
            "https://en.wikipedia.org/w/api.php?action=query&prop=revisions&rvprop=content&rvsection=0"
            f"&titles={urllib.parse.quote(title)}&format=json"
        )
        raw = _http_get_text(url, timeout=5)
        if not raw:
            return ""
        pages = ((json.loads(raw).get("query") or {}).get("pages") or {})
        page_obj = next(iter(pages.values()), {})
        revs = page_obj.get("revisions") or []
        if not revs:
            return ""
        wikitext = revs[0].get("*") or ""
        m = re.search(r"\|\s*incumbent\s*=\s*([^\n]+)", wikitext, flags=re.IGNORECASE)
        if not m:
            return ""
        val = m.group(1)
        # Iteratively strip nested {{...}} templates so malformed fragments like 'acting =' cannot leak
        for _ in range(4):
            prev = val
            val = re.sub(r"\{\{[^{}]*\}\}", "", val)
            if val == prev:
                break
        val = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", val)
        val = re.sub(r"<[^>]+>", "", val)
        val = re.sub(r"\s+", " ", val).strip(" |•")
        # Validate that extracted incumbent looks like a clean person name (no '=', '{', '}', 'acting', etc.)
        if not val or any(bad in val.lower() for bad in ("=", "{", "}", "acting", "vacant", "none", "n/a")):
            return ""
        alpha_words = [w for w in re.findall(r"[A-Za-z]+", val) if len(w) >= 2]
        if len(alpha_words) < 2:
            return ""
        return val[:100]
    except Exception:
        return ""


def search_wikipedia(query, max_sections=6):
    """
    Searches Wikipedia and retrieves structured plain-text summary + key sections
    (excluding References/See also/External links), with caching and acronym expansion.
    Returns: (structured_text, citation_dict_or_None, resolved_title)
    """
    clean_q = re.sub(r"[?!.]+", "", (query or "").strip())
    if not clean_q:
        return "", None, ""

    topic_q = re.sub(
        r"^(?:who\s+is\s+(?:the\s+)?(?:current\s+)?|who\s+was\s+|what\s+is\s+(?:the\s+)?|what\s+are\s+(?:the\s+)?|"
        r"define\s+|explain\s+(?:the\s+)?(?:working\s+of\s+|architecture\s+of\s+)?|"
        r"(?:make|prepare|create|generate)\s+(?:(?:detailed|short|exam[- ]ready)\s+)*notes\s+(?:on|for)\s+|"
        r"working\s+of\s+|architecture\s+of\s+)",
        "",
        clean_q,
        flags=re.IGNORECASE,
    ).strip()
    m_mid_notes = re.match(
        r"^(?:make|prepare|create|generate)\s+(?:(?:detailed|short|exam[- ]ready)\s+)*(.+?)\s+notes\b.*$",
        topic_q,
        flags=re.IGNORECASE,
    )
    if m_mid_notes:
        topic_q = m_mid_notes.group(1).strip()
    topic_q = re.sub(
        r"\b(?:in\s+detail|step\s+by\s+step|with\s+(?:a\s+)?diagram|with\s+examples?|and\s+download\s+as\s+pdf|"
        r"including\s+.*|advantages\s+and\s+disadvantages\s+of|disadvantages\s+of)\b",
        "",
        topic_q,
        flags=re.IGNORECASE,
    ).strip()

    # Word-boundary technical/political acronym expansions so "RAG" never matches "RagTime"
    wb_expansions = [
        (r"\bpm\s+(?:of\s+)?india\b", "Prime Minister of India"),
        (r"\bpm\b", "Prime Minister"),
        (r"\bcm\s+(?:of\s+)?([a-z]+)\b", r"Chief Minister of \1"),
        (r"\brag\b", "Retrieval-augmented generation"),
        (r"\bcnn\b", "Convolutional neural network"),
        (r"\bann\b", "Artificial neural network"),
        (r"\bai\b", "Artificial intelligence"),
        (r"\bml\b", "Machine learning"),
        (r"\bagentic\s+artificial\s+intelligence\b", "AI agent"),
        (r"\bagentic\s+ai\b", "AI agent"),
        (r"\bpooling\s+types?\b", "Pooling layer"),
        (r"\bpython\b", "Python (programming language)"),
    ]
    lookup_q = topic_q
    for pat, repl in wb_expansions:
        if "\\" in repl or repl.lower() not in lookup_q.lower():
            lookup_q = re.sub(pat, repl, lookup_q, flags=re.IGNORECASE).strip()
        else:
            lookup_q = re.sub(pat, "", lookup_q, flags=re.IGNORECASE).strip()
    lookup_q = re.sub(r"\s+", " ", lookup_q)
    lookup_q = re.sub(r"\b(?:from\s+(?:my\s+)?(?:uploaded|attached)\s+(?:notes|pdf|document|file))\b", "", lookup_q, flags=re.IGNORECASE).strip()

    # Check in-memory cache (also check canonical Wikipedia REST summary first if direct match to avoid 429)
    canonical_slugs = {
        "artificial intelligence": "Artificial_intelligence",
        "machine learning": "Machine_learning",
        "convolutional neural network": "Convolutional_neural_network",
        "artificial neural network": "Artificial_neural_network",
        "retrieval-augmented generation": "Retrieval-augmented_generation",
        "ai agent": "AI_agent",
        "python (programming language)": "Python_(programming_language)",
        "pooling layer": "Convolutional_neural_network",
    }

    cache_key = (lookup_q.lower(), max_sections)
    if cache_key in _WIKI_CACHE:
        return _WIKI_CACHE[cache_key]

    try:
        # Fast CDN-cached REST summary check when canonical title is known or matched as a core phrase
        lq = lookup_q.lower()
        canonical_hit = canonical_slugs.get(lq)
        if not canonical_hit:
            for c_key, c_slug in canonical_slugs.items():
                if re.search(rf"\b{re.escape(c_key)}\b", lq):
                    canonical_hit = c_slug
                    break
        if canonical_hit:
            best_title = canonical_hit.replace("_", " ")
        else:
            time.sleep(0.45)
            sr_url = (
                "https://en.wikipedia.org/w/api.php?action=query&list=search"
                f"&srsearch={urllib.parse.quote_plus(lookup_q)}&format=json&srlimit=5"
            )
            raw_sr = _http_get_text(sr_url, timeout=6)
            if not raw_sr:
                ddg_t, ddg_c = _search_duckduckgo_instant(lookup_q, max_results=2)
                if ddg_t:
                    return f"TOPIC_TITLE: {lookup_q}\n\nOVERVIEW: {ddg_t}", (ddg_c[0] if ddg_c else None), lookup_q
                return "", None, ""
            sr_data = json.loads(raw_sr)
            hits = (sr_data.get("query") or {}).get("search") or []
            if not hits:
                return "", None, ""

            best_title = hits[0]["title"]
            for h in hits:
                ht = h["title"].lower()
                if ht == lookup_q.lower() or lookup_q.lower() in ht:
                    best_title = h["title"]
                    break

            if any(k in lookup_q.lower() for k in ("prime minister of", "chief minister of")):
                best_title = lookup_q.title().replace(" Of ", " of ")

        ext_url = (
            "https://en.wikipedia.org/w/api.php?action=query&prop=extracts|info"
            f"&titles={urllib.parse.quote(best_title)}&explaintext=1&inprop=url&redirects=1&format=json"
        )
        raw_ext = _http_get_text(ext_url, timeout=7)
        if not raw_ext:
            return "", None, ""
        pages = ((json.loads(raw_ext).get("query") or {}).get("pages") or {})
        page_obj = next(iter(pages.values()), {})
        best_title = page_obj.get("title") or best_title
        extract = page_obj.get("extract") or ""
        fullurl = page_obj.get("fullurl") or f"https://en.wikipedia.org/wiki/{urllib.parse.quote(best_title.replace(' ', '_'))}"

        if not extract.strip():
            return "", None, ""

        blocks = re.split(r"\n==+\s*([^=\n]+?)\s*==+\n", "\n" + extract)
        lead = _clean_web_text(blocks[0])
        if len(lead) > 1000:
            lead = lead[:1000].rsplit(".", 1)[0] + "."

        section_texts = [f"TOPIC_TITLE: {best_title}"]
        if any(k in best_title.lower() for k in ("prime minister", "chief minister", "president of")):
            incumbent = _extract_wiki_incumbent(best_title)
            if incumbent:
                section_texts.append(f"INCUMBENT_HOLDER: {incumbent} is the current {best_title}.")
        section_texts.append(f"OVERVIEW: {lead}")

        kept = 0
        for idx in range(1, len(blocks) - 1, 2):
            sec_title = blocks[idx].strip()
            sec_body = _clean_web_text(blocks[idx + 1])
            if sec_title.lower() in NOISE_SECTION_TITLES or len(sec_body) < 60:
                continue
            if len(sec_body) > 750:
                sec_body = sec_body[:750].rsplit(".", 1)[0] + "."
            section_texts.append(f"SECTION [{sec_title}]: {sec_body}")
            kept += 1
            if kept >= max_sections:
                break

        citation = {
            "title": f"{best_title} — Wikipedia",
            "url": fullurl,
            "source": "Wikipedia",
        }
        res = ("\n\n".join(section_texts), citation, best_title)
        _WIKI_CACHE[cache_key] = res
        return res
    except Exception as e:
        print(f"Wikipedia search warning: {e}")
        # Try Wikipedia REST summary endpoint (separate CDN cache) if action=query was rate-limited
        try:
            slug_key = lookup_q.lower()
            slug = canonical_slugs.get(slug_key, urllib.parse.quote(lookup_q.replace(" ", "_")))
            rest_raw = _http_get_text(f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}", timeout=5)
            if rest_raw:
                rdata = json.loads(rest_raw)
                ext = _clean_web_text(rdata.get("extract") or "")
                rtitle = rdata.get("title") or lookup_q
                rurl = ((rdata.get("content_urls") or {}).get("desktop") or {}).get("page") or f"https://en.wikipedia.org/wiki/{slug}"
                if ext:
                    res = (
                        f"TOPIC_TITLE: {rtitle}\n\nOVERVIEW: {ext}",
                        {"title": f"{rtitle} — Wikipedia", "url": rurl, "source": "Wikipedia"},
                        rtitle,
                    )
                    _WIKI_CACHE[cache_key] = res
                    return res
        except Exception:
            pass
        ddg_t, ddg_c = _search_duckduckgo_instant(lookup_q, max_results=2)
        if ddg_t:
            res = (f"TOPIC_TITLE: {lookup_q}\n\nOVERVIEW: {ddg_t}", (ddg_c[0] if ddg_c else None), lookup_q)
            _WIKI_CACHE[cache_key] = res
            return res
        return "", None, ""


def _search_duckduckgo_instant(query, max_results=3):
    """Queries DuckDuckGo Instant Answer JSON API using clean entity phrasing."""
    clean_q = re.sub(r"^(?:who\s+is\s+(?:the\s+)?|what\s+is\s+(?:the\s+)?|define\s+)", "", (query or "").strip(), flags=re.IGNORECASE).strip(" ?.")
    clean_q = re.sub(r"\bpm\s+(?:of\s+)?india\b", "Prime Minister of India", clean_q, flags=re.IGNORECASE)
    clean_q = re.sub(r"\bcm\s+of\b", "Chief Minister of", clean_q, flags=re.IGNORECASE)
    encoded = urllib.parse.quote_plus(clean_q or query.strip())
    url = f"https://api.duckduckgo.com/?q={encoded}&format=json&no_html=1&skip_disambig=1"
    snippets = []
    citations = []
    try:
        raw = _http_get_text(url, timeout=5)
        if not raw:
            return "", []
        data = json.loads(raw)
        if data.get("AbstractText"):
            snippets.append(_clean_web_text(data["AbstractText"]))
            citations.append({
                "title": _clean_web_text(data.get("Heading") or query),
                "url": clean_target_url(data.get("AbstractURL"), query),
                "source": data.get("AbstractSource") or "DuckDuckGo Instant Answer",
            })
            for topic in (data.get("RelatedTopics") or [])[:max_results]:
                if isinstance(topic, dict) and topic.get("Text") and topic.get("FirstURL"):
                    snippets.append(_clean_web_text(topic["Text"]))
                    citations.append({
                        "title": _clean_web_text(topic["Text"][:70]),
                        "url": clean_target_url(topic["FirstURL"], query),
                        "source": "DuckDuckGo Reference",
                    })
        if data.get("Answer"):
            snippets.append(_clean_web_text(str(data["Answer"])))
    except Exception as e:
        print(f"DuckDuckGo Instant API warning: {e}")
    return "\n\n".join(snippets), citations


def _extract_requested_site(query):
    """Detects explicit tutorial site requests (e.g. 'from geeksforgeeks') and returns (site_domain, clean_topic)."""
    ql = (query or "").lower()
    site_map = [
        (r"\b(?:from|on|in|via|by)?\s*(?:geeks\s*for\s*geeks|geeksforgeeks|gfg)\b", "geeksforgeeks.org", "GeeksforGeeks"),
        (r"\b(?:from|on|in|via|by)?\s*(?:javatpoint|tpointtech)\b", "javatpoint.com", "Javatpoint"),
        (r"\b(?:from|on|in|via|by)?\s*w3schools\b", "w3schools.com", "W3Schools"),
        (r"\b(?:from|on|in|via|by)?\s*tutorialspoint\b", "tutorialspoint.com", "TutorialsPoint"),
    ]
    for pat, dom, label in site_map:
        if re.search(pat, ql):
            topic = re.sub(pat, " ", query, flags=re.IGNORECASE)
            topic = re.sub(r"\s+", " ", topic).strip(" ?.,:-")
            return dom, label, (topic or query)
    return None, None, query


def _fetch_direct_gfg_article(topic):
    """Fetches a real GeeksforGeeks article directly by slug or ?s= search."""
    core = re.sub(r"^(?:what\s+is|explain|define|about)\s+", "", (topic or "").strip(), flags=re.IGNORECASE).strip()
    slug = re.sub(r"[^a-z0-9]+", "-", core.lower()).strip("-")
    if not slug:
        return "", None
    candidates = [
        f"https://www.geeksforgeeks.org/{slug}/",
        f"https://www.geeksforgeeks.org/what-is-{slug}/",
        f"https://www.geeksforgeeks.org/dsa/{slug}/",
        f"https://www.geeksforgeeks.org/python/{slug}/",
        f"https://www.geeksforgeeks.org/machine-learning/{slug}/",
        f"https://www.geeksforgeeks.org/artificial-intelligence/{slug}/",
        f"https://www.geeksforgeeks.org/artificial-intelligence/what-is-{slug}/",
        f"https://www.geeksforgeeks.org/dbms/{slug}/",
        f"https://www.geeksforgeeks.org/operating-systems/{slug}/",
        f"https://www.geeksforgeeks.org/computer-networks/{slug}/",
        f"https://www.geeksforgeeks.org/{slug}-ai/",
        f"https://www.geeksforgeeks.org/what-is-{slug}-ai/",
    ]
    # Also discover matching article links from GeeksforGeeks ?s= search
    try:
        s_url = f"https://www.geeksforgeeks.org/?s={urllib.parse.quote(core)}"
        s_req = urllib.request.Request(s_url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"})
        with urllib.request.urlopen(s_req, timeout=7) as sr:
            s_html = sr.read(80000).decode("utf-8", "ignore")
        slug_words = [w for w in slug.split("-") if len(w) > 2]
        for found_u in re.findall(r'href="(https://www\.geeksforgeeks\.org/[a-z0-9/-]+/)"', s_html):
            if "/page/" in found_u or "/tag/" in found_u or "/category/" in found_u:
                continue
            if slug_words and any(w in found_u.lower() for w in slug_words) and found_u not in candidates:
                candidates.append(found_u)
                if len(candidates) >= 16:
                    break
    except Exception:
        pass

    for url in candidates:
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            )
            with urllib.request.urlopen(req, timeout=7) as r:
                if r.status != 200:
                    continue
                raw = r.read(140000).decode("utf-8", errors="ignore")
            title_m = re.search(r"<title[^>]*>(.*?)</title>", raw, flags=re.IGNORECASE | re.DOTALL)
            page_title = html_lib.unescape(re.sub(r"<[^>]+>", "", title_m.group(1))).strip() if title_m else ""
            if "page not found" in page_title.lower() or "404" in page_title.lower():
                continue
            body_html = re.sub(r"<(script|style|noscript|nav|header|footer)[^>]*>[\s\S]*?</\1>", " ", raw, flags=re.IGNORECASE)
            text = html_lib.unescape(re.sub(r"<[^>]+>", " ", body_html))
            text = re.sub(r"\s+", " ", text).strip()
            if len(text) < 250 or not any(w in text.lower() for w in slug.split("-") if len(w) > 2):
                continue
            cit = {
                "name": page_title[:75] or f"{core.title()} - GeeksforGeeks",
                "title": page_title[:75] or f"{core.title()} - GeeksforGeeks",
                "source": "GeeksforGeeks",
                "url": url,
                "score": 0.96,
            }
            return f"[GEEKSFORGEEKS VERIFIED ARTICLE: {page_title}]\nURL: {url}\n{text[:2800]}", cit
        except Exception:
            continue
    return "", None


def search_web_knowledge(query, max_results=4, deep_fetch=False):
    """
    Unified live web search router:
      - Weather queries -> wttr.in JSON API
      - Latest news / recent updates -> Google News RSS
      - General / officeholders / factual queries -> DuckDuckGo Instant API + Wikipedia Extracts
    Returns: (context_text, list_of_citations)
    """
    clean_query = (query or "").strip()
    if not clean_query:
        return "", []

    ql = clean_query.lower()

    # 0. Optional Google SerpApi (if SERPAPI_API_KEY is configured in environment/.env)
    serpapi_key = (os.environ.get("SERPAPI_API_KEY") or "").strip()
    if serpapi_key:
        try:
            q_enc = urllib.parse.quote(clean_query)
            s_url = f"https://serpapi.com/search.json?engine=google&q={q_enc}&hl=en&gl=in&api_key={urllib.parse.quote(serpapi_key)}"
            s_req = urllib.request.Request(s_url, headers={"User-Agent": _USER_AGENT})
            with urllib.request.urlopen(s_req, timeout=10) as resp:
                s_data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            s_parts = []
            s_cits = []
            ab = s_data.get("answer_box") or {}
            if ab.get("answer") or ab.get("snippet"):
                s_parts.append(f"GOOGLE_ANSWER_BOX: {ab.get('title', '')} — {ab.get('answer') or ab.get('snippet')}")
            for item in (s_data.get("organic_results") or [])[:max(max_results, 4)]:
                t = (item.get("title") or "").strip()
                sn = (item.get("snippet") or "").strip()
                lk = (item.get("link") or "").strip()
                if t and lk:
                    s_parts.append(f"- **{t}** ({lk})\n  {sn}")
                    s_cits.append({"name": t[:70], "title": t, "source": "Google (SerpApi)", "url": lk, "score": 0.95})
            if s_parts:
                return "[GOOGLE SEARCH RESULTS]\n" + "\n".join(s_parts), s_cits[:6]
        except Exception as se:
            print("SerpApi fallback warning:", se)

    # 1. Explicit tutorial site request (e.g. 'from geeksforgeeks', 'from javatpoint', 'from w3schools')
    site_dom, site_label, topic_clean = _extract_requested_site(clean_query)
    if site_dom:
        site_snippets = []
        site_cits = []
        if site_dom == "geeksforgeeks.org":
            gfg_txt, gfg_cit = _fetch_direct_gfg_article(topic_clean)
            if gfg_txt and gfg_cit:
                site_snippets.append(gfg_txt)
                site_cits.append(gfg_cit)
        # Also query site-scoped Google News RSS (strictly keeping results from that site)
        core_topic = re.sub(r"^(?:what\s+is|explain|define)\s+", "", topic_clean, flags=re.IGNORECASE).strip() or topic_clean
        n_ctx, n_cits = search_news_rss(f"site:{site_dom} {core_topic}", max_results=4)
        for nc in n_cits:
            title_l = (nc.get("title") or "").lower()
            src_l = (nc.get("source") or "").lower()
            if site_label.lower() in title_l or site_label.lower() in src_l or site_dom in (nc.get("url") or "").lower():
                if not any(c.get("url") == nc.get("url") for c in site_cits):
                    site_cits.append(nc)
        if n_ctx and site_cits:
            site_snippets.append(n_ctx)
        if site_snippets and site_cits:
            return "\n\n".join(site_snippets), site_cits[:5]
        # Update clean_query to topic_clean so Wikipedia/fallback never searches the word "geeks"
        clean_query = topic_clean
        ql = clean_query.lower()

    # 2. Weather queries (never fall through to unrelated Wikipedia articles if weather fails)
    if any(w in ql for w in ("weather", "temperature", "forecast")):
        return search_weather(clean_query)

    # 2. Latest news / live markets / current events -> Google News RSS first
    live_news_triggers = (
        "latest", "news", "headlines", "recent developments", "current events", "trending",
        "today", "stock", "share", "nifty", "sensex", "gold", "silver", "bitcoin", "crypto",
        "price", "rate", "score", "match", "ipl", "election", "who won", "2026", "2027",
    )
    if any(w in ql for w in live_news_triggers):
        n_ctx, n_cits = search_news_rss(clean_query, max_results=max(max_results, 5))
        if n_ctx:
            return n_ctx, n_cits

    # 3. Officeholders / factual / conceptual queries -> DuckDuckGo Instant + Wikipedia
    snippets = []
    citations = []
    seen_urls = set()

    ddg_text, ddg_cits = _search_duckduckgo_instant(clean_query, max_results=max_results)
    if ddg_text:
        snippets.append(ddg_text)
        for c in ddg_cits:
            u = c.get("url", "")
            if u and u not in seen_urls:
                seen_urls.add(u)
                citations.append(c)

    # Also query Wikipedia (for current officeholders like PM/CM, or rich sections when deep_fetch=True)
    wiki_text, wiki_cit, _ = search_wikipedia(clean_query, max_sections=6 if deep_fetch else 3)
    if wiki_text and wiki_cit:
        # Guard against off-topic Wikipedia mismatches (e.g. "Freaks and Geeks" for "agentic")
        core_terms = [
            w for w in re.findall(r"[a-z0-9]+", ql)
            if len(w) > 3 and w not in {"what", "when", "where", "which", "explain", "define", "about", "from", "with"}
        ]
        wt_low = wiki_text.lower()
        if not core_terms or any(t in wt_low for t in core_terms):
            snippets.append(wiki_text)
            if wiki_cit["url"] not in seen_urls:
                seen_urls.add(wiki_cit["url"])
                citations.append(wiki_cit)

    # If the user asked about PM of India / CM of a state and DDG didn't already name the current person,
    # also run a targeted news/entity check for the current officeholder.
    # For "who is ..." / officeholder / titled person queries, also run Google News RSS
    # so niche titles (e.g. "AI kid of India") aren't masked by generic Wikipedia pages
    if re.search(r"\bwho\s+(?:is|was)\b", ql) or any(k in ql for k in ("prime minister", "pm of india", "pm india", "chief minister", "cm of")):
        news_ctx, news_cits = search_news_rss(clean_query, max_results=4)
        if news_ctx:
            snippets.insert(0, "RECENT_WEB_ARTICLES:\n" + news_ctx)
            for c in news_cits[:3]:
                if c["url"] not in seen_urls:
                    seen_urls.add(c["url"])
                    citations.insert(0, c)

    # 4. StackExchange (StackOverflow) free API for technical/programming queries when few citations exist
    if len(citations) < 2:
        try:
            import gzip
            so_q = urllib.parse.quote(clean_query[:120])
            so_url = f"https://api.stackexchange.com/2.3/search/advanced?order=desc&sort=relevance&q={so_q}&site=stackoverflow&pagesize=3"
            so_req = urllib.request.Request(so_url, headers={"User-Agent": _USER_AGENT, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(so_req, timeout=8) as r:
                raw_bytes = r.read()
                if r.headers.get("Content-Encoding", "").lower() == "gzip" or raw_bytes[:2] == b"\x1f\x8b":
                    raw_bytes = gzip.decompress(raw_bytes)
                so_data = json.loads(raw_bytes.decode("utf-8", errors="ignore"))
            so_parts = []
            for item in (so_data.get("items") or [])[:3]:
                t = html_lib.unescape(item.get("title") or "").strip()
                lk = (item.get("link") or "").strip()
                if t and lk:
                    so_parts.append(f"- **{t}** ({lk})")
                    citations.append({
                        "name": f"StackOverflow — {t[:60]}",
                        "title": f"StackOverflow — {t[:60]}",
                        "source": "StackOverflow",
                        "url": lk,
                        "score": 0.88,
                    })
            if so_parts:
                snippets.append("TECHNICAL_WEB_REFERENCES:\n" + "\n".join(so_parts))
        except Exception as so_err:
            print("StackExchange search warning:", so_err)

    # 5. Universal Google News RSS fallback if still empty or deep_fetch needs extra web citations
    if not snippets or (deep_fetch and len(citations) < 2):
        n_ctx, n_cits = search_news_rss(clean_query, max_results=max(max_results, 5))
        if n_ctx:
            snippets.append(n_ctx)
            for c in n_cits:
                if c["url"] not in seen_urls:
                    seen_urls.add(c["url"])
                    citations.append(c)

    return "\n\n".join(s for s in snippets if s.strip()), citations[:6]
