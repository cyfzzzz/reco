import json
import hashlib
import secrets
from urllib.request import Request, urlopen
from django.core.paginator import Paginator
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.db.models import F
from psutil import *
from numpy import *
from django.db import transaction
from collections import defaultdict

from problem import models
from problem import problem_recommend,problem_recomm,sql
from problem.recommender.engine import recommend_for_user
import operator
from datetime import datetime, timezone as dt_timezone

def _read_request_data(request):
    if request.content_type and "application/json" in request.content_type:
        try:
            raw = request.body.decode("utf-8") if request.body else "{}"
            return json.loads(raw)
        except Exception:
            return {}
    return request.POST.dict()


def _to_bool(value, default=True):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def _normalize_tags(raw_tag):
    if raw_tag is None:
        return []

    if isinstance(raw_tag, list):
        values = raw_tag
    else:
        values = str(raw_tag).split(",")

    tags = []
    seen = set()
    for v in values:
        tag = str(v).strip()
        if not tag:
            continue
        lower_tag = tag.lower()
        if lower_tag in seen:
            continue
        seen.add(lower_tag)
        tags.append(tag)
    return tags


def _sync_user_expect_tags(user_obj, tags):
    if not tags:
        return

    models.UserExpect.objects.filter(user=user_obj).delete()
    models.UserExpect.objects.bulk_create(
        [models.UserExpect(user=user_obj, tag=tag) for tag in tags]
    )

def login(request):
    if request.method == "POST":
        user = request.POST.get('user')
        pass_word = request.POST.get('password')
        print('user------>', user)
        users_list = list(
            models.UserList.objects.all().values("user_id"))
        users_id = [x['user_id'] for x in users_list]
        print(users_id)
        ret = models.UserList.objects.filter(user_id=user, pass_word=pass_word)  # 查询数据库中是否有用户，有则返回 True，无则返回 False
        if user not in users_id:  # 判断用户是否存在
            return JsonResponse({'code': 1, 'msg': '该账号不存在'})
        elif ret:
            request.session['user_id'] = user  # 设置缓存
            user_obj = ret.last()  # 获取最后一个对象，也就是最新的对象
            user_name = user_obj.user_name  # 获取用户名
            request.session['user_name'] = user_name  # 设置缓存
            return JsonResponse({'code': 0, 'msg': '登录成功'})
        else:
            return JsonResponse({'code': 1, 'msg': '密码错误'})
    else:
        return render(request, "login.html")


def register(request):
    if request.method == "POST":
        user = request.POST.get('user')
        pass_word = request.POST.get('password')
        user_name = request.POST.get('user_name')
        users_list = list(models.UserList.objects.all().values("user_id"))
        users_id = [x['user_id'] for x in users_list]
        if user in users_id:
            return JsonResponse({'code': 1, 'msg': '该账号已存在'})
        else:
            models.UserList.objects.create(user_id=user, user_name=user_name, pass_word=pass_word)
            request.session['user_id'] = user  # 设置缓存
            request.session['user_name'] = user_name
            return JsonResponse({'code': 0, 'msg': '注册成功'})
    else:
        return render(request, "register.html")


def logout(request):
    request.session.flush()
    return redirect('login')


def index(request):
    """Render the main index page."""
    return render(request, "index.html")


def welcome(request):
    """Render dashboard welcome page."""
    problem_data = models.ProblemData.objects.all().values()
    all_problem = len(problem_data)
    spider_info = models.SpiderInfo.objects.filter(spider_id=1).first()
    return render(request, "welcome.html", locals())


def get_user_rating(username):
    req = Request(
        url=f'https://codeforces.com/api/user.rating?handle={username}',
        headers={'User-Agent': 'Mozilla/5.0'}
    )
    context = json.loads(urlopen(req).read().decode('utf-8'))
    if context.get("status") != "OK":
        raise ValueError(context.get("comment", "Codeforces rating API request failed"))
    results = context["result"]
    # 获取最后一行并提取 newRating
    if results:  # 确保数组非空
        last_entry = results[-1]
        rating = last_entry["newRating"]
    else:
        rating = 1500
    # print(rating)
    return rating

def _build_handle_candidates(user_id, username):
    handle_candidates = []
    if username and str(username).strip():
        handle_candidates.append(str(username).strip())
    if user_id and str(user_id).strip():
        user_id_str = str(user_id).strip()
        if user_id_str not in handle_candidates:
            handle_candidates.append(user_id_str)
    return handle_candidates


