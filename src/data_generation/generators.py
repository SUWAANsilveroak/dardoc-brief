import uuid
from datetime import date, timedelta, datetime
from typing import List, Tuple

import numpy as np
import pandas as pd
from faker import Faker

from src.data_generation.constants import (
    EMIRATES, EMIRATE_WEIGHTS, DISTRICTS,
    NATIONALITIES, NATIONALITY_WEIGHTS,
    SPECIALIZATIONS, SPECIALIZATION_WEIGHTS,
    AGE_GROUPS, AGE_GROUP_WEIGHTS,
    BOOKING_STATUSES, STATUS_WEIGHTS,
    CANCELLATION_REASONS,
    SERVICES, SERVICE_DEMAND_WEIGHTS,
    TIER_NAMES, TIER_MULTIPLIERS, TIER_WEIGHTS,
    MONTHLY_DEMAND, DOW_MULTIPLIERS,
    RAMADAN_START, RAMADAN_END, TIME_SLOTS,
    BASE_DAILY_BOOKINGS,
)

fake = Faker('en_US')
Faker.seed(42)
rng = np.random.default_rng(42)

# Pre-normalised weight arrays
_EW  = np.array(EMIRATE_WEIGHTS,        dtype=float); _EW  /= _EW.sum()
_NW  = np.array(NATIONALITY_WEIGHTS,    dtype=float); _NW  /= _NW.sum()
_SW  = np.array(SPECIALIZATION_WEIGHTS, dtype=float); _SW  /= _SW.sum()
_AW  = np.array(AGE_GROUP_WEIGHTS,      dtype=float); _AW  /= _AW.sum()
_BW  = np.array(STATUS_WEIGHTS,         dtype=float); _BW  /= _BW.sum()
_TW  = np.array(TIER_WEIGHTS,           dtype=float); _TW  /= _TW.sum()
_SDW = np.array(SERVICE_DEMAND_WEIGHTS, dtype=float); _SDW /= _SDW.sum()
_TS_NORMAL  = np.array([s[2] for s in TIME_SLOTS], dtype=float); _TS_NORMAL  /= _TS_NORMAL.sum()
_TS_RAMADAN = np.array([s[3] for s in TIME_SLOTS], dtype=float); _TS_RAMADAN /= _TS_RAMADAN.sum()


def _emirate_district(size: int) -> Tuple[List[str], List[str]]:
    em_idx = rng.choice(len(EMIRATES), size=size, p=_EW)
    ems    = [EMIRATES[i] for i in em_idx]
    dists  = [DISTRICTS[e][int(rng.integers(0, len(DISTRICTS[e])))] for e in ems]
    return ems, dists


def generate_services() -> pd.DataFrame:
    return pd.DataFrame([
        {
            'service_id':     str(uuid.uuid4()),
            'service_name':   s['service_name'],
            'category':       s['category'],
            'duration_hours': s['duration_hours'],
        }
        for s in SERVICES
    ])


def generate_pricing(services_df: pd.DataFrame) -> pd.DataFrame:
    price_lookup = {s['service_name']: s['base_price_aed'] for s in SERVICES}
    rows = []
    for _, svc in services_df.iterrows():
        base = price_lookup[svc['service_name']]
        for tier in TIER_NAMES:
            rows.append({
                'pricing_id': str(uuid.uuid4()),
                'service_id': svc['service_id'],
                'tier':       tier,
                'price_aed':  round(base * TIER_MULTIPLIERS[tier], 2),
                'valid_from': date(2025, 1, 1),
                'valid_to':   None,
            })
    df = pd.DataFrame(rows)
    df['valid_from'] = pd.to_datetime(df['valid_from'])
    return df


def generate_nurses(n: int = 200) -> pd.DataFrame:
    ems, dists   = _emirate_district(n)
    nat_idx      = rng.choice(len(NATIONALITIES),   size=n, p=_NW)
    spec_idx     = rng.choice(len(SPECIALIZATIONS), size=n, p=_SW)
    statuses     = rng.choice(['active', 'inactive', 'on_leave'], size=n, p=[0.85, 0.10, 0.05])
    years        = rng.integers(1, 16, size=n)
    join_offsets = rng.integers(0, 365 * 5, size=n)
    base_join    = date(2020, 1, 1)

    rows = [
        {
            'nurse_id':       str(uuid.uuid4()),
            'full_name':      fake.name(),
            'nationality':    NATIONALITIES[nat_idx[i]],
            'emirate':        ems[i],
            'district':       dists[i],
            'specialization': SPECIALIZATIONS[spec_idx[i]],
            'years_exp':      int(years[i]),
            'status':         str(statuses[i]),
            'joined_date':    base_join + timedelta(days=int(join_offsets[i])),
        }
        for i in range(n)
    ]
    df = pd.DataFrame(rows)
    df['joined_date'] = pd.to_datetime(df['joined_date'])
    return df


