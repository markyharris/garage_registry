from django.urls import path

from . import views

app_name = "registry"

urlpatterns = [
    path("", views.home, name="home"),
    path("accounts/signup/", views.signup, name="signup"),
    path(
        "accounts/verify-email/<uidb64>/<token>/",
        views.verify_email,
        name="verify_email",
    ),
    path(
        "accounts/resend-verification/",
        views.resend_verification,
        name="resend_verification",
    ),
    path("my-cars/", views.my_cars, name="my_cars"),
    path("moderation/", views.moderation, name="moderation"),
    path(
        "r/<slug:slug>/moderators/",
        views.registry_moderators,
        name="registry_moderators",
    ),
    path("r/<slug:slug>/", views.car_list, name="car_list"),
    path("r/<slug:slug>/summary/", views.registry_summary, name="registry_summary"),
    path("r/<slug:slug>/research/", views.registry_research, name="registry_research"),
    path("r/<slug:slug>/research/vin-decoder/", views.vin_decoder, name="vin_decoder"),
    path("r/<slug:slug>/research/x19-facts/", views.x19_facts, name="x19_facts"),
    path("r/<slug:slug>/research/factory-data/", views.x19_factory_data, name="x19_factory_data"),
    path("r/<slug:slug>/add/", views.car_add, name="car_add"),
    path("r/<slug:slug>/cars/<int:pk>/", views.car_detail, name="car_detail"),
    path("r/<slug:slug>/cars/<int:pk>/claim/", views.claim_car, name="claim_car"),
    path("r/<slug:slug>/cars/<int:pk>/edit/", views.car_edit, name="car_edit"),
    path(
        "r/<slug:slug>/cars/<int:pk>/photos/add/",
        views.photo_upload,
        name="photo_upload",
    ),
    path(
        "r/<slug:slug>/cars/<int:pk>/photos/<int:photo_pk>/delete/",
        views.photo_delete,
        name="photo_delete",
    ),
    path(
        "r/<slug:slug>/cars/<int:pk>/photos/<int:photo_pk>/move/<str:direction>/",
        views.photo_move,
        name="photo_move",
    ),
    path(
        "r/<slug:slug>/cars/<int:pk>/sold/",
        views.car_mark_sold,
        name="car_mark_sold",
    ),
    path(
        "r/<slug:slug>/cars/<int:pk>/withdraw/",
        views.car_withdraw,
        name="car_withdraw",
    ),
    path("r/<slug:slug>/cars/<int:pk>/report/", views.flag_car, name="flag_car"),
]
