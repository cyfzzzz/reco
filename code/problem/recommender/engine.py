from problem import models
from .config import MIN_USERS_FOR_CF, MIN_SOLVED_FOR_CF, DEFAULT_TOP_N
from .cold_start import cold_start_recommend
from .collaborative import collaborative_recommend


def recommend_for_user(user_id, top_n=DEFAULT_TOP_N):
    try:
        user = models.UserList.objects.get(user_id=user_id)
    except models.UserList.DoesNotExist:
        return [], 1500, "no-user"

    rating = user.rating if user.rating is not None else 1500

    total_users = models.UserList.objects.count()
    solved_count = models.SendList.objects.filter(
        user=user,
        ac_count__gt=0
    ).count()

    if total_users < MIN_USERS_FOR_CF or solved_count < MIN_SOLVED_FOR_CF:
        recommend_list = cold_start_recommend(user, top_n)
        return recommend_list, int(rating), "KG-ColdStart"

    recommend_list = collaborative_recommend(user, top_n)
    return recommend_list, int(rating), "Vector-CF-KG-Time"