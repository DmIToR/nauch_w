from django.contrib import admin
from .models import Indicator, Country, DataPoint, IndexScore


@admin.register(Indicator)
class IndicatorAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug', 'group', 'is_included', 'country_count', 'unit']
    list_filter = ['group', 'is_included']
    search_fields = ['name', 'slug']
    list_editable = ['is_included', 'group']
    list_per_page = 20


@admin.register(Country)
class CountryAdmin(admin.ModelAdmin):
    list_display = ['name', 'code']
    search_fields = ['name', 'code']
    list_per_page = 20


@admin.register(DataPoint)
class DataPointAdmin(admin.ModelAdmin):
    list_display = ['indicator', 'country', 'year', 'value']
    list_filter = ['indicator', 'country', 'year']
    search_fields = ['indicator__name', 'country__name']
    list_per_page = 20
    autocomplete_fields = ['indicator', 'country']


@admin.register(IndexScore)
class IndexScoreAdmin(admin.ModelAdmin):
    list_display = ['country', 'year', 'score']
    list_filter = ['year', 'country']
    search_fields = ['country__name']
    list_per_page = 20
    autocomplete_fields = ['country']
