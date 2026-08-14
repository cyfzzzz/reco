import os
import sys
import django
import random
from math import sqrt
from django.db.models import Subquery

# 设置 Django 环境
sys.path.append(r"C:\Users\18454\Desktop\recommend_problem (3)\recommend_problem\code")
os.environ["DJANGO_SETTINGS_MODULE"] = "problemRecommend.settings"
django.setup()

from problem import models


def problem_to_dict(problem):
    return {
        "ID": problem.ID,
        "Title": problem.Title,
        "Tags": problem.Tags,
        "Rating": problem.Rating,
        "Solved": problem.Solved,
    }


def user_similarity(user1_id, user2_id):
    user1_problems = models.SendList.objects.filter(user=user1_id).values("problem")
    user1_count = user1_problems.count()
    if user1_count == 0:
        return 0

    user2_problems = models.SendList.objects.filter(user=user2_id)
    user2_count = user2_problems.count()
    if user2_count == 0:
        return 0

    common = user2_problems.filter(problem__in=Subquery(user1_problems)).count()
    return common / sqrt(user1_count * user2_count)


def recommend_by_user_cf(user_id, k=20):
    try:
        user = models.UserList.objects.get(user_id=user_id)
    except models.UserList.DoesNotExist:
        return [], 1500

    user_rating = user.rating if user.rating is not None else 1500
    sent_problems = list(
        models.SendList.objects.filter(user=user).values_list("problem_id", flat=True)
    )

    preferred_tags = list(
        models.UserExpect.objects.filter(user=user).values_list("tag", flat=True)
    )
    preferred_tags = [tag for tag in preferred_tags if tag]

    all_users = models.UserList.objects.exclude(user_id=user_id)
    sim_users = []
    for other_user in all_users:
        other_rating = other_user.rating if other_user.rating is not None else 1500
        sim_users.append((other_user, abs(user_rating - other_rating)))

    sim_users.sort(key=lambda x: x[1])
    candidate_users = [u for u, _ in sim_users[:15]]

    similarities = []
    for other_user in candidate_users:
        sim = user_similarity(user_id, other_user.user_id)
        if sim > 0:
            similarities.append((other_user.user_id, sim))

    similarities.sort(key=lambda x: x[1], reverse=True)
    top_users = [uid for uid, _ in similarities[:10]]

    if not top_users:
        fallback = fallback_recommendation(sent_problems, user_rating, 9)
        return [problem_to_dict(p) for p in fallback], int(user_rating)

    problem_scores = {}
    user_sim_map = dict(similarities[:10])

    candidate_entries = models.SendList.objects.filter(
        user_id__in=top_users
    ).exclude(problem_id__in=sent_problems).select_related("problem")

    for entry in candidate_entries:
        pid = entry.problem_id
        score = user_sim_map.get(entry.user_id, 0)
        problem_scores[pid] = problem_scores.get(pid, 0) + score

    sorted_problems = sorted(problem_scores.items(), key=lambda x: x[1], reverse=True)

    recommendations = []

    for pid, _ in sorted_problems:
        try:
            problem = models.ProblemData.objects.get(ID=pid)
            tags = problem.Tags.split(", ") if problem.Tags else []
            if any(tag in tags for tag in preferred_tags) and abs(int(problem.Rating) - user_rating) <= 500:
                recommendations.append(problem)
                if len(recommendations) >= 9:
                    break
        except models.ProblemData.DoesNotExist:
            continue

    for pid, _ in sorted_problems:
        try:
            problem = models.ProblemData.objects.get(ID=pid)
            if abs(int(problem.Rating) - user_rating) <= 500 and problem not in recommendations:
                recommendations.append(problem)
                if len(recommendations) >= k:
                    break
        except models.ProblemData.DoesNotExist:
            continue

    if len(recommendations) < k:
        needed = k - len(recommendations)
        additional = get_fallback_problems(sent_problems, user_rating, needed)
        for problem in additional:
            if problem not in recommendations:
                recommendations.append(problem)

    sample_size = min(9, len(recommendations))
    if sample_size > 0:
        recommendations = random.sample(recommendations, sample_size)

    return [problem_to_dict(p) for p in recommendations], int(user_rating)


def fallback_recommendation(sent_problems, user_rating, k):
    candidates = models.ProblemData.objects.exclude(ID__in=sent_problems).filter(
        Rating__gte=user_rating - 500,
        Rating__lte=user_rating + 500
    ).order_by("?")[:k * 2]
    return random.sample(list(candidates), min(k, len(candidates)))


def get_fallback_problems(sent_problems, user_rating, num):
    return list(
        models.ProblemData.objects.exclude(ID__in=sent_problems).filter(
            Rating__gte=user_rating - 500,
            Rating__lte=user_rating + 500
        ).order_by("?")[:num]
    )


if __name__ == "__main__":
    recommendations, rating = recommend_by_user_cf(1)
    print(recommendations)
    print(rating)

