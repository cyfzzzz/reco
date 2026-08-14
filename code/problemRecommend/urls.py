from django.contrib import admin
from django.urls import path, re_path
from problem import views

urlpatterns = [
    path('admin/', admin.site.urls),

    # Session-based recommend API (existing)
    path('api/recommend/', views.api_recommend, name='api_recommend'),

    # Hydro APIs (no session required)
    path('api/hydro/resolve_user/', views.api_hydro_resolve_user, name='api_hydro_resolve_user'),
    path('api/hydro/recommend/', views.api_hydro_recommend, name='api_hydro_recommend'),

    re_path(r'^$', views.login),
    path('login/', views.login, name='login'),
    path('register/', views.register, name='register'),
    path('logout/', views.logout, name='logout'),
    path('index/', views.index, name='index'),
    path('welcome/', views.welcome, name='welcome'),
    path('start_spider/', views.start_spider, name='start_spider'),

    path('problem_list/', views.problem_list, name='problem_list'),
    re_path(r'^get_problem_list/$', views.get_problem_list, name='get_problem_list'),
    path('get_psutil/', views.get_psutil, name='get_psutil'),
    path('get_pie/', views.get_pie, name='get_pie'),
    path('send_problem/', views.send_problem, name='send_problem'),
    path('problem_expect/', views.problem_expect, name='problem_expect'),
    path('get_recommend/', views.get_recommend, name='get_recommend'),
    path('send_list/', views.send_list, name='send_list'),
    path('send_page/', views.send_page, name='send_page'),
    path('pass_page/', views.pass_page, name='pass_page'),
    path('up_info/', views.up_info, name='up_info'),
    path('Heatmap/', views.Heatmap, name='Heatmap'),
    path('radar/', views.radar, name='radar'),
    path('chart/', views.chart, name='chart'),

    # AI 助教
    path('ai_assistant/', views.ai_assistant_page, name='ai_assistant_page'),
    path('api/ai/assistant/', views.api_ai_assistant, name='api_ai_assistant'),
]
