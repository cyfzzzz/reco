from problem import models


def safe_int(value, default=1500):
    try:
        if value is None:
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def parse_tags(raw_tags):
    if not raw_tags:
        return []
    if isinstance(raw_tags, list):
        source = raw_tags
    else:
        source = str(raw_tags).split(",")
    tags = []
    seen = set()
    for item in source:
        tag = str(item).strip()
        if not tag:
            continue
        key = tag.lower()
        if key in seen:
            continue
        seen.add(key)
        tags.append(tag)
    return tags


def problem_to_dict(problem):
    if isinstance(problem, dict):
        return {
            "ID": problem.get("ID"),
            "Title": problem.get("Title"),
            "Tags": problem.get("Tags"),
            "Rating": problem.get("Rating"),
            "Solved": problem.get("Solved")
        }
    return {
        "ID": problem.ID,
        "Title": problem.Title,
        "Tags": problem.Tags,
        "Rating": problem.Rating,
        "Solved": problem.Solved
    }


def get_user_selected_tags(user):
    tags = list(
        models.UserExpect.objects.filter(user=user).values_list("tag", flat=True)
    )
    result = []
    seen = set()
    for tag in tags:
        for item in parse_tags(tag):
            key = item.lower()
            if key not in seen:
                seen.add(key)
                result.append(item)
    return result


def get_touched_problem_ids(user_id):
    return set(
        models.SendList.objects.filter(
            user_id=user_id
        ).values_list("problem_id", flat=True)
    )


def rating_match_score(user_rating, problem_rating):
    from .config import RATING_MATCH_RANGE
    user_rating = safe_int(user_rating)
    problem_rating = safe_int(problem_rating)
    return max(0.0, 1.0 - abs(user_rating - problem_rating) / RATING_MATCH_RANGE)


def tag_match_score(user_tags, problem_tags):
    user_tags = {tag.lower() for tag in user_tags}
    problem_tags = {tag.lower() for tag in problem_tags}
    if not problem_tags:
        return 0.0
    return len(user_tags & problem_tags) / len(problem_tags)