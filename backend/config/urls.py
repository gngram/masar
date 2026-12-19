import os
from django.conf import settings
from django.urls import path, include, re_path
from django.http import HttpResponse, JsonResponse
from django.views.static import serve

def serve_page(template_name):
    def view(request):
        file_path = os.path.join(settings.BASE_DIR, 'frontend', 'pages', template_name)
        if os.path.exists(file_path):
            with open(file_path, 'rb') as f:
                resp = HttpResponse(f.read(), content_type='text/html; charset=utf-8')
                resp['Cache-Control'] = 'no-cache'
                return resp
        return HttpResponse(f"Page {template_name} not found", status=404)
    return view


def serve_static_no_cache(request, path, document_root=None):
    resp = serve(request, path, document_root=document_root)
    resp['Cache-Control'] = 'no-cache'
    return resp

def healthz(request):
    from backend.masar_core.managers.database_manager import DatabaseManager
    healthy, db_status = DatabaseManager.check_health()
    return JsonResponse({
        "status": "healthy" if healthy else "degraded",
        "database": db_status,
        "service": "masar-manufacturing-portal",
        "engine": "python-django-masar",
        "auth": "bearer-token"
    }, status=200 if healthy else 503)

urlpatterns = [
    # Health probe
    path('healthz', healthz, name='healthz'),

    # REST APIs namespace /api/v1/
    path('api/v1/', include('backend.apps.identity.urls')),
    path('api/v1/', include('backend.apps.stock.urls')),
    path('api/v1/', include('backend.apps.production.urls')),
    path('api/v1/', include('backend.apps.procurement.urls')),
    path('api/v1/', include('backend.apps.customization.urls')),

    # Frontend HTML Pages
    path('', serve_page('index.html'), name='root'),
    path('index.html', serve_page('index.html'), name='index'),
    path('about', serve_page('about.html'), name='about_alias'),
    path('about.html', serve_page('about.html'), name='about'),
    path('production', serve_page('production.html'), name='production_alias'),
    path('production.html', serve_page('production.html'), name='production'),
    path('stock', serve_page('stock.html'), name='stock_alias'),
    path('stock.html', serve_page('stock.html'), name='stock'),
    path('procurement', serve_page('procurement.html'), name='procurement_alias'),
    path('procurement.html', serve_page('procurement.html'), name='procurement'),
    path('settings', serve_page('settings.html'), name='settings_alias'),
    path('settings.html', serve_page('settings.html'), name='settings'),
    path('pipeline', serve_page('pipeline.html'), name='pipeline_alias'),
    path('pipeline.html', serve_page('pipeline.html'), name='pipeline'),
    path('stage', serve_page('stage.html'), name='stage_alias'),
    path('stage.html', serve_page('stage.html'), name='stage'),
    path('instructions', serve_page('instructions.html'), name='instructions_alias'),
    path('instructions.html', serve_page('instructions.html'), name='instructions'),
    path('build', serve_page('build.html'), name='build_alias'),
    path('build.html', serve_page('build.html'), name='build'),

    # Static assets serving (no-cache ensures ES6 modules and CSS revalidate cleanly)
    re_path(r'^css/(?P<path>.*)$', serve_static_no_cache, {'document_root': os.path.join(settings.BASE_DIR, 'frontend', 'css')}),
    re_path(r'^js/(?P<path>.*)$', serve_static_no_cache, {'document_root': os.path.join(settings.BASE_DIR, 'frontend', 'js')}),
    re_path(r'^assets/(?P<path>.*)$', serve, {'document_root': os.path.join(settings.BASE_DIR, 'frontend', 'assets')}),
]