def _safe_non_negative_int(value, default=0):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def _upsert_send_record(
    user_id,
    problem_id,
    submission_count=None,
    ac_count=None,
    last_submit_time=None,
    last_ac_time=None
):
    user_id = str(user_id).strip() if user_id is not None else ""
    problem_id = str(problem_id).strip() if problem_id is not None else ""

    if not user_id or not problem_id:
        return None

    records = models.SendList.objects.filter(
        user_id=user_id,
        problem_id=problem_id
    ).order_by("send_id")

    record = records.first()

    if record:
        duplicate_qs = records.exclude(send_id=record.send_id)

        if duplicate_qs.exists():
            duplicate_qs.delete()

        update_fields = []

        if submission_count is not None:
            record.submission_count = _safe_non_negative_int(submission_count)
            update_fields.append("submission_count")

        if ac_count is not None:
            record.ac_count = _safe_non_negative_int(ac_count)
            update_fields.append("ac_count")

        if last_submit_time is not None:
            old_time = getattr(record, "last_submit_time", None)
            if old_time is None or last_submit_time > old_time:
                record.last_submit_time = last_submit_time
                update_fields.append("last_submit_time")

        if last_ac_time is not None:
            old_time = getattr(record, "last_ac_time", None)
            if old_time is None or last_ac_time > old_time:
                record.last_ac_time = last_ac_time
                update_fields.append("last_ac_time")

        if update_fields:
            record.save(update_fields=list(set(update_fields)))

        return record

    payload = {
        "user_id": user_id,
        "problem_id": problem_id,
    }

    if submission_count is not None:
        payload["submission_count"] = _safe_non_negative_int(submission_count)

    if ac_count is not None:
        payload["ac_count"] = _safe_non_negative_int(ac_count)

    if last_submit_time is not None:
        payload["last_submit_time"] = last_submit_time

    if last_ac_time is not None:
        payload["last_ac_time"] = last_ac_time

    return models.SendList.objects.create(**payload)


def sync_user_cf_data(user_id, username):
    if not user_id:
        return False, "请先登录后再执行同步", None

    handle_candidates = _build_handle_candidates(user_id, username)
    if not handle_candidates:
        return False, "未找到 Codeforces handle，请检查账号信息", None

    context = None
    active_handle = None
    last_error = "未找到有效的 Codeforces handle"

    for handle in handle_candidates:
        req = Request(
            url=f'https://codeforces.com/api/user.status?handle={handle}',
            headers={'User-Agent': 'Mozilla/5.0'}
        )
        context = json.loads(urlopen(req).read().decode('utf-8'))
        if context.get("status") == "OK":
            active_handle = handle
            break
        last_error = context.get("comment", last_error)

    if not active_handle or not context or context.get("status") != "OK":
        return False, f"同步失败：当前账号未绑定有效的 Codeforces handle。{last_error}", None

    problem_stats = defaultdict(lambda: {
        "submissions": 0,
        "ac": 0,
        "last_submit_time": None,
        "last_ac_time": None
    })

    for submission in context.get("result", []):
        problem = submission.get("problem", {})
        contest_id = problem.get("contestId")
        index = problem.get("index")

        if contest_id is None or not index:
            continue

        problem_id = f"{contest_id}{index}"
        verdict = submission.get("verdict")
        creation_time = submission.get("creationTimeSeconds")
        submit_time = None

        if creation_time is not None:
            submit_time = datetime.fromtimestamp(
                int(creation_time),
                tz=dt_timezone.utc
            )

        problem_stats[problem_id]["submissions"] += 1

        if submit_time is not None:
            old_submit_time = problem_stats[problem_id]["last_submit_time"]
            if old_submit_time is None or submit_time > old_submit_time:
                problem_stats[problem_id]["last_submit_time"] = submit_time

        if verdict == "OK":
            problem_stats[problem_id]["ac"] += 1

            if submit_time is not None:
                old_ac_time = problem_stats[problem_id]["last_ac_time"]
                if old_ac_time is None or submit_time > old_ac_time:
                    problem_stats[problem_id]["last_ac_time"] = submit_time

    with transaction.atomic():
        for problem_id, stats in problem_stats.items():
            if models.ProblemData.objects.filter(ID=problem_id).exists():
                models.SendList.objects.update_or_create(
                    user_id=user_id,
                    problem_id=problem_id,
                    defaults={
                        "submission_count": stats["submissions"],
                        "ac_count": stats["ac"],
                        "last_submit_time": stats["last_submit_time"],
                        "last_ac_time": stats["last_ac_time"],
                    }
                )

    rating = get_user_rating(active_handle)
    models.UserList.objects.filter(user_id=user_id).update(rating=rating)
    models.SpiderInfo.objects.filter(spider_id=1).update(count=F('count') + 1)
    return True, f"同步完成，已同步 handle：{active_handle}", active_handle


