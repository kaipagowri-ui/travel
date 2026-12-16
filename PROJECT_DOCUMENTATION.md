# TravelGo — Full-Stack Cloud Travel Booking Platform

## 1. Project Overview

**TravelGo** is a full-stack, cloud-native travel booking web application built with **Python Flask**, **HTML/CSS/JavaScript**, and **AWS Boto3**. From one unified interface, users can register, log in, search for **buses, trains, flights, and hotels**, pick interactive bus seats, filter hotels by **Luxury** or **Budget**, review detailed booking summaries, view activity history, and cancel reservations.

### Core Capabilities
- **Unified Multi-Modal Search**: Search Buses, Trains, Flights, and Hotels from a single responsive interface.
- **Interactive Bus Seat Selection**: Visual `2+2` coach seat map (`1A`–`8D`, 32 seats) with real-time occupied seat checking against DynamoDB so booked seats cannot be double-booked.
- **Hotel Tier Filtering**: Filter stays effortlessly between **Luxury** resorts and **Budget** stays with check-in/check-out night calculations.
- **Booking Summaries & Receipts**: Review itemized fare breakdowns before confirming, view printable booking summaries, and manage active/cancelled reservations.
- **Real-Time Email Notifications (Amazon SNS)**: Dispatches confirmation and cancellation emails automatically via Amazon SNS with `user_email` message attributes.
- **Secure Cloud Access (AWS IAM Role)**: Runs on Amazon EC2 using an attached IAM Instance Profile — zero hardcoded AWS credentials in code.

---

## 2. Cloud Architecture

```
+-----------------------+         HTTP / HTTPS         +----------------------------------+
|   User Web Browser    | <--------------------------> |  Amazon EC2 Instance (Port 5000) |
| (HTML / CSS / JS UI)  |                              |  Python Flask + Gunicorn + Boto3 |
+-----------------------+                              +----------------+-----------------+
                                                                        |
                                                       Authenticates via Attached
                                                          AWS IAM Role (EC2)
                                                                        |
                                            +---------------------------+---------------------------+
                                            |                                                       |
                                            v                                                       v
                            +-------------------------------+                       +-------------------------------+
                            |       Amazon DynamoDB         |                       |          Amazon SNS           |
                            |  1. TravelGo_Users            |                       |  Topic: TravelGo-Notifications|
                            |  2. TravelGo_Bookings         |                       |  Real-time Booking & Cancel   |
                            |  3. TravelGo_History          |                       |  Email Alerts                 |
                            +-------------------------------+                       +-------------------------------+
```

---

## 3. Folder Structure

All HTML templates, embedded CSS, and embedded JavaScript reside inside `templates/`, and all Python backend logic resides in `app.py` (no separate `static/` folder):

```text
travelgo/
├── app.py                     # Complete Flask backend + Boto3 DynamoDB & SNS logic
├── requirements.txt           # Python dependencies (Flask, boto3, Werkzeug, gunicorn, python-dotenv)
├── README.md                  # Quick-start guide
├── PROJECT_DOCUMENTATION.md   # Complete documentation & AWS setup guide
└── templates/                 # All frontend HTML files (with inline CSS & JS)
    ├── base.html              # Shared layout, navbar, alerts, responsive CSS design system
    ├── index.html             # Landing page & 4-tab unified search interface
    ├── register.html          # User registration page
    ├── login.html             # User login page
    ├── search.html            # Search results, bus seat picker modal, hotel Luxury/Budget filters
    ├── booking_summary.html   # Checkout summary preview & confirmed/cancelled receipt view
    └── dashboard.html         # User bookings & chronological activity history dashboard
```

---

## 4. DynamoDB Database Design

TravelGo uses **3 dedicated Amazon DynamoDB tables** with simple, beginner-friendly Partition Keys connected to `app.py` via Boto3.

### Table 1: `TravelGo_Users`
Stores registered user accounts and hashed passwords.
- **Partition Key:** `email` (`String`)
- **Attributes:**
  - `email` (String, PK) — Normalized lowercase user email
  - `user_id` (String) — Unique user identifier (e.g., `USR-A1B2C3D4`)
  - `full_name` (String) — Traveler's full name
  - `phone` (String) — Contact phone number
  - `password_hash` (String) — PBKDF2/scrypt hash via `werkzeug.security`
  - `created_at` (String) — UTC timestamp

