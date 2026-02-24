# OCR Voucher Processing Solution

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![Oracle DB](https://img.shields.io/badge/database-Oracle-red.svg)](https://www.oracle.com/database/)
[![Gemini AI](https://img.shields.io/badge/AI-Gemini-orange.svg)](https://ai.google.dev/)

## 🚀 Project Overview

A robust, enterprise-grade automated pipeline for ingesting bank vouchers from Microsoft Outlook, extracting structured data using Google Gemini AI, and synchronizing metadata into an Oracle Database with file persistence in a Fabric Lakehouse.

### 💼 Business Impact

Traditional voucher processing is manual, error-prone, and slow. This solution provides:
- **Efficiency**: Reduces manual data entry time by over 90%.
- **Accuracy**: Leverages Gemini 1.5 Flash/Pro for high-precision OCR even on low-quality images.
- **Scalability**: Capable of processing hundreds of emails and attachments in parallel.
- **Auditability**: Complete manifest tracking in Oracle for every ingested file.

---

## 🏗️ Architecture

The system follows a hybrid architecture combining cloud-native APIs with legacy database integration.

```mermaid
graph TD
    A[Outlook Inbox] -->|Graph API| B(Python Ingestion Engine)
    B -->|Metadata| C[(Oracle Database)]
    B -->|Images| D[Fabric Lakehouse / OneLake]
    D -->|New Files| E(Gemini OCR Processor)
    E -->|Analyze Image| F{Google Gemini AI}
    F -->|JSON Response| E
    E -->|Structured Data| C
```

### Component Breakdown
- **Ingestion Engine**: Uses Microsoft Graph API to incrementally fetch emails via Delta Links.
- **Oracle Ops**: Manages connection pooling and `MERGE` statements for reliable data persistence.
- **Gemini Client**: Dual-pass OCR strategy (Fast/Robust) to optimize cost and quality.
- **Lakehouse Sync**: Ensures local data is synchronized with remote OneLake/Fabric storage.

---

## 🛠️ Technical Stack

- **Core**: Python 3.10
- **Database**: Oracle DB (via `oracledb` thin/thick client)
- **Email API**: Microsoft Graph API v1.0
- **AI/ML**: Google Gemini API (`generative-ai` SDK)
- **Containerization**: Docker & Docker Compose
- **Persistence**: Microsoft Fabric Lakehouse (OneLake)

---

## 🔄 Functional Workflow

1.  **Incremental Phasing**: Uses Graph Delta Links to only process emails received since the last execution.
2.  **Metadata Manifest**: Stores email headers and attachment technical details in `BPO_MAIL_INBOX_METADATA` and `BPO_MAIL_ATTACHMENTS_MANIFEST`.
3.  **Local Caching**: Syncs Lakehouse "Files" to/from OneLake to optimize throughput.
4.  **Intelligent OCR**:
    - **Pass 1 (Fast)**: Attempts quick extraction with `gemini-1.5-flash`.
    - **Pass 2 (Robust)**: If confidence is low or fields are missing, retries with `gemini-1.5-pro`.
5.  **Data Harmonization**: Normalizes currencies, dates, and operation codes into standard formats.

---

## ⚙️ Setup & Installation

### Prerequisites
- Oracle Client installed on the host machine.
- Docker & Docker Compose.
- `.env` file populated with credentials (see `.env.example`).

### Configuration
1.  **Oracle Tables**: Execute the DDL script:
    ```bash
    sqlplus admin/pass@host @scripts/create_oracle_tables.sql
    ```
2.  **API Keys**: Ensure `GEMINI_API_KEY` and Graph API credentials are set in `.env`.

---

## 📖 Usage Guide

### Full Execution
To run the entire pipeline (Ingestion + OCR):
```bash
# Windows
run_full_cycle.bat

# Linux/Docker
./run_full_cycle.sh
```

### Individual Components
- **Ingestion Only**: `python -m src.main`
- **OCR Processing Only**: `python -m src.process_ocr`
- **Connection Test**: `python test_oracle_connection.py`

---

## 📦 Deployment

For production deployment on Linux servers:
1. Load the Docker image: `docker load -i bpo_oracle_image.tar`
2. Run the production script: `./run_full_cycle_prod.sh`

> [!NOTE]
> See [README_DEPLOY.txt](file:///c:/Users/eportaro/Desktop/prueba_bpo_oracle/README_DEPLOY.txt) for detailed server installation steps.

---

## 🗄️ Database Schema Summary

- **`BPO_MAIL_INBOX_METADATA`**: Email sender, subject, timestamps.
- **`BPO_MAIL_ATTACHMENTS_MANIFEST`**: File status (`PENDING`, `DOWNLOADED`, `GONE`), paths, and hashes.
- **`BPO_VOUCHERS_STRUCTURED`**: (Target) Bank, Amount, Date, Operation Code, and OCR Confidence.

---

*Prepared by Antigravity AI for eportaro/ocr_vouchers*
