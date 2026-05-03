from django.db import models


class Indicator(models.Model):
    slug = models.SlugField(unique=True, verbose_name='Код показателя')
    name = models.CharField(max_length=255, verbose_name='Название')
    unit = models.CharField(max_length=100, blank=True, verbose_name='Единица измерения')
    country_count = models.IntegerField(default=0, verbose_name='Количество стран')
    is_included = models.BooleanField(default=False, verbose_name='Включён в индекс')
    group = models.CharField(max_length=10, blank=True, verbose_name='Группа')

    class Meta:
        ordering = ['name']
        verbose_name = 'Показатель'
        verbose_name_plural = 'Показатели'

    def __str__(self):
        return self.name


class Country(models.Model):
    code = models.CharField(max_length=10, blank=True, verbose_name='Код страны')
    name = models.CharField(max_length=255, unique=True, verbose_name='Название')

    class Meta:
        ordering = ['name']
        verbose_name = 'Страна'
        verbose_name_plural = 'Страны'

    def __str__(self):
        return self.name


class DataPoint(models.Model):
    indicator = models.ForeignKey(Indicator, on_delete=models.CASCADE, related_name='points', verbose_name='Показатель')
    country = models.ForeignKey(Country, on_delete=models.CASCADE, related_name='points', verbose_name='Страна')
    year = models.CharField(max_length=10, verbose_name='Год')
    value = models.FloatField(null=True, blank=True, verbose_name='Значение')

    class Meta:
        ordering = ['year']
        unique_together = ['indicator', 'country', 'year']
        verbose_name = 'Значение показателя'
        verbose_name_plural = 'Значения показателей'

    def __str__(self):
        return f"{self.country} {self.year}: {self.value}"


class IndexScore(models.Model):
    country = models.ForeignKey(Country, on_delete=models.CASCADE, related_name='index_scores', verbose_name='Страна')
    year = models.CharField(max_length=10, verbose_name='Год')
    score = models.FloatField(verbose_name='Индекс')
    components = models.JSONField(default=dict, verbose_name='Компоненты')

    class Meta:
        ordering = ['-year', '-score']
        unique_together = ['country', 'year']
        verbose_name = 'Индексная оценка'
        verbose_name_plural = 'Индексные оценки'

    def __str__(self):
        return f"{self.country} {self.year}: {self.score:.2f}"
