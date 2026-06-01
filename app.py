import os
import uuid
import re
import io
import base64
import logging
from datetime import datetime

import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches

from flask import Flask, render_template, request, jsonify, send_file
from werkzeug.utils import secure_filename
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, Image
)

from config import Config

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# ── OpenAI (optional) ─────────────────────────────────────────────────────────
try:
    from openai import OpenAI
    _openai_available = True
except ImportError:
    _openai_available = False
    logger.warning("openai package not installed — AI insights unavailable.")

# ── App ───────────────────────────────────────────────────────────────────────
app = Flask(__name__)
app.config.from_object(Config)

# Ensure runtime directories always exist
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['REPORT_FOLDER'], exist_ok=True)

ALLOWED_EXTENSIONS = {'csv', 'xlsx'}


# ── Helpers ───────────────────────────────────────────────────────────────────

def allowed_file(filename):
    return (
        '.' in filename
        and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def fig_to_base64(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=120, bbox_inches='tight',
                facecolor=fig.get_facecolor())
    buf.seek(0)
    encoded = base64.b64encode(buf.read()).decode('utf-8')
    plt.close(fig)
    return encoded


EMAIL_RE = re.compile(r'^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$')
PHONE_RE = re.compile(r'^[\+\d][\d\s\-\(\)\.]{6,19}$')


# ── Core Analysis ─────────────────────────────────────────────────────────────

def analyse(df):
    result = {}
    rows, cols = df.shape
    result['rows'] = rows
    result['cols'] = cols
    result['columns'] = list(df.columns)

    missing = df.isnull().sum()
    result['missing'] = {col: int(missing[col]) for col in df.columns}
    result['missing_pct'] = {
        col: round(missing[col] / rows * 100, 1) for col in df.columns
    }
    total_missing = int(missing.sum())
    result['total_missing'] = total_missing
    result['total_cells'] = rows * cols

    dup_mask = df.duplicated()
    result['duplicate_rows'] = int(dup_mask.sum())
    result['duplicate_indices'] = df[dup_mask].index.tolist()[:10]

    col_stats = []
    for col in df.columns:
        stat = {'name': col, 'dtype': str(df[col].dtype)}
        stat['non_null'] = int(df[col].notna().sum())
        stat['null'] = int(df[col].isnull().sum())
        stat['unique'] = int(df[col].nunique())
        if pd.api.types.is_numeric_dtype(df[col]):
            stat['kind'] = 'numeric'
            stat['min'] = round(float(df[col].min()), 2) if stat['non_null'] else None
            stat['max'] = round(float(df[col].max()), 2) if stat['non_null'] else None
            stat['mean'] = round(float(df[col].mean()), 2) if stat['non_null'] else None
            stat['std'] = round(float(df[col].std()), 2) if stat['non_null'] else None
        else:
            stat['kind'] = 'categorical'
            top = df[col].value_counts().head(3)
            stat['top_values'] = top.to_dict()
        col_stats.append(stat)
    result['col_stats'] = col_stats

    email_cols = [c for c in df.columns if 'email' in c.lower() or 'mail' in c.lower()]
    email_issues = {}
    for col in email_cols:
        bad = df[col].dropna().apply(lambda v: not EMAIL_RE.match(str(v)))
        bad_count = int(bad.sum())
        if bad_count:
            email_issues[col] = bad_count
    result['email_issues'] = email_issues

    phone_cols = [c for c in df.columns
                  if 'phone' in c.lower() or 'mobile' in c.lower() or 'tel' in c.lower()]
    phone_issues = {}
    for col in phone_cols:
        bad = df[col].dropna().apply(lambda v: not PHONE_RE.match(str(v).strip()))
        bad_count = int(bad.sum())
        if bad_count:
            phone_issues[col] = bad_count
    result['phone_issues'] = phone_issues

    negative_issues = {}
    for col in df.select_dtypes(include='number').columns:
        neg = int((df[col] < 0).sum())
        if neg:
            negative_issues[col] = neg
    result['negative_issues'] = negative_issues

    completeness = 1 - (total_missing / max(result['total_cells'], 1))
    dup_score    = 1 - (result['duplicate_rows'] / max(rows, 1))

    total_email_vals = sum(df[c].notna().sum() for c in email_cols) or 1
    total_email_bad  = sum(email_issues.values())
    email_score = 1 - (total_email_bad / total_email_vals)

    total_phone_vals = sum(df[c].notna().sum() for c in phone_cols) or 1
    total_phone_bad  = sum(phone_issues.values())
    phone_score = 1 - (total_phone_bad / total_phone_vals)

    total_num_vals = sum(
        df[c].notna().sum() for c in df.select_dtypes(include='number').columns
    ) or 1
    total_neg  = sum(negative_issues.values())
    neg_score  = 1 - (total_neg / total_num_vals)

    score = (
        completeness * 40 +
        dup_score    * 20 +
        email_score  * 20 +
        phone_score  * 10 +
        neg_score    * 10
    )
    result['score'] = round(max(0, min(100, score)), 1)
    result['score_breakdown'] = {
        'Completeness': round(completeness * 100, 1),
        'Uniqueness':   round(dup_score    * 100, 1),
        'Email Format': round(email_score  * 100, 1),
        'Phone Format': round(phone_score  * 100, 1),
        'Valid Ranges': round(neg_score    * 100, 1),
    }

    return result


# ── Charts ────────────────────────────────────────────────────────────────────

BG   = '#0f1117'
CARD = '#1a1d27'
ACC  = '#6c63ff'
ACC2 = '#ff6584'
TXT  = '#e2e8f0'
GRID = '#2d3148'


def chart_missing(result):
    missing = {k: v for k, v in result['missing'].items() if v > 0}
    if not missing:
        return None
    fig, ax = plt.subplots(figsize=(8, max(3, len(missing) * 0.5)), facecolor=BG)
    ax.set_facecolor(CARD)
    cols = list(missing.keys())
    vals = list(missing.values())
    bars = ax.barh(cols, vals, color=ACC2, height=0.55, zorder=3)
    ax.set_xlabel('Missing Values', color=TXT, fontsize=9)
    ax.tick_params(colors=TXT, labelsize=9)
    ax.spines[:].set_color(GRID)
    ax.xaxis.label.set_color(TXT)
    ax.grid(axis='x', color=GRID, linewidth=0.5, zorder=0)
    for bar, val in zip(bars, vals):
        ax.text(bar.get_width() + 0.1, bar.get_y() + bar.get_height() / 2,
                str(val), va='center', color=TXT, fontsize=8)
    fig.tight_layout()
    return fig_to_base64(fig)


def chart_score_gauge(score):
    fig, ax = plt.subplots(figsize=(4, 2.2), facecolor=BG)
    ax.set_facecolor(BG)
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 5)
    ax.axis('off')
    theta1 = 0
    arc_bg = mpatches.Wedge((5, 0), 4, theta1, 180, width=1.2,
                             facecolor=GRID, zorder=2)
    ax.add_patch(arc_bg)
    color = '#22c55e' if score >= 80 else '#f59e0b' if score >= 60 else '#ef4444'
    arc_fill = mpatches.Wedge((5, 0), 4, theta1, theta1 + score * 1.8,
                               width=1.2, facecolor=color, zorder=3)
    ax.add_patch(arc_fill)
    ax.text(5, 1.2, f'{score}', ha='center', va='center',
            fontsize=28, fontweight='bold', color=color, zorder=4)
    ax.text(5, 0.3, 'Quality Score', ha='center', va='center',
            fontsize=9, color=TXT, zorder=4)
    fig.tight_layout(pad=0)
    return fig_to_base64(fig)


