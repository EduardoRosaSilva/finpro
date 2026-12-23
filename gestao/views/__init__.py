from django.utils import timezone

from gestao.services.cobranca import (
    construir_mensagem_cobranca_whatsapp,
    formatar_moeda_brl,
)
from gestao.services.financeiro import (
    analisar_inteligencia_cartoes,
    calcular_datas_ciclo_cartao,
    calcular_indicadores_contabeis,
    determinar_competencia_inicial,
    garantir_titular_conta,
    get_mes_fatura,
    obter_transacoes_competencia_conta,
)
from gestao.services.parcelamentos import (
    obter_data_para_competencia,
    obter_parcelas_relacionadas,
)
from gestao.services.seguranca import (
    disparar_email_confirmacao,
    encerrar_todas_sessoes_usuario,
    enviar_email_seguro,
    gerar_token_confirmacao_email,
    is_email_confirmado,
    marcar_email_como_confirmado,
)
from gestao.views.auth import (
    admin_login_protegido,
    confirmar_email_view,
    login_view,
    logout_view,
    recuperar_senha_view,
    redefinir_senha_confirmar_view,
    reenviar_confirmacao_email_view,
    reenviar_confirmacao_publica_view,
    registro_view,
    vincular_email_view,
)
from gestao.views.dashboard import dashboard
from gestao.views.lgpd import (
    excluir_conta_lgpd,
    exportar_dados_lgpd,
    exportar_relatorio_csv,
    limpar_dados_financeiros,
)
from gestao.views.parcelas import (
    antecipar_parcelas,
    excluir_cartao,
    excluir_transacao,
)
from gestao.views.public import (
    erro_404_personalizado,
    erro_500_personalizado,
    health_check,
    pagina_obrigado_view,
    politica_privacidade_view,
    robots_txt_view,
    sitemap_xml_view,
    termos_uso_view,
)

__all__ = [
    'timezone',
    'admin_login_protegido',
    'antecipar_parcelas',
    'confirmar_email_view',
    'construir_mensagem_cobranca_whatsapp',
    'dashboard',
    'determinar_competencia_inicial',
    'erro_404_personalizado',
    'erro_500_personalizado',
    'excluir_cartao',
    'excluir_conta_lgpd',
    'excluir_transacao',
    'exportar_dados_lgpd',
    'exportar_relatorio_csv',
    'formatar_moeda_brl',
    'gerar_token_confirmacao_email',
    'health_check',
    'is_email_confirmado',
    'limpar_dados_financeiros',
    'login_view',
    'logout_view',
    'marcar_email_como_confirmado',
    'pagina_obrigado_view',
    'politica_privacidade_view',
    'recuperar_senha_view',
    'redefinir_senha_confirmar_view',
    'reenviar_confirmacao_email_view',
    'reenviar_confirmacao_publica_view',
    'registro_view',
    'robots_txt_view',
    'sitemap_xml_view',
    'termos_uso_view',
    'vincular_email_view',
]
