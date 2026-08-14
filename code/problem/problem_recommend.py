#!/usr/bin/python3.9.10
# -*- coding: utf-8 -*-
# @Time    : 2023/2/18 9:41
# @File    : problem_recommend.py
import os
import sys
import random
from math import sqrt

sys.path.append(r"C:\Users\18454\Desktop\recommend_problem (3)\recommend_problem\code")
os.environ["DJANGO_SETTINGS_MODULE"] = "problemRecommend.settings"

import django
django.setup()

from django.db.models import Subquery, Q
from problem import models


def problem_to_dict(problem):
    if isinstance(problem, dict):
        return {
            "ID": problem.get("ID"),
            "Title": problem.get("Title"),
            "Tags": problem.get("Tags"),
            "Rating": problem.get("Rating"),
            "Solved": problem.get("Solved"),
        }
    return {
        "ID": problem.ID,
        "Title": problem.Title,
        "Tags": problem.Tags,
        "Rating": problem.Rating,
        "Solved": problem.Solved,
    }


def similarity(problem1_id, problem2_id):
    problem1_set = models.SendList.objects.filter(problem=problem1_id)
    problem1_sum = problem1_set.count()
    problem2_sum = models.SendList.objects.filter(problem=problem2_id).count()
    common = models.SendList.objects.filter(
        user__in=Subquery(problem1_set.values("user")),
        problem=problem2_id
    ).values("user").count()

    if problem1_sum == 0 or problem2_sum == 0:
        return 0

    return common / sqrt(problem1_sum * problem2_sum)


def recommend_by_item_id(user_id, k=20):
    try:
        current_user = models.UserList.objects.get(user_id=user_id)
    except models.UserList.DoesNotExist:
        return [], 1500

    rating = current_user.rating if current_user.rating is not None else 1500

    problems_id = list(
        models.SendList.objects.filter(user_id=user_id).values("problem_id")
    )

    # 1. 用户手动选择的标签偏好
    preferred_tags = list(
        models.UserExpect.objects.filter(user=current_user).values_list("tag", flat=True)
    )
    preferred_tags = [tag.strip() for tag in preferred_tags if tag and tag.strip()]

    # 2. 用户历史做题中提取的标签偏好
    key_word_list = []
    for problem in problems_id:
        try:
            db_problem = models.ProblemData.objects.get(ID=problem["problem_id"])
            if db_problem.Tags:
                key_word_list.extend([tag.strip() for tag in db_problem.Tags.split(",") if tag.strip()])
        except models.ProblemData.DoesNotExist:
            continue

    key_word_list_1 = list(set(key_word_list))
    history_prefer = []
    for key_word in key_word_list_1:
        history_prefer.append([key_word, key_word_list.count(key_word)])

    history_prefer = sorted(history_prefer, key=lambda x: x[1], reverse=True)
    history_prefer = [x[0] for x in history_prefer[:9]]

    # 3. 合并手动标签和历史标签，手动标签优先
    user_prefer = list(dict.fromkeys(preferred_tags + history_prefer))

    un_send = list(
        models.ProblemData.objects.filter(
            ~Q(sendlist__user=user_id)
        ).values("ID", "Title", "Tags", "Rating", "Solved")
    )

    # 4. 优先筛选符合偏好标签的题目
    filtered_problems = []
    for problem in un_send:
        tags = [tag.strip() for tag in problem["Tags"].split(",")] if problem["Tags"] else []
        if not user_prefer or any(tag in user_prefer for tag in tags):
            filtered_problems.append(problem)

    # 如果按标签筛选后没有结果，则退回全部未做题
    if filtered_problems:
        candidate_problems = filtered_problems
    else:
        candidate_problems = un_send

    if len(candidate_problems) > 30:
        candidate_problems = random.sample(candidate_problems, 30)

    # 新用户：没有提交记录时，按标签偏好 + rating范围推荐
    if current_user.sendlist_set.count() == 0:
        problem_list = []
        for un_send_problem in candidate_problems:
            try:
                problem_rating = int(un_send_problem["Rating"])
            except (TypeError, ValueError):
                continue

            if abs(rating - problem_rating) <= 500:
                problem_list.append(un_send_problem)

        # 如果筛得太少，再从全部未做题里按 rating 补
        if len(problem_list) < 9:
            for un_send_problem in un_send:
                if un_send_problem in problem_list:
                    continue
                try:
                    problem_rating = int(un_send_problem["Rating"])
                except (TypeError, ValueError):
                    continue

                if abs(rating - problem_rating) <= 500:
                    problem_list.append(un_send_problem)
                if len(problem_list) >= 9:
                    break

        sample_size = min(9, len(problem_list))
        if sample_size > 0:
            problem_list = random.sample(problem_list, sample_size)

        return [problem_to_dict(p) for p in problem_list], int(rating)

    send = []
    for problem in problems_id:
        try:
            send.append(
                models.ProblemData.objects.filter(ID=problem["problem_id"]).values(
                    "ID", "Title", "Tags", "Rating", "Solved"
                )[0]
            )
        except IndexError:
            continue

    distances = []
    names = []

    # 5. 在候选题中做 item-based 相似度计算
    for un_send_problem in candidate_problems:
        for send_problem in send:
            if un_send_problem not in names:
                names.append(un_send_problem)
                try:
                    problem_rating = int(un_send_problem["Rating"])
                except (TypeError, ValueError):
                    continue

                if abs(rating - problem_rating) <= 500:
                    distances.append(
                        (similarity(un_send_problem["ID"], send_problem["ID"]), un_send_problem)
                    )

    distances.sort(key=lambda x: x[0], reverse=True)

    recommend_list = []
    for _, problem in distances:
        if len(recommend_list) >= k:
            break
        if problem not in recommend_list:
            recommend_list.append(problem)

    # 如果 item-based 结果太少，再按 rating 从未做题中补足
    if len(recommend_list) < 9:
        for problem in un_send:
            if problem in recommend_list:
                continue
            try:
                problem_rating = int(problem["Rating"])
            except (TypeError, ValueError):
                continue

            if abs(rating - problem_rating) <= 500:
                recommend_list.append(problem)
            if len(recommend_list) >= 9:
                break

    sample_size = min(9, len(recommend_list))
    if sample_size > 0:
        recommend_list = random.sample(recommend_list, sample_size)

    return [problem_to_dict(p) for p in recommend_list], int(rating)


if __name__ == '__main__':
    recommend_list, rating = recommend_by_item_id(1)
    print(recommend_list)
    print(rating)

