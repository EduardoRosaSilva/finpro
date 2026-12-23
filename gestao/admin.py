from django.contrib import admin

from .models import Cartao, MetaMensal, Pessoa, Transacao


@admin.register(Pessoa)
class PessoaAdmin(admin.ModelAdmin):
    list_display = ('nome', 'conta', 'is_titular', 'telefone')
    list_filter = ('is_titular',)
    search_fields = ('nome', 'conta')


@admin.register(Cartao)
class CartaoAdmin(admin.ModelAdmin):
    list_display = ('nome', 'conta', 'dia_fechamento', 'dia_vencimento')
    search_fields = ('nome', 'conta')


@admin.register(Transacao)
class TransacaoAdmin(admin.ModelAdmin):
    list_display = ('descricao', 'valor', 'tipo', 'data', 'dono', 'cartao', 'conta', 'recorrente')
    list_filter = ('tipo', 'categoria', 'recorrente')
    search_fields = ('descricao', 'conta', 'dono__nome')
    date_hierarchy = 'data'


@admin.register(MetaMensal)
class MetaMensalAdmin(admin.ModelAdmin):
    list_display = ('conta', 'valor')
    search_fields = ('conta',)