def _make_hydro_internal_user_id(uid):
    digest = hashlib.md5(str(uid).encode("utf-8")).hexdigest()[:10]
    return f"h{digest}"


def resolve_hydro_user(uid, handle):
    internal_user_id = _make_hydro_internal_user_id(uid)
    defaults = {
        "user_name": handle or str(uid),
        "pass_word": secrets.token_hex(8),
        "rating": 1500,
    }
    user_obj, created = models.UserList.objects.get_or_create(
        user_id=internal_user_id,
        defaults=defaults
    )

    if handle and user_obj.user_name != handle:
        user_obj.user_name = handle
        user_obj.save(update_fields=["user_name"])

    return user_obj, created


def api_hydro_resolve_user(request):
    if request.method != "POST":
        return JsonResponse({"status": "error", "msg": "method not allowed"}, status=405)

    data = _read_request_data(request)
    uid = str(data.get("uid", "")).strip()
    handle = str(data.get("handle", "")).strip()
    tags = _normalize_tags(data.get("tag"))

    if not uid:
        return JsonResponse({"status": "error", "msg": "uid is required"}, status=400)

    user_obj, created = resolve_hydro_user(uid, handle)
    _sync_user_expect_tags(user_obj, tags)
    return JsonResponse({
        "status": "success",
        "source": "hydro",
        "uid": uid,
        "handle": handle,
        "tag": tags,
        "user_id": user_obj.user_id,
        "is_new_user": created
    })


def api_hydro_recommend(request):
    if request.method != "POST":
        return JsonResponse({"status": "error", "msg": "method not allowed"}, status=405)

    data = _read_request_data(request)
    uid = str(data.get("uid", "")).strip()
    handle = str(data.get("handle", "")).strip()
    tags = _normalize_tags(data.get("tag"))
    auto_sync = _to_bool(data.get("auto_sync"), True)

    if not uid:
        return JsonResponse({"status": "error", "msg": "uid is required"}, status=400)

    user_obj, created = resolve_hydro_user(uid, handle)
    _sync_user_expect_tags(user_obj, tags)
    user_id = user_obj.user_id

    sync_status = "skip"
    sync_msg = ""
    if auto_sync and not models.SendList.objects.filter(user_id=user_id).exists() and handle:
        sync_status = "fallback"
        try:
            success, sync_msg, _ = sync_user_cf_data(user_id, handle)
            if success:
                sync_status = "success"
        except Exception as e:
            sync_msg = f"自动同步失败：{str(e)}"
    elif auto_sync and not handle:
        sync_status = "fallback"
        sync_msg = "未传 handle，跳过自动同步"

    recommend_list, rating, algorithm = recommend_for_user(user_id)

    return JsonResponse({
        "status": "success",
        "source": "hydro",
        "uid": uid,
        "handle": handle,
        "tag": tags,
        "user_id": user_id,
        "is_new_user": created,
        "recommendations": recommend_list,
        "ratings": rating,
        "algorithm": algorithm,
        "sync_status": sync_status,
        "sync_msg": sync_msg
    })


def start_spider(request):
    if request.method == "POST":
        user_id = request.session.get("user_id")
        username = request.session.get("user_name")
        try:
            success, msg, _ = sync_user_cf_data(user_id, username)
            return JsonResponse({"msg": msg, "status": "success" if success else "error"})
        except Exception as e:
            return JsonResponse({"msg": f"同步失败：{str(e)}", "status": "error"})

    return JsonResponse({"msg": "请求方式错误", "status": "error"})
def problem_list(request):
    return render(request, "problem_list.html", locals())