def chart_score_breakdown(breakdown):
    fig, ax = plt.subplots(figsize=(7, 3.5), facecolor=BG)
    ax.set_facecolor(CARD)
    labels  = list(breakdown.keys())
    values  = list(breakdown.values())
    palette = [ACC, ACC2, '#38bdf8', '#a78bfa', '#34d399']
    bars = ax.bar(labels, values, color=palette[:len(labels)], width=0.5, zorder=3)
    ax.set_ylim(0, 110)
    ax.set_ylabel('Score (%)', color=TXT, fontsize=9)
    ax.tick_params(colors=TXT, labelsize=8)
    ax.spines[:].set_color(GRID)
    ax.grid(axis='y', color=GRID, linewidth=0.5, zorder=0)
    for bar, val in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1.5,
                f'{val}%', ha='center', va='bottom', color=TXT, fontsize=8)
    fig.tight_layout()
    return fig_to_base64(fig)


def chart_dtype_pie(col_stats):
    counts = {'Numeric': 0, 'Categorical': 0}
    for s in col_stats:
        if s['kind'] == 'numeric':
            counts['Numeric'] += 1
        else:
            counts['Categorical'] += 1
    fig, ax = plt.subplots(figsize=(3.5, 3.5), facecolor=BG)
    ax.set_facecolor(BG)
    wedges, texts, autotexts = ax.pie(
        counts.values(), labels=counts.keys(),
        colors=[ACC, ACC2], autopct='%1.0f%%',
        startangle=90, wedgeprops={'width': 0.55},
        textprops={'color': TXT, 'fontsize': 9}
    )
    for at in autotexts:
        at.set_color(BG)
        at.set_fontweight('bold')
    fig.tight_layout(pad=0)
    return fig_to_base64(fig)


