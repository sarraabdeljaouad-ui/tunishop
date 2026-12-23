"""Adresses du site : l'administration sous /admin/, la boutique à la racine."""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("boutique.urls")),
]