def get_problem_list(request):
    page = request.GET.get("page", "1")
    page = int(page) if page.isdigit() else 1

    limit = request.GET.get("limit", "15")
    limit = int(limit) if limit.isdigit() else 15

    rating_min = request.GET.get("rating_min", "")
    rating_max = request.GET.get("rating_max", "")
    tag = request.GET.get("tag", "")

    filtered_problems = models.ProblemData.objects.all()
    if rating_min or rating_max:
        filtered_problems = filtered_problems.filter(
            Rating__gte=rating_min if rating_min else None,
            Rating__lte=rating_max if rating_max else None
        )
    if tag:
        filtered_problems = filtered_problems.filter(Tags__icontains=tag)

    paginator = Paginator(filtered_problems, limit)
    problem_page = paginator.get_page(page)
    problem_data_page = list(
        problem_page.object_list.values('ID', 'Title', 'Tags', 'Rating', 'Solved')
    )

    user_id = request.session.get("user_id")
    sent_problem_ids = models.SendList.objects.filter(user_id=user_id).values_list("problem_id", flat=True)
    for problem in problem_data_page:
        problem['send_key'] = 1 if problem['ID'] in sent_problem_ids else 0

    if not problem_data_page:
        return JsonResponse({"code": 1, "msg": "没有找到数据", "count": 0, "data": []})

    return JsonResponse({"code": 0, "msg": "success", "count": paginator.count, "data": problem_data_page})


def get_psutil(request):
    return JsonResponse({'cpu_data': cpu_percent(interval=1), 'memory_data': virtual_memory()[2]})


def get_pie(request):
    tag_data = []
    problem_data = models.ProblemData.objects.all()
    tag_count = {}

    for problem in problem_data:
        tags = (problem.Tags or '').split(',')
        for tag in tags:
            tag = tag.strip()
            if not tag:
                continue
            tag_count[tag] = tag_count.get(tag, 0) + 1

    for tag, count in tag_count.items():
        tag_data.append({'name': tag, 'value': count})

    rating_data = {'0-1000': 0, '1001-1500': 0, '1501-2000': 0, '2001-2500': 0, '2500-3000+': 0}
    for problem in problem_data:
        try:
            rating = int(problem.Rating)
            if rating <= 1000:
                rating_data['0-1000'] += 1
            elif 1001 <= rating <= 1500:
                rating_data['1001-1500'] += 1
            elif 1501 <= rating <= 2000:
                rating_data['1501-2000'] += 1
            elif 2001 <= rating <= 2500:
                rating_data['2001-2500'] += 1
            else:
                rating_data['2500-3000+'] += 1
        except Exception:
            continue

    rating_data_list = [{'name': key, 'value': value} for key, value in rating_data.items()]
    return JsonResponse({'tag_data': tag_data, 'rating_data': rating_data_list})


def send_problem(request):
    if request.method == "POST":
        user_id = request.session.get("user_id")
        problem_id = request.POST.get("problem_id")
        send_key = request.POST.get("send_key")
        if int(send_key) == 1:
            models.SendList.objects.filter(user_id=user_id, problem_id=problem_id).delete()
        else:
            models.SendList.objects.create(user_id=user_id, problem_id=problem_id)
        return JsonResponse({"Code": 0, "msg": "操作成功"})
    return JsonResponse({"Code": 1, "msg": "请求方式错误"})


def problem_expect(request):
    if request.method == "POST":
        tag = request.POST.get("tag")
        if tag == "None":
            tag = None
        user_id = request.session.get("user_id")
        user = models.UserList.objects.get(user_id=user_id)
        ret = models.UserExpect.objects.filter(user=user)
        if ret.exists():
            ret.update(tag=tag)
        else:
            models.UserExpect.objects.create(user=user, tag=tag)
        return JsonResponse({"Code": 0, "msg": "操作成功"})

    ret = models.UserExpect.objects.filter(user=request.session.get("user_id")).values()
    place = ret[0]['tag'] if len(ret) != 0 else ''
    return render(request, "expect.html", locals())


def get_recommend(request):
    user_id = request.session.get("user_id")
    if not user_id:
        return redirect('login')

    sync_status = "skip"
    sync_msg = ""
    if not models.SendList.objects.filter(user_id=user_id).exists():
        sync_status = "fallback"
        try:
            success, sync_msg, _ = sync_user_cf_data(user_id, request.session.get("user_name"))
            if success:
                sync_status = "success"
        except Exception as e:
            sync_msg = f"首次推荐前自动同步失败：{str(e)}"

    recommend_list, rating, algorithm = recommend_for_user(user_id)

    return render(request, "recommend.html", locals())


