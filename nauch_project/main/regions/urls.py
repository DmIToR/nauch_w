from django.urls import path
from . import views

urlpatterns = [
    path('', views.index, name='index'),
    path('map/', views.map_view, name='map'),
    path('api/map-data/', views.api_map_data, name='api_map_data'),
    path('country/<int:country_id>/', views.country_detail, name='country_detail'),
    path('methodology/', views.methodology, name='methodology'),
    path('about/', views.about, name='about'),
    path('compare/', views.compare_select, name='compare_select'),
    path('compare-result/', views.compare_result, name='compare_result'),
]
