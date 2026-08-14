from collections import defaultdict
from datetime import timezone as dt_timezone
from django.utils import timezone
from problem import models
from .config import MAX_RATING_DIFF, TOP_K_NEIGHBORS, REVIEW_MAX_DAYS
from .kg import kg_match_score, get_expanded_tag_set
from .utils import (
    parse_tags,
    problem_to_dict,
    rating_match_score,
    tag_match_score,
    get_user_selected_tags,
    get_touched_problem_ids
)
from .vectorizer import build_user_vector, cosine_similarity


def build_last_practice_map(records):
    last_map = {}
    for record in records:
        problem = getattr(record, "problem", None)
        if not problem:
            continue
        practice_time = getattr(record, "last_ac_time", None) or getattr(record, "last_submit_time", None)
        if not practice_time:
            continue
        for tag in parse_tags(problem.Tags):
            key = tag.lower()
            if key not in last_map or practice_time > last_map[key]:
                last_map[key] = practice_time
    return last_map


def time_review_score(problem_tags, last_practice_map):
    if not problem_tags:
        return 0.0
    now = timezone.now()
    best = 0.0
    for tag in problem_tags:
        key = tag.lower()
        last_time = last_practice_map.get(key)
        if not last_time:
            best = max(best, 0.5)
            continue
        try:
            delta_days = max(0, (now - last_time).days)
        except TypeError:
            delta_days = 0
        best = max(best, min(delta_days / REVIEW_MAX_DAYS, 1.0))
    return best


def get_recent_tags(records, limit=20):
    def _record_sort_key(record):
        t = getattr(record, "last_ac_time", None)
        if t is not None:
            return t
        t = getattr(record, "last_submit_time", None)
        if t is not None:
            return t
        return timezone.datetime.min.replace(tzinfo=dt_timezone.utc)

    recent_records = sorted(records, key=_record_sort_key, reverse=True)[:limit]
    tags = []
    seen = set()
    for record in recent_records:
        problem = getattr(record, "problem", None)
        if not problem:
            continue
        for tag in parse_tags(problem.Tags):
            key = tag.lower()
            if key not in seen:
                seen.add(key)
                tags.append(tag)
    return tags


def _selected_tag_sets(selected_tags):
    selected_tag_keys = {tag.lower() for tag in selected_tags if str(tag).strip()}
    expanded_tags = get_expanded_tag_set(selected_tags) if selected_tag_keys else set()
    return selected_tag_keys, expanded_tags


def _selected_tag_priority(problem_tags, selected_tag_keys, expanded_tags):
    if not selected_tag_keys:
        return 0

    lower_tags = {tag.lower() for tag in problem_tags}
    if lower_tags & selected_tag_keys:
        return 2
    if lower_tags & expanded_tags:
        return 1
    return 0


def _tag_preference_score(problem, problem_tags, selected_tags, user_rating):
    return (
        0.5 * tag_match_score(selected_tags, problem_tags)
        + 0.3 * rating_match_score(user_rating, problem.Rating)
        + 0.2 * kg_match_score(problem_tags, selected_tags)
    )


def _tag_priority_candidates(
    user,
    touched_problem_ids,
    selected_tags,
    selected_tag_keys,
    expanded_tags,
    top_n,
    exclude_ids=None
):
    if not selected_tag_keys:
        return []

    user_rating = user.rating if user.rating is not None else 1500
    ignored_ids = set(touched_problem_ids)
    if exclude_ids:
        ignored_ids.update(exclude_ids)

    problems = models.ProblemData.objects.exclude(ID__in=ignored_ids).filter(
        Rating__gte=user_rating - 500,
        Rating__lte=user_rating + 500
    )

    candidates = []
    for problem in problems:
        problem_tags = parse_tags(problem.Tags)
        priority = _selected_tag_priority(problem_tags, selected_tag_keys, expanded_tags)
        if not priority:
            continue
        score = _tag_preference_score(problem, problem_tags, selected_tags, user_rating)
        candidates.append((problem, priority, score, problem.Solved or 0))

    candidates.sort(key=lambda item: (item[1], item[2], item[3]), reverse=True)
    return candidates[:top_n]


def fallback_recommend(user, touched_problem_ids, top_n=9):
    user_rating = user.rating if user.rating is not None else 1500
    selected_tags = get_user_selected_tags(user)
    selected_tag_keys, expanded_tags = _selected_tag_sets(selected_tags)

    problems = (
        models.ProblemData.objects.exclude(ID__in=touched_problem_ids)
        .filter(Rating__gte=user_rating - 500, Rating__lte=user_rating + 500)
    )

    result = []
    existing_ids = set()

    tag_candidates = _tag_priority_candidates(
        user,
        touched_problem_ids,
        selected_tags,
        selected_tag_keys,
        expanded_tags,
        top_n
    )

    for problem, _, _, _ in tag_candidates:
        result.append(problem_to_dict(problem))
        existing_ids.add(problem.ID)
        if len(result) >= top_n:
            return result

    for problem in problems.order_by("-Solved")[:top_n]:
        if problem.ID in existing_ids:
            continue
        result.append(problem_to_dict(problem))
        if len(result) >= top_n:
            break

    return result


