from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .viewsets import CityListView, PassageViewSet

router = DefaultRouter()
router.register(r"", PassageViewSet, basename="passage")

urlpatterns = [
    path("city/", CityListView.as_view(), name="city-list"),
    path("", include(router.urls)),
]
