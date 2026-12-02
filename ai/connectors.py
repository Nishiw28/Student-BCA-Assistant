"""
Live Workspace Connectors for Student BCA Assistant.
Provides real-time context fetching from GitHub Repositories, ArXiv Research Papers,
and public Web/Documentation URLs (with SSRF protection).
"""

import ipaddress
import json
import re
import socket
import ssl
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


_UA = "StudentBCAAssistant/1.0 (+https://student-bca-assistant.onrender.com)"


def _ssl_context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _parse_github_slug(repo_input):
    """Extracts 'owner/repo' from 'owner/repo' or 'https://github.com/owner/repo'."""
    s = (repo_input or "").strip().rstrip("/")
    m = re.search(r"github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", s)
    if m:
        slug = m.group(1)
    elif re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", s):
        slug = s
    else:
        return None
    return slug[:-4] if slug.endswith(".git") else slug


def fetch_github_repo_context(repo_input):
    """Fetches live repository metadata, file tree, and README from GitHub REST API."""
    slug = _parse_github_slug(repo_input)
    if not slug:
        return "", None
    headers = {"User-Agent": _UA, "Accept": "application/vnd.github+json"}
    try:
        req_meta = urllib.request.Request(f"https://api.github.com/repos/{slug}", headers=headers)
        with urllib.request.urlopen(req_meta, timeout=8) as r:
            meta = json.loads(r.read().decode("utf-8", errors="ignore"))

        tree_names = []
        try:
            req_tree = urllib.request.Request(f"https://api.github.com/repos/{slug}/contents", headers=headers)
            with urllib.request.urlopen(req_tree, timeout=8) as r:
                items = json.loads(r.read().decode("utf-8", errors="ignore"))
                if isinstance(items, list):
                    tree_names = [f"{it.get('type', 'file')}: {it.get('name', '')}" for it in items[:25]]
        except Exception:
            pass

        readme_text = ""
        try:
            req_rm = urllib.request.Request(
                f"https://api.github.com/repos/{slug}/readme",
                headers={"User-Agent": _UA, "Accept": "application/vnd.github.raw+json"},
            )
            with urllib.request.urlopen(req_rm, timeout=8) as r:
                readme_text = r.read().decode("utf-8", errors="ignore")[:2800]
        except Exception:
            pass

        ctx = (
            f"[CONNECTED GITHUB REPO: {slug}]\n"
            f"Description: {meta.get('description') or 'N/A'}\n"
            f"Primary Language: {meta.get('language') or 'N/A'} | Stars: {meta.get('stargazers_count', 0)}\n"
            f"Top-Level Files: {', '.join(tree_names) or 'N/A'}\n"
            f"README Excerpt:\n{readme_text}"
        )
        citation = {
            "name": f"GitHub: {slug}",
            "source": "GitHub Connector",
            "url": meta.get("html_url") or f"https://github.com/{slug}",
            "score": 0.95,
        }
        return ctx.strip(), citation
    except Exception as e:
        print(f"GitHub connector warning ({slug}):", e)
        return "", None


def fetch_arxiv_context(query, max_results=3):
    """Queries ArXiv API (with OpenAlex academic fallback) for peer-reviewed papers relevant to the query."""
    clean_q = re.sub(r"[^a-zA-Z0-9\s+-]", " ", query or "").strip()
    if not clean_q:
        return "", []
    parts = []
    citations = []
    try:
        q_enc = urllib.parse.quote(clean_q[:120])
        url = f"https://export.arxiv.org/api/query?search_query=all:{q_enc}&start=0&max_results={max_results}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8, context=_ssl_context()) as r:
            xml_data = r.read()
        root = ET.fromstring(xml_data)
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for entry in root.findall("atom:entry", ns):
            title = re.sub(r"\s+", " ", (entry.findtext("atom:title", "", ns) or "")).strip()
            summary = re.sub(r"\s+", " ", (entry.findtext("atom:summary", "", ns) or "")).strip()[:450]
            link = (entry.findtext("atom:id", "", ns) or "").strip()
            if title and link:
                parts.append(f"- **{title}** ({link})\n  Summary: {summary}")
                citations.append({
                    "name": f"ArXiv: {title[:65]}",
                    "source": "Academic Research Connector",
                    "url": link,
                    "score": 0.9,
                })
    except Exception as e:
        print("ArXiv connector warning:", e)

    if not parts:
        try:
            q_enc = urllib.parse.quote(clean_q[:120])
            oa_url = f"https://api.openalex.org/works?search={q_enc}&per-page={max_results}&select=title,publication_year,id,doi,primary_location"
            req = urllib.request.Request(oa_url, headers={"User-Agent": _UA})
            with urllib.request.urlopen(req, timeout=8, context=_ssl_context()) as r:
                oa_data = json.loads(r.read().decode("utf-8", errors="ignore"))
            for w in oa_data.get("results", []):
                title = (w.get("title") or "").strip()
                yr = w.get("publication_year") or ""
                link = w.get("doi") or ((w.get("primary_location") or {}).get("landing_page_url")) or w.get("id") or ""
                if title and link:
                    parts.append(f"- **{title}** ({yr}) — {link}")
                    citations.append({
                        "name": f"Paper ({yr}): {title[:60]}",
                        "source": "Academic Research Connector",
                        "url": link,
                        "score": 0.88,
                    })
        except Exception as e2:
            print("OpenAlex fallback warning:", e2)

    if not parts:
        return "", []
    return "[CONNECTED ACADEMIC RESEARCH PAPERS]\n" + "\n".join(parts), citations


def _is_safe_public_url(url):
    """Blocks non-HTTP(S) schemes and private/loopback IP targets (SSRF protection)."""
    try:
        parsed = urllib.parse.urlparse((url or "").strip())
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        host = parsed.hostname.lower()
        if host in ("localhost", "127.0.0.1", "0.0.0.0", "::1"):
            return False
        ip_str = socket.gethostbyname(host)
        ip_obj = ipaddress.ip_address(ip_str)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved:
            return False
        return True
    except Exception:
        return False


def fetch_url_reader_context(url):
    """Fetches and extracts readable text from a user-connected public webpage/doc URL."""
    url = (url or "").strip()
    if not _is_safe_public_url(url):
        return "", None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _UA})
        with urllib.request.urlopen(req, timeout=8, context=_ssl_context()) as r:
            raw = r.read(180000).decode("utf-8", errors="ignore")
        # Strip scripts, styles, and HTML tags
        raw = re.sub(r"<(script|style|noscript)[^>]*>[\s\S]*?</\1>", " ", raw, flags=re.IGNORECASE)
        title_m = re.search(r"<title[^>]*>(.*?)</title>", raw, flags=re.IGNORECASE | re.DOTALL)
        page_title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", title_m.group(1))).strip() if title_m else url
        text = re.sub(r"<[^>]+>", " ", raw)
        text = re.sub(r"\s+", " ", text).strip()[:3200]
        if not text:
            return "", None
        ctx = f"[CONNECTED WEB/DOC URL: {page_title} ({url})]\n{text}"
        citation = {
            "name": f"Web Doc: {page_title[:65]}",
            "source": "URL Connector",
            "url": url,
            "score": 0.9,
        }
        return ctx, citation
    except Exception as e:
        print(f"URL connector warning ({url}):", e)
        return "", None