def _batch_load_user_records(user_ids):
    """Batch load all AC SendList records for given user IDs in a single query."""
    records = list(
        models.SendList.objects
        .filter(user_id__in=user_ids, ac_count__gt=0)
        .select_related("problem")
    )
    grouped = defaultdict(list)
    for r in records:
        grouped[r.user_id].append(r)
    return grouped


def collaborative_recommend(user, top_n=9):
    user_rating = user.rating if user.rating is not None else 1500
    touched_problem_ids = get_touched_problem_ids(user.user_id)

    all_users = list(models.UserList.objects.exclude(user_id=user.user_id))
    if not all_users:
        return fallback_recommend(user, touched_problem_ids, top_n)

    candidate_user_ids = [
        u.user_id for u in all_users
        if abs((u.rating if u.rating is not None else 1500) - user_rating) <= MAX_RATING_DIFF
    ]
    if not candidate_user_ids:
        return fallback_recommend(user, touched_problem_ids, top_n)

    target_user_ids = [user.user_id] + candidate_user_ids
    records_by_user = _batch_load_user_records(target_user_ids)

    target_records = records_by_user.get(user.user_id, [])
    target_vector = build_user_vector(target_records)
    if not target_vector:
        return fallback_recommend(user, touched_problem_ids, top_n)

    # Compute similarity for each candidate using cached records
    neighbors = []
    for other_user in candidate_user_ids:
        other_records = records_by_user.get(other_user, [])
        if not other_records:
            continue
        other_vector = build_user_vector(other_records)
        sim = cosine_similarity(target_vector, other_vector)
        if sim > 0:
            neighbors.append((other_user, sim, other_records))

    neighbors.sort(key=lambda item: item[1], reverse=True)
    neighbors = neighbors[:TOP_K_NEIGHBORS]

    if not neighbors:
        return fallback_recommend(user, touched_problem_ids, top_n)

    cf_scores = defaultdict(float)
    total_sim = sum(sim for _, sim, _ in neighbors)
    for neighbor_id, sim, neighbor_records in neighbors:
        for record in neighbor_records:
            pid = record.problem_id
            if pid not in touched_problem_ids:
                cf_scores[pid] += sim

    if total_sim > 0:
        for pid in cf_scores:
            cf_scores[pid] /= total_sim

    if not cf_scores:
        return fallback_recommend(user, touched_problem_ids, top_n)

    selected_tags = get_user_selected_tags(user)
    selected_tag_keys, selected_expanded_tags = _selected_tag_sets(selected_tags)
    recent_tags = get_recent_tags(target_records)
    kg_user_tags = selected_tags + recent_tags
    expanded_tags = get_expanded_tag_set(kg_user_tags)
    last_practice_map = build_last_practice_map(target_records)

    problems = models.ProblemData.objects.filter(ID__in=cf_scores.keys())
    candidates = []
    for problem in problems:
        problem_tags = parse_tags(problem.Tags)
        s_cf = cf_scores.get(problem.ID, 0.0)
        s_rating = rating_match_score(user_rating, problem.Rating)
        s_kg = kg_match_score(problem_tags, kg_user_tags)
        s_time = time_review_score(problem_tags, last_practice_map)
        lower_tags = {tag.lower() for tag in problem_tags}
        if lower_tags & expanded_tags:
            s_kg = max(s_kg, 0.5)
        priority = _selected_tag_priority(problem_tags, selected_tag_keys, selected_expanded_tags)
        score = 0.6 * s_cf + 0.2 * s_rating + 0.1 * s_kg + 0.1 * s_time
        candidates.append((problem, priority, score, problem.Solved or 0))

    existing_candidate_ids = {problem.ID for problem, _, _, _ in candidates}
    candidates.extend(
        _tag_priority_candidates(
            user,
            touched_problem_ids,
            selected_tags,
            selected_tag_keys,
            selected_expanded_tags,
            top_n,
            exclude_ids=existing_candidate_ids
        )
    )

    candidates.sort(key=lambda item: (item[1], item[2], item[3]), reverse=True)
    result = [problem_to_dict(problem) for problem, _, _, _ in candidates[:top_n]]

    if len(result) >= top_n:
        return result

    fallback = fallback_recommend(user, touched_problem_ids, top_n)
    existing_ids = {item["ID"] for item in result}
    for item in fallback:
        if item["ID"] not in existing_ids:
            result.append(item)
        if len(result) >= top_n:
            break
    return result
