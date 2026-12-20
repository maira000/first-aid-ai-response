# First-Aid AI Response

**An AI-assisted first-aid information and emergency-support tool**

> **⚠️ In an emergency, call your local emergency service first.** Do not wait to open, complete or troubleshoot this app. It is an information tool only. It is not a doctor, an ambulance or a dispatch service, and it does not replace professional medical care. See the full [Disclaimer](#disclaimer).

**Status:** Hackathon prototype / minimum viable product (MVP), in development. Not for public emergency reliance.
**Primary context:** Pakistan

---

## Contents

- [What it does](#what-it-does)
- [Supported scenarios](#supported-scenarios)
- [What it does not do](#what-it-does-not-do)
- [How it works](#how-it-works)
- [Project structure](#project-structure)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Using the app](#using-the-app)
- [Language support and RTL layout](#language-support-and-rtl-layout)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [Emergency contacts](#emergency-contacts)
- [Contributing](#contributing)
- [Disclaimer](#disclaimer)
- [Privacy](#privacy)
- [Regulatory status](#regulatory-status)
- [Licence](#licence)
- [References](#references)

---

## What it does

First-Aid AI Response gives a person helping at an emergency simple, step-by-step first-aid information while professional help is being contacted or is on its way.

- Step-by-step guidance for a small set of emergencies (see [Supported scenarios](#supported-scenarios)).
- Rule-based screening that flags danger signs and prompts the user to call emergency services.
- Emergency contact information, configured for the area where the app is deployed.
- Short incident summary to share with responders.
- Optional AI explanations that put pre-written instructions in simpler words.

The rule-based safety logic always takes priority. AI is only an optional explainer. It must not create new first-aid instructions, override an alert or replace the protocol text. If AI is unavailable, the app falls back to the protocol text.

## Supported scenarios

| Scenario | Protocol ID |
|---|---|
| Severe bleeding | `severe_bleeding` |
| Burns and scalds | `burns_scalds` |
| Choking | `choking` |

This is **not** a complete first-aid reference. It does not cover every injury, illness, age group (including infants and children), pregnancy or medical condition.

## What it does not do

It does not diagnose, prescribe or recommend medicines, decide that professional care is unnecessary, replace emergency dispatch, or guide procedures beyond the user's training.

## How it works

| Part | Role |
|---|---|
| Streamlit interface (`app.py`) | Shows questions, alerts and guidance |
| Safety engine (`modules/safety_engine.py`) | Applies screening rules and decides when to escalate. Blank, invalid or missing answers are never treated as safe |
| Protocol files (`data/protocols/*.json`) | Store pre-written questions and instructions for each scenario |
| Translations (`data/translations/*.json`) | Provide English and Urdu interface text |
| Emergency contacts (`config/emergency_contacts.json`) | Stores dispatch numbers, regions and availability notes |
| Groq API (optional) | Rewrites existing protocol text in simpler language |

**Technology:** Python, Streamlit, JSON, Pytest and optional Groq API.

**Design principles:**

1. **Protocol-first** – guidance comes from pre-written protocol files, not AI-generated instructions.
2. **Safety checks first** – deterministic safety rules run before and after optional AI explanations.
3. **AI as explainer only** – AI may simplify existing protocol text but must not introduce or change first-aid instructions.
4. **Fail closed** – missing answers, invalid protocols or AI failures must never downgrade an alert.

## Project structure

```text
first-aid-ai-response/
├── app.py                        # Streamlit UI: pages, layout, styles
├── requirements.txt
├── .env.example                  # Template for local configuration
├── .streamlit/
│   └── config.toml               # Theme configuration
├── config/
│   └── emergency_contacts.json   # Dispatch numbers, regions, availability
├── data/
│   ├── protocols/                # Per-scenario question and instruction files
│   │   ├── severe_bleeding.json
│   │   ├── burns_scalds.json
│   │   └── choking.json
│   └── translations/
│       ├── en.json               # English interface strings
│       └── ur.json               # Urdu interface strings
├── modules/
│   ├── safety_engine.py          # Triage, screening and AI-safety rules
│   ├── protocol_manager.py       # Loads and validates protocol files
│   ├── language_manager.py       # Translation helpers
│   ├── session_manager.py        # Session state lifecycle
│   ├── incident_summary.py       # Summary payload for responders
│   ├── emergency_contacts.py     # Contact loading
│   └── ai_explainer.py           # Optional Groq explanation
└── tests/
    └── test_safety_engine.py     # Automated test suite
```

## Getting started

**Prerequisites:** Python 3.10+ and Git.

Clone the repository:

```bash
git clone https://github.com/maira000/first-aid-ai-response.git
cd first-aid-ai-response
```

Create and activate a virtual environment:

```bash
python -m venv .venv
```

On Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

On macOS or Linux:

```bash
source .venv/bin/activate
```

Install dependencies and run the application:

```bash
python -m pip install -r requirements.txt
streamlit run app.py
```

Open the local address printed by Streamlit in your terminal (default: `http://localhost:8501`).

**A development instance must not be used as a live emergency service.**

## Configuration

Use `.env.example` as a reference for the required configuration. Set environment variables in your local development environment or deployment environment as appropriate. Never commit `.env` files or API keys.

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `GROQ_API_KEY` | No | – | Enables optional AI explanations. Without it, the app runs in rules-only mode |
| `GROQ_MODEL` | No | `openai/gpt-oss-20b` | Groq chat model used for explanations |
| `FIRST_AID_DEBUG` | No | Disabled | Set to `1` to enable developer data, such as the raw JSON payload on the Summary page |

Debug data is intended for development and troubleshooting only. It is disabled by default and can be enabled by setting the server-side `FIRST_AID_DEBUG=1` environment variable. It cannot be enabled through a public URL parameter.

If Streamlit secrets are configured, use the application's supported secret-loading configuration for the relevant keys.

## Using the app

1. **Homepage** – read the disclaimer, then start.
2. **Initial triage** – answer the initial critical question. Answering "Yes" escalates immediately and skips scenario screening.
3. **Categories** – choose the emergency scenario.
4. **Screening** – answer scenario questions. Red-flag answers raise alerts; unanswered questions block progress.
5. **Guidance** – view step-by-step instructions with a safety warning, a completion checkbox and an optional AI explanation.
6. **Summary** – view an incident overview containing the category, red flags, confirmed steps and timestamp. This can be shared with responders.

The emergency banner with dispatch numbers stays visible on every page.

## Language support and RTL layout

- Full English and Urdu interface (`data/translations/en.json` and `data/translations/ur.json`).
- Urdu switches the layout to right-to-left (RTL), mirrors cards and navigation, and uses the Noto Nastaliq Urdu typeface with adjusted line height.
- Emergency numbers, timestamps and JSON stay left-to-right even inside the RTL layout.
- The language selector is in the sidebar and keeps your place in the workflow when switched.

## Testing

Run the automated test suite:

```bash
python -m pytest -q
```

The suite covers triage, screening, red-flag escalation, AI-safety enforcement and session handling.

Use synthetic data only; never real patient or incident data. Passing tests show the software behaves as programmed. They are **not** clinical validation or regulatory approval.

Manual UI checks worth repeating after interface changes:

- English and Urdu at desktop, tablet and mobile widths (no horizontal overflow; cards stack on small screens).
- Language switch mid-flow, then reset (language must persist).
- Sidebar collapse/expand on narrow windows.
- Emergency contact numbers are correct `tel:` links.
- Debug data is disabled by default and appears only when the server-side `FIRST_AID_DEBUG` environment variable is enabled.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Browser cannot reach `localhost:8501` | The Streamlit process stopped. Re-run `streamlit run app.py` |
| Sidebar hidden in a narrow window | Use the `»` arrow at the top-left to open it |
| AI explanation says "temporarily unavailable" | Missing or invalid `GROQ_API_KEY`, unknown `GROQ_MODEL`, or no internet connection. The app stays in rules-only mode |
| Urdu text does not look right | The Urdu font is loaded from Google Fonts; without internet, the browser uses a fallback font |
| SQLite / cache errors on start | Check the application's writable directory and Streamlit cache configuration |

## Emergency contacts

Emergency numbers differ by country, province and service. For example, 1122 is the Punjab Emergency Service number and should not be assumed to apply across all of Pakistan.

Each number and its coverage in the app must be checked against the service's official source before release and re-checked regularly. If a user's location is unknown, the app should direct them to their local emergency service rather than show an unverified number.

Configured contacts (see `config/emergency_contacts.json`):

| Service | Number | Configured coverage (unverified) |
|---|---|---|
| Rescue 1122 | 1122 | Punjab, Sindh (SEHS), AJ&K and participating districts |
| Edhi Ambulance | 115 | Major cities and regions across Pakistan |
| Chhipa Ambulance | 1020 | Karachi and selected Sindh regions |

These entries are configuration information, not a guarantee of service availability or coverage.

## Contributing

Contributions are welcome through pull requests on a branch. Please add tests for code changes, use synthetic data only, and never commit credentials.

**Clinical content, emergency numbers and translations need a source reference and documented review by a qualified reviewer. A code review alone is not enough.**

See `CONTRIBUTING.md` for details, if included in the repository.

---

## Disclaimer

Please read this before using or relying on the app.

**1. Information only, not medical care.**

This app provides general first-aid information. It is not a doctor, nurse, paramedic, dispatcher, ambulance service or healthcare provider, and using it creates no doctor–patient or other professional relationship. It does not diagnose, prescribe or give individual medical advice. It is not a substitute for accredited first-aid training or professional judgement.

**2. Get help first.**

If someone may be seriously hurt, very unwell or in danger, call your local emergency service immediately and follow the call-taker's instructions. A red-flag alert is a prompt to seek help, not a diagnosis. **The absence of an alert does not mean a person is safe.** When in doubt, seek urgent professional help.

**3. Limited scope.**

The app covers only the scenarios listed above. Its instructions may not suit every person or situation. Act only within your training, role and the law, and follow instructions from emergency services over anything shown here.

**4. AI explanations may be wrong.**

AI-generated text can be incomplete, inaccurate, outdated or unavailable. It is not clinical advice. If an AI explanation conflicts with the protocol text, an on-screen alert, an emergency dispatcher or a healthcare professional, ignore the AI explanation. Safety filters reduce risk but cannot remove it.

**5. No warranty.**

The software and its content are provided **"as is" and "as available"**, without warranty of any kind, express or implied. This includes any warranty of accuracy, completeness, currency, fitness for a particular purpose, availability or non-infringement. The maintainers do not guarantee any emergency response or any medical outcome.

**6. Limitation of liability and use at your own risk.**

You use the app and act on its content at your own risk. To the fullest extent permitted by applicable law, the authors, maintainers and contributors are not liable for any injury, illness, death, loss or damage arising from use of, reliance on, or inability to use the app. This includes AI output, outdated or modified copies, use outside the stated scope, and failures of devices, networks, hosting or third-party services. Nothing in this disclaimer excludes or limits any right, remedy or liability that cannot lawfully be excluded or limited.

**7. Third-party services and your information.**

If AI explanations are enabled, text may be sent to a third-party provider (Groq), which may process it outside Pakistan under its own terms. **Do not enter names, ID numbers, addresses, phone numbers or other identifying details.** Incident and health-related details can be sensitive. Do not treat this README as a privacy notice (see [Privacy](#privacy)).

**8. No endorsement or approval.**

Mentions of WHO, IFRC, ICRC, DRAP, PM&DC, Rescue 1122, FDA or any other body refer to public guidance or law only. None of them has reviewed, approved, certified or endorsed this app. No regulatory registration, clinical approval or certification is claimed.

**9. Development status.**

This is a hackathon prototype. The first-aid protocol files are placeholders pending qualified clinical review. They have not been clinically approved, validated or certified. Do not rely on this prototype as a clinical reference or live emergency service.

*This disclaimer does not override any mandatory legal rights. A README is not a contract; the same notice should also be shown inside the app before first use.*

---

## Privacy

The app is designed to collect as little information as possible. Before any real-world launch, publish a separate privacy notice that explains what is collected, why, where it is processed, who receives it, how long it is kept, and how to contact the maintainers.

This must cover hosting logs, analytics and the Groq data flow. Do not claim that data is "not stored" unless it has been verified.

**Contact:** [Add a public project contact email before release.]

## Regulatory status

No regulatory classification has been determined. In Pakistan, DRAP's definition of a medical device can include software intended for treating or alleviating injury, so a first-aid app may be affected. A disclaimer does not decide this question.

Before any public or commercial launch, obtain a written assessment from DRAP and qualified Pakistani counsel covering medical-device status, privacy and cybersecurity law, and any other applicable rules.

## Licence

See the `LICENSE` file, if included in the repository. The software licence and the licence for the clinical/protocol content may differ; check both before reusing or redistributing.

## References

- [DRAP: Is it a medical device?](https://www.dra.gov.pk/therapeutic-goods/medical-devices/is-it-a-medical-device/)
- [Medical Devices Rules, 2017](https://dra.gov.pk/wp-content/uploads/2022/02/FFMedicalDevicesRules2017Notifiedon16-01-2018-1.pdf)
- [Pakistan Code](https://pakistancode.gov.pk/)
- [PM&DC](https://pmdc.pk/)
- [Punjab Emergency Service (Rescue 1122)](https://www.rescue.gov.pk/)
- [IFRC First Aid Guidelines 2025](https://www.ifrc.org/document/ifrc-international-first-aid-resuscitation-and-education-guidelines-2025)
- [WHO: Ethics and governance of AI for health](https://www.who.int/publications/i/item/9789240029200)

---

**Project principle:** Support timely first response, preserve human judgement and professional care, escalate emergencies, and never let software or AI delay appropriate medical help.