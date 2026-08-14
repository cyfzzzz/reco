from problem import models
from .kg import get_expanded_tag_set, kg_match_score
from .utils import (
    parse_tags,
    problem_to_dict,
    rating_match_score,
    tag_match_score,
    get_user_selected_tags,
    get_touched_problem_ids
)


def cold_start_recommend(user, top_n=9):
    user_rating = user.rating if user.rating is not None else 1500
    selected_tags = get_user_selected_tags(user)
    expanded_tags = get_expanded_tag_set(selected_tags)
    touched_problem_ids = get_touched_problem_ids(user.user_id)

    problems = models.ProblemData.objects.exclude(ID__in=touched_problem_ids).filter(
        Rating__gte=user_rating - 500,
        Rating__lte=user_rating + 500
    )

    candidates = []

    for problem in problems:
        problem_tags = parse_tags(problem.Tags)
        lower_problem_tags = {tag.lower() for tag in problem_tags}

        if selected_tags:
            if not (lower_problem_tags & expanded_tags):
                continue

        s_tag = tag_match_score(selected_tags, problem_tags)
        s_rating = rating_match_score(user_rating, problem.Rating)
        s_kg = kg_match_score(problem_tags, selected_tags)

        if selected_tags:
            score = 0.5 * s_tag + 0.3 * s_rating + 0.2 * s_kg
        else:
            score = s_rating

        candidates.append((problem, score))

    candidates.sort(key=lambda item: item[1], reverse=True)

    result = [problem_to_dict(problem) for problem, _ in candidates[:top_n]]

    if len(result) >= top_n:
        return result

    fallback = list(
        models.ProblemData.objects.exclude(ID__in=touched_problem_ids)
        .filter(
            Rating__gte=user_rating - 500,
            Rating__lte=user_rating + 500
        )
        .order_by("-Solved")[:top_n]
    )

    existing_ids = {item["ID"] for item in result}

    for problem in fallback:
        if problem.ID not in existing_ids:
            result.append(problem_to_dict(problem))
        if len(result) >= top_n:
            break

    return result