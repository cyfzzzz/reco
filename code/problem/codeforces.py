#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Sync Codeforces problemset into MySQL table `problem_set`.

Env vars (optional):
- MYSQL_HOST (default: recommend_db)
- MYSQL_PORT (default: 3306)
- MYSQL_USER (default: django)
- MYSQL_PASSWORD (default: django123)
- MYSQL_DATABASE (default: recommend_problem)
- CF_REBUILD (default: 0)  # 1 => TRUNCATE problem_set before sync
"""

import json
import os
from urllib.request import Request, urlopen

import pymysql


CF_API_URL = "https://codeforces.com/api/problemset.problems"


def get_db_conn():
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "recommend_db"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "django"),
        password=os.getenv("MYSQL_PASSWORD", "django123"),
        database=os.getenv("MYSQL_DATABASE", "recommend_problem"),
        charset="utf8mb4",
        autocommit=False,
    )


def fetch_cf_problemset():
    req = Request(CF_API_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    if payload.get("status") != "OK":
        raise RuntimeError(f"Codeforces API failed: {payload}")

    problems = payload["result"]["problems"]
    stats = payload["result"]["problemStatistics"]
    return problems, stats


def build_rows(problems, stats):
    rows = []
    for p, s in zip(problems, stats):
        contest_id = p.get("contestId")
        index = p.get("index")

        if contest_id is None or not index:
            continue
        if "rating" not in p:
            continue

        pid = f"{contest_id}{index}"
        title = str(p.get("name", "")).replace("\x00", "").strip()
        tags = ", ".join(p.get("tags", []))
        rating = int(p.get("rating"))
        solved = int(s.get("solvedCount", 0))

        rows.append((pid, title, tags, rating, solved))

    return rows


def sync_problem_set(rows):
    conn = get_db_conn()
    inserted = 0
    updated = 0
    try:
        with conn.cursor() as cur:
            if os.getenv("CF_REBUILD", "0") == "1":
                cur.execute("TRUNCATE TABLE problem_set")
                insert_sql = (
                    "INSERT INTO problem_set (`ID`, `Title`, `Tags`, `Rating`, `Solved`) "
                    "VALUES (%s, %s, %s, %s, %s)"
                )
                cur.executemany(insert_sql, rows)
                inserted = len(rows)
            else:
                cur.execute("SELECT `ID` FROM problem_set")
                existing_ids = {row[0] for row in cur.fetchall()}

                update_rows = []
                insert_rows = []
                for pid, title, tags, rating, solved in rows:
                    if pid in existing_ids:
                        update_rows.append((title, tags, rating, solved, pid))
                    else:
                        insert_rows.append((pid, title, tags, rating, solved))

                update_sql = (
                    "UPDATE problem_set "
                    "SET `Title`=%s, `Tags`=%s, `Rating`=%s, `Solved`=%s "
                    "WHERE `ID`=%s"
                )
                insert_sql = (
                    "INSERT INTO problem_set (`ID`, `Title`, `Tags`, `Rating`, `Solved`) "
                    "VALUES (%s, %s, %s, %s, %s)"
                )

                if update_rows:
                    cur.executemany(update_sql, update_rows)
                    updated = len(update_rows)
                if insert_rows:
                    cur.executemany(insert_sql, insert_rows)
                    inserted = len(insert_rows)

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return inserted, updated


def main():
    problems, stats = fetch_cf_problemset()
    rows = build_rows(problems, stats)
    inserted, updated = sync_problem_set(rows)
    print(
        "Sync complete. "
        f"total={len(rows)}, inserted={inserted}, updated={updated}"
    )


if __name__ == "__main__":
    main()
