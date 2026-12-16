"""
TravelGo - Full-Stack Cloud Travel Booking Platform
Backend built with Python Flask and AWS Boto3 (DynamoDB, SNS, IAM Role, EC2).
"""

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import logging
import os
import uuid
from functools import wraps

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv
from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

# Load optional .env file for local configuration (on EC2, env vars or IAM role are used)
load_dotenv()

# ---------------------------------------------------------------------------
# Application & AWS Configuration
# ---------------------------------------------------------------------------
app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "travelgo-cloud-secret-key-2026")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("travelgo")

AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "").strip()

# DynamoDB Table Names
USERS_TABLE_NAME = os.environ.get("DYNAMODB_USERS_TABLE", "TravelGo_Users")
BOOKINGS_TABLE_NAME = os.environ.get("DYNAMODB_BOOKINGS_TABLE", "TravelGo_Bookings")
HISTORY_TABLE_NAME = os.environ.get("DYNAMODB_HISTORY_TABLE", "TravelGo_History")

# Storage mode: "aws" (default for EC2/IAM + DynamoDB + SNS) or "local" (in-memory dev testing)
STORAGE_MODE = os.environ.get("STORAGE_MODE", "aws").strip().lower()

# Service Fee / Tax Rate (8%)
TAX_RATE = Decimal("0.08")

# Local in-memory store used ONLY when STORAGE_MODE="local"
_LOCAL_DB = {
    "users": {},
    "bookings": {},
    "history": [],
}

# Lazy-initialized Boto3 clients/resources (uses EC2 IAM Role automatically)
_dynamodb_resource = None
_sns_client = None


def get_dynamodb_resource():
    """Return a cached Boto3 DynamoDB resource authenticated via IAM Role / env."""
    global _dynamodb_resource
    if _dynamodb_resource is None:
        _dynamodb_resource = boto3.resource("dynamodb", region_name=AWS_REGION)
    return _dynamodb_resource


def get_sns_client():
    """Return a cached Boto3 SNS client authenticated via IAM Role / env."""
    global _sns_client
    if _sns_client is None:
        _sns_client = boto3.client("sns", region_name=AWS_REGION)
    return _sns_client


def get_table(table_name):
    """Return a Boto3 DynamoDB Table object."""
    return get_dynamodb_resource().Table(table_name)


