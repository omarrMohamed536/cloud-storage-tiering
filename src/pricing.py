"""Amazon S3 cost model (US East, N. Virginia).

Prices come from the AWS Price List API offer file for AmazonS3/us-east-1,
publication date 2026-12-14 (first-50-TB Standard band). All three tiers used
here (Standard, Standard-IA, Glacier Instant Retrieval) give millisecond
first-byte latency, so tier choice is a pure cost decision.
"""
import numpy as np

DAYS_PER_MONTH = 30.4375
GB = 1024 ** 3
MIN_BILLABLE_GB = 128 * 1024 / GB  # 128 KB minimum for IA and Glacier IR

STANDARD, STANDARD_IA, GLACIER_IR = 0, 1, 2
TIER_NAMES = ["STANDARD", "STANDARD_IA", "GLACIER_IR"]

# per tier:            Standard   Standard-IA  Glacier IR
STORAGE_GB_MONTH = np.array([0.023, 0.0125, 0.004])
GET_PER_REQUEST = np.array([0.0004, 0.001, 0.01]) / 1000
RETRIEVAL_PER_GB = np.array([0.0, 0.01, 0.03])
PUT_COPY_PER_REQUEST = np.array([0.005, 0.01, 0.02]) / 1000
LIFECYCLE_TRANSITION_PER_REQUEST = np.array([0.0, 0.01, 0.02]) / 1000
MIN_STORAGE_DAYS = np.array([0, 30, 90])
MIN_BILLABLE = np.array([0.0, MIN_BILLABLE_GB, MIN_BILLABLE_GB])

# S3 Intelligent-Tiering (used as an AWS-managed baseline)
INT_STORAGE_GB_MONTH = np.array([0.023, 0.0125, 0.004])  # Frequent, Infrequent, Archive Instant
INT_MONITORING_PER_OBJECT_MONTH = 0.0025 / 1000
INT_GET_PER_REQUEST = 0.0004 / 1000


class CostModel:
    """Cost of keeping one namespace in a tier for one decision horizon.

    read_mb: megabytes read by one access, capped at the namespace volume
    (the traces give access counts and stored bytes, not bytes read, so this
    is an assumption; train.py runs a sensitivity analysis over it).
    objects_per_namespace: request-priced operations (transitions, copies,
    monitoring) are charged this many times per namespace.
    """

    def __init__(self, read_mb=16.0, objects_per_namespace=1):
        self.read_gb = read_mb / 1024
        self.n_obj = objects_per_namespace

    def horizon_costs(self, accesses, vol_gb_weeks):
        """accesses: (n,) access count in the horizon.
        vol_gb_weeks: (n, w) stored GB in each horizon week.
        Returns (n, 3) cost in USD of each tier over the horizon."""
        accesses = np.asarray(accesses, dtype=float)[:, None]
        vol = np.asarray(vol_gb_weeks, dtype=float)
        mean_vol = vol.mean(axis=1, keepdims=True)
        billable = np.maximum(vol[:, :, None], MIN_BILLABLE[None, None, :])
        storage = billable.sum(axis=1) * 7 / DAYS_PER_MONTH * STORAGE_GB_MONTH[None, :]
        read_gb = np.minimum(mean_vol, self.read_gb)
        access = accesses * (GET_PER_REQUEST[None, :] + read_gb * RETRIEVAL_PER_GB[None, :])
        return storage + access

    def switch_cost(self, old, new, vol_gb, days_in_old):
        """Cost of moving namespaces from tier `old` to tier `new` (vectorised)."""
        old = np.asarray(old); new = np.asarray(new)
        vol = np.asarray(vol_gb, dtype=float); days = np.asarray(days_in_old, dtype=float)
        moved = old != new
        early_days = np.clip(MIN_STORAGE_DAYS[old] - days, 0, None)
        early = STORAGE_GB_MONTH[old] * np.maximum(vol, MIN_BILLABLE[old]) * early_days / DAYS_PER_MONTH
        colder = new > old
        down = LIFECYCLE_TRANSITION_PER_REQUEST[new] * self.n_obj
        up = PUT_COPY_PER_REQUEST[new] * self.n_obj + RETRIEVAL_PER_GB[old] * vol
        return np.where(moved, early + np.where(colder, down, up), 0.0)