# ── AI Recommendations ────────────────────────────────────────────────────────

def get_ai_recommendations(result, api_key_override=''):
    api_key = api_key_override or app.config.get('OPENAI_API_KEY', '')

    if not _openai_available or not api_key:
        logger.info("AI insights unavailable — using fallback recommendations.")
        return _fallback_recommendations(result)

    summary = (
        f"Dataset: {result['rows']} rows x {result['cols']} columns. "
        f"Quality Score: {result['score']}/100. "
        f"Missing values: {result['total_missing']} total. "
        f"Duplicate rows: {result['duplicate_rows']}. "
        f"Email issues: {result['email_issues']}. "
        f"Phone issues: {result['phone_issues']}. "
        f"Negative value issues: {result['negative_issues']}. "
        f"Score breakdown: {result['score_breakdown']}. "
        f"Columns: {result['columns']}."
    )

    try:
        client = OpenAI(api_key=api_key)
        resp = client.chat.completions.create(
            model='gpt-3.5-turbo',
            messages=[
                {
                    'role': 'system',
                    'content': (
                        'You are a data quality expert. Given a dataset summary, '
                        'provide exactly 5 concise, actionable recommendations to '
                        'improve data quality. Format as a plain numbered list. '
                        'Be specific about column names where relevant. '
                        'Keep each recommendation to 1-2 sentences.'
                    ),
                },
                {'role': 'user', 'content': summary},
            ],
            max_tokens=400,
            temperature=0.5,
        )
        text  = resp.choices[0].message.content.strip()
        lines = [l.strip() for l in text.split('\n') if l.strip()]
        logger.info("OpenAI recommendations generated successfully.")
        return lines
    except Exception as exc:
        logger.error("OpenAI request failed: %s", exc)
        return _fallback_recommendations(result) + [
            "AI insights unavailable — OpenAI request failed."
        ]


def _fallback_recommendations(result):
    recs = []
    if result['total_missing'] > 0:
        worst = max(result['missing'], key=result['missing'].get)
        recs.append(
            f"1. Address missing values — '{worst}' has the most gaps "
            f"({result['missing'][worst]} missing). Consider imputation or "
            f"flagging incomplete records."
        )
    else:
        recs.append('1. No missing values detected — great data completeness!')

    if result['duplicate_rows'] > 0:
        recs.append(
            f"2. Remove {result['duplicate_rows']} duplicate row(s) using "
            f"`df.drop_duplicates()` to prevent skewed analysis."
        )
    else:
        recs.append('2. No duplicate rows found — dataset is unique.')

    if result['email_issues']:
        col, cnt = next(iter(result['email_issues'].items()))
        recs.append(
            f"3. Fix {cnt} invalid email(s) in '{col}'. "
            r"Use regex validation: ^[\w.+-]+@[\w-]+\.[a-z]{2,}$"
        )
    else:
        recs.append('3. All email addresses pass format validation.')

    if result['phone_issues']:
        col, cnt = next(iter(result['phone_issues'].items()))
        recs.append(
            f"4. Standardise {cnt} phone number(s) in '{col}' "
            f"to E.164 format (+1XXXXXXXXXX) for consistency."
        )
    else:
        recs.append('4. Phone numbers are well-formatted.')

    if result['negative_issues']:
        col, cnt = next(iter(result['negative_issues'].items()))
        recs.append(
            f"5. Investigate {cnt} negative value(s) in '{col}' — "
            f"these may represent data entry errors."
        )
    else:
        recs.append('5. No unexpected negative values found in numeric columns.')

    return recs


# ── PDF Report ────────────────────────────────────────────────────────────────