### Table 2: `TravelGo_Bookings`
Stores all bus, train, flight, and hotel reservations.
- **Partition Key:** `booking_id` (`String`)
- **Attributes:**
  - `booking_id` (String, PK) — e.g., `TG-BUS-9F3A12BC`
  - `user_email` (String) — Owner's email
  - `passenger_name` (String) — Primary traveler/guest name
  - `contact_phone` (String) — Contact phone
  - `travel_type` (String) — `bus` | `train` | `flight` | `hotel`
  - `item_id` (String) — Catalog option ID (e.g., `BUS-101`, `HTL-401`)
  - `provider_name` (String) — Carrier or hotel brand
  - `title` (String) — Route or hotel title
  - `origin` (String) — Departure city
  - `destination` (String) — Arrival or hotel city
  - `departure_time` / `arrival_time` (String)
  - `travel_date` (String) — `YYYY-MM-DD`
  - `checkout_date` (String) — For hotels
  - `nights` (Number) — Stay duration for hotels
  - `passengers_or_guests` (Number)
  - `selected_seats` (List of Strings) — e.g., `["2A", "2B"]` for buses
  - `selection_label` (String) — Readable summary of seats/cabin/room
  - `hotel_tier` (String) — `luxury` | `budget` | `standard`
  - `subtotal` / `taxes` / `total_amount` (Number / Decimal)
  - `status` (String) — `CONFIRMED` | `CANCELLED`
  - `created_at` / `updated_at` (String)

### Table 3: `TravelGo_History`
Stores an immutable audit trail of every booking creation and cancellation event.
- **Partition Key:** `history_id` (`String`)
- **Attributes:**
  - `history_id` (String, PK) — e.g., `HIS-7C4E91AB02`
  - `booking_id` (String) — Related booking ID
  - `user_email` (String) — Owner's email
  - `action` (String) — `BOOKING_CREATED` | `BOOKING_CANCELLED`
  - `travel_type` (String) — `bus` | `train` | `flight` | `hotel`
  - `summary` (String) — Human-readable event description
  - `amount` (Number / Decimal) — Total transaction amount
  - `timestamp` (String) — UTC timestamp

---

### How to Create the DynamoDB Tables Manually in AWS Console

Repeat these steps in the **AWS Management Console** (make sure your region matches `AWS_REGION`, e.g., `us-east-1`):

1. Open the **Amazon DynamoDB** console and click **Tables** in the left navigation.
2. Click **Create table**.
3. Create **Table 1**:
   - **Table name:** `TravelGo_Users`
   - **Partition key:** `email` — Type: **String**
   - **Sort key:** Leave blank
   - **Table settings:** Choose **Default settings** (or **Customize settings** -> **On-demand** capacity mode for pay-per-request).
   - Click **Create table**.
4. Create **Table 2**:
   - **Table name:** `TravelGo_Bookings`
   - **Partition key:** `booking_id` — Type: **String**
   - **Sort key:** Leave blank
   - **Table settings:** Default / On-demand.
   - Click **Create table**.
5. Create **Table 3**:
   - **Table name:** `TravelGo_History`
   - **Partition key:** `history_id` — Type: **String**
   - **Sort key:** Leave blank
   - **Table settings:** Default / On-demand.
   - Click **Create table**.
6. Wait until all 3 tables show status **Active**.

### How `app.py` Connects via Boto3
In `app.py`, Boto3 initializes the DynamoDB resource using the EC2 IAM Role automatically:
```python
_dynamodb_resource = boto3.resource("dynamodb", region_name=AWS_REGION)
```
All floating-point amounts are converted to `Decimal` before writes (`to_dynamo_safe`) and converted back for JSON/Jinja2 rendering (`from_dynamo_safe`).

---

## 5. Amazon SNS Setup (Email Notifications)

1. Open the **Amazon SNS** console in the same AWS region (e.g., `us-east-1`).
2. Go to **Topics** -> click **Create topic**.
3. Select **Standard** type, enter **Name:** `TravelGo-Notifications`, and click **Create topic**.
4. Copy the **Topic ARN** (example: `arn:aws:sns:us-east-1:123456789012:TravelGo-Notifications`).
5. **Testing Subscriptions:**
   - **Automatic per-user subscription:** When a user registers on `/register`, `app.py` automatically calls `sns.subscribe(...)` with a `FilterPolicy` (`{"user_email": [email]}`) so each user must click **Confirm subscription** in their inbox once, and will only receive their own booking/cancellation alerts.
   - **Manual admin/demo subscription:** In AWS Console under your topic, click **Create subscription** -> Protocol: **Email** -> Endpoint: your test email -> confirm the AWS email in your inbox. (Subscribers without a filter policy receive all topic messages.)

---

## 6. AWS IAM Role Setup (EC2 Security)

Never store `AWS_ACCESS_KEY_ID` or `AWS_SECRET_ACCESS_KEY` inside `app.py`. Instead, attach an IAM Role to your EC2 instance.

