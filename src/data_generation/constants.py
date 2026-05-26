from datetime import date

EMIRATES = ['Dubai', 'Abu Dhabi', 'Sharjah']
EMIRATE_WEIGHTS = [0.60, 0.25, 0.15]

DISTRICTS = {
    'Dubai': [
        'Jumeirah', 'Marina', 'Downtown', 'Mirdif', 'Deira',
        'Bur Dubai', 'JLT', 'Business Bay', 'Karama', 'Al Quoz',
        'Silicon Oasis', 'Sports City', 'Barsha', 'Meadows', 'Springs',
    ],
    'Abu Dhabi': [
        'Khalifa City', 'Al Reem Island', 'Corniche', 'Mohammed Bin Zayed',
        'Yas Island', 'Saadiyat Island', 'Al Mushrif', 'Madinat Zayed',
    ],
    'Sharjah': ['Al Nahda', 'Al Qasimia', 'Muwaileh', 'Al Khan', 'Halwan'],
}

NATIONALITIES = ['Indian', 'Filipino', 'Pakistani', 'Egyptian', 'Emirati', 'British', 'Other']
NATIONALITY_WEIGHTS = [0.35, 0.25, 0.10, 0.08, 0.07, 0.05, 0.10]

SPECIALIZATIONS = ['General Nursing', 'IV Therapy', 'Pediatric', 'Critical Care', 'Physiotherapy']
SPECIALIZATION_WEIGHTS = [0.40, 0.25, 0.15, 0.10, 0.10]

AGE_GROUPS = ['18-30', '31-45', '46-60', '60+']
AGE_GROUP_WEIGHTS = [0.15, 0.30, 0.35, 0.20]

BOOKING_STATUSES = ['completed', 'cancelled', 'no_show', 'confirmed', 'pending']
STATUS_WEIGHTS    = [0.68,       0.16,        0.06,      0.05,        0.05]

CANCELLATION_REASONS = [
    'Patient recovered',
    'Rescheduled to later date',
    'No nurse available',
    'Cost concern',
    'Emergency hospitalization',
    'Duplicate booking',
    'No response from patient',
]

# 10 services: names drive FK joins and demand split in generators
SERVICES = [
    {'service_name': 'Home Nursing - Standard',   'category': 'nursing',      'duration_hours': 4,  'base_price_aed': 350},
    {'service_name': 'Home Nursing - Overnight',  'category': 'nursing',      'duration_hours': 12, 'base_price_aed': 900},
    {'service_name': 'IV Drip Therapy',           'category': 'therapy',      'duration_hours': 1,  'base_price_aed': 280},
    {'service_name': 'IV Drip Therapy - Premium', 'category': 'therapy',      'duration_hours': 2,  'base_price_aed': 450},
    {'service_name': 'Blood Test at Home',        'category': 'diagnostics',  'duration_hours': 1,  'base_price_aed': 180},
    {'service_name': 'Full Lab Panel',            'category': 'diagnostics',  'duration_hours': 2,  'base_price_aed': 350},
    {'service_name': 'Physiotherapy - Standard',  'category': 'therapy',      'duration_hours': 1,  'base_price_aed': 220},
    {'service_name': 'Physiotherapy - Extended',  'category': 'therapy',      'duration_hours': 2,  'base_price_aed': 380},
    {'service_name': 'Doctor Home Visit',         'category': 'consultation', 'duration_hours': 1,  'base_price_aed': 400},
    {'service_name': 'Pediatric Nursing',         'category': 'nursing',      'duration_hours': 4,  'base_price_aed': 420},
]

SERVICE_DEMAND_WEIGHTS = [0.25, 0.08, 0.18, 0.07, 0.15, 0.07, 0.10, 0.04, 0.04, 0.02]

TIER_NAMES        = ['standard', 'premium', 'express']
TIER_MULTIPLIERS  = {'standard': 1.00, 'premium': 1.35, 'express': 1.25}
TIER_WEIGHTS      = [0.60, 0.25, 0.15]

# Monthly demand multiplier (key = month int 1-12)
# Ramadan 2026 falls Feb-Mar; summer trough Jul-Aug; Dec peak
MONTHLY_DEMAND = {
    1: 1.05,
    2: 0.88,   # Ramadan 2026 starts mid-Feb
    3: 0.85,   # Ramadan 2026 ends mid-Mar
    4: 0.92,   # post-Eid
    5: 1.00,
    6: 0.95,
    7: 0.90,   # peak summer heat
    8: 0.92,
    9: 1.05,
    10: 1.10,
    11: 1.12,
    12: 1.15,
}

# UAE weekend = Fri(4) + Sat(5); weekday() → Mon=0 … Sun=6
DOW_MULTIPLIERS = {0: 0.95, 1: 1.00, 2: 1.00, 3: 1.05, 4: 1.20, 5: 1.10, 6: 0.90}

RAMADAN_START = date(2026, 2, 17)
RAMADAN_END   = date(2026, 3, 18)

# (slot_hour_start, slot_hour_end_excl, normal_weight, ramadan_weight)
TIME_SLOTS = [
    (8,  12, 0.30, 0.15),
    (12, 17, 0.40, 0.25),
    (17, 22, 0.30, 0.60),
]

BASE_DAILY_BOOKINGS = 33
