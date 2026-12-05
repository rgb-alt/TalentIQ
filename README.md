# TalentIQ

TalentIQ provides career reviews and interview practice. Assessments are kept in
the current Streamlit session; there is no application database. Use **Clear my
session data** to clear that session's inputs, reports, and interview history.
The dashboard includes a Resume Enhancer that produces an evidence-preserving
resume draft with prioritized recommendations. Workspace selection and settings
are available in the top navigation; the app does not use a sidebar.
User materials are not cached or shared between sessions. AI reviews send the
materials selected by the user to Anthropic; users must consent before submitting.
Live job search uses public listings and does not send candidate materials to job
boards.

## Run locally

```powershell
python -m pip install -r requirements.txt
streamlit run full_app.py
```

Configure Streamlit secrets in `.streamlit/secrets.toml` (do not commit this
file):

```toml
ANTHROPIC_API_KEY = "..."

SMTP_HOST = "smtp.example.com"
SMTP_PORT = 587
SMTP_USERNAME = "..."
SMTP_PASSWORD = "..."
SMTP_FROM_EMAIL = "reports@example.com"
SMTP_USE_SSL = false
```

For port 587, TalentIQ uses STARTTLS. Set `SMTP_USE_SSL = true` for implicit TLS
(typically port 465). `SMTP_USERNAME` and `SMTP_PASSWORD` may both be omitted
when the relay does not require authentication; otherwise configure both. Your
SMTP provider may require a verified sender address.
Email reports are sent only after the user enters a recipient address and checks
the email consent box. Recipient addresses are not included in the report or
stored in an application database. Email delivery requires the SMTP settings
above; no email is sent when they are missing.
The configured SMTP provider and recipient's mail provider may retain the email
and attachment under their own terms; TalentIQ cannot guarantee their deletion.

Exported reports are generated in memory and include the assessment, scores,
date, recommendations, and action plan. Common email-address and formatted
phone-number patterns are redacted from generated report text before display or
export. Anthropic's data-use and retention practices are subject to its current
terms and the configured account; TalentIQ does not guarantee provider-side
deletion or retention periods.
