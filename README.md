# TravelGo — Cloud Travel Booking Platform

A full-stack travel booking web application built with **Python Flask**, **HTML/CSS/JavaScript** (inline inside `templates/`), and **AWS Boto3** (**Amazon EC2**, **Amazon DynamoDB**, **Amazon SNS**, and **AWS IAM**).

## Features
- Reserve **Buses**, **Trains**, **Flights**, and **Hotels** from one responsive interface.
- **Interactive Bus Seat Picker** (`2+2` layout, 32 seats) with DynamoDB-backed double-book prevention.
- **Hotel Luxury & Budget Filtering** with check-in/check-out night calculations.
- **Booking Summary & Dashboard** with printable receipts, activity history (`TravelGo_History`), and one-click cancellation.
- **Real-Time Email Alerts** via **Amazon SNS** for booking confirmations and cancellations.
- **IAM Role Authentication** on **Amazon EC2** (zero hardcoded AWS keys).

## Folder Structure
```text
├── app.py                     # Flask backend + Boto3 DynamoDB & SNS integration
├── requirements.txt           # Python package dependencies
├── PROJECT_DOCUMENTATION.md   # Full architecture, DynamoDB console setup, IAM & EC2 guide
├── README.md                  # Quick-start overview
└── templates/                 # All HTML, CSS, and JS files (no static/ folder)
    ├── base.html
    ├── index.html
    ├── register.html
    ├── login.html
    ├── search.html
    ├── booking_summary.html
    └── dashboard.html
```

## Quick Start
1. Create the 3 DynamoDB tables (`TravelGo_Users`, `TravelGo_Bookings`, `TravelGo_History`), an SNS Topic, and an EC2 IAM Role — see [PROJECT_DOCUMENTATION.md](PROJECT_DOCUMENTATION.md) for step-by-step AWS Console instructions.
2. Install dependencies and run on EC2:
   ```bash
   pip install -r requirements.txt
   export AWS_REGION="us-east-1"
   export SNS_TOPIC_ARN="arn:aws:sns:us-east-1:<ACCOUNT_ID>:TravelGo-Notifications"
   python3 app.py
   ```
3. Open `http://<EC2-PUBLIC-IP>:5000` (or `http://localhost:5000` with `STORAGE_MODE=local` for offline UI testing).