# ---------------------------------------------------------------------------
# DynamoDB Serialization Helpers
# ---------------------------------------------------------------------------
def to_dynamo_safe(obj):
    """Recursively convert float values to Decimal for DynamoDB compatibility."""
    if isinstance(obj, float):
        return Decimal(str(round(obj, 2)))
    if isinstance(obj, dict):
        return {k: to_dynamo_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [to_dynamo_safe(v) for v in obj]
    return obj


def from_dynamo_safe(obj):
    """Recursively convert Decimal values back to float/int for templates & JSON."""
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    if isinstance(obj, dict):
        return {k: from_dynamo_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [from_dynamo_safe(v) for v in obj]
    return obj


# ---------------------------------------------------------------------------
# Sample Travel Inventory Catalog (Buses, Trains, Flights, Hotels)
# ---------------------------------------------------------------------------
POPULAR_CITIES = [
    "New York",
    "Boston",
    "Washington DC",
    "Chicago",
    "San Francisco",
    "Los Angeles",
    "Miami",
    "Seattle",
    "Austin",
    "Las Vegas",
]

TRAVEL_CATALOG = [
    # ---- BUSES ----
    {
        "item_id": "BUS-101",
        "travel_type": "bus",
        "provider_name": "MetroLine Express",
        "title": "MetroLine Executive Sleeper",
        "origin": "New York",
        "destination": "Boston",
        "departure_time": "07:30 AM",
        "arrival_time": "12:00 PM",
        "duration": "4h 30m",
        "price": 38,
        "rating": 4.7,
        "tier": "standard",
        "amenities": ["Free Wi-Fi", "Power Outlets", "Reclining Seats", "AC"],
        "seat_layout": "2+2",
        "total_seats": 32,
    },
    {
        "item_id": "BUS-102",
        "travel_type": "bus",
        "provider_name": "CloudCoach Premium",
        "title": "CloudCoach Luxury Liner",
        "origin": "New York",
        "destination": "Washington DC",
        "departure_time": "09:15 AM",
        "arrival_time": "01:45 PM",
        "duration": "4h 30m",
        "price": 45,
        "rating": 4.8,
        "tier": "standard",
        "amenities": ["High-Speed Wi-Fi", "USB-C Charging", "Extra Legroom", "Restroom"],
        "seat_layout": "2+2",
        "total_seats": 32,
    },
    {
        "item_id": "BUS-103",
        "travel_type": "bus",
        "provider_name": "Pacific Breeze Coaches",
        "title": "Pacific Coastal Cruiser",
        "origin": "San Francisco",
        "destination": "Los Angeles",
        "departure_time": "08:00 AM",
        "arrival_time": "02:30 PM",
        "duration": "6h 30m",
        "price": 52,
        "rating": 4.6,
        "tier": "standard",
        "amenities": ["Panoramic Windows", "Wi-Fi", "Snacks Included", "AC"],
        "seat_layout": "2+2",
        "total_seats": 32,
    },
    {
        "item_id": "BUS-104",
        "travel_type": "bus",
        "provider_name": "SunBelt Shuttle",
        "title": "SunBelt Night Express",
        "origin": "Los Angeles",
        "destination": "Las Vegas",
        "departure_time": "10:30 PM",
        "arrival_time": "03:45 AM",
        "duration": "5h 15m",
        "price": 34,
        "rating": 4.5,
        "tier": "standard",
        "amenities": ["Sleep Pillows", "Power Outlets", "Wi-Fi", "Luggage Included"],
        "seat_layout": "2+2",
        "total_seats": 32,
    },
    # ---- TRAINS ----
    {
        "item_id": "TRN-201",
        "travel_type": "train",
        "provider_name": "Amtrak Acela",
        "title": "Acela High-Speed 2154",
        "origin": "New York",
        "destination": "Boston",
        "departure_time": "08:00 AM",
        "arrival_time": "11:40 AM",
        "duration": "3h 40m",
        "price": 98,
        "rating": 4.9,
        "tier": "standard",
        "amenities": ["Quiet Car", "Cafe Car", "5G Wi-Fi", "Wide Seats"],
        "cabin_options": ["Business Class", "First Class (+$55)"],
    },
    {
        "item_id": "TRN-202",
        "travel_type": "train",
        "provider_name": "Northeast Regional",
        "title": "Regional Express 171",
        "origin": "New York",
        "destination": "Washington DC",
        "departure_time": "10:15 AM",
        "arrival_time": "01:35 PM",
        "duration": "3h 20m",
        "price": 74,
        "rating": 4.6,
        "tier": "standard",
        "amenities": ["Free Wi-Fi", "Power Outlets", "Bistro Car", "2 Bags Free"],
        "cabin_options": ["Coach Class", "Business Class (+$35)"],
    },
    {
        "item_id": "TRN-203",
        "travel_type": "train",
        "provider_name": "Coast Starlight Rail",
        "title": "Coast Starlight 14",
        "origin": "San Francisco",
        "destination": "Seattle",
        "departure_time": "09:00 AM",
        "arrival_time": "08:30 PM",
        "duration": "11h 30m",
        "price": 129,
        "rating": 4.8,
        "tier": "standard",
        "amenities": ["Sightseer Lounge", "Dining Car", "Sleeper Option", "Scenic Route"],
        "cabin_options": ["Coach Class", "Roomette Sleeper (+$90)"],
    },
    {
        "item_id": "TRN-204",
        "travel_type": "train",
        "provider_name": "Midwest Rail Link",
        "title": "Lincoln Service 303",
        "origin": "Chicago",
        "destination": "Austin",
        "departure_time": "01:45 PM",
        "arrival_time": "09:15 PM",
        "duration": "7h 30m",
        "price": 86,
        "rating": 4.5,
        "tier": "standard",
        "amenities": ["Wi-Fi", "Cafe Access", "Reclining Seats"],
        "cabin_options": ["Coach Class", "Business Class (+$40)"],
    },
    # ---- FLIGHTS ----
    {
        "item_id": "FLT-301",
        "travel_type": "flight",
        "provider_name": "SkyJet Airways",
        "title": "SkyJet Non-Stop SJ-402",
        "origin": "New York",
        "destination": "Miami",
        "departure_time": "06:45 AM",
        "arrival_time": "09:55 AM",
        "duration": "3h 10m",
        "price": 189,
        "rating": 4.7,
        "tier": "standard",
        "amenities": ["Non-Stop", "Carry-On Included", "In-Flight Entertainment", "Refreshments"],
        "cabin_options": ["Economy", "Premium Economy (+$65)", "Business (+$160)"],
    },
    {
        "item_id": "FLT-302",
        "travel_type": "flight",
        "provider_name": "AeroCloud Airlines",
        "title": "AeroCloud Direct AC-880",
        "origin": "Chicago",
        "destination": "San Francisco",
        "departure_time": "11:20 AM",
        "arrival_time": "01:55 PM",
        "duration": "4h 35m",
        "price": 245,
        "rating": 4.8,
        "tier": "standard",
        "amenities": ["High-Speed Wi-Fi", "Live TV", "Seat Selection", "Meal Service"],
        "cabin_options": ["Economy", "Economy Plus (+$70)", "First Class (+$210)"],
    },
    {
        "item_id": "FLT-303",
        "travel_type": "flight",
        "provider_name": "Horizon Air",
        "title": "Horizon Express HZ-119",
        "origin": "Seattle",
        "destination": "Los Angeles",
        "departure_time": "02:10 PM",
        "arrival_time": "04:50 PM",
        "duration": "2h 40m",
        "price": 154,
        "rating": 4.6,
        "tier": "standard",
        "amenities": ["Non-Stop", "USB Power", "Complimentary Snacks"],
        "cabin_options": ["Economy", "Main Cabin Extra (+$45)", "Business (+$140)"],
    },
    {
        "item_id": "FLT-304",
        "travel_type": "flight",
        "provider_name": "DeltaWing Cloud",
        "title": "DeltaWing Jet DW-705",
        "origin": "New York",
        "destination": "Los Angeles",
        "departure_time": "08:30 AM",
        "arrival_time": "11:45 AM",
        "duration": "6h 15m",
        "price": 299,
        "rating": 4.9,
        "tier": "standard",
        "amenities": ["Flat-Bed Business Option", "Wi-Fi", "Hot Meal", "2 Carry-Ons"],
        "cabin_options": ["Economy", "Comfort+ (+$85)", "Delta One Business (+$290)"],
    },
    # ---- HOTELS (Luxury & Budget) ----
    {
        "item_id": "HTL-401",
        "travel_type": "hotel",
        "provider_name": "The Aurelia Grand",
        "title": "The Aurelia Grand Palace & Spa",
        "origin": "New York",
        "destination": "New York",
        "departure_time": "Check-in 03:00 PM",
        "arrival_time": "Check-out 11:00 AM",
        "duration": "Per Night",
        "price": 320,
        "rating": 4.9,
        "tier": "luxury",
        "amenities": ["5-Star Spa", "Rooftop Infinity Pool", "Breakfast Included", "Concierge"],
        "room_type": "Deluxe King Suite",
    },
    {
        "item_id": "HTL-402",
        "travel_type": "hotel",
        "provider_name": "UrbanNest Pods",
        "title": "UrbanNest Midtown Smart Stay",
        "origin": "New York",
        "destination": "New York",
        "departure_time": "Check-in 02:00 PM",
        "arrival_time": "Check-out 11:00 AM",
        "duration": "Per Night",
        "price": 89,
        "rating": 4.4,
        "tier": "budget",
        "amenities": ["Free Wi-Fi", "24/7 Self Check-In", "Subway Adjacent", "Coffee Bar"],
        "room_type": "Cozy Queen Room",
    },
    {
        "item_id": "HTL-403",
        "travel_type": "hotel",
        "provider_name": "OceanCrest Resorts",
        "title": "OceanCrest Miami Beachfront Resort",
        "origin": "Miami",
        "destination": "Miami",
        "departure_time": "Check-in 03:00 PM",
        "arrival_time": "Check-out 12:00 PM",
        "duration": "Per Night",
        "price": 285,
        "rating": 4.8,
        "tier": "luxury",
        "amenities": ["Private Beach", "Ocean View Balcony", "Fine Dining", "Valet"],
        "room_type": "Oceanfront Suite",
    },
    {
        "item_id": "HTL-404",
        "travel_type": "hotel",
        "provider_name": "PalmWay Inn",
        "title": "PalmWay Budget Boutique Inn",
        "origin": "Miami",
        "destination": "Miami",
        "departure_time": "Check-in 02:00 PM",
        "arrival_time": "Check-out 11:00 AM",
        "duration": "Per Night",
        "price": 75,
        "rating": 4.3,
        "tier": "budget",
        "amenities": ["Outdoor Pool", "Free Parking", "Wi-Fi", "Continental Breakfast"],
        "room_type": "Standard Double Room",
    },
    {
        "item_id": "HTL-405",
        "travel_type": "hotel",
        "provider_name": "HarborView Residences",
        "title": "HarborView Luxury Suites Boston",
        "origin": "Boston",
        "destination": "Boston",
        "departure_time": "Check-in 03:00 PM",
        "arrival_time": "Check-out 11:00 AM",
        "duration": "Per Night",
        "price": 265,
        "rating": 4.9,
        "tier": "luxury",
        "amenities": ["Harbor Panorama", "Fitness Club", "24h Room Service", "Lounge"],
        "room_type": "Executive Harbor Suite",
    },
    {
        "item_id": "HTL-406",
        "travel_type": "hotel",
        "provider_name": "Beacon Budget Stay",
        "title": "Beacon Hill Traveler Hostel & Rooms",
        "origin": "Boston",
        "destination": "Boston",
        "departure_time": "Check-in 02:00 PM",
        "arrival_time": "Check-out 10:30 AM",
        "duration": "Per Night",
        "price": 68,
        "rating": 4.2,
        "tier": "budget",
        "amenities": ["Free Wi-Fi", "Shared Kitchen", "Walkable Downtown", "Lockers"],
        "room_type": "Private Compact Room",
    },
    {
        "item_id": "HTL-407",
        "travel_type": "hotel",
        "provider_name": "Pacific Crown Hotel",
        "title": "Pacific Crown San Francisco Luxury",
        "origin": "San Francisco",
        "destination": "San Francisco",
        "departure_time": "Check-in 03:00 PM",
        "arrival_time": "Check-out 12:00 PM",
        "duration": "Per Night",
        "price": 310,
        "rating": 4.8,
        "tier": "luxury",
        "amenities": ["Bay Views", "Michelin Bistro", "Wellness Spa", "Chauffeur"],
        "room_type": "Skyline Penthouse Junior",
    },
    {
        "item_id": "HTL-408",
        "travel_type": "hotel",
        "provider_name": "BayBridge Lodge",
        "title": "BayBridge Value Express Hotel",
        "origin": "San Francisco",
        "destination": "San Francisco",
        "departure_time": "Check-in 02:00 PM",
        "arrival_time": "Check-out 11:00 AM",
        "duration": "Per Night",
        "price": 84,
        "rating": 4.3,
        "tier": "budget",
        "amenities": ["Free Wi-Fi", "Transit Access", "Complimentary Tea/Coffee"],
        "room_type": "Economy Queen Room",
    },
]


def _generate_dynamic_options(travel_type, origin, destination):
    """
    Generate deterministic realistic travel options when a user searches
    for any custom city pair not explicitly listed in TRAVEL_CATALOG.
    """
    orig = origin.strip().title() or "New York"
    dest = destination.strip().title() or "Boston"
    seed = int(hashlib.md5(f"{travel_type}:{orig}:{dest}".encode()).hexdigest()[:6], 16)

    if travel_type == "bus":
        return [
            {
                "item_id": f"BUS-DYN-{seed % 900 + 100}-A",
                "travel_type": "bus",
                "provider_name": "TravelGo Express Coach",
                "title": f"{orig} - {dest} Morning Direct",
                "origin": orig,
                "destination": dest,
                "departure_time": "08:30 AM",
                "arrival_time": "01:15 PM",
                "duration": "4h 45m",
                "price": 35 + (seed % 25),
                "rating": 4.6,
                "tier": "standard",
                "amenities": ["Free Wi-Fi", "Charging Ports", "AC Sleeper", "Water Bottle"],
                "seat_layout": "2+2",
                "total_seats": 32,
            },
            {
                "item_id": f"BUS-DYN-{seed % 900 + 100}-B",
                "travel_type": "bus",
                "provider_name": "CloudLine Coaches",
                "title": f"{orig} - {dest} Evening Luxury",
                "origin": orig,
                "destination": dest,
                "departure_time": "06:00 PM",
                "arrival_time": "10:30 PM",
                "duration": "4h 30m",
                "price": 46 + (seed % 20),
                "rating": 4.8,
                "tier": "standard",
                "amenities": ["Extra Legroom", "Wi-Fi", "USB-C Power", "Live Tracking"],
                "seat_layout": "2+2",
                "total_seats": 32,
            },
        ]

    if travel_type == "train":
        return [
            {
                "item_id": f"TRN-DYN-{seed % 900 + 100}-A",
                "travel_type": "train",
                "provider_name": "TravelGo Rail Express",
                "title": f"{orig} - {dest} Intercity Superfast",
                "origin": orig,
                "destination": dest,
                "departure_time": "07:45 AM",
                "arrival_time": "11:50 AM",
                "duration": "4h 05m",
                "price": 68 + (seed % 35),
                "rating": 4.7,
                "tier": "standard",
                "amenities": ["Wi-Fi", "Dining Car", "Scenic Windows"],
                "cabin_options": ["Coach Class", "Business Class (+$40)"],
            },
            {
                "item_id": f"TRN-DYN-{seed % 900 + 100}-B",
                "travel_type": "train",
                "provider_name": "SilverBullet Rail",
                "title": f"{orig} - {dest} High-Speed Evening",
                "origin": orig,
                "destination": dest,
                "departure_time": "05:15 PM",
                "arrival_time": "08:45 PM",
                "duration": "3h 30m",
                "price": 89 + (seed % 30),
                "rating": 4.9,
                "tier": "standard",
                "amenities": ["Quiet Coach", "5G Wi-Fi", "Complimentary Tea/Snacks"],
                "cabin_options": ["Coach Class", "First Class (+$60)"],
            },
        ]

    if travel_type == "flight":
        return [
            {
                "item_id": f"FLT-DYN-{seed % 900 + 100}-A",
                "travel_type": "flight",
                "provider_name": "SkyCloud Airlines",
                "title": f"{orig} - {dest} Non-Stop Jet",
                "origin": orig,
                "destination": dest,
                "departure_time": "09:10 AM",
                "arrival_time": "11:45 AM",
                "duration": "2h 35m",
                "price": 159 + (seed % 90),
                "rating": 4.7,
                "tier": "standard",
                "amenities": ["Non-Stop", "Carry-On Free", "In-Flight Wi-Fi"],
                "cabin_options": ["Economy", "Premium Economy (+$60)", "Business (+$150)"],
            },
            {
                "item_id": f"FLT-DYN-{seed % 900 + 100}-B",
                "travel_type": "flight",
                "provider_name": "Apex Air",
                "title": f"{orig} - {dest} Evening Flyer",
                "origin": orig,
                "destination": dest,
                "departure_time": "07:25 PM",
                "arrival_time": "10:05 PM",
                "duration": "2h 40m",
                "price": 185 + (seed % 70),
                "rating": 4.8,
                "tier": "standard",
                "amenities": ["Meal Included", "Extra Legroom Option", "Live Entertainment"],
                "cabin_options": ["Economy", "Comfort+ (+$75)", "First Class (+$195)"],
            },
        ]

    # Hotel dynamic options (always provide both a Luxury and a Budget hotel!)
    city = dest if dest else orig
    return [
        {
            "item_id": f"HTL-DYN-{seed % 900 + 100}-LUX",
            "travel_type": "hotel",
            "provider_name": f"Grand {city} Imperial",
            "title": f"The {city} Grand Imperial & Spa",
            "origin": city,
            "destination": city,
            "departure_time": "Check-in 03:00 PM",
            "arrival_time": "Check-out 11:00 AM",
            "duration": "Per Night",
            "price": 240 + (seed % 95),
            "rating": 4.9,
            "tier": "luxury",
            "amenities": ["5-Star Luxury", "Infinity Pool", "Breakfast Buffet", "Spa & Sauna"],
            "room_type": "Executive Luxury Suite",
        },
        {
            "item_id": f"HTL-DYN-{seed % 900 + 100}-BUD",
            "travel_type": "hotel",
            "provider_name": f"{city} SmartStay",
            "title": f"{city} SmartStay Budget Inn",
            "origin": city,
            "destination": city,
            "departure_time": "Check-in 02:00 PM",
            "arrival_time": "Check-out 11:00 AM",
            "duration": "Per Night",
            "price": 62 + (seed % 32),
            "rating": 4.3,
            "tier": "budget",
            "amenities": ["Budget Friendly", "Free Wi-Fi", "Central Transit", "24/7 Front Desk"],
            "room_type": "Standard Comfort Room",
        },
    ]


def search_catalog(travel_type, origin="", destination="", tier="all"):
    """Filter TRAVEL_CATALOG by type, cities, and hotel tier, with dynamic fallback."""
    t_type = (travel_type or "bus").lower()
    orig_q = (origin or "").strip().lower()
    dest_q = (destination or "").strip().lower()
    tier_q = (tier or "all").strip().lower()

    results = []
    for item in TRAVEL_CATALOG:
        if item["travel_type"] != t_type:
            continue
        if t_type == "hotel":
            city_query = dest_q or orig_q
            if city_query and city_query not in item["destination"].lower():
                continue
            if tier_q in ("luxury", "budget") and item["tier"] != tier_q:
                continue
        else:
            if orig_q and orig_q not in item["origin"].lower():
                continue
            if dest_q and dest_q not in item["destination"].lower():
                continue
        results.append(item)

    # If user searched specific city/route and static catalog had no exact match,
    # synthesize realistic dynamic options so any route works seamlessly.
    if not results and (orig_q or dest_q):
        dynamic_items = _generate_dynamic_options(t_type, origin or destination, destination or origin)
        if t_type == "hotel" and tier_q in ("luxury", "budget"):
            dynamic_items = [d for d in dynamic_items if d["tier"] == tier_q]
        results = dynamic_items

    return results


def get_catalog_item(item_id, origin="", destination=""):
    """Look up a static or dynamically generated catalog item by ID."""
    for item in TRAVEL_CATALOG:
        if item["item_id"] == item_id:
            return item

    # Reconstruct dynamic item if needed
    if item_id.startswith(("BUS-DYN-", "TRN-DYN-", "FLT-DYN-", "HTL-DYN-")):
        prefix_map = {"BUS": "bus", "TRN": "train", "FLT": "flight", "HTL": "hotel"}
        t_type = prefix_map.get(item_id[:3], "bus")
        for dyn in _generate_dynamic_options(t_type, origin, destination):
            if dyn["item_id"] == item_id:
                return dyn
    return None


# ---------------------------------------------------------------------------
# Database Abstraction Layer (DynamoDB via Boto3 or Local Dev Store)
# ---------------------------------------------------------------------------
def db_get_user(email):
    """Fetch a user record from TravelGo_Users by email (Partition Key)."""
    normalized_email = email.strip().lower()
    if STORAGE_MODE == "local":
        return _LOCAL_DB["users"].get(normalized_email)

    table = get_table(USERS_TABLE_NAME)
    resp = table.get_item(Key={"email": normalized_email})
    item = resp.get("Item")
    return from_dynamo_safe(item) if item else None


def db_create_user(user_record):
    """Insert a new user into TravelGo_Users."""
    if STORAGE_MODE == "local":
        _LOCAL_DB["users"][user_record["email"]] = user_record
        return

    table = get_table(USERS_TABLE_NAME)
    table.put_item(Item=to_dynamo_safe(user_record))


def db_create_booking(booking_record):
    """Save a new booking into TravelGo_Bookings."""
    if STORAGE_MODE == "local":
        _LOCAL_DB["bookings"][booking_record["booking_id"]] = booking_record
        return

    table = get_table(BOOKINGS_TABLE_NAME)
    table.put_item(Item=to_dynamo_safe(booking_record))


def db_get_booking(booking_id):
    """Retrieve a single booking from TravelGo_Bookings by booking_id (Partition Key)."""
    if STORAGE_MODE == "local":
        return _LOCAL_DB["bookings"].get(booking_id)

    table = get_table(BOOKINGS_TABLE_NAME)
    resp = table.get_item(Key={"booking_id": booking_id})
    item = resp.get("Item")
    return from_dynamo_safe(item) if item else None


def db_get_user_bookings(user_email):
    """Retrieve all bookings belonging to a user, newest first."""
    normalized_email = user_email.strip().lower()
    if STORAGE_MODE == "local":
        items = [
            b for b in _LOCAL_DB["bookings"].values()
            if b["user_email"] == normalized_email
        ]
    else:
        table = get_table(BOOKINGS_TABLE_NAME)
        resp = table.scan(FilterExpression=Attr("user_email").eq(normalized_email))
        items = [from_dynamo_safe(i) for i in resp.get("Items", [])]

    return sorted(items, key=lambda x: x.get("created_at", ""), reverse=True)


def db_cancel_booking(booking_id, updated_at):
    """Update booking status to CANCELLED in TravelGo_Bookings."""
    if STORAGE_MODE == "local":
        if booking_id in _LOCAL_DB["bookings"]:
            _LOCAL_DB["bookings"][booking_id]["status"] = "CANCELLED"
            _LOCAL_DB["bookings"][booking_id]["updated_at"] = updated_at
        return

    table = get_table(BOOKINGS_TABLE_NAME)
    table.update_item(
        Key={"booking_id": booking_id},
        UpdateExpression="SET #st = :cancelled, updated_at = :ts",
        ExpressionAttributeNames={"#st": "status"},
        ExpressionAttributeValues={":cancelled": "CANCELLED", ":ts": updated_at},
    )


def db_get_booked_bus_seats(item_id, travel_date):
    """Return a sorted list of already-reserved seat labels for a bus on a given date."""
    if STORAGE_MODE == "local":
        bookings = [
            b for b in _LOCAL_DB["bookings"].values()
            if b.get("item_id") == item_id
            and b.get("travel_date") == travel_date
            and b.get("status") == "CONFIRMED"
        ]
    else:
        table = get_table(BOOKINGS_TABLE_NAME)
        resp = table.scan(
            FilterExpression=(
                Attr("item_id").eq(item_id)
                & Attr("travel_date").eq(travel_date)
                & Attr("status").eq("CONFIRMED")
            )
        )
        bookings = [from_dynamo_safe(i) for i in resp.get("Items", [])]

    taken = set()
    for b in bookings:
        for seat in b.get("selected_seats", []):
            taken.add(seat)
    return sorted(taken)


def db_add_history(history_record):
    """Write a booking or cancellation audit event to TravelGo_History."""
    if STORAGE_MODE == "local":
        _LOCAL_DB["history"].append(history_record)
        return

    table = get_table(HISTORY_TABLE_NAME)
    table.put_item(Item=to_dynamo_safe(history_record))


def db_get_user_history(user_email):
    """Retrieve a user's chronological booking history from TravelGo_History."""
    normalized_email = user_email.strip().lower()
    if STORAGE_MODE == "local":
        items = [
            h for h in _LOCAL_DB["history"]
            if h["user_email"] == normalized_email
        ]
    else:
        table = get_table(HISTORY_TABLE_NAME)
        resp = table.scan(FilterExpression=Attr("user_email").eq(normalized_email))
        items = [from_dynamo_safe(i) for i in resp.get("Items", [])]

    return sorted(items, key=lambda x: x.get("timestamp", ""), reverse=True)


# ---------------------------------------------------------------------------
# Amazon SNS Email Notification Helper
# ---------------------------------------------------------------------------
def subscribe_user_to_sns(email):
    """
    Optionally subscribe a newly registered user's email to the SNS topic
    with a FilterPolicy so they receive only their own booking/cancellation emails.
    """
    if STORAGE_MODE == "local" or not SNS_TOPIC_ARN:
        return False

    try:
        sns = get_sns_client()
        sns.subscribe(
            TopicArn=SNS_TOPIC_ARN,
            Protocol="email",
            Endpoint=email,
            Attributes={
                "FilterPolicy": json.dumps({"user_email": [email]})
            },
        )
        logger.info("SNS email subscription requested for %s", email)
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.warning("Could not auto-subscribe %s to SNS: %s", email, exc)
        return False


def send_sns_notification(user_email, subject, message_body):
    """
    Publish a real-time booking or cancellation notification to Amazon SNS.
    Includes MessageAttributes for per-user FilterPolicy delivery.
    Returns (sent: bool, detail: str).
    """
    if STORAGE_MODE == "local":
        logger.info("[LOCAL SNS SIMULATED] To: %s | Subject: %s", user_email, subject)
        return True, "Simulated SNS email logged (local mode)."

    if not SNS_TOPIC_ARN:
        logger.info("SNS_TOPIC_ARN not set; skipping SNS publish for %s", user_email)
        return False, "SNS_TOPIC_ARN not configured; notification skipped."

    try:
        sns = get_sns_client()
        response = sns.publish(
            TopicArn=SNS_TOPIC_ARN,
            Subject=subject[:100],
            Message=message_body,
            MessageAttributes={
                "user_email": {
                    "DataType": "String",
                    "StringValue": user_email,
                }
            },
        )
        msg_id = response.get("MessageId", "unknown")
        logger.info("SNS notification published (MessageId=%s) for %s", msg_id, user_email)
        return True, f"Email notification queued via Amazon SNS (ID: {msg_id})."
    except (BotoCoreError, ClientError) as exc:
        logger.error("Amazon SNS publish error: %s", exc)
        return False, f"SNS notification error: {exc}"


# ---------------------------------------------------------------------------
# Auth Decorator & Utilities
# ---------------------------------------------------------------------------
def login_required(view_func):
    """Redirect unauthenticated users to /login."""
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if "user_email" not in session:
            flash("Please log in to continue with your reservation.", "warning")
            return redirect(url_for("login", next=request.full_path))
        return view_func(*args, **kwargs)

    return wrapped


def generate_seat_grid():
    """Return 32 bus seat labels in a 2+2 layout across 8 rows (1A..8D)."""
    rows = []
    for row_num in range(1, 9):
        rows.append({
            "row": row_num,
            "left": [f"{row_num}A", f"{row_num}B"],
            "right": [f"{row_num}C", f"{row_num}D"],
        })
    return rows


def compute_nights(checkin_str, checkout_str):
    """Calculate positive integer nights between check-in and check-out dates."""
    if not checkin_str or not checkout_str:
        return 1
    try:
        d1 = datetime.strptime(checkin_str, "%Y-%m-%d").date()
        d2 = datetime.strptime(checkout_str, "%Y-%m-%d").date()
        diff = (d2 - d1).days
        return diff if diff > 0 else 1
    except ValueError:
        return 1


def utc_now_iso():
    """Return current UTC ISO-8601 timestamp string."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def default_travel_date():
    """Return today's date in YYYY-MM-DD format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# Flask Routes
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    """Home page with unified Bus/Train/Flight/Hotel search and featured options."""
    featured_hotels = [i for i in TRAVEL_CATALOG if i["travel_type"] == "hotel"][:4]
    featured_routes = [
        i for i in TRAVEL_CATALOG if i["travel_type"] in ("bus", "train", "flight")
    ][:6]
    return render_template(
        "index.html",
        cities=POPULAR_CITIES,
        default_date=default_travel_date(),
        featured_hotels=featured_hotels,
        featured_routes=featured_routes,
        storage_mode=STORAGE_MODE,
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    """Register a new user in TravelGo_Users."""
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not full_name or not email or not password:
            flash("Full name, email, and password are required.", "danger")
            return render_template("register.html")

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("register.html")

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template("register.html")

        try:
            existing = db_get_user(email)
            if existing:
                flash("An account with this email already exists. Please log in.", "warning")
                return redirect(url_for("login"))

            user_record = {
                "email": email,
                "user_id": f"USR-{uuid.uuid4().hex[:8].upper()}",
                "full_name": full_name,
                "phone": phone or "N/A",
                "password_hash": generate_password_hash(password),
                "created_at": utc_now_iso(),
            }
            db_create_user(user_record)
            subscribed = subscribe_user_to_sns(email)

            session["user_email"] = email
            session["user_name"] = full_name
            session["user_phone"] = phone or "N/A"

            if subscribed:
                flash(
                    "Welcome to TravelGo! Check your inbox to confirm Amazon SNS email alerts.",
                    "success",
                )
            else:
                flash("Welcome to TravelGo! Your account has been created.", "success")
            return redirect(url_for("index"))

        except (BotoCoreError, ClientError) as exc:
            logger.error("DynamoDB registration error: %s", exc)
            flash(f"AWS DynamoDB error during registration: {exc}", "danger")

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an existing user against TravelGo_Users."""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        next_url = request.form.get("next") or request.args.get("next")

        if not email or not password:
            flash("Please enter both email and password.", "danger")
            return render_template("login.html")

        try:
            user = db_get_user(email)
            if not user or not check_password_hash(user["password_hash"], password):
                flash("Invalid email or password.", "danger")
                return render_template("login.html")

            session["user_email"] = user["email"]
            session["user_name"] = user["full_name"]
            session["user_phone"] = user.get("phone", "N/A")
            flash(f"Welcome back, {user['full_name']}!", "success")

            if next_url and next_url.startswith("/"):
                return redirect(next_url)
            return redirect(url_for("dashboard"))

        except (BotoCoreError, ClientError) as exc:
            logger.error("DynamoDB login error: %s", exc)
            flash(f"AWS DynamoDB error during login: {exc}", "danger")

    return render_template("login.html")


@app.route("/logout")
def logout():
    """Log out current user."""
    session.clear()
    flash("You have been logged out safely.", "info")
    return redirect(url_for("index"))


@app.route("/search")
def search():
    """Search buses, trains, flights, or hotels (with Luxury/Budget hotel filtering)."""
    travel_type = request.args.get("type", "bus").lower()
    if travel_type not in ("bus", "train", "flight", "hotel"):
        travel_type = "bus"

    origin = request.args.get("origin", "").strip()
    destination = request.args.get("destination", "").strip()
    travel_date = request.args.get("date", default_travel_date()).strip() or default_travel_date()
    checkout_date = request.args.get("checkout_date", "").strip()
    try:
        guests = max(1, int(request.args.get("guests", 1) or 1))
    except ValueError:
        guests = 1
    tier = request.args.get("tier", "all").lower()

    results = search_catalog(travel_type, origin=origin, destination=destination, tier=tier)

    # For bus searches, attach already-booked seats from DynamoDB
    booked_seats_map = {}
    if travel_type == "bus":
        for item in results:
            try:
                booked_seats_map[item["item_id"]] = db_get_booked_bus_seats(
                    item["item_id"], travel_date
                )
            except (BotoCoreError, ClientError) as exc:
                logger.warning("Could not load bus seats for %s: %s", item["item_id"], exc)
                booked_seats_map[item["item_id"]] = []

    return render_template(
        "search.html",
        travel_type=travel_type,
        origin=origin,
        destination=destination,
        travel_date=travel_date,
        checkout_date=checkout_date,
        guests=guests,
        tier=tier,
        results=results,
        cities=POPULAR_CITIES,
        seat_grid=generate_seat_grid(),
        booked_seats_map=booked_seats_map,
    )


@app.route("/api/bus-seats")
def api_bus_seats():
    """Return occupied bus seats for a given bus item_id and date."""
    item_id = request.args.get("item_id", "").strip()
    travel_date = request.args.get("date", default_travel_date()).strip()
    if not item_id:
        return jsonify({"error": "item_id is required", "booked_seats": []}), 400

    try:
        booked = db_get_booked_bus_seats(item_id, travel_date)
        return jsonify({"item_id": item_id, "date": travel_date, "booked_seats": booked})
    except (BotoCoreError, ClientError) as exc:
        logger.error("Error fetching bus seats: %s", exc)
        return jsonify({"error": str(exc), "booked_seats": []}), 500


@app.route("/checkout/<item_id>", methods=["GET", "POST"])
@login_required
def checkout(item_id):
    """
    Review reservation details on the Booking Summary preview page (GET),
    or confirm and persist the booking to DynamoDB + trigger Amazon SNS (POST).
    """
    origin = request.values.get("origin", "").strip()
    destination = request.values.get("destination", "").strip()
    item = get_catalog_item(item_id, origin=origin, destination=destination)

    if not item:
        flash("Selected travel option could not be found.", "danger")
        return redirect(url_for("search"))

    travel_type = item["travel_type"]
    travel_date = request.values.get("date", default_travel_date()).strip() or default_travel_date()
    checkout_date = request.values.get("checkout_date", "").strip()

    # Parse seat / cabin / guest parameters
    raw_seats = request.values.get("seats", "").strip()
    selected_seats = [s.strip().upper() for s in raw_seats.split(",") if s.strip()]
    cabin_choice = request.values.get("cabin", "").strip()

    try:
        guests = max(1, int(request.values.get("guests", 1) or 1))
    except ValueError:
        guests = 1

    if travel_type == "bus" and selected_seats:
        guests = len(selected_seats)

    # Calculate pricing breakdown
    base_unit_price = Decimal(str(item["price"]))
    cabin_surcharge = Decimal("0")
    if cabin_choice and "(+$" in cabin_choice:
        try:
            surcharge_str = cabin_choice.split("(+$")[1].split(")")[0]
            cabin_surcharge = Decimal(surcharge_str)
        except (IndexError, ValueError):
            cabin_surcharge = Decimal("0")

    effective_unit_price = base_unit_price + cabin_surcharge
    nights = compute_nights(travel_date, checkout_date) if travel_type == "hotel" else 1
    quantity = nights if travel_type == "hotel" else guests

    subtotal = effective_unit_price * quantity
    taxes = (subtotal * TAX_RATE).quantize(Decimal("0.01"))
    total_amount = (subtotal + taxes).quantize(Decimal("0.01"))

    # Fetch occupied seats if bus
    booked_seats = []
    if travel_type == "bus":
        try:
            booked_seats = db_get_booked_bus_seats(item_id, travel_date)
        except (BotoCoreError, ClientError):
            booked_seats = []

    if request.method == "POST":
        passenger_name = request.form.get("passenger_name", session.get("user_name", "")).strip()
        contact_phone = request.form.get("contact_phone", session.get("user_phone", "")).strip()
        special_notes = request.form.get("special_notes", "").strip()

        if travel_type == "bus":
            if not selected_seats:
                flash("Please select at least one bus seat before confirming.", "warning")
                return redirect(
                    url_for(
                        "search",
                        type="bus",
                        origin=item["origin"],
                        destination=item["destination"],
                        date=travel_date,
                    )
                )
            conflict_seats = set(selected_seats).intersection(set(booked_seats))
            if conflict_seats:
                flash(
                    f"Seat(s) {', '.join(sorted(conflict_seats))} were just booked. Please pick another seat.",
                    "danger",
                )
                return redirect(
                    url_for(
                        "search",
                        type="bus",
                        origin=item["origin"],
                        destination=item["destination"],
                        date=travel_date,
                    )
                )

        booking_id = f"TG-{travel_type.upper()}-{uuid.uuid4().hex[:8].upper()}"
        now_iso = utc_now_iso()

        if travel_type == "bus":
            selection_label = f"Seats: {', '.join(selected_seats)}"
        elif travel_type == "hotel":
            selection_label = f"{item.get('room_type', 'Standard Room')} ({nights} night{'s' if nights > 1 else ''})"
        else:
            selection_label = cabin_choice or (item.get("cabin_options", ["Standard"])[0])

        booking_record = {
            "booking_id": booking_id,
            "user_email": session["user_email"],
            "passenger_name": passenger_name or session["user_name"],
            "contact_phone": contact_phone or session.get("user_phone", "N/A"),
            "travel_type": travel_type,
            "item_id": item["item_id"],
            "provider_name": item["provider_name"],
            "title": item["title"],
            "origin": item["origin"],
            "destination": item["destination"],
            "departure_time": item["departure_time"],
            "arrival_time": item["arrival_time"],
            "travel_date": travel_date,
            "checkout_date": checkout_date if travel_type == "hotel" else "",
            "nights": nights,
            "passengers_or_guests": guests,
            "selected_seats": selected_seats,
            "selection_label": selection_label,
            "hotel_tier": item.get("tier", "standard"),
            "subtotal": float(subtotal),
            "taxes": float(taxes),
            "total_amount": float(total_amount),
            "special_notes": special_notes,
            "status": "CONFIRMED",
            "created_at": now_iso,
            "updated_at": now_iso,
        }

        history_record = {
            "history_id": f"HIS-{uuid.uuid4().hex[:10].upper()}",
            "booking_id": booking_id,
            "user_email": session["user_email"],
            "action": "BOOKING_CREATED",
            "travel_type": travel_type,
            "summary": f"{item['title']} ({item['origin']} -> {item['destination']}) | {selection_label}",
            "amount": float(total_amount),
            "timestamp": now_iso,
        }

        try:
            db_create_booking(booking_record)
            db_add_history(history_record)
        except (BotoCoreError, ClientError) as exc:
            logger.error("DynamoDB booking write failed: %s", exc)
            flash(f"Could not save booking to DynamoDB: {exc}", "danger")
            return redirect(url_for("search", type=travel_type))

        email_subject = f"TravelGo Booking Confirmed: {booking_id}"
        email_body = (
            f"Hello {booking_record['passenger_name']},\n\n"
            f"Your TravelGo reservation is CONFIRMED!\n\n"
            f"Booking ID: {booking_id}\n"
            f"Service: {travel_type.upper()} - {item['title']} ({item['provider_name']})\n"
            f"Route / Location: {item['origin']} -> {item['destination']}\n"
            f"Travel / Check-in Date: {travel_date}\n"
            f"Selection: {selection_label}\n"
            f"Guests / Passengers: {guests}\n"
            f"Total Paid: ${float(total_amount):.2f}\n\n"
            f"View or manage your booking anytime on your TravelGo Dashboard.\n"
            f"Thank you for traveling with TravelGo!"
        )
        sns_ok, sns_msg = send_sns_notification(session["user_email"], email_subject, email_body)
        flash(f"Booking {booking_id} confirmed! {sns_msg}", "success" if sns_ok else "info")
        return redirect(url_for("booking_summary", booking_id=booking_id))

    # GET -> Render Booking Summary Checkout Preview
    return render_template(
        "booking_summary.html",
        mode="preview",
        item=item,
        travel_type=travel_type,
        travel_date=travel_date,
        checkout_date=checkout_date,
        nights=nights,
        guests=guests,
        selected_seats=selected_seats,
        cabin_choice=cabin_choice or (item.get("cabin_options", [""])[0]),
        subtotal=float(subtotal),
        taxes=float(taxes),
        total_amount=float(total_amount),
        booked_seats=booked_seats,
        seat_grid=generate_seat_grid(),
    )


@app.route("/booking/<booking_id>")
@login_required
def booking_summary(booking_id):
    """Display confirmed or cancelled booking receipt summary."""
    try:
        booking = db_get_booking(booking_id)
    except (BotoCoreError, ClientError) as exc:
        logger.error("Error reading booking %s: %s", booking_id, exc)
        flash(f"AWS DynamoDB error: {exc}", "danger")
        return redirect(url_for("dashboard"))

    if not booking or booking.get("user_email") != session["user_email"]:
        flash("Booking not found or access denied.", "danger")
        return redirect(url_for("dashboard"))

    return render_template("booking_summary.html", mode="receipt", booking=booking)


@app.route("/dashboard")
@login_required
def dashboard():
    """User dashboard displaying all bookings and activity history from DynamoDB."""
    user_email = session["user_email"]
    try:
        bookings = db_get_user_bookings(user_email)
        history = db_get_user_history(user_email)
    except (BotoCoreError, ClientError) as exc:
        logger.error("DynamoDB dashboard error: %s", exc)
        flash(f"AWS DynamoDB error loading dashboard: {exc}", "danger")
        bookings = []
        history = []

    confirmed_count = sum(1 for b in bookings if b.get("status") == "CONFIRMED")
    cancelled_count = sum(1 for b in bookings if b.get("status") == "CANCELLED")
    total_spent = sum(
        float(b.get("total_amount", 0)) for b in bookings if b.get("status") == "CONFIRMED"
    )

    return render_template(
        "dashboard.html",
        bookings=bookings,
        history=history,
        confirmed_count=confirmed_count,
        cancelled_count=cancelled_count,
        total_spent=round(total_spent, 2),
    )


@app.route("/cancel/<booking_id>", methods=["POST"])
@login_required
def cancel_booking(booking_id):
    """Cancel an existing booking, log to TravelGo_History, and send SNS alert."""
    try:
        booking = db_get_booking(booking_id)
    except (BotoCoreError, ClientError) as exc:
        flash(f"Error looking up booking: {exc}", "danger")
        return redirect(url_for("dashboard"))

    if not booking or booking.get("user_email") != session["user_email"]:
        flash("Booking not found or access denied.", "danger")
        return redirect(url_for("dashboard"))

    if booking.get("status") == "CANCELLED":
        flash("This booking is already cancelled.", "info")
        return redirect(url_for("booking_summary", booking_id=booking_id))

    now_iso = utc_now_iso()
    try:
        db_cancel_booking(booking_id, now_iso)
        history_record = {
            "history_id": f"HIS-{uuid.uuid4().hex[:10].upper()}",
            "booking_id": booking_id,
            "user_email": session["user_email"],
            "action": "BOOKING_CANCELLED",
            "travel_type": booking.get("travel_type", ""),
            "summary": f"Cancelled {booking.get('title')} ({booking.get('origin')} -> {booking.get('destination')})",
            "amount": float(booking.get("total_amount", 0)),
            "timestamp": now_iso,
        }
        db_add_history(history_record)
    except (BotoCoreError, ClientError) as exc:
        logger.error("DynamoDB cancel error: %s", exc)
        flash(f"Could not cancel booking in DynamoDB: {exc}", "danger")
        return redirect(url_for("dashboard"))

    email_subject = f"TravelGo Booking Cancelled: {booking_id}"
    email_body = (
        f"Hello {booking.get('passenger_name', session.get('user_name'))},\n\n"
        f"Your TravelGo booking ({booking_id}) has been CANCELLED as requested.\n\n"
        f"Service: {booking.get('travel_type', '').upper()} - {booking.get('title')}\n"
        f"Route / Location: {booking.get('origin')} -> {booking.get('destination')}\n"
        f"Date: {booking.get('travel_date')}\n"
        f"Refund Amount: ${float(booking.get('total_amount', 0)):.2f}\n"
        f"Cancelled At: {now_iso}\n\n"
        f"Thank you for using TravelGo."
    )
    sns_ok, sns_msg = send_sns_notification(session["user_email"], email_subject, email_body)
    flash(f"Booking {booking_id} has been cancelled. {sns_msg}", "info" if sns_ok else "warning")
    return redirect(url_for("booking_summary", booking_id=booking_id))


@app.route("/health")
def health():
    """Health check endpoint for Amazon EC2 / ALB monitoring."""
    return jsonify(
        {
            "status": "healthy",
            "service": "TravelGo",
            "storage_mode": STORAGE_MODE,
            "aws_region": AWS_REGION,
            "tables": {
                "users": USERS_TABLE_NAME,
                "bookings": BOOKINGS_TABLE_NAME,
                "history": HISTORY_TABLE_NAME,
            },
            "sns_configured": bool(SNS_TOPIC_ARN),
        }
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug_mode = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug_mode)