def api_recommend(request):
    user_id = request.session.get('user_id')
    if not user_id:
        return JsonResponse({"msg": "请先登录", "status": "error"}, status=401)

    sync_status = "skip"
    sync_msg = ""
    if not models.SendList.objects.filter(user_id=user_id).exists():
        sync_status = "fallback"
        try:
            success, sync_msg, _ = sync_user_cf_data(user_id, request.session.get("user_name"))
            if success:
                sync_status = "success"
        except Exception as e:
            sync_msg = f"首次推荐前自动同步失败：{str(e)}"

    recommend_list, rating, algorithm = recommend_for_user(user_id)

    response_data = {
        "user_id": user_id,
        "recommendations": recommend_list,
        "ratings": rating,
        "algorithm": algorithm,
        "sync_status": sync_status,
        "sync_msg": sync_msg
    }
    return JsonResponse(response_data)


def send_page(request):
    return render(request, "send_list.html")


def send_list(request):
    data = list(models.ProblemData.objects.filter(sendlist__user=request.session.get("user_id")).values())
    for send in data:
        send['send_key'] = 1
    if len(data) == 0:
        return JsonResponse({"code": 1, "msg": "没有找到数据", "count": "0", "data": []})
    return JsonResponse({"code": 0, "msg": "success", "count": str(len(data)), "data": data})


def pass_page(request):
    user_obj = models.UserList.objects.filter(user_id=request.session.get("user_id")).first()
    return render(request, "pass_page.html", locals())


def up_info(request):
    if request.method == "POST":
        user_name = request.POST.get("user_name")
        old_pass = request.POST.get("old_pass")
        pass_word = request.POST.get("pass_word")
        user_obj = models.UserList.objects.filter(user_id=request.session.get("user_id")).first()
        if old_pass != user_obj.pass_word:
            return JsonResponse({"Code": 0, "msg": "原密码错误"})
        models.UserList.objects.filter(user_id=request.session.get("user_id")).update(
            user_name=user_name,
            pass_word=pass_word
        )
        return JsonResponse({"Code": 0, "msg": "密码修改成功"})
    return JsonResponse({"Code": 1, "msg": "请求方式错误"})


def Heatmap(request):
    codeforces = sql.fetch_codeforces_data(request.session.get("user_id"))
    difficult_level = {}
    tags_level = {}

    for _, data in codeforces.items():
        if data["ac_count"] == 0:
            continue
        difficult = data["rating"]
        tags = data["tags"]
        difficult_level[difficult] = difficult_level.get(difficult, 0) + 1
        for tag in tags:
            tags_level[tag] = tags_level.get(tag, 0) + 1

    tag_level = sorted(tags_level.items(), key=operator.itemgetter(1), reverse=True)
    tag_list = [foo[0] for foo in tag_level]
    difficult_level = sorted(difficult_level.items(), key=lambda x: int(x[0]))
    difficult_list = [foo[0] for foo in difficult_level]

    individual_solved = [[0] * len(difficult_list) for _ in range(len(tag_list))]
    for _, data in codeforces.items():
        difficult = data["rating"]
        if difficult in difficult_list:
            difficult_id = difficult_list.index(difficult)
            tags = data["tags"]
            for tag in tags:
                if tag in tag_list:
                    tag_id = tag_list.index(tag)
                    individual_solved[tag_id][difficult_id] += 1

    num = []
    for i in range(len(individual_solved)):
        for j in range(len(individual_solved[i])):
            num.append([i, j, individual_solved[i][j]])

    image_data = {'tag_list': tag_list, 'difficult_list': difficult_list, 'num': num}
    return render(request, 'Heatmap.html', image_data)


