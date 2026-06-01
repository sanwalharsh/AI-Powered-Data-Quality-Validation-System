# AI Data Quality Inspector

A clean Flask web app that lets you upload any CSV or XLSX file and instantly get:

- **Data profiling** — row/column counts, types, unique values, statistics
- **Missing value analysis** — per-column counts with a visual chart
- **Duplicate detection** — flags identical rows
- **Email & phone validation** — regex-based format checks
- **Negative value detection** — flags suspicious numeric values
- **Quality score** — weighted 0–100 score across 5 dimensions
- **AI recommendations** — GPT-3.5 powered suggestions (smart fallback if no key)
- **Downloadable PDF report** — charts, stats, and recommendations in one file

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python · Flask |
| Data analysis | Pandas · NumPy |
| Charts | Matplotlib |
| PDF generation | ReportLab |
| AI layer | OpenAI GPT-3.5 (optional) |
| Frontend | HTML · CSS · Vanilla JavaScript |
| Production server | Gunicorn |

---

## Local Run

```bash
# 1. Clone
git clone https://github.com/your-username/ai-data-inspector.git
cd ai-data-inspector

# 2. Virtual environment
python3 -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. (Optional) Set OpenAI key
cp .env.example .env
# Edit .env and paste your OPENAI_API_KEY

# 5. Run
python app.py
```

Open **http://127.0.0.1:5000**

---

## Deploy to Render

### Step 1 — Push to GitHub
1. Create a new repo at https://github.com/new (name: `ai-data-inspector`)
2. In GitHub Desktop: File → Add Local Repository → select this folder → Initialize → Commit all files → Publish

### Step 2 — Create Render service
1. Go to https://render.com → **New → Web Service**
2. Connect your GitHub account and select the `ai-data-inspector` repo
3. Render auto-detects the `render.yaml` — confirm settings:
   - **Runtime:** Python
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn wsgi:app`
4. Click **Create Web Service**

### Step 3 — Set environment variables on Render
In your Render dashboard → **Environment**:

| Key | Value |
|---|---|
| `SECRET_KEY` | Click "Generate" or paste a random string |
| `OPENAI_API_KEY` | Your key (optional — app works without it) |

### Step 4 — Deploy
Render auto-deploys on every push to `main`. Your app will be live at:
```
https://ai-data-inspector.onrender.com
```

---

## Project Structure

```
ai-data-inspector/
├── app.py                    # Flask app — all routes and analysis logic
├── wsgi.py                   # Gunicorn entry point
├── config.py                 # Config class (reads env vars)
├── requirements.txt          # All dependencies incl. gunicorn
├── Procfile                  # For Heroku / Railway compatibility
├── render.yaml               # Render deployment config
├── .env.example              # Template for local env vars
├── .gitignore
├── README.md
├── templates/
│   ├── index.html            # Main page
│   ├── 404.html              # Not found page
│   └── 500.html              # Server error page
├── static/
│   ├── css/style.css
│   ├── js/main.js
│   └── sample_customers.csv  # Demo dataset
├── uploads/                  # Uploaded files (git-ignored)
└── reports/                  # Generated PDFs (git-ignored)
```

---

## Quality Score Formula

```
Score = Completeness × 40%
      + Uniqueness   × 20%
      + Email Format × 20%
      + Phone Format × 10%
      + Valid Ranges × 10%
```

**80–100** = Good · **60–79** = Needs attention · **< 60** = Critical issues

---

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `SECRET_KEY` | Recommended | Flask session key — auto-generated on Render |
| `OPENAI_API_KEY` | Optional | GPT-3.5 recommendations; falls back gracefully if missing |

---

## License

MIT
