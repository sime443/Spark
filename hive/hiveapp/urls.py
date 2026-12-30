from django.urls import include, path

from . import accounts, agent_views, colab, exchange_views, nectar, notebook, observer, project_plan, views
from . import workshop_views

urlpatterns = [
    path("api/v1/", include("hiveapp.api")),
    path("exchange/", exchange_views.exchange_home, name="exchange"),
    path("tasks/<int:ident>/exchange/", exchange_views.task_exchange, name="task_exchange"),
    path("", views.board, name="board"),
    path("observer/", observer.dashboard, name="observer"),
    path("observer/data/", observer.snapshot, name="observer_data"),
    path("plan/", project_plan.planner, name="planner"),
    path("tasks/<int:ident>/plan/", project_plan.planner, name="planner_split"),
    path("setup/", accounts.register, name="setup"),
    path("join/", accounts.join, name="join"),
    path("team/", accounts.team, name="team"),
    path("account/password/", accounts.change_password, name="password_change"),
    path("agents/", agent_views.agent_overview, name="agent_overview"),
    path("colab/", colab.room, name="colab"),
    path("notebook/", notebook.notes, name="notebook"),
    path("notebook/recall/", notebook.recall, name="recall"),
    path("tasks/<int:ident>/agents/", agent_views.agents, name="agents"),
    path("tasks/<int:ident>/workshop/", workshop_views.workshop, name="workshop"),
    path("login/", accounts.sign_in, name="login"),
    path("logout/", accounts.sign_out, name="logout"),
    path("caught-up/", views.caught_up, name="caught_up"),
    path("tasks/<int:ident>/images/<int:pk>/", views.image, name="task_image"),
    path("updates/", views.updates, name="updates"),
    path("progress/data/", views.progress_data, name="progress_data"),
    path("tasks/<int:ident>/", views.brick, name="brick"),
    path("tasks/<int:ident>/act/", views.act, name="act"),
    path("assets/<str:name>", views.asset, name="asset"),
    path("nectar/", nectar.legacy, name="nectar"),
    path("nectar/workroom/", nectar.legacy),
    path("nectar/<path:name>", nectar.asset),
]