def build_pdf(result, recommendations, charts, filename):
    path = os.path.join(app.config['REPORT_FOLDER'], filename)
    doc  = SimpleDocTemplate(
        path, pagesize=letter,
        leftMargin=0.75*inch, rightMargin=0.75*inch,
        topMargin=0.75*inch,  bottomMargin=0.75*inch,
    )

    styles = getSampleStyleSheet()
    H1   = ParagraphStyle('H1',   parent=styles['Heading1'],
                          fontSize=20, textColor=colors.HexColor('#6c63ff'), spaceAfter=4)
    H2   = ParagraphStyle('H2',   parent=styles['Heading2'],
                          fontSize=13, textColor=colors.HexColor('#6c63ff'),
                          spaceBefore=14, spaceAfter=6)
    BODY = ParagraphStyle('BODY', parent=styles['Normal'],
                          fontSize=9, textColor=colors.HexColor('#1a1d27'), spaceAfter=4)
    NOTE = ParagraphStyle('NOTE', parent=styles['Normal'],
                          fontSize=8, textColor=colors.grey, spaceAfter=2)

    story = []
    story.append(Paragraph('AI Data Quality Inspector', H1))
    story.append(Paragraph(
        f'Report generated: {datetime.now().strftime("%B %d, %Y %H:%M")}', NOTE
    ))
    story.append(HRFlowable(width='100%', thickness=1,
                             color=colors.HexColor('#6c63ff'), spaceAfter=12))

    story.append(Paragraph('Dataset Overview', H2))
    ov_data = [
        ['Metric', 'Value'],
        ['Total Rows',     str(result['rows'])],
        ['Total Columns',  str(result['cols'])],
        ['Total Cells',    str(result['total_cells'])],
        ['Missing Values', str(result['total_missing'])],
        ['Duplicate Rows', str(result['duplicate_rows'])],
        ['Quality Score',  f"{result['score']} / 100"],
    ]
    ov_table = Table(ov_data, colWidths=[3*inch, 3*inch])
    ov_table.setStyle(TableStyle([
        ('BACKGROUND',     (0, 0), (-1, 0),  colors.HexColor('#6c63ff')),
        ('TEXTCOLOR',      (0, 0), (-1, 0),  colors.white),
        ('FONTNAME',       (0, 0), (-1, 0),  'Helvetica-Bold'),
        ('FONTSIZE',       (0, 0), (-1, -1), 9),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1),
         [colors.HexColor('#f8f7ff'), colors.white]),
        ('GRID',           (0, 0), (-1, -1), 0.4, colors.HexColor('#d1d5db')),
        ('PADDING',        (0, 0), (-1, -1), 6),
    ]))
    story.append(ov_table)
    story.append(Spacer(1, 10))

    for chart_key, width, height, title in [
        ('gauge',     3.0, 1.7, 'Quality Score'),
        ('breakdown', 5.5, 2.8, 'Score Breakdown'),
        ('missing',   5.5, 2.5, 'Missing Values by Column'),
    ]:
        if charts.get(chart_key):
            story.append(Paragraph(title, H2))
            img_buf = io.BytesIO(base64.b64decode(charts[chart_key]))
            story.append(Image(img_buf, width=width*inch, height=height*inch))
            story.append(Spacer(1, 6))

    story.append(Paragraph('Validation Issues', H2))
    issues_text = []
    for col, cnt in result['email_issues'].items():
        issues_text.append(f'Invalid emails in "{col}": {cnt} row(s)')
    for col, cnt in result['phone_issues'].items():
        issues_text.append(f'Invalid phones in "{col}": {cnt} row(s)')
    for col, cnt in result['negative_issues'].items():
        issues_text.append(f'Negative values in "{col}": {cnt} row(s)')
    if not issues_text:
        issues_text = ['No format or range issues detected.']
    for line in issues_text:
        story.append(Paragraph(f'• {line}', BODY))
    story.append(Spacer(1, 6))

    story.append(Paragraph('AI Recommendations', H2))
    for rec in recommendations:
        story.append(Paragraph(f'• {rec}', BODY))
    story.append(Spacer(1, 6))

    story.append(Paragraph('Column Statistics', H2))
    col_data = [['Column', 'Type', 'Non-Null', 'Null', 'Unique']]
    for s in result['col_stats']:
        col_data.append([
            s['name'], s['kind'],
            str(s['non_null']), str(s['null']), str(s['unique'])
        ])
    col_table = Table(
        col_data,
        colWidths=[1.8*inch, 1.1*inch, 1.0*inch, 0.8*inch, 0.8*inch]
    )
    col_table.setStyle(TableStyle([
        ('BACKGROUND',     (0, 0), (-1, 0),  colors.HexColor('#6c63ff')),
        ('TEXTCOLOR',      (0, 0), (-1, 0),  colors.white),
        ('FONTNAME',       (0, 0), (-1, 0),  'Helvetica-Bold'),
        ('FONTSIZE',       (0, 0), (-1, -1), 8),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1),
         [colors.HexColor('#f8f7ff'), colors.white]),
        ('GRID',           (0, 0), (-1, -1), 0.4, colors.HexColor('#d1d5db')),
        ('PADDING',        (0, 0), (-1, -1), 5),
    ]))
    story.append(col_table)

    doc.build(story)
    logger.info("PDF report generated: %s", filename)
    return path


