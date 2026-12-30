from datetime import date
from django import forms
import logging
import zlib
from zipfile import BadZipFile

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q, Count, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from . import services
from .models import Lote

log = logging.getLogger(__name__)


def historico(request):
    return Lote.objects.filter(usuario=request.user).defer("planilha", "resumo")


@never_cache
@require_GET
def dashboard(request):
    lotes = historico(request)
    totais = lotes.aggregate(lotes=Count("pk"), notas=Sum("notas", default=0),
                             itens=Sum("itens", default=0), divergencias=Sum("divergencias", default=0))
    hoje = timezone.localdate()
    marcos = [m for m in services.agenda() if m["dia"] >= hoje][:4]
    return render(request, "dashboard.html", {
        "lotes": lotes[:5], "totais": totais, "marcos": marcos, "hoje": hoje,
    })


@never_cache
@require_http_methods(["GET", "POST"])
def auditoria(request):
    if request.method == "POST":
        try:
            registro = services.processar(request.user, request.FILES.getlist("arquivos"), request.POST.get("fluxo"), request.FILES.get("sped"))
        except services.LoteInvalido as exc:
            log.warning("Lote recusado. %s", exc)
            messages.error(request, str(exc))
        except (BadZipFile, zlib.error, EOFError, ValueError, ArithmeticError, OSError, UnicodeError) as exc:
            log.warning("Falha ao conferir o lote (%s)", type(exc).__name__)
            messages.error(request, "Não foi possível concluir a análise. Confira o formato dos arquivos e as bases locais.")
        else:
            return redirect("lote", pk=registro.pk)
    page = Paginator(historico(request), 10).get_page(request.GET.get("page"))
    return render(request, "auditoria.html", {"page_obj": page, "lotes": page.object_list})


@never_cache
@require_GET
def lote(request, pk):
    registro = get_object_or_404(Lote.objects.defer("planilha"), usuario=request.user, pk=pk)
    linhas = registro.linhas.all()
    filtro = request.GET.get("resultado", "")
    if filtro in ("Divergência", "Atenção", "Conferido"):
        linhas = linhas.filter(resultado=filtro)
    q = request.GET.get("q", "").strip()[:100]
    if q:
        linhas = linhas.filter(Q(produto__icontains=q) | Q(nota__icontains=q) | Q(ncm__icontains=q)
                                | Q(cfop__icontains=q) | Q(classe__icontains=q) | Q(cst__icontains=q)
                                | Q(achados__icontains=q))
    page = Paginator(linhas, 30).get_page(request.GET.get("page"))
    return render(request, "lote.html", {
        "lote": registro, "linhas": page.object_list, "page_obj": page,
        "resumo": registro.resumo, "filtro": filtro, "q": q,
    })


@never_cache
@require_POST
def excluir_lote(request, pk):
    registro = get_object_or_404(historico(request), pk=pk)
    registro.delete()
    messages.success(request, "Lote e relatório excluídos do histórico.")
    return redirect("auditoria")


@never_cache
@require_GET
def relatorio(request, pk):
    registro = get_object_or_404(Lote.objects.only("planilha"), usuario=request.user, pk=pk)
    resposta = HttpResponse(bytes(registro.planilha),
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resposta["Content-Disposition"] = f'attachment; filename="Nascel_Correcoes_{pk}.xlsx"'
    return resposta


@never_cache
@require_GET
def consultas(request):
    q = request.GET.get("q", "").strip()[:160]
    tipo = request.GET.get("tipo", "Artigo")
    if tipo not in services.TIPOS:
        tipo = "Artigo"
    contexto = services.pesquisar(q, tipo)
    page = Paginator(contexto["resultados"], 20).get_page(request.GET.get("page"))
    contexto.update(q=q, tipo=tipo, tipos=services.TIPOS, resultados=page.object_list, page_obj=page)
    return render(request, "consultas.html", contexto)


@never_cache
@require_GET
def calendario(request):
    return render(request, "calendario.html", {"marcos": services.agenda(), "hoje": timezone.localdate()})




class Simulacao(forms.Form):
    emissao = forms.DateField(label="Data de emissão", initial=timezone.localdate,
                             widget=forms.DateInput(format="%Y-%m-%d",attrs={"type":"date"}))
    quantidade = forms.DecimalField(label="Quantidade",min_value=0,max_digits=10,decimal_places=3,initial=1)
    unitario = forms.DecimalField(label="Valor unitário (R$)",min_value=0,max_digits=12,decimal_places=2,initial=1000)
    uf = forms.DecimalField(label="IBS estadual (%)",min_value=0,max_value=100,decimal_places=4,required=False)
    municipal = forms.DecimalField(label="IBS municipal (%)",min_value=0,max_value=100,decimal_places=4,required=False)
    cbs = forms.DecimalField(label="CBS (%)",min_value=0,max_value=100,decimal_places=4,required=False)

    def clean(self):
        dados=super().clean()
        dia=dados.get("emissao")
        if dia and dia.year not in (2026,2027) and any(dados.get(k) is None for k in ("uf","municipal","cbs")):
            raise forms.ValidationError("Informe as três alíquotas para anos fora de 2026 e 2027.")
        return dados


@never_cache
@require_http_methods(["GET","POST"])
def simulador(request):
    import simulador_fiscal as fiscal
    form=Simulacao(request.POST if request.method=="POST" else None)
    contexto={"form":form}
    if request.method=="POST" and form.is_valid():
        valores=form.cleaned_data
        dia=valores["emissao"]
        padrao=("0.1","0","0.9") if dia.year==2026 else ("0.05","0.05","10.4")
        taxas=[valores[chave] if valores[chave] is not None else t
               for chave,t in zip(("uf","municipal","cbs"),padrao)]
        calculo=fiscal.calcular_item(dict(quantidade=valores["quantidade"],valor_unitario=valores["unitario"],
            p_ibs_uf=taxas[0],p_ibs_mun=taxas[1],p_cbs=taxas[2]))
        teste=date(2026,1,1)<=dia<date(2027,3,1)
        contexto.update(teste=teste,taxas=taxas,
            valores=[(nome,fiscal.moeda(calculo[k])) for nome,k in (
                ("Produtos","base"),("IBS","v_ibs"),("CBS","v_cbs"),("Total ilustrativo","base" if teste else "total"))])
    return render(request,"simulador.html",contexto)


@never_cache
@require_http_methods(["GET","POST"])
def danfe(request):
    if request.method=="POST":
        import danfe_rtc
        from simulador_fiscal import gerar_danfe_pdf
        from fpdf.errors import FPDFException
        arquivo=request.FILES.get("documento")
        if not arquivo or not arquivo.name.lower().endswith(".xml") or arquivo.size>5*services.MB:
            messages.error(request,"Selecione um XML de NF-e de até 5 MB.")
        else:
            try:
                dados=danfe_rtc.ler_nfe(arquivo.read(),arquivo.name)
                if len(dados["itens"])>500:
                    raise ValueError("Limite de itens")
                resposta=HttpResponse(gerar_danfe_pdf(dados),content_type="application/pdf")
                resposta["Content-Disposition"]='inline; filename="Danfe_Nascel.pdf"'
                return resposta
            except (FPDFException,ValueError,ArithmeticError,UnicodeError,IndexError) as exc:
                log.warning("DANFE não gerado (%s)",type(exc).__name__)
                messages.error(request,"Confira a chave, o modelo e o conteúdo do XML. Limite de 500 itens.")
    return render(request,"danfe.html")
