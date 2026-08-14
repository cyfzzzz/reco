#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import pymysql
from problem import models


# 连接 MySQL 数据库
def fetch_codeforces_data(user):
    """从 MySQL 数据库中读取 Codeforces 题目数据

    使用环境变量优先（与容器运行时的 `MYSQL_*` 保持一致），
    回退到合理默认值以便本地开发。
    """
    records = (
        models.SendList.objects
        .filter(user_id=user)
        .select_related("problem")
    )

    codeforces = {}

    for record in records:
        problem = getattr(record, "problem", None)

        if not problem:
            continue

        tags = problem.Tags

        if isinstance(tags, str) and tags.strip():
            tags = [tag.strip() for tag in tags.split(",") if tag.strip()]
        else:
            tags = []

        codeforces[problem.ID] = {
            "rating": problem.Rating or 0,
            "tags": tags,
            "submission_count": record.submission_count or 0,
            "ac_count": record.ac_count or 0,
        }

    return codeforces