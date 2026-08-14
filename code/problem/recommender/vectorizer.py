import math
from collections import defaultdict
from django.utils import timezone
from .config import RATING_BUCKETS, AC_WEIGHT, SUBMIT_ONLY_WEIGHT, HALF_LIFE_DAYS
from .utils import parse_tags, safe_int


def rating_to_bucket(rating):
    rating = safe_int(rating)
    bucket = RATING_BUCKETS[0]
    for item in RATING_BUCKETS:
        if rating >= item:
            bucket = item
    return f"R{bucket}"


def get_record_time(record):
    last_ac_time = getattr(record, "last_ac_time", None)
    last_submit_time = getattr(record, "last_submit_time", None)

    if record.ac_count and record.ac_count > 0 and last_ac_time:
        return last_ac_time, AC_WEIGHT

    if last_submit_time:
        return last_submit_time, SUBMIT_ONLY_WEIGHT

    if record.ac_count and record.ac_count > 0:
        return None, AC_WEIGHT

    return None, SUBMIT_ONLY_WEIGHT


def decay_weight(record_time, base_weight=1.0):
    if not record_time:
        return base_weight

    now = timezone.now()

    try:
        delta_days = max(0, (now - record_time).days)
    except TypeError:
        return base_weight

    return base_weight * (0.5 ** (delta_days / HALF_LIFE_DAYS))


def normalize_vector(vec):
    norm = math.sqrt(sum(value * value for value in vec.values()))

    if norm == 0:
        return dict(vec)

    return {key: value / norm for key, value in vec.items()}


def build_user_vector(records):
    vec = defaultdict(float)

    for record in records:
        problem = getattr(record, "problem", None)

        if not problem:
            continue

        record_time, base_weight = get_record_time(record)
        weight = decay_weight(record_time, base_weight)

        tags = parse_tags(problem.Tags)

        for tag in tags:
            vec[f"tag:{tag.lower()}"] += weight

        bucket = rating_to_bucket(problem.Rating)
        vec[f"bucket:{bucket}"] += weight

    return normalize_vector(vec)


def cosine_similarity(vec1, vec2):
    if not vec1 or not vec2:
        return 0.0

    if len(vec1) > len(vec2):
        vec1, vec2 = vec2, vec1

    return sum(value * vec2.get(key, 0.0) for key, value in vec1.items())