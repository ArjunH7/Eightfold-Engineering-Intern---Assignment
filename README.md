# Multi-Source Candidate Data Transformer

A production-quality Python CLI tool that ingests candidate information from multiple sources (Recruiter CSV, GitHub JSON, Resume text/PDF), merges duplicates, normalizes data, and produces a single clean canonical profile per candidate.

Built for the **Eightfold Engineering Intern Assignment**.

---

## Table of Contents

- [Installation](#installation)
- [Required Libraries](#required-libraries)
- [Folder Structure](#folder-structure)
- [Running the Pipeline](#running-the-pipeline)
- [Sample Input](#sample-input)
- [Sample Output](#sample-output)
- [Configuration](#configuration)
- [Design Decisions](#design-decisions)
- [Edge Cases Handled](#edge-cases-handled)
- [Assumptions](#assumptions)
- [Running Tests](#running-tests)

---

## Installation

```bash
# Clone the repository
git clone <repo-url>
cd Eightfold-Assignment

# Create a virtual environment (recommended)
python -m venv venv
source venv/bin/activate   # Linux/Mac
venv\Scripts\activate      # Windows

# Install dependencies
pip install -r requirements.txt
```

## Required Libraries

| Library | Version | Purpose |
|---------|---------|---------|
| `phonenumbers` | ≥ 8.13.0 | Phone number parsing & E.164 formatting |
| `PyPDF2` | ≥ 3.0.0 | Resume PDF text extraction |
| `pytest` | ≥ 7.0.0 | Unit testing framework |

All other functionality uses the Python standard library only (csv, json, re, argparse, hashlib, etc.).

## Folder Structure

```
Eightfold-Assignment/
├── README.md                 # This file
├── requirements.txt          # Python dependencies
├── main.py                   # CLI entry-point
├── config.json               # Custom output configuration
├── input/                    # Source data files
│   ├── recruiter.csv         # Structured: recruiter export
│   ├── github.json           # Unstructured: GitHub profiles
│   └── resume.txt            # Unstructured: plain-text resume
├── output/                   # Generated output (created at runtime)
│   ├── default_output.json   # Full canonical schema
│   └── custom_output.json    # Projected per config.json
├── src/                      # Source modules
│   ├── __init__.py
│   ├── extractor.py          # Extract raw data from each source
│   ├── normalizer.py         # Normalize phones, dates, skills
│   ├── merger.py             # Deduplicate and merge candidates
│   ├── validator.py          # Validate emails, phones, required fields
│   ├── confidence.py         # Compute confidence scores
│   ├── provenance.py         # Track field origin metadata
│   ├── projector.py          # Reshape output per runtime config
│   └── utils.py              # Shared constants, helpers, skill map
├── tests/                    # Unit tests
│   ├── __init__.py
│   ├── test_merger.py        # Merge logic tests
│   ├── test_validator.py     # Validation tests
│   └── test_normalizer.py    # Normalization tests
└── docs/                     # Documentation
    └── design.md             # Technical design document
```

## Running the Pipeline

### Default run (uses bundled config.json):
```bash
python main.py
```

### With a custom config:
```bash
python main.py --config config.json
```

### With custom input/output directories:
```bash
python main.py --input input/ --output output/ --config config.json
```

### All CLI options:
```
usage: main.py [-h] [--config CONFIG] [--input INPUT] [--output OUTPUT]

  --config CONFIG   Path to custom config.json (default: bundled config.json)
  --input INPUT     Path to input directory (default: input/)
  --output OUTPUT   Path to output directory (default: output/)
```

## Sample Input

### Recruiter CSV (`input/recruiter.csv`)
```csv
name,email,phone,current_company,title,location,skills,linkedin
Alice Johnson,alice.johnson@email.com,+1-555-123-4567,Acme Corp,Senior Software Engineer,"San Francisco, CA","Python, Machine Learning, AWS, Docker",https://linkedin.com/in/alicejohnson
Bob Smith,bob.smith@gmail.com,(555) 987-6543,Beta Inc,Data Scientist,"New York, NY","Python, R, SQL, TensorFlow, Data Analysis",https://linkedin.com/in/bobsmith
```

### GitHub JSON (`input/github.json`)
```json
[
  {
    "login": "alicejohnson",
    "name": "Alice Johnson",
    "email": "alice.johnson@email.com",
    "bio": "Senior Software Engineer | Open Source Enthusiast",
    "location": "San Francisco, CA",
    "repos": [
      { "name": "ml-pipeline", "language": "Python", "stargazers_count": 156 }
    ]
  }
]
```

### Resume text (`input/resume.txt`)
A plain-text résumé with structured sections (EXPERIENCE, EDUCATION, SKILLS, etc.).

## Sample Output

### Default output (excerpt):
```json
[
  {
    "candidate_id": "cand_a1b2c3d4e5f6",
    "full_name": "Alice Johnson",
    "emails": ["alice.johnson@email.com", "a.johnson@acme.com"],
    "phones": ["+15551234567"],
    "location": { "city": "San Francisco", "region": "CA", "country": "US" },
    "links": {
      "linkedin": "https://linkedin.com/in/alicejohnson",
      "github": "https://github.com/alicejohnson",
      "portfolio": "https://alicejohnson.dev"
    },
    "headline": "Senior Software Engineer with 8 years of experience...",
    "years_experience": 8,
    "skills": [
      { "name": "Python", "confidence": 1.0, "sources": ["resume", "recruiter_csv", "github"] },
      { "name": "Machine Learning", "confidence": 1.0, "sources": ["resume", "recruiter_csv"] }
    ],
    "experience": [
      {
        "company": "Acme Corp",
        "title": "Senior Software Engineer",
        "start": "2020-01",
        "end": null,
        "summary": "Led development of ML inference platform..."
      }
    ],
    "education": [
      { "institution": "Stanford University", "degree": "M.S. Computer Science", "field": "Computer Science", "end_year": 2015 }
    ],
    "provenance": [
      { "field": "full_name", "source": "resume", "method": "priority" },
      { "field": "emails", "source": "resume", "method": "merged" }
    ],
    "overall_confidence": 0.92
  }
]
```

## Configuration

The `config.json` file controls output shaping without code changes:

```json
{
  "fields": [
    { "path": "full_name", "type": "string", "required": true },
    { "path": "primary_email", "from": "emails[0]", "type": "string", "required": true },
    { "path": "phone", "from": "phones[0]", "type": "string", "normalize": "E164" },
    { "path": "skills", "from": "skills[].name", "type": "string[]", "normalize": "canonical" }
  ],
  "include_confidence": true,
  "include_provenance": true,
  "on_missing": "null"
}
```

### Configuration options:

| Key | Type | Description |
|-----|------|-------------|
| `fields` | array | List of field definitions for projection |
| `fields[].path` | string | Output field name |
| `fields[].from` | string | Source path in canonical profile (supports dot-notation, `[0]`, `[].key`) |
| `fields[].required` | boolean | If true, field is mandatory |
| `include_confidence` | boolean | Include `overall_confidence` in output |
| `include_provenance` | boolean | Include `provenance` array in output |
| `on_missing` | string | `"null"` (default), `"omit"`, or `"error"` |

## Design Decisions

### 1. Pipeline Architecture
The transformer follows a **6-stage pipeline**: Extract → Normalize → Merge → Validate → Project → Output. Each stage is a pure function operating on a list of dicts, making the system easy to test, debug, and extend.

### 2. Union-Find for Candidate Matching
Candidates are matched using a **union-find (disjoint set)** algorithm. Two records merge if they share an email OR have the same name (case-insensitive). The union-find handles **transitive merges**: if A shares email with B, and B shares name with C, all three merge into one profile. This is O(n·α(n)) ≈ O(n).

### 3. Source Priority for Conflict Resolution
Scalar fields use **priority-based resolution**: Resume (3) > Recruiter CSV (2) > GitHub (1). Self-reported resume data is the most authoritative. List fields (emails, skills) are **unioned** across all sources rather than picking a winner.

### 4. Deterministic Candidate IDs
Candidate IDs are generated using SHA-256 hashing of sorted, lowercased emails + name. This ensures **same inputs → same ID** across runs, which is critical for idempotent pipelines.

### 5. Confidence Scoring
Overall confidence = 40% source reliability + 40% field completeness + 20% cross-source corroboration. Skills also carry per-skill confidence based on how many sources confirm them.

### 6. Separation of Canonical Record and Projection
The internal canonical record is **never modified** by the projection layer. The projector creates a **new output dict** by selecting/renaming fields from the canonical profile. This clean separation means the engine is reusable with any config.

### 7. Regex-Based Resume Parsing
Rather than using ML/NLP for resume parsing (which would be overkill for this scope), the system uses **structured regex heuristics** that work reliably on conventionally formatted résumés. It gracefully degrades for unconventional formats.

## Edge Cases Handled

1. **Duplicate candidates across sources** — Alice appears in CSV, GitHub, and resume with different emails → all three are merged via union-find matching.

2. **Invalid/garbage rows** — CSV rows with missing name+email, or malformed JSON objects, are silently skipped without crashing.

3. **Phone format variations** — `+1-555-123-4567`, `(555) 123-4567`, `555.123.4567` all normalize to `+15551234567`.

4. **Skill aliases** — `"ML"`, `"machine learning"`, `"Machine Learning"` all canonicalize to `"Machine Learning"`. `"k8s"` → `"Kubernetes"`, `"Amazon Web Services"` → `"AWS"`.

5. **Missing source files** — If a source file is missing or unreadable, the pipeline continues with remaining sources. Empty input produces empty output gracefully.

6. **International phone numbers** — UK numbers (`+44 20 7946 0958`) are correctly normalized via the `phonenumbers` library.

7. **Transitive merge chains** — If A shares email with B, and B shares name with C, all three are correctly grouped and merged.

## Assumptions

1. **Email is the primary match key** — Two records with the same email are assumed to be the same person.
2. **Name matching is exact** (case-insensitive) — "Alice Johnson" ≠ "A. Johnson". Fuzzy matching is deliberately omitted to avoid false positives.
3. **Resume format** — Résumés follow conventional section headers (EXPERIENCE, EDUCATION, SKILLS). Highly creative layouts may not parse fully.
4. **Phone default region** — Phone numbers without a country code are assumed to be US (+1).
5. **GitHub repos → skills** — Repository programming languages are treated as inferred skills with lower confidence than self-reported skills.
6. **Single run, no persistence** — The tool is stateless; each run processes all inputs fresh. No database is used.

## Running Tests

```bash
# Run all tests
pytest tests/ -v

# Run specific test file
pytest tests/test_merger.py -v
pytest tests/test_validator.py -v
pytest tests/test_normalizer.py -v

# Run with coverage (install pytest-cov first)
pip install pytest-cov
pytest tests/ -v --cov=src --cov-report=term-missing
```

---

*Built with ❤️ for the Eightfold Engineering Intern Assignment*