1. Open the **IAM** console -> **Policies** -> **Create policy** -> **JSON** tab.
2. Paste this least-privilege policy (replace `<REGION>`, `<ACCOUNT_ID>`, and `<TOPIC_NAME>` with your values):
   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Sid": "TravelGoDynamoDBAccess",
         "Effect": "Allow",
         "Action": [
           "dynamodb:GetItem",
           "dynamodb:PutItem",
           "dynamodb:UpdateItem",
           "dynamodb:Scan",
           "dynamodb:Query"
         ],
         "Resource": [
           "arn:aws:dynamodb:<REGION>:<ACCOUNT_ID>:table/TravelGo_Users",
           "arn:aws:dynamodb:<REGION>:<ACCOUNT_ID>:table/TravelGo_Bookings",
           "arn:aws:dynamodb:<REGION>:<ACCOUNT_ID>:table/TravelGo_History"
         ]
       },
       {
         "Sid": "TravelGoSNSPublishAndSubscribe",
         "Effect": "Allow",
         "Action": [
           "sns:Publish",
           "sns:Subscribe"
         ],
         "Resource": "arn:aws:sns:<REGION>:<ACCOUNT_ID>:<TOPIC_NAME>"
       }
     ]
   }
   ```
3. Name the policy `TravelGo-App-Policy` and click **Create policy**.
4. Go to **Roles** -> **Create role**:
   - **Trusted entity type:** AWS service
   - **Use case:** **EC2**
   - Attach `TravelGo-App-Policy`
   - Name the role `TravelGo-EC2-Role` and click **Create role**.

---

## 7. Amazon EC2 Deployment Guide

### Step 1: Launch EC2 Instance
1. Open **Amazon EC2** console -> **Launch instance**.
2. Choose **Amazon Linux 2023** (or **Ubuntu 24.04 LTS**), instance type `t2.micro` or `t3.micro` (Free Tier eligible).
3. Configure **Security Group** inbound rules:
   - `SSH` (Port `22`) — Your IP
   - `Custom TCP` (Port `5000`) — `0.0.0.0/0` (for Flask testing)
   - `HTTP` (Port `80`) — `0.0.0.0/0` (optional if proxying with Nginx)
4. Under **Advanced details** -> **IAM instance profile**, select `TravelGo-EC2-Role` (or attach it afterward via *Actions -> Security -> Modify IAM role*).
5. Launch and SSH into your instance.

### Step 2: Install Dependencies & Configure Environment
On **Amazon Linux 2023**:
```bash
sudo dnf update -y
sudo dnf install -y python3 python3-pip git
```
On **Ubuntu 24.04**:
```bash
sudo apt update && sudo apt install -y python3 python3-pip python3-venv git
```

Upload or clone your project files into `~/travelgo`, then run:
```bash
cd ~/travelgo
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Set environment variables (replace the SNS ARN and secret key with your values):
```bash
export AWS_REGION="us-east-1"
export SNS_TOPIC_ARN="arn:aws:sns:us-east-1:123456789012:TravelGo-Notifications"
export FLASK_SECRET_KEY="replace-with-a-strong-random-string"
export STORAGE_MODE="aws"
```

### Step 3: Run the Application
For development/classroom testing:
```bash
python3 app.py
```
For production-style serving with Gunicorn:
```bash
gunicorn --bind 0.0.0.0:5000 --workers 2 app:app
```
Open `http://<EC2-PUBLIC-IP>:5000` in your browser.

### Optional: Local Offline Testing (Without AWS)
If students want to test the UI on a laptop before setting up AWS tables, set `STORAGE_MODE=local`:
```bash
export STORAGE_MODE="local"   # PowerShell: $env:STORAGE_MODE="local"
python app.py
```
*(In `local` mode, data is kept in memory and SNS emails are simulated in the terminal log. Always switch back to `STORAGE_MODE=aws` on EC2.)*

---

## 8. End-to-End Verification & Testing Flow

Follow this checklist after deploying to EC2 to verify all requirements:

1. **Health Check:** Visit `http://<EC2-PUBLIC-IP>:5000/health` and confirm JSON shows `"status": "healthy"`, `"storage_mode": "aws"`, and `"sns_configured": true`.
2. **User Registration & SNS Opt-In:** Register a new account at `/register`. Check DynamoDB `TravelGo_Users` for the new item and confirm the AWS SNS subscription email in your inbox.
3. **Login:** Log out and log back in at `/login` to verify password hashing and session persistence.
4. **Bus Seat Selection & Double-Booking Prevention:**
   - Search **Buses** (`New York` -> `Boston`).
   - Click **Pick Bus Seats**, choose seats `1A` and `1B`, and confirm on the Booking Summary page.
   - Search the exact same bus and date again — verify seats `1A` and `1B` now appear **Booked (disabled)** in red.
5. **Hotel Luxury vs. Budget Filtering:**
   - Search **Hotels** (`New York` or `Miami`).
   - Toggle the **Luxury** and **Budget** filter pills and reserve a stay with check-in/check-out dates.
6. **Trains & Flights:** Reserve a Train (`Business`/`First Class`) and a Flight (`Economy`/`Business`) and confirm totals include the 8% tax/fee.
7. **DynamoDB & SNS Verification:**
   - Verify confirmed records in `TravelGo_Bookings` and `BOOKING_CREATED` events in `TravelGo_History`.
   - Verify real-time confirmation emails arrived from Amazon SNS.
8. **Booking Cancellation:**
   - Open `/dashboard` -> **My Bookings** -> click **Cancel** on the bus booking.
   - Verify status updates to `CANCELLED` in `TravelGo_Bookings`, a `BOOKING_CANCELLED` row appears in **Activity History** (`TravelGo_History`), a cancellation email arrives via Amazon SNS, and seats `1A`/`1B` are available again on `/search`.
