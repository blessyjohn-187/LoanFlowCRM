# LoanFlow CRM

A beginner-friendly Flask + SQLite demo CRM for a loan sales and call-centre workflow.

## Features
- Admin and staff login with password hashing
- Admin dashboard and mobile-responsive Admin view
- Lead creation, search, staff assignment and CSV import
- Employee account creation and access activation/deactivation
- Staff call logging, call status, remarks and follow-up dates
- Call history and follow-up list
- Customer document upload and Admin verification/rejection
- Bank/loan scheme management
- Loan application tracking and status updates
- Staff and application summary reports

## Requirements
- Python 3.10 or later
- Internet connection for Bootstrap styling (CDN)

## Run on Windows
1. Extract the ZIP file.
2. Open the extracted `LoanFlowCRM_Complete` folder in VS Code.
3. Open Terminal > New Terminal.
4. Run:

```powershell
python -m venv venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

5. Visit http://127.0.0.1:5000

## Demo logins
- Admin: `admin@loancrm.com` / `Admin@123`
- Staff: `staff@loancrm.com` / `Staff@123`

Change demo passwords before using this outside a local assessment demo.

## CSV lead import
Use a CSV file with these headings:
`customer_name,phone,email,loan_type,loan_amount`

Example:
```csv
customer_name,phone,email,loan_type,loan_amount
Anu Thomas,9876543210,anu@example.com,Personal Loan,150000
Rahul Kumar,9876543211,rahul@example.com,Home Loan,2500000
```

## Important notes
- Use dummy customer data only for the assessment.
- Uploaded files are stored in `uploads/`.
- SQLite is suitable for a local demo. For deployment, configure persistent storage or migrate to a managed database.
- Set a strong `SECRET_KEY` environment variable before deployment. Do not use the development fallback secret publicly.
- This is an assessment prototype, not a production banking system. It does not connect to banks, credit bureaus, payment systems, or real loan approval services.
- Add CSRF protection, audit logs, stronger validation, file scanning, HTTPS and production server configuration before real-world use.