# ── Error handlers ────────────────────────────────────────────────────────────

@app.errorhandler(404)
def not_found(e):
    logger.warning("404 — %s", request.url)
    return render_template('404.html'), 404


@app.errorhandler(500)
def server_error(e):
    logger.error("500 — %s", e)
    return render_template('500.html'), 500


@app.errorhandler(413)
def too_large(e):
    return jsonify({'error': 'File too large. Maximum size is 10 MB.'}), 413


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route('/')
def index():
    return render_template('index.html')


@app.route('/analyse', methods=['POST'])
def analyse_route():
    if 'file' not in request.files:
        logger.warning("Upload attempt with no file attached.")
        return jsonify({'error': 'No file uploaded'}), 400

    file    = request.files['file']
    api_key = request.form.get('api_key', '').strip()

    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400

    if not allowed_file(file.filename):
        return jsonify({'error': 'Unsupported file type. Please upload a CSV or XLSX file.'}), 400

    filename  = secure_filename(file.filename)
    save_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)

    try:
        file.save(save_path)
        logger.info("File uploaded: %s", filename)
    except Exception as exc:
        logger.error("Could not save uploaded file: %s", exc)
        return jsonify({'error': 'Could not save file on server.'}), 500

    # Parse — support both CSV and XLSX
    try:
        ext = filename.rsplit('.', 1)[1].lower()
        df  = pd.read_csv(save_path) if ext == 'csv' else pd.read_excel(save_path)
    except Exception as exc:
        logger.error("Could not parse file %s: %s", filename, exc)
        return jsonify({'error': f'Could not parse file: {exc}'}), 400

    if df.empty:
        return jsonify({'error': 'Uploaded file is empty.'}), 400

    logger.info("Running analysis on %s (%d rows, %d cols)", filename, *df.shape)
    result = analyse(df)

    charts = {}
    try:
        charts['gauge']     = chart_score_gauge(result['score'])
        charts['breakdown'] = chart_score_breakdown(result['score_breakdown'])
        missing_chart       = chart_missing(result)
        if missing_chart:
            charts['missing'] = missing_chart
        charts['dtype_pie'] = chart_dtype_pie(result['col_stats'])
    except Exception as exc:
        logger.error("Chart generation error: %s", exc)

    recommendations = get_ai_recommendations(result, api_key)

    report_name = f"report_{uuid.uuid4().hex[:8]}.pdf"
    try:
        build_pdf(result, recommendations, charts, report_name)
    except Exception as exc:
        logger.error("PDF generation error: %s", exc)
        report_name = None

    return jsonify({
        'result':          result,
        'charts':          charts,
        'recommendations': recommendations,
        'report_file':     report_name,
    })


@app.route('/download/<filename>')
def download(filename):
    # Sanitise — only allow safe filenames from our own reports folder
    safe_name = secure_filename(filename)
    path = os.path.join(app.config['REPORT_FOLDER'], safe_name)
    if not os.path.exists(path):
        logger.warning("Report not found: %s", safe_name)
        return render_template('404.html'), 404
    logger.info("Report downloaded: %s", safe_name)
    return send_file(path, as_attachment=True,
                     download_name='data_quality_report.pdf')


if __name__ == '__main__':
    print('\n  AI Data Quality Inspector')
    print('  → Open http://127.0.0.1:5000 in your browser\n')
    app.run(debug=True)
