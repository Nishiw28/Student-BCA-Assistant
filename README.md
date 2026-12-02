# Student BCA Assistant

An intelligent Flask-based web application featuring **Student BCA Assistant** (**Student BCA Desk**), built around **Syllabus-First Retrieval-Augmented Generation (RAG)**, **Grok / OpenAI-compatible LLM integration**, live **Web Search**, student document Q&A, diagram rendering, and downloadable study notes PDFs for BCA students (Semesters 1–6, NCSC Bharuch / VNSGU).

---

## Main Features

- **Syllabus-First Intelligent RAG**:
  - Automatically matches academic queries against indexed VNSGU BCA Semester 1–6 syllabus units (`SyllabusTopic`).
  - Filters retrieval strictly to the matched **Semester** and **Subject** notes so unrelated subjects or semesters never leak into answers.
  - Displays academic context (**Semester**, **Subject**, **Unit**, **Source Document**) clearly.
- **Smart Web Search Fallback & Live Facts**:
  - Falls back to live web search (Wikipedia extracts, Google News RSS, DuckDuckGo Instant API, wttr.in / Open-Meteo weather) when a syllabus topic lacks local notes or when a user asks time-sensitive/current questions (with clickable source URLs).
- **General & Study Assistant Modes**:
  - Handles casual greetings, ambiguous queries (e.g., national vs. state Chief Minister clarifications), follow-up pronouns (`"Make it shorter"`, `"What about Maharashtra?"`), definitions, comparison tables, 5/10-mark exam answers, and 2-line summaries.
- **Student Document Upload & Private Q&A**:
  - Students can attach PDF, DOCX, or TXT files directly inside chat conversations (`POST /ai/upload`), ask page-specific questions, and receive clear disclosures if an uploaded document only partially answers or lacks the topic.
- **Diagrams & Professional Study Notes Export**:
  - Renders Mermaid flowcharts and architecture diagrams inline in the chat UI (with local backend SVG fallback via `POST /ai/render-diagram`).
  - Exports structured A4 study-notes **PDF** (`POST /ai/download-pdf`) with embedded PNG diagrams, formatted comparison tables, Definition/Example callouts, and citations, plus **TXT** export (`POST /ai/download-txt`).
- **Student Accounts, College Portal & Admin Panel**:
  - Student authentication (`/ai/auth/register`, `/ai/auth/login`) with saved multi-chat history.
  - College portal pages (`/courses/`, `/bca/`, `/faculty/`, `/facilities/`, `/admissions/`, `/events/`, `/about`, `/contact`).
  - Admin Dashboard (`/admin/login`) for managing knowledge base documents (PDF, DOCX, TXT, ZIP batch extraction), announcements, and enquiries.

---

## Technologies Used

- **Backend**: Python 3.12, Flask, Flask-SQLAlchemy, Flask-Login, Werkzeug, python-dotenv
- **Database**: SQLite (`instance/ncsc_college.db`, configurable via `DATABASE_URL`)
- **AI & Embeddings**: `openai` SDK (xAI Grok API / OpenAI-compatible endpoints), `sentence-transformers`, `numpy`, `scikit-learn`
- **Document & Export Pipeline**: `PyPDF2`, `python-docx`, `ReportLab`, `Pillow`, `Matplotlib`
- **Frontend**: HTML5, CSS3, Bootstrap 5, JavaScript, Marked.js, Mermaid.js

---

## Project Folder Structure

```text
Student-BCA-Assistant/
├── app.py                  # Flask application factory & entry point
├── config.py               # Environment-based configuration
├── extensions.py           # SQLAlchemy & LoginManager instances
├── models.py               # Database models (Document, DocumentChunk, SyllabusTopic, StudentUser, ChatHistory, etc.)
├── init_db.py              # Database & initial admin setup helper
├── requirements.txt        # Python dependencies
├── .env.example            # Sample environment configuration (no real secrets)
├── .gitignore              # Git exclusions for secrets, DBs, uploads, caches
├── README.md               # Project documentation
├── ai/                     # AI, RAG, Web Search, Diagram & PDF modules
│   ├── college_info.py
│   ├── diagram_renderer.py
│   ├── embeddings.py
│   ├── grok_client.py
│   ├── pdf_exporter.py
│   ├── query_router.py
│   ├── rag.py
│   ├── smart_formatter.py
│   ├── syllabus_rag.py
│   ├── web_search.py
│   └── win_ocr.ps1
├── blueprints/             # Flask Blueprints (public portal, AI chat, admin)
│   ├── admin.py
│   ├── admissions.py
│   ├── ai_assistant.py
│   ├── bca.py
│   ├── careers.py
│   ├── courses.py
│   ├── events.py
│   ├── facilities.py
│   ├── faculty.py
│   └── main.py
├── templates/              # Jinja2 HTML templates (chat desk, portal, admin)
├── static/                 # CSS, JS, and college images
├── knowledge_base/         # Place college syllabi/notes here & sync via Admin Panel
└── uploads/                # Runtime uploaded documents (ignored in Git)
```

---

## Installation Steps

1. **Clone the repository**
   ```bash
   git clone https://github.com/<your-username>/Student-BCA-Assistant.git
   cd Student-BCA-Assistant
   ```

2. **Create and activate a virtual environment**
   ```bash
   python -m venv venv
   # Windows:
   venv\Scripts\activate
   # Linux / macOS:
   source venv/bin/activate
   ```

3. **Install Python dependencies**
   ```bash
   pip install -r requirements.txt
   ```

---

## Environment Variable Setup

1. Copy `.env.example` to `.env`:
   ```bash
   # Windows:
   copy .env.example .env
   # Linux / macOS:
   cp .env.example .env
   ```

2. Open `.env` and set your own credentials (never commit `.env` to GitHub):
   - `SECRET_KEY` — long random Flask session key
   - `XAI_API_KEY` — your xAI Grok API key (or compatible OpenAI-format key)
   - `GROK_MODEL` — model name (default: `grok-3-mini`)
   - `DATABASE_URL` — defaults to `sqlite:///ncsc_college.db`
   - `ADMIN_USERNAME` / `ADMIN_PASSWORD` — credentials for `/admin/login`
   - `FLASK_DEBUG` & `SESSION_COOKIE_SECURE` — keep `false` locally, set `SESSION_COOKIE_SECURE=true` behind HTTPS

3. *(Optional)* Add your semester syllabi and study materials into `knowledge_base/` or upload them after starting the app via **Admin Portal (`/admin/login`)**.

---

## Running the Flask Application

Initialize the database (first run) and start the server:

```bash
python init_db.py
python app.py
```

Open **http://127.0.0.1:5000** in your browser:
- **Student BCA Assistant / Desk**: `http://127.0.0.1:5000/ai/`
- **Admin Portal**: `http://127.0.0.1:5000/admin/login`
