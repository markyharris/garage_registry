from django.urls import path

from . import views

app_name = "registry"

urlpatterns = [
    path("", views.home, name="home"),
    path("r/<slug:slug>/", views.car_list, name="car_list"),
    path("r/<slug:slug>/summary/", views.registry_summary, name="registry_summary"),
    path("r/<slug:slug>/cars/<int:pk>/", views.car_detail, name="car_detail"),
]