def radar(request):
    codeforces = sql.fetch_codeforces_data(request.session.get("user_id"))

    ac_per = {'图论': 0, '数论': 0, '字符串': 0, '动态规划': 0, '数据结构': 0, '其他': 0}
    sub_num = {'图论': 0, '数论': 0, '字符串': 0, '动态规划': 0, '数据结构': 0, '其他': 0}
    ac_num = {'图论': 0, '数论': 0, '字符串': 0, '动态规划': 0, '数据结构': 0, '其他': 0}
    acc = {'图论': 0, '数论': 0, '字符串': 0, '动态规划': 0, '数据结构': 0, '其他': 0}

    tulun = ['dfs and similar', 'graphs', 'trees', 'shortest paths', '2-sat', 'flows', 'graph matchings']
    shulun = ['math', 'combinatorics', 'number theory', 'dsu', 'geometry', 'matrices', 'chinese remainder theorem', 'fft']
    qita = ['greedy', 'implementation', 'constructive algorithms', 'dp', 'brute force', 'binary search', 'sortings', 'games', 'probabilities', 'interactive', 'ternary search']
    zifu = ['strings', 'hashing', 'string suffix structures']
    dp_tags = ['dp']
    ds = ['data structures', 'two pointers', 'bitmasks', 'divide and conquer']

    for _, data in codeforces.items():
        tags = data["tags"]
        for tag in tags:
            if tag in tulun:
                key = '图论'
            elif tag in shulun:
                key = '数论'
            elif tag in zifu:
                key = '字符串'
            elif tag in dp_tags:
                key = '动态规划'
            elif tag in ds:
                key = '数据结构'
            elif tag in qita:
                key = '其他'
            else:
                continue

            if data["ac_count"] > 0:
                acc[key] += 1
                ac_num[key] += data["ac_count"]
            sub_num[key] += data["submission_count"]

    for key in ac_per.keys():
        ac_per[key] = ac_num[key] / sub_num[key] * 100 if sub_num[key] else 0

    image_data = {'acc': acc, 'ac_per': ac_per}
    return render(request, 'radar.html', image_data)


def chart(request):
    codeforces = sql.fetch_codeforces_data(request.session.get("user_id"))
    difficult_level = {}
    tags_level = {}

    for _, data in codeforces.items():
        if data["ac_count"] == 0:
            continue
        difficult = data["rating"]
        tags = data["tags"]
        difficult_level[difficult] = difficult_level.get(difficult, 0) + 1
        for tag in tags:
            tags_level[tag] = tags_level.get(tag, 0) + 1

    tag_level = sorted(tags_level.items(), key=operator.itemgetter(1), reverse=True)
    tag_list = [foo[0] for foo in tag_level]
    difficult_level = sorted(difficult_level.items(), key=lambda x: int(x[0]))
    difficult_list = [foo[0] for foo in difficult_level]

    image_data = {
        'tag_level': tag_level,
        'tag_list': tag_list,
        'difficult_level': difficult_level,
        'difficult_list': difficult_list
    }
    return render(request, "chart.html", image_data)


# ---- AI 助教 ----
def ai_assistant_page(request):
    user_id = request.session.get("user_id")
    if not user_id:
        return redirect('login')
    return render(request, "ai_assistant.html", {"user_id": user_id})


def api_ai_assistant(request):
    user_id = request.session.get("user_id")
    if not user_id and request.method == "POST":
        data = _read_request_data(request)
        user_id = str(data.get("user_id", "")).strip()
    if not user_id:
        return JsonResponse({"status": "error", "msg": "请先登录"}, status=401)

    from problem.recommender.ai_assistant import get_ai_assistant_data
    from problem.recommender.utils import get_user_selected_tags

    user = models.UserList.objects.filter(user_id=user_id).first()
    if not user:
        return JsonResponse({"status": "error", "msg": "用户不存在"}, status=404)

    user_rating = user.rating if user.rating is not None else 1500
    recommend_list, rating, algorithm = recommend_for_user(user_id)

    target_records = list(
        models.SendList.objects.filter(user=user, ac_count__gt=0)
        .select_related("problem")
    )
    selected_tags = get_user_selected_tags(user)

    data = get_ai_assistant_data(
        user_id, user_rating, algorithm, recommend_list,
        target_records, selected_tags
    )

    return JsonResponse({
        "status": "success",
        "user_id": user_id,
        "rating": user_rating,
        "algorithm": algorithm,
        "explanation": data["explanation"],
        "explanation_error": data["explanation_error"],
        "learning_path": data["learning_path"],
        "learning_path_error": data["learning_path_error"],
        "per_problem_reasons": data["per_problem_reasons"],
        "per_problem_reasons_error": data["per_problem_reasons_error"],
    })
