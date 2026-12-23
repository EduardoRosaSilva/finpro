from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache


@never_cache
def health_check(request):
    return JsonResponse({
        'status': 'ok',
        'service': 'finpro-web',
        'timestamp': timezone.now().isoformat(),
    })


def robots_txt_view(request):
    base_url = request.build_absolute_uri('/').rstrip('/')
    linhas = [
        'User-agent: *',
        'Allow: /login/',
        'Allow: /registro/',
        'Allow: /privacidade/',
        'Allow: /termos/',
        'Disallow: /lgpd/',
        'Disallow: /exportar-csv/',
        f'Sitemap: {base_url}/sitemap.xml',
    ]
    return HttpResponse('\n'.join(linhas), content_type='text/plain; charset=utf-8')


def sitemap_xml_view(request):
    base_url = request.build_absolute_uri('/').rstrip('/')
    hoje_iso = timezone.localdate().isoformat()
    rotas_publicas = [
        reverse('login'),
        reverse('registro'),
        reverse('politica_privacidade'),
        reverse('termos_uso'),
    ]
    xml_items = ''.join([
        f'<url><loc>{base_url}{rota}</loc><lastmod>{hoje_iso}</lastmod>'
        '<changefreq>monthly</changefreq><priority>0.8</priority></url>'
        for rota in rotas_publicas
    ])
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{xml_items}</urlset>'
    )
    return HttpResponse(xml, content_type='application/xml; charset=utf-8')


def politica_privacidade_view(request):
    return render(request, 'gestao/privacidade.html')


def termos_uso_view(request):
    return render(request, 'gestao/termos.html')


@never_cache
@login_required(login_url='login')
def pagina_obrigado_view(request):
    return render(request, 'gestao/obrigado.html')


def erro_404_personalizado(request, exception=None):
    return render(request, 'gestao/404.html', status=404)


def erro_500_personalizado(request):
    return render(request, '500.html', status=500)
