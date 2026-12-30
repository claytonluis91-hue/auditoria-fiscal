from django.contrib.auth import views as auth
from django.urls import path
from painel import views

urlpatterns = [
    path("danfe/", views.danfe, name="danfe"),
    path("simulador/", views.simulador, name="simulador"),
    path("entrar/", auth.LoginView.as_view(), name="login"),
    path("sair/", auth.LogoutView.as_view(), name="logout"),
    path("", views.dashboard, name="dashboard"),
    path("auditoria/", views.auditoria, name="auditoria"),
    path("auditoria/<uuid:pk>/", views.lote, name="lote"),
    path("auditoria/<uuid:pk>/relatorio/", views.relatorio, name="relatorio"),
    path("auditoria/<uuid:pk>/excluir/", views.excluir_lote, name="excluir_lote"),
    path("consultas/", views.consultas, name="consultas"),
    path("calendario/", views.calendario, name="calendario"),
]
