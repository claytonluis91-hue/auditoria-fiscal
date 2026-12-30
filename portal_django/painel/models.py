import uuid
from django.conf import settings
from django.db import models


class Lote(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    criado_em = models.DateTimeField(auto_now_add=True)
    nome = models.CharField(max_length=255)
    fluxo = models.CharField(max_length=7, choices=[("ENTRADA", "Entrada"), ("SAIDA", "Saída")])
    notas = models.PositiveIntegerField()
    itens = models.PositiveIntegerField()
    divergencias = models.PositiveIntegerField()
    alertas = models.PositiveIntegerField()
    resumo = models.JSONField(default=list)
    planilha = models.BinaryField()

    class Meta:
        ordering = ["-criado_em"]
        indexes = [models.Index(fields=["usuario", "-criado_em"])]


class Item(models.Model):
    lote = models.ForeignKey(Lote, on_delete=models.CASCADE, related_name="linhas")
    nota = models.CharField(max_length=20)
    item = models.CharField(max_length=10)
    produto = models.CharField(max_length=255)
    ncm = models.CharField(max_length=16)
    cfop = models.CharField(max_length=8)
    cst = models.CharField(max_length=6)
    classe = models.CharField(max_length=12)
    ibs = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    cbs = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    resultado = models.CharField(max_length=16)
    achados = models.TextField()

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["lote", "resultado"])]