def generate_customers(n: int = 2000) -> pd.DataFrame:
    ems, dists    = _emirate_district(n)
    nat_idx       = rng.choice(len(NATIONALITIES), size=n, p=_NW)
    age_idx       = rng.choice(len(AGE_GROUPS),    size=n, p=_AW)
    genders       = rng.choice(['M', 'F'], size=n)
    sign_offsets  = rng.integers(0, 365, size=n)
    base_signup   = date(2024, 5, 1)

    rows = [
        {
            'customer_id': str(uuid.uuid4()),
            'full_name':   fake.name(),
            'nationality': NATIONALITIES[nat_idx[i]],
            'emirate':     ems[i],
            'district':    dists[i],
            'age_group':   AGE_GROUPS[age_idx[i]],
            'gender':      str(genders[i]),
            'signup_date': base_signup + timedelta(days=int(sign_offsets[i])),
        }
        for i in range(n)
    ]
    df = pd.DataFrame(rows)
    df['signup_date'] = pd.to_datetime(df['signup_date'])
    return df


def generate_bookings(
    customers_df: pd.DataFrame,
    nurses_df:    pd.DataFrame,
    services_df:  pd.DataFrame,
    pricing_df:   pd.DataFrame,
    start_date: date = date(2025, 5, 1),
    end_date:   date = date(2026, 4, 30),
) -> pd.DataFrame:

    cust_ids = customers_df['customer_id'].tolist()
    n_custs  = len(cust_ids)
    cust_w   = np.ones(n_custs)
    heavy    = rng.choice(n_custs, size=n_custs // 5, replace=False)
    cust_w[heavy] = 3.0
    cust_w /= cust_w.sum()

    cust_loc = {
        row['customer_id']: (row['emirate'], row['district'])
        for _, row in customers_df.iterrows()
    }

    active_nurses = nurses_df.loc[nurses_df['status'] == 'active', 'nurse_id'].tolist()
    n_nurses = len(active_nurses)
    nurse_w  = np.ones(n_nurses)
    star     = rng.choice(n_nurses, size=max(1, n_nurses // 7), replace=False)
    nurse_w[star] = 3.0
    nurse_w /= nurse_w.sum()

    svc_ids = services_df['service_id'].tolist()
    svc_dur = dict(zip(services_df['service_id'], services_df['duration_hours']))

    pricing_map: dict = {}
    for _, row in pricing_df.iterrows():
        pricing_map[(row['service_id'], row['tier'])] = (row['pricing_id'], float(row['price_aed']))

    rows = []
    current = start_date
    while current <= end_date:
        is_ramadan = RAMADAN_START <= current <= RAMADAN_END
        ts_w = _TS_RAMADAN if is_ramadan else _TS_NORMAL
        n_day = max(5, int(round(
            BASE_DAILY_BOOKINGS
            * MONTHLY_DEMAND[current.month]
            * DOW_MULTIPLIERS[current.weekday()]
        )))

        for _ in range(n_day):
            cust_id = cust_ids[int(rng.choice(n_custs, p=cust_w))]

            svc_idx = int(rng.choice(len(svc_ids), p=_SDW))
            svc_id  = svc_ids[svc_idx]
            dur_h   = int(svc_dur[svc_id])

            tier_idx   = int(rng.choice(3, p=_TW))
            tier       = TIER_NAMES[tier_idx]
            pricing_id, price_aed = pricing_map[(svc_id, tier)]

            status = BOOKING_STATUSES[int(rng.choice(len(BOOKING_STATUSES), p=_BW))]

            if status == 'pending':
                nurse_id = None
            elif status == 'cancelled' and rng.random() < 0.5:
                nurse_id = None
            else:
                nurse_id = active_nurses[int(rng.choice(n_nurses, p=nurse_w))]

            slot_idx = int(rng.choice(3, p=ts_w))
            hour     = int(rng.integers(TIME_SLOTS[slot_idx][0], TIME_SLOTS[slot_idx][1]))
            minute   = int(rng.choice([0, 30]))
            sched_start = datetime(current.year, current.month, current.day, hour, minute)
            sched_end   = sched_start + timedelta(hours=dur_h)

            actual_start = actual_end = None
            if status in ('completed', 'no_show', 'confirmed'):
                delay        = int(rng.integers(-10, 31))
                actual_start = sched_start + timedelta(minutes=delay)
                if status == 'completed':
                    actual_end = actual_start + timedelta(
                        hours=dur_h, minutes=int(rng.integers(-5, 16))
                    )

            cancel_reason = None
            if status == 'cancelled':
                cancel_reason = CANCELLATION_REASONS[int(rng.integers(0, len(CANCELLATION_REASONS)))]

            emirate, district = cust_loc[cust_id]

            rows.append({
                'booking_id':          str(uuid.uuid4()),
                'customer_id':         cust_id,
                'nurse_id':            nurse_id,
                'service_id':          svc_id,
                'pricing_id':          pricing_id,
                'booking_date':        current,
                'scheduled_start':     sched_start,
                'scheduled_end':       sched_end,
                'actual_start':        actual_start,
                'actual_end':          actual_end,
                'status':              status,
                'cancellation_reason': cancel_reason,
                'emirate':             emirate,
                'district':            district,
                'total_amount_aed':    price_aed,
            })

        current += timedelta(days=1)

    df = pd.DataFrame(rows)
    for col in ('booking_date', 'scheduled_start', 'scheduled_end', 'actual_start', 'actual_end'):
        df[col] = pd.to_datetime(df[col])
    return df
